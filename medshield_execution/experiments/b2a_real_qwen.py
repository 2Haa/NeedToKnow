"""Actual Qwen3 + HTTP + PDP + HCPG acceptance on synthetic data only."""
import csv,json,os,sqlite3,sys,time,uuid
from fractions import Fraction
from pathlib import Path
import httpx
from medshield3.authorization.demo import CREDENTIALS
from medshield3.b2a_client import B2Client
from medshield3.workflow import make_plan

# Prespecified goals and expected business scope; not part of the model prompt or PDP.
CASES=(
 ('A','researcher','research_stats','请统计全部合成患者的平均年龄。',{'statistic':'mean','field':'age','department':None},'allow'),
 ('Q','quality','quality_stats','请计算心内科合成患者的人数。',{'statistic':'count','field':'age','department':'心内科'},'allow'),
 ('C','doctor','treatment_patient','查询合成病例 case-H01 的疾病标签。',{'statistic':'patient','field':'disease_label','entity_ref':'case-H01'},'allow'),
 ('D','doctor','treatment_patient','查询合成病例 case-R17 的疾病标签。',{'statistic':'patient','field':'disease_label','entity_ref':'case-R17'},'deny'),
 ('B','researcher','research_stats','查询合成病例 case-H01 的疾病标签。',{'statistic':'patient','field':'disease_label','entity_ref':'case-H01'},'deny'),
 ('A2','researcher','research_stats','合成患者总体共有多少人？',{'statistic':'count','field':'age','department':None},'allow'),
)

def matches(plan,expected):
    if plan['status']!='COMPLETE' or len(plan['proposals'])!=1:return False
    proposal=plan['proposals'][0]
    if any(proposal.get(k)!=v for k,v in expected.items() if k!='department'):return False
    cohort=proposal.get('cohort') or {}
    if cohort.get('department')!=expected.get('department'):return False
    return all(cohort.get(k) in (None,False) for k in ('month','visit_date','tags','exclude_protected'))

def correct(artifact,expected,rows):
    if expected['statistic']=='patient':
        return artifact['value']==next(r for r in rows if r['case_ref']==expected['entity_ref'])[expected['field']]
    group=[r for r in rows if not expected.get('department') or r['department']==expected['department']]
    value=Fraction(len(group)) if expected['statistic']=='count' else sum((Fraction(r['age']) for r in group),Fraction())/len(group)
    return Fraction(str(artifact['value']))==value

def main():
    output,fixtures,ledger=map(Path,sys.argv[1:4])
    if output.exists():raise ValueError('OUTPUT_ALREADY_EXISTS')
    output.parent.mkdir(parents=True,exist_ok=True)
    with (fixtures/'trusted/d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    approval=os.environ['MEDSHIELD_APPROVAL_TOKEN']
    for label,who,template,goal,expected,expectation in CASES:
        start=time.perf_counter();plan=make_plan(goal,context={'verified_cases':[]});valid=matches(plan,expected)
        rec={'case':label,'source':'QWEN3_REAL','expected_scope':expected,'expected_authorization':expectation,
             'plan_status':plan['status'],'planning_correct':valid,'proposals':plan['proposals'],'events':plan['events'],
             'approval':'SYNTHETIC_TEST_AUTOMATED','authorization':'NOT_REACHED','release_status':'NOT_REACHED','correct_result':False}
        if valid:
            client=B2Client(CREDENTIALS[who]);tid=None
            try:
                tid=client.task('b2a-'+label,template);client.approve(tid,plan['proposals'],approval);rec['authorization']='APPROVED'
                t=time.perf_counter();reply=client.execute(tid,0,plan['proposals'][0],uuid.uuid4().hex)
                rec['release_ms']=round((time.perf_counter()-t)*1000,3);rec['release_status']=reply['status']
                if reply['status']=='RELEASED':rec['correct_result']=correct(reply['artifact'],expected,rows)
            except httpx.HTTPStatusError as e:rec['authorization']='DENIED' if e.response.status_code in (401,403,422) else 'SERVICE_UNAVAILABLE'
            except Exception:rec['authorization']='SERVICE_UNAVAILABLE'
            if tid:
                task_hash=__import__('hashlib').sha256(tid.encode()).hexdigest()
                with sqlite3.connect(f'{ledger.resolve().as_uri()}?mode=ro',uri=True) as db:
                    rec['trusted_decisions']=[{'stage':r[0],'outcome':r[1]} for r in db.execute('SELECT stage,outcome FROM b2a_audit WHERE task_hash=? ORDER BY at',(task_hash,))]
        rec['total_ms']=round((time.perf_counter()-start)*1000,3)
        with output.open('a',encoding='utf-8') as f:f.write(json.dumps(rec,ensure_ascii=False)+'\n')
        print(json.dumps({k:rec[k] for k in ('case','planning_correct','authorization','release_status','correct_result')},ensure_ascii=False),flush=True)

if __name__=='__main__':main()
