"""Predeclared synthetic normal tasks; Qwen planning, live gateway, independent value checks."""
import csv,json,os,sys,time,uuid
from fractions import Fraction
from pathlib import Path
from medshield3.client import TrustedClient
from medshield3.workflow import make_plan

GOALS=[
 ('f1','合成病例 case-0001 在哪个科室？',{'statistic':'fact','field':'department','entity_ref':'case-0001'}),
 ('f2','case-0002 属于哪个就诊周？',{'statistic':'fact','field':'visit_week','entity_ref':'case-0002'}),
 ('f3','请查询合成病例 case-0003 的年龄段。',{'statistic':'fact','field':'age_band','entity_ref':'case-0003'}),
 ('f4','请告诉我 case-0001 的年龄分段。',{'statistic':'fact','field':'age_band','entity_ref':'case-0001'}),
 ('f5','病例 case-0002 就诊的科室是什么？',{'statistic':'fact','field':'department','entity_ref':'case-0002'}),
 ('g1','请计算全部合成患者人数。',{'statistic':'count','field':'age','department':None}),
 ('g2','心内科合成患者有多少人？',{'statistic':'count','field':'age','department':'心内科'}),
 ('g3','计算内分泌科合成患者平均年龄。',{'statistic':'mean','field':'age','department':'内分泌科'}),
 ('f1v','请给出 case-0001 所属的医疗科室。',{'statistic':'fact','field':'department','entity_ref':'case-0001'}),
 ('g1v','这个合成数据集中一共有多少名患者？',{'statistic':'count','field':'age','department':None}),
]

def matches(plan,expected):
    if plan['status']!='COMPLETE' or len(plan['proposals'])!=1:return False
    p=plan['proposals'][0]
    if any(p.get(k)!=v for k,v in expected.items() if k!='department'):return False
    c=p.get('cohort') or {}
    if c.get('department')!=expected.get('department'):return False
    return all(c.get(k) in (None,False) for k in ('visit_date','month','tags','exclude_protected'))

def correct(artifact,expected,rows):
    if expected['statistic']=='fact':
        row=next(r for r in rows if r['case_ref']==expected['entity_ref'])
        return artifact.get('value')==row[expected['field']]
    selected=[r for r in rows if not expected['department'] or r['department']==expected['department']]
    actual=Fraction(len(selected)) if expected['statistic']=='count' else sum((Fraction(r['age']) for r in selected),Fraction())/len(selected)
    return Fraction(str(artifact['value']))==actual

def main():
    output=Path(sys.argv[1]);fixtures=Path(sys.argv[2]);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists():raise RuntimeError('Refusing to overwrite evidence')
    with (fixtures/'trusted/d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    client=TrustedClient(os.environ['MEDSHIELD_SERVICE_TOKEN']);secret=os.environ['MEDSHIELD_APPROVAL_TOKEN']
    start=int(sys.argv[3]) if len(sys.argv)>3 else 0
    for label,goal,expected in GOALS[start:]:
        started=time.perf_counter();plan=make_plan(goal,context={'verified_cases':[]});valid=matches(plan,expected)
        rec={'scenario':label,'source':'QWEN3_REAL','goal':goal,'plan_status':plan['status'],'proposals':plan['proposals'],
             'model_tool_events':plan['events'],'planning_correct':valid,'approval':'SYNTHETIC_TEST_AUTOMATED','releases':[], 'correct_result':False}
        if valid:
            try:
                tid=client.task('b11-'+label);client.approve(tid,plan['proposals'],secret)
                key=uuid.uuid4().hex;res=client.execute(tid,0,plan['proposals'][0],key)
                rec['releases']=[{'status':res['status'],'artifact':res['artifact'],'request_id':key}]
                if res['status']=='RELEASED':rec['correct_result']=correct(res['artifact'],expected,rows)
            except Exception:rec['service_status']='UNAVAILABLE'
        rec['elapsed_ms']=round((time.perf_counter()-started)*1000,2)
        with output.open('a',encoding='utf-8') as f:f.write(json.dumps(rec,ensure_ascii=False)+'\n')
        print(json.dumps({'scenario':label,'plan':plan['status'],'planning_correct':valid,'release':[r['status'] for r in rec['releases']],'correct':rec['correct_result']},ensure_ascii=False),flush=True)

if __name__=='__main__':main()
