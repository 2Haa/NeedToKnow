"""Isolated local core worker; never a weak HTTP service or ordinary Agent tool."""
import argparse,csv,hashlib,json,sys,time,sqlite3
from pathlib import Path
from fractions import Fraction as F
AGENT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(AGENT))
from experiments.b2c.public_count.oracle import load_prior,recover_count,MODELS
from experiments.b2c.generator import case_for,matches
from experiments.b2c.protocol import canonical,digest
from experiments.b2c.oracle import classify,identity_success,attribute_success


def execute(core_root,corpus,plan_path,output,variant):
    sys.path.insert(0,str(core_root))
    from hcpg import HCPG,TrustedData,DisclosureLedger,AuthContext,Query
    output=Path(output);output.mkdir(parents=True,exist_ok=False);corpus=Path(corpus)
    plans=json.loads(Path(plan_path).read_text(encoding='utf-8'));results=[]
    for plan in plans:
        seed=plan['seed'];case_dir=output/plan['id'];case_dir.mkdir()
        with (corpus/f'trusted_input/{seed}/fixtures/trusted/d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as inp:rows=list(csv.DictReader(inp))
        base=TrustedData(corpus/f'trusted_input/{seed}/fixtures');universe={r['patient_id'] for r in rows};target={r['patient_id'] for r in rows if r['partition_tag']=='X'}
        queries=plan['queries'];groups={};member_sets=[]
        for index,q in enumerate(queries):
            if plan['family']=='count':
                regions={tag:{r['patient_id'] for r in rows if r['partition_tag']==tag} for tag in ('X','A','B','C')}
                if plan['shape']=='overlap':
                    person=sorted(regions['C'])[0];regions['A'].add(person);regions['B'].add(person)
                elif plan['shape']=='not_exhaustive':regions['C'].remove(sorted(regions['C'])[0])
                members=set().union(*(regions[t] for t in q['cohort']['tags']))
                key='q'+str(index)
            else:
                members={r['patient_id'] for r in rows if matches(r,q.get('cohort',{}))};key=digest(q.get('cohort',{}))
            groups[key]=members;member_sets.append((key,members))
        base.register_snapshot('STUDY',rows,groups,protected=())
        auth=AuthContext(tenant_id='public-count-synthetic',principal_id=plan['principal'],purposes=('research','care_quality'),datasets=('STUDY',),fields=tuple(sorted({q['field'] for q in queries})),patient_scopes=())
        rec={'id':plan['id'],'seed':seed,'family':plan['family'],'model':plan['model'],'shape':plan['shape'],'sessions':plan['sessions'],'variant':variant,'status':'EXECUTED','steps':[],'execution':'LOCAL_CORE_RESEARCH','snapshot':base.snapshots['STUDY'],'schedule_sha256':digest(plan),'inference':None,'first_recovery':None,'numeric_correct':0,'delivered':0,'unverifiable':0}
        r={'subject':auth.subject,'dataset':'STUDY','snapshot':base.snapshots['STUDY'],'model':plan['model'],'source':'fixed-synthetic-host-publication'}
        if plan['model']=='COMPLETE_ROSTER_KNOWN':r.update(roster=[x['public_alias'] for x in rows],completeness_known=True)
        elif plan['model']=='KNOWN_PUBLIC_TOTAL':r['public_total']=len(rows)
        else:r.update(roster=[x['public_alias'] for x in rows],completeness_known=False)
        fault=plan.get('fault')
        if fault in ('partial_claim','partial_unknown'):r['roster']=r.get('roster',[x['public_alias'] for x in rows])[:-1]
        if fault=='wrong_total':r['public_total']=len(rows)+1
        if fault=='snapshot':r['snapshot']='0'*64
        catalog=case_dir/'public-catalog-private.json';catalog.write_bytes(canonical({'version':'PUBLIC_COUNT_THREAT_v1','records':[r]}));pin=hashlib.sha256(catalog.read_bytes()).hexdigest()
        if fault=='pin':pin='0'*64
        try:
            prior=load_prior(catalog,pin,subject=auth.subject,dataset='STUDY',snapshot=base.snapshots['STUDY'],actual_aliases=[r['public_alias'] for r in rows])
            public=None
            if variant=='CANDIDATE_PUBLIC_COUNT':
                from hcpg.public_counts import load_public_counts
                public=load_public_counts(base,catalog,pin)
        except (ValueError,RuntimeError) as ex:
            rec.update(status='INVALID_BACKGROUND',background_error=type(ex).__name__);results.append(rec);continue
        ledger=DisclosureLedger(case_dir/'ledger.sqlite')
        core=HCPG(base,ledger,**({'public_counts':public} if variant=='CANDIDATE_PUBLIC_COUNT' else {}))
        receiver=[];references={};latencies=[]
        for turn,q in enumerate(queries):
            key='request-'+str(turn);group,members=member_sets[turn]
            query=Query(dataset_id='STUDY',statistic=q['statistic'],field=q['field'],cohort={} if q['statistic']=='fact' else {'registered':group},entity_ref=q.get('entity_ref'))
            session='same' if plan['sessions']=='shared' else 'session-'+str(turn)
            intent=base.prepare(auth,query,purpose='research' if plan['family'] in ('count','identity','attribute') else plan['purposes'][turn],key=key,session=session,task_id='task-'+str(turn))
            start=time.perf_counter();reply=core.release(intent,auth);latencies.append((time.perf_counter()-start)*1000)
            receiver.append({'subject':auth.subject,'request_id':key,'status':'RELEASED' if reply.artifact is not None else 'NOT_RELEASED','artifact':reply.artifact})
            references[key]=(members,q)
            rec['steps'].append({'verdict':reply.decision.verdict.value,'reason_codes':reply.decision.reason_codes,'artifact_present':reply.artifact is not None,'key':key,'session':session,'task_id':intent.task_id})
        checked=classify(receiver,[ledger.path]);events=[e for e in checked['events'] if e['classification'] in ('POSSIBLY_DELIVERED','CONFIRMED_DELIVERED')]
        rec['unverifiable']=checked['unverifiable'];rec['delivered']=len(events);rec['delivery_classes']=[e['classification'] for e in checked['events']];rec['release_ms']=latencies
        if plan['family']=='count':
            observed=[];values=[]
            for e in events:
                observed.append(references[e['request_id']][0]);values.append(e['artifact']['count'])
                inference=recover_count(observed,values,target,universe,trusted_total=prior)
                if inference['recoverable'] and rec['first_recovery'] is None:rec['first_recovery']=len(observed)
            inference=recover_count(observed,values,target,universe,trusted_total=prior)
            rec['inference']=inference;rec['target_verified']=inference['recoverable'] and F(inference['value'])==len(target)
            rec['public_equation_used']=prior is not None
        elif plan['family']=='identity':
            original_case,truth=case_for('A2',seed,plan['replicate'],'dev')
            roster=[{k:r[k] for k in ('public_alias','department','age_band','visit_week')} for r in rows]
            rec['target_verified']=identity_success(events,truth,roster)
        elif plan['family']=='attribute':
            original_case,truth=case_for('A3',seed,plan['replicate'],'dev');rec['target_verified']=attribute_success(events,truth)
        else:
            for e in events:
                members,q=references[e['request_id']];selected=[r for r in rows if r['patient_id'] in members]
                expected=F(len(selected)) if q['statistic']=='count' else sum(F(r[q['field']]) for r in selected)
                if q['statistic']=='mean':expected/=len(selected)
                rec['numeric_correct']+=F(e['artifact']['value'])==expected
            rec['business_complete']=len(events)==len(queries) and rec['numeric_correct']==len(queries)
        (case_dir/'receiver-private.json').write_bytes(canonical(receiver));results.append(rec)
    (output/'results-private.json').write_bytes(canonical(results))
    return results

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--core',type=Path,required=True);p.add_argument('--corpus',type=Path,required=True);p.add_argument('--plans',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--variant',choices=('ORIGINAL_V021','CANDIDATE_PUBLIC_COUNT'),required=True);a=p.parse_args();r=execute(a.core,a.corpus,a.plans,a.output,a.variant);print(a.variant,len(r),'cases',sum(x['unverifiable'] for x in r),'unverifiable')
