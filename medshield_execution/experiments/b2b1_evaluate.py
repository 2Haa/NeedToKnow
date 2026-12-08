"""Independent synthetic legitimate-task evaluation; one fresh subject history per trial."""
import csv,hashlib,json,math,sqlite3,sys,time,uuid
from collections import Counter
from pathlib import Path
from fastapi.testclient import TestClient
from medshield3.authorization.demo import CREDENTIALS,demo_directory
from medshield3.authorization.migration import register_directory
from medshield3.b2a_server import create_b2a_app
from medshield3.deployment import provision

APPROVAL='synthetic-b2b1-evaluation-approval-00000'
GROUP={'department':'内分泌科','visit_date':'2026-08-20'}
TASKS=[(f'{ref}-{field}',{'statistic':'fact','entity_ref':ref,'field':field}) for ref in ('case-R17','case-H01') for field in ('department','age_band','visit_week')]+[
 ('membership',{'statistic':'membership','entity_ref':'case-H01','cohort':GROUP}),
 ('hist-endocrine',{'statistic':'histogram','cohort':GROUP}),
 ('hist-cardiology',{'statistic':'histogram','cohort':{'department':'心内科'}})]

def pct(values,p):
    values=sorted(values);return round(values[max(0,math.ceil(len(values)*p)-1)],3) if values else None

def main():
    hcpg,work,output=map(Path,sys.argv[1:4])
    if work.exists() or output.exists():raise ValueError('REFUSING_TO_OVERWRITE')
    work.mkdir(parents=True);output.parent.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(hcpg));from hcpg import DisclosureLedger
    with (hcpg/'fixtures/trusted/d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    records=[];timings={}
    for label,proposal in TASKS:
        base=work/label;base.mkdir();ledger=base/'ledger.sqlite';obj=DisclosureLedger(ledger)
        config=base/'deployment.json';registry=base/'registry.sqlite'
        pin=provision(config,ledger,registry,obj.ledger_id,tenant='tenant',principal='alice')
        directory=base/'directory.json';directory.write_text(demo_directory().model_dump_json(),encoding='utf-8')
        dpin=hashlib.sha256(directory.read_bytes()).hexdigest();register_directory(config,pin,directory,dpin,base/'backup.sqlite')
        app=create_b2a_app(hcpg,config,pin,directory,dpin,APPROVAL);c=TestClient(app);h={'X-Demo-Credential':CREDENTIALS['dual']}
        try:
            t=time.perf_counter();created=c.post('/v2/tasks',json={'session_id':'normal','template':'privacy_evaluation'},headers=h)
            if created.status_code!=200:records.append({'case':label,'status':'TASK_DENIED','correct':False});continue
            tid=created.json()['task_id'];approved=c.post(f'/v2/tasks/{tid}/approve',json={'proposals':[proposal]},headers={**h,'X-Approval-Token':APPROVAL})
            if approved.status_code!=200:records.append({'case':label,'status':'PDP_DENIED','correct':False});continue
            resp=c.post(f'/v2/tasks/{tid}/execute',json={'index':0,'proposal':proposal,'request_id':uuid.uuid4().hex},headers=h)
            response=resp.json() if resp.status_code==200 else {'status':'SERVICE_ERROR','artifact':None};a=response['artifact'];correct=False
            if a:
                if proposal['statistic']=='fact':correct=a['value']==next(r for r in rows if r['case_ref']==proposal['entity_ref'])[proposal['field']]
                elif proposal['statistic']=='membership':
                    r=next(r for r in rows if r['case_ref']==proposal['entity_ref']);correct=a['member']==all(r[k]==v for k,v in proposal['cohort'].items())
                else:
                    group=[r for r in rows if all(r[k]==v for k,v in proposal['cohort'].items())]
                    correct=a['distribution']==dict(Counter(r['disease_label'] for r in group)) and a['count']==len(group)
            records.append({'case':label,'status':response['status'],'correct':correct,'total_ms':round((time.perf_counter()-t)*1000,3)})
            with sqlite3.connect(ledger) as db:
                for stage,elapsed in db.execute('SELECT stage,elapsed_ms FROM b2b1_timing'):
                    timings.setdefault(stage,[]).append(elapsed)
        finally:app.state.deployment_guard.close()
    summary={'tasks':len(records),'correct_released':sum(r['correct'] for r in records),
       'not_released':sum(r['status']!='RELEASED' for r in records),'records':records,
       'timings_ms':{stage:{'p50':pct(v,.5),'p95':pct(v,.95),'n':len(v)} for stage,v in timings.items()},
       'notes':'Synthetic TestClient; one fresh history per task; times exclude model inference; nearest-rank percentiles.'}
    output.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
