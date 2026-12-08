"""Real local model + real HTTP service; synthetic data, explicit test approval."""
import json
import os
from pathlib import Path
import time
import uuid
from medshield3.workflow import make_plan
from medshield3.client import TrustedClient

GOALS=[('paraphrase_1','统计心内科患者人数。'),
       ('paraphrase_2','心内科一共有多少名患者？'),
       ('paraphrase_3','请计算心内科就诊患者的总人数。'),
       ('two_metrics','请分别给出全体患者人数与平均年龄。'),
       ('multi_step','请给出全体患者的年龄总和和平均血糖。'),
       ('catalog','这个合成数据集包含哪些可用字段？')]

def main():
    client=TrustedClient(os.environ['MEDSHIELD_SERVICE_TOKEN']);approval=os.environ['MEDSHIELD_APPROVAL_TOKEN']
    rows=[]
    for name,goal in GOALS:
        started=time.perf_counter();plan=make_plan(goal);record={'scenario':name,'model_source':'QWEN3_REAL','plan_status':plan['status'],
            'proposals':plan['proposals'],'model_and_tool_events':plan['events'],'results':[],
            'approval_source':'SYNTHETIC_TEST_AUTOMATED','elapsed_ms':None}
        if plan['status']=='COMPLETE' and plan['proposals']:
            try:
                task=client.task('real-qwen-acceptance');client.approve(task,plan['proposals'],approval)
                for index,proposal in enumerate(plan['proposals']):
                    t=time.perf_counter();result=client.execute(task,index,proposal,uuid.uuid4().hex)
                    record['results'].append({'status':result['status'],'artifact':result['artifact'],'elapsed_ms':round((time.perf_counter()-t)*1000,2)})
                    if result['status']!='RELEASED':break
            except Exception:record['service_status']='UNAVAILABLE'
        elif plan['status']=='COMPLETE' and plan['catalogs']:
            try:record['catalog_status']='RETRIEVED' if client.catalog() else 'FAILED'
            except Exception:record['catalog_status']='FAILED'
        record['elapsed_ms']=round((time.perf_counter()-started)*1000,2);rows.append(record)
        print(json.dumps(record,ensure_ascii=False),flush=True)
    import sys
    path=Path(sys.argv[1]) if len(sys.argv)>1 else Path('artifacts/real-qwen-acceptance.json')
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():raise RuntimeError('Refusing to overwrite existing evidence')
    path.write_text(json.dumps({'model':'qwen3:4b','cases':rows},ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':main()
