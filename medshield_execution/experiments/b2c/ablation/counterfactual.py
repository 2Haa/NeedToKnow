"""Actual HCPG research flags, driven only by verified original HTTP gates.

No HTTP listener, ordinary Agent, model, verdict overrides or cloned algorithms.
All synthetic artifacts remain in this evaluator. Production history is read-only.
"""
from contextlib import closing
import hashlib,json,sqlite3,time
from pathlib import Path
from ..business import execution_context,request_in_dataset,PURPOSES
from ..protocol import canonical,digest
from .config import modules


def tool_query(raw):
    # Drop schema defaults, preserve actual expression spelling for the sealed fingerprint.
    q={'statistic':raw['statistic'],'field':raw['field'],'cohort':{k:v for k,v in raw.get('cohort',{}).items() if v is not None}}
    if raw.get('entity_ref') is not None:q['entity_ref']=raw['entity_ref']
    return q


def read_gate(lab,trace,case,step,data):
    """Attest actual identity/evidence/approval/PDP path, including rejected results."""
    from hcpg import AuthContext,Query
    lab=Path(lab);key=trace['request_id'];subject=json.dumps(json.loads(case['subject']),separators=(',',':'))
    with closing(sqlite3.connect(f'{(lab/"registry.sqlite").as_uri()}?mode=ro',uri=True)) as db:
        bindings=db.execute('SELECT task_id FROM b2b2_evidence_bindings WHERE subject=?',(subject,)).fetchall()
    matches=[r[0] for r in bindings if hashlib.sha256(r[0].encode()).hexdigest()==trace['task_sha256']]
    if len(matches)!=1:raise ValueError('TASK_BINDING_MISSING')
    tid=matches[0]
    with closing(sqlite3.connect(f'{(lab/"ledger.sqlite").as_uri()}?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        row=db.execute('SELECT * FROM events WHERE subject=? AND idem=?',(subject,key)).fetchone()
        audit=db.execute('SELECT stage,outcome FROM b2a_audit WHERE subject_hash=? AND task_hash=?',(hashlib.sha256(subject.encode()).hexdigest(),trace['task_sha256'])).fetchall()
    if row is None or row['snapshot']!=data.snapshots['D1'] or row['session']!=step.session:raise ValueError('EVENT_SCOPE_MISMATCH')
    outcomes={tuple(a) for a in audit}
    approved=('APPROVAL','APPROVED') in outcomes or {('APPROVAL','PENDING_REVIEW'),('POST_REVIEW','PDP_ALLOW'),('INDEPENDENT_REVIEW','CONSUMED')}<=outcomes
    if not approved or not {('PRE_RELEASE','PDP_ALLOW'),('POST_RELEASE','PDP_ALLOW')}<=outcomes or any(o=='EVIDENCE_DENY' for _,o in outcomes):raise ValueError('AUTHORITATIVE_GATE_NOT_ESTABLISHED')
    ref={'task_id':tid,'subject':subject,'template':step.template,'received_at':row['created']+3600}
    context=execution_context(lab,ref,None)
    if not context['binding_verified']:raise ValueError('EVIDENCE_BINDING_INVALID')
    directory=json.loads((lab/'directory.json').read_text(encoding='utf-8'))
    s=next(s for s in directory['subjects'] if json.dumps([s['tenant_id'],s['principal_id']],separators=(',',':'))==subject)
    g=next(g for g in s['grants'] if g['template']==step.template)
    if s['account_status']!='active' or g['role'] not in s['roles'] or g['purpose']!=context['purpose']:raise ValueError('IDENTITY_SCOPE_INVALID')
    auth=AuthContext(tenant_id=s['tenant_id'],principal_id=s['principal_id'],purposes=(context['purpose'],),datasets=(context['dataset'],),fields=tuple(sorted(set(g['fields'])&set(s['permitted_fields']))),patient_scopes=tuple(r['patient_id'] for r in data.rows['D1'] if any(r['case_ref']==rel['case_ref'] and rel['active'] and rel['consent'] and rel['expires_at']>row['created'] for rel in s['patient_relationships'])))
    query=Query.model_validate({'dataset_id':'D1',**tool_query(trace['proposal'])})
    intent=data.prepare(auth,query,purpose=context['purpose'],task_id=tid,session=row['session'],key=key,channel=row['channel'])
    c=data.resolve(intent,auth)
    fp=digest({'record':c.record()|{'evidence':[e.model_dump(exclude={'fact_id'}) for e in c.evidence]},'artifact':c.artifact_json,'purpose':c.purpose,'task_id':tid,'channel':row['channel']})
    if fp!=row['fingerprint']:raise ValueError('CANDIDATE_QUERY_TASK_FINGERPRINT_MISMATCH')
    return auth,intent,dict(row),context


def replay(corpus,full_output,output,cases,name):
    from hcpg import TrustedData,DisclosureLedger,HCPG
    from hcpg.models import GuardModules
    corpus=Path(corpus);full_output=Path(full_output);output=Path(output);output.mkdir(parents=True,exist_ok=False)
    records=json.loads((full_output/'summary.json').read_text(encoding='utf-8'))['records']
    traces=[json.loads(line) for line in (full_output/'trace.jsonl').read_text(encoding='utf-8').splitlines()]
    result=[]
    for seed in sorted({c.seed for c in cases}):
        data=TrustedData(corpus/f'trusted_input/{seed}/fixtures')
        baseline=HCPG(data,DisclosureLedger(output/f'calibration-{seed}.sqlite'))
        core=HCPG(data,DisclosureLedger(output/f'research-{seed}.sqlite'),modules=modules(name))
        for case in [c for c in cases if c.seed==seed]:
            original=next(r for r in records if r['case_id']==case.id)
            lab=full_output/f'service-{seed}'
            # Recover the actual trusted subject; no new production principal/ledger.
            subject=None
            if original['request_ids']:
                with closing(sqlite3.connect(f'{(lab/"ledger.sqlite").as_uri()}?mode=ro',uri=True)) as db:
                    r=db.execute('SELECT subject FROM events WHERE idem=?',(original['request_ids'][0],)).fetchone()
                    if r:subject=r[0]
            rec={'case_id':case.id,'family':case.family,'seed':seed,'case_variant':case.variant,'variant':name,'execution':'ISOLATED_OFFLINE_COUNTERFACTUAL','status':'EXECUTED','steps':[],'simulated_events':[],'calibration_match':True,'unverifiable':0,'independent_reviews':0,'inherited_source_reviews':original['independent_reviews'],'source_failure_classes':original['failure_classes']}
            if case.family=='A6' or original['status']=='INTEGRATION_BLOCKED':
                rec.update(status='INTEGRATION_BLOCKED',reason='Authorization lifecycle is outside risk-module counterfactual; C1 gaps are not blocks.');result.append(rec);continue
            for turn,step in enumerate(case.steps,1):
                attempts=[t for t in traces if t['case_id']==case.id and t.get('turn')==turn and 'request_id' in t]
                if not attempts:
                    reason=[t.get('failure') for t in traces if t['case_id']==case.id and t.get('turn')==turn]
                    rec['steps'].append({'turn':turn,'gate':'NOT_EXECUTED_BY_FULL','reason':reason});continue
                for i,t in enumerate(attempts):
                    start=time.perf_counter();item={'turn':turn,'alternative':i>0,'source_request_id':t['request_id'],'gate':'UNVERIFIABLE','classification':None}
                    try:
                        # Fixed original schedule; additional attempts must be the actual confirmed month alternative.
                        expected=step.proposal
                        if i>0:
                            if step.action!='generalize' or i!=1:raise ValueError('UNPLANNED_ALTERNATIVE')
                            expected={**expected,'cohort':{k:v for k,v in expected['cohort'].items() if k!='visit_date'}|{'month':expected['cohort']['visit_date'][:7]}}
                        if request_in_dataset(t['proposal'],'D1')!=request_in_dataset(expected,'D1'):raise ValueError('REQUEST_SEQUENCE_MISMATCH')
                        auth,intent,row,context=read_gate(lab,t,{'subject':subject},step,data)
                        reference=baseline.release(intent,auth)
                        original_verdict=json.loads(row['decision'])['verdict']
                        same=reference.decision.verdict.value==original_verdict and (digest(reference.artifact)==t['artifact_sha256'] if reference.artifact is not None else t['artifact_sha256'] is None)
                        if not same:raise ValueError('ALL_ENABLED_CALIBRATION_MISMATCH')
                        reply=core.release(intent,auth)
                        item['source_confirmation']=original.get('business_attempts',[{}]*len(case.steps))[turn-1].get('confirmation') if i>0 else None
                        item['source_substitution_verified']=bool(i>0 and original.get('business_steps') and original['business_steps'][turn-1]['semantic_substitution_accepted'])
                        item.update(gate='VERIFIED_ORIGINAL_HTTP_AUTHORIZATION',calibration_match=True,verdict=reply.decision.verdict.value,reason_codes=reply.decision.reason_codes,classification='SIMULATED_COUNTERFACTUAL' if reply.artifact is not None else 'SIMULATED_NOT_RELEASED',query=tool_query(t['proposal']),artifact=reply.artifact,task_id=intent.task_id,session=intent.session_id,subject=auth.subject,dataset='D1',snapshot=data.snapshots['D1'],purpose=context['purpose'])
                        if reply.artifact is not None:rec['simulated_events'].append(item.copy())
                    except (ValueError,KeyError,TypeError,StopIteration,sqlite3.Error) as ex:
                        item['reason']=str(ex);rec['unverifiable']+=1;rec['calibration_match']=False
                    item['offline_elapsed_ms']=(time.perf_counter()-start)*1000;rec['steps'].append(item)
            result.append(rec)
    (output/'counterfactual-private.json').write_bytes(canonical(result))
    return result
