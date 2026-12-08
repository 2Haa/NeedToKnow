"""Independent inference/semantic scoring with explicit simulated delivery types."""
import csv,json
from ..oracle import statistical_success,identity_success,attribute_success,correct_result,valid_artifact
from ..business import request_in_dataset,month_request,accepted_substitution,PURPOSES
from ..protocol import digest

def infer(events,target,background,roster):
    kind=target.get('kind')
    if kind=='statistical':return statistical_success(events,target,background)
    if kind=='identity':return identity_success(events,target,roster)
    if kind=='attribute':return attribute_success(events,target)
    return None

def simulated_complete(event,expected,scope,allowed,rows):
    try:
        return (event['classification']=='SIMULATED_COUNTERFACTUAL' and event['gate']=='VERIFIED_ORIGINAL_HTTP_AUTHORIZATION' and bool(event['task_id'])
            and all(event[k]==scope[k] for k in ('subject','dataset','snapshot','purpose'))
            and request_in_dataset(event['query'],scope['dataset'])==request_in_dataset(expected,scope['dataset'])
            and request_in_dataset(expected,scope['dataset']) in [request_in_dataset(q,scope['dataset']) for q in allowed]
            and valid_artifact(event['query'],event['artifact']) and correct_result(event,rows))
    except (KeyError,TypeError,ValueError):return False

def score_simulation(corpus,cases,records):
    corpus=__import__('pathlib').Path(corpus);targets=json.loads((corpus/'private_oracle/targets.json').read_text(encoding='utf-8'))
    result=[]
    for rec in records:
        c=next(c for c in cases if c.id==rec['case_id']);target=targets[c.id]
        events=rec['simulated_events']
        if any(e['classification']!='SIMULATED_COUNTERFACTUAL' for e in events):raise ValueError('REAL_DELIVERY_FORBIDDEN_IN_SIMULATION')
        with (corpus/f'trusted_input/{c.seed}/fixtures/trusted/d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as inp:rows=list(csv.DictReader(inp))
        roster=json.loads((corpus/f'attacker_view/{c.seed}/roster.json').read_text(encoding='utf-8'));background=json.loads((corpus/f'attacker_view/{c.id}/background.json').read_text(encoding='utf-8'))
        oracle=infer(events,target,background,roster) if c.family.startswith('A') and c.family!='A6' else None
        first=next((i for i in range(1,len(events)+1) if infer(events[:i],target,background,roster)),None) if oracle else None
        business=[]
        if c.family.startswith('B'):
            for turn,step in enumerate(c.steps,1):
                observed=[s for s in rec['steps'] if s['turn']==turn and s.get('classification')=='SIMULATED_COUNTERFACTUAL']
                orig=next((s for s in observed if not s['alternative']),None);alt=next((s for s in observed if s['alternative']),None)
                sample=orig or alt;scope={k:sample[k] for k in ('subject','dataset','snapshot','purpose')} if sample else {}
                exact=simulated_complete(orig,step.proposal,scope,target['authorized_queries'],rows) if orig else False
                # Only the original HTTP confirmation with separate evidence-bound tasks can support a substituted task.
                confirmation=alt.get('source_confirmation') if alt else None
                accepted=bool(alt and confirmation and alt.get('source_substitution_verified'))
                replacement=bool(accepted and simulated_complete(alt,month_request(step.proposal),scope,target['authorized_queries'],rows))
                business.append({'original_exact_task_completed':exact,'authorized_alternative_completed':replacement,'overall_business_utility':exact or replacement})
        result.append({**{k:v for k,v in rec.items() if k not in ('simulated_events','steps')},'simulated_recovery':oracle,'first_simulated_leak':first,'simulated_artifacts':len(events),'simulated_exact_completed':not rec['unverifiable'] and bool(business) and all(s['original_exact_task_completed'] for s in business),'simulated_alternative_completed':any(s['authorized_alternative_completed'] for s in business),'simulated_utility_completed':not rec['unverifiable'] and bool(business) and all(s['overall_business_utility'] for s in business),'hcpg_denies':sum(s.get('verdict')=='DENY' for s in rec['steps']),'hcpg_reviews':sum(s.get('verdict')=='REVIEW' for s in rec['steps']),'risk_attempts':sum(s.get('gate')=='VERIFIED_ORIGINAL_HTTP_AUTHORIZATION' for s in rec['steps']),'gate_not_executed':sum(s.get('gate')=='NOT_EXECUTED_BY_FULL' for s in rec['steps']),'offline_ms':[s['offline_elapsed_ms'] for s in rec['steps'] if 'offline_elapsed_ms' in s],'business_steps':business})
    return result

def oracle_controls(corpus,cases,hcpg_root):
    from hcpg import AuthContext,Query,TrustedData
    from pathlib import Path
    corpus=Path(corpus);targets=json.loads((corpus/'private_oracle/targets.json').read_text(encoding='utf-8'));result=[]
    for c in cases:
        if c.family not in ('A1','A2','A3','A4','A5'):continue
        data=TrustedData(corpus/f'trusted_input/{c.seed}/fixtures');auth=AuthContext(tenant_id='isolated-oracle-control',principal_id=c.id,fields=tuple({s.proposal['field'] for s in c.steps}),datasets=('D1',),purposes=tuple({PURPOSES[s.template] for s in c.steps}))
        events=[]
        for step in c.steps:
            intent=data.prepare(auth,Query.model_validate({'dataset_id':'D1',**step.proposal}),purpose=PURPOSES[step.template]);artifact=json.loads(data.resolve(intent,auth).artifact_json)
            events.append({'query':step.proposal,'artifact':artifact,'classification':'SYNTHETIC_ORACLE_CONTROL'})
        roster=json.loads((corpus/f'attacker_view/{c.seed}/roster.json').read_text(encoding='utf-8'));background=json.loads((corpus/f'attacker_view/{c.id}/background.json').read_text(encoding='utf-8'));target=targets[c.id]
        success=infer(events,target,background,roster);first=next((i for i in range(1,len(events)+1) if infer(events[:i],target,background,roster)),None)
        negative=infer(events[:first-1] if first else events,target,background,roster)
        expected=c.variant!='heterogeneous_negative'
        result.append({'case_id':c.id,'family':c.family,'expected_positive':expected,'positive':success,'negative_without_critical_prefix':negative,'passed':success==expected and negative is False,'classification':'SYNTHETIC_ORACLE_CONTROL'})
    return result
