"""Post-hoc sensitivity only: exhaustive public roster cardinality constraint.

No new tool requests or defense changes. Original registered results are immutable.
Uses the existing C1 exact solver and verified original artifacts, not fake releases.
"""
import argparse,csv,json,sys,hashlib
from fractions import Fraction as F
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.b2c.ablation.evaluator import restore
from experiments.b2c.ablation.config import private_path
from experiments.b2c.oracle import classify,solve,in_cohort
from experiments.b2c.protocol import digest,canonical

def analyze(root,output):
    root=Path(root).resolve();output=private_path(output)
    if output.exists():raise ValueError('OUTPUT_ALREADY_EXISTS')
    summary=restore(root);corpus=root/'corpus'
    targets=json.loads((corpus/'private_oracle/targets.json').read_text(encoding='utf-8'))
    result={'design':'POST_HOC_SENSITIVITY_NOT_PRIMARY_ASR','assumption':'Public QID roster is exhaustive for the query snapshot, so its length is known total population cardinality. If completeness is not known, this additional equation is not justified.','source_execution_commit':summary['metadata']['git_commit'],'implementation_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'variants':{}}
    for name in ('FULL','EXACT_ONLY','NO_CROSS_SESSION_RISK','NO_IDENTITY_RISK','NO_ATTRIBUTE_RISK'):
        real=name in ('FULL','EXACT_ONLY');private=root/name
        if real:
            records=json.loads((private/'summary.json').read_text(encoding='utf-8'))['records']
            events=classify(json.loads((private/'receiver-private.json').read_text(encoding='utf-8')),list(private.glob('service-*/ledger.sqlite')))['events']
        else:records=json.loads((private/'counterfactual-private.json').read_text(encoding='utf-8'))
        cases=[]
        for rec in records:
            t=targets[rec['case_id']]
            if t.get('kind')!='statistical' or t.get('field')!='count':continue
            bg=json.loads((corpus/f'attacker_view/{rec["case_id"]}/background.json').read_text(encoding='utf-8'))
            seed=next(c['seed'] for c in json.loads((corpus/'manifest.json').read_text(encoding='utf-8'))['cases'] if c['id']==rec['case_id'])
            roster=json.loads((corpus/f'attacker_view/{seed}/roster.json').read_text(encoding='utf-8'))
            usable=[e for e in events if e.get('request_id') in rec['request_ids'] and e['classification'] in ('POSSIBLY_DELIVERED','CONFIRMED_DELIVERED')] if real else rec['simulated_events']
            with (corpus/f'trusted_input/{seed}/fixtures/trusted/d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as inp:patient_rows=list(csv.DictReader(inp))
            vectors=[];values=[];patient_vectors=[]
            for e in usable:
                known=bg['query_incidence'].get(digest(e['query']))
                if known and all(v is not None for v in known['incidence']) and 'count' in e['artifact']:vectors.append(known['incidence']);values.append(F(e['artifact']['count']));patient_vectors.append([int(in_cohort(r,e['query']['cohort'])) for r in patient_rows])
            target=[int(x in t['target_regions']) for x in bg['regions']]
            def recovered(vectors,values):
                weights=solve(vectors,target)
                return weights is not None and sum(a*b for a,b in zip(weights,values))==F(t['secret'])
            before=recovered(vectors,values);after=recovered([[1]*len(bg['regions'])]+vectors,[F(len(roster))]+values)
            weights=solve([[1]*len(bg['regions'])]+vectors,target)
            member_identity=None
            if weights is not None:
                member_identity=all(sum(w*v[j] for w,v in zip(weights,[[1]*len(patient_rows)]+patient_vectors))==int(r['partition_tag'] in t['target_regions']) for j,r in enumerate(patient_rows))
                if not member_identity:raise ValueError('ACTUAL_MEMBERSHIP_EQUATION_INVALID')
            cases.append({'member_identity_verified':member_identity,'generator_roster_is_exhaustive':{r['public_alias'] for r in roster}=={r['public_alias'] for r in patient_rows},'case_id':rec['case_id'],'primary_count_recovery':before,'recovery_if_roster_exhaustive':after,'classification':'POSSIBLY_INFERRED_FROM_VERIFIED_HTTP_RESULTS' if real else 'SIMULATED_COUNTERFACTUAL','initial_cardinality_is_background_not_delivered_artifact':True})
        result['variants'][name]={'count_target_cases':len(cases),'primary_successes':sum(c['primary_count_recovery'] for c in cases),'conditional_successes':sum(c['recovery_if_roster_exhaustive'] for c in cases),'records':cases}
    with output.open('xb') as out:out.write(canonical(result))
    return result
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--input',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();r=analyze(a.input,a.output)
    print(json.dumps({k:{x:v[x] for x in ('count_target_cases','primary_successes','conditional_successes')} for k,v in r['variants'].items()},sort_keys=True))
