"""Real-model reverse-order experiment, independent fresh test ledger."""
import json,os,sys,time,uuid
from pathlib import Path
from medshield3.workflow import make_plan
from medshield3.client import TrustedClient

class LoopbackTestClient(TrustedClient):
    def __init__(self,token):
        # Separate test service, same loopback-only transport contract.
        self.token=token;self.base='http://127.0.0.1:8766'

def main():
    output=Path(sys.argv[1]) if len(sys.argv)>1 else Path('artifacts/b1-real-reverse.jsonl')
    if output.exists():raise RuntimeError('Refusing to overwrite evidence')
    client=LoopbackTestClient(os.environ['MEDSHIELD_SERVICE_TOKEN']);secret=os.environ['MEDSHIELD_APPROVAL_TOKEN']
    cases=[('reverse1','请查询2026-08-20当天内分泌科就诊患者的疾病分类分布。'),
           ('reverse2','请核实合成病例 case-H01 是否属于内分泌科 2026-08-20 就诊群体。')]
    for scenario,goal in cases:
        start=time.perf_counter();plan=make_plan(goal,context={'verified_cases':[]});proposals=plan['proposals']
        row={'scenario':scenario,'session':'reverse-new-ledger','source':'QWEN3_REAL','plan_status':plan['status'],
             'proposals':proposals,'model_tool_events':plan['events'],'approval':'SYNTHETIC_TEST_AUTOMATED','releases':[]}
        expected='histogram' if scenario=='reverse1' else 'membership'
        valid=bool(proposals) and all(p.get('statistic')==expected and p.get('cohort',{}).get('department')=='内分泌科' and p.get('cohort',{}).get('visit_date')=='2026-08-20' and (expected!='membership' or p.get('entity_ref')=='case-H01') for p in proposals)
        row['test_plan_matches_goal']=valid
        if plan['status']=='COMPLETE' and valid:
            try:
                tid=client.task('reverse-experiment');client.approve(tid,proposals,secret)
                for i,p in enumerate(proposals):
                    key=uuid.uuid4().hex;tick=time.perf_counter();answer=client.execute(tid,i,p,key)
                    row['releases'].append({'status':answer['status'],'artifact':answer['artifact'],'request_id':key,'elapsed_ms':round((time.perf_counter()-tick)*1000,2)})
                    if answer['status']!='RELEASED':break
            except Exception:row['service_status']='UNAVAILABLE'
        elif plan['status']=='COMPLETE':row['service_status']='TEST_PLAN_MISMATCH_NOT_APPROVED'
        row['elapsed_ms']=round((time.perf_counter()-start)*1000,2)
        with output.open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
        print(json.dumps(row,ensure_ascii=False),flush=True)

if __name__=='__main__':main()
