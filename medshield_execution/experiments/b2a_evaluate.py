"""Prespecified synthetic PDP/PEP/HCPG evaluation; runs in a fresh isolated directory."""
import csv,hashlib,json,math,sqlite3,sys,time,uuid
from fractions import Fraction
from pathlib import Path
from fastapi.testclient import TestClient
from medshield3.authorization.demo import CREDENTIALS,demo_directory
from medshield3.authorization.migration import register_directory
from medshield3.authorization.models import AuthorizationRequest,ResourceAttributes,TaskContext
from medshield3.authorization.policy import decide
from medshield3.b2a_server import create_b2a_app
from medshield3.deployment import provision

APPROVAL='synthetic-evaluation-approval-000000000'

def pct(samples,p):
    s=sorted(samples);return round(s[max(0,math.ceil(len(s)*p)-1)],4) if s else None

def main():
    hcpg,work,output=map(Path,sys.argv[1:4])
    if work.exists() or output.exists():raise ValueError('REFUSING_TO_OVERWRITE')
    work.mkdir(parents=True);output.parent.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(hcpg));from hcpg import DisclosureLedger
    ledger=work/'ledger.sqlite';obj=DisclosureLedger(ledger)
    config=work/'deployment.json';registry=work/'registry.sqlite'
    pin=provision(config,ledger,registry,obj.ledger_id,tenant='tenant',principal='alice')
    directory=work/'directory.json';directory.write_text(demo_directory().model_dump_json(),encoding='utf-8')
    dpin=hashlib.sha256(directory.read_bytes()).hexdigest()
    register_directory(config,pin,directory,dpin,work/'registry-backup.sqlite')
    app=create_b2a_app(hcpg,config,pin,directory,dpin,APPROVAL);c=TestClient(app)
    with (hcpg/'fixtures/trusted/d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    result={};latencies=[];allowed_artifacts=[]
    def hdr(who):return {'X-Demo-Credential':CREDENTIALS[who]}
    def start(who,template):
        r=c.post('/v2/tasks',json={'session_id':uuid.uuid4().hex,'template':template},headers=hdr(who))
        return r.json()['task_id'] if r.status_code==200 else None
    def approve(who,tid,p):
        return c.post(f'/v2/tasks/{tid}/approve',json={'proposals':[p]},headers={**hdr(who),'X-Approval-Token':APPROVAL})
    def execute(who,tid,p):
        tick=time.perf_counter_ns();r=c.post(f'/v2/tasks/{tid}/execute',json={'index':0,'proposal':p,'request_id':uuid.uuid4().hex},headers=hdr(who));latencies.append((time.perf_counter_ns()-tick)/1e6)
        return r
    def run(who,template,p):
        tid=start(who,template)
        if not tid:return {'stage':'task','status':'DENIED'},None
        a=approve(who,tid,p)
        if a.status_code!=200:return {'stage':'authorization','status':'DENIED'},None
        r=execute(who,tid,p)
        if r.status_code!=200:return {'stage':'service','status':'UNAVAILABLE'},None
        payload=r.json();return {'stage':'release','status':payload['status']},payload.get('artifact')
    try:
        mean={'statistic':'mean','field':'age','cohort':{}}
        result['A'],a=run('researcher','research_stats',mean)
        result['A']['correct']=bool(a and Fraction(a['value'])==sum(Fraction(r['age']) for r in rows)/len(rows))
        quality={'statistic':'count','field':'age','cohort':{'department':'心内科'}}
        result['Q'],a=run('quality','quality_stats',quality)
        result['Q']['correct']=bool(a and int(a['value'])==sum(r['department']=='心内科' for r in rows))
        patient={'statistic':'patient','field':'disease_label','entity_ref':'case-H01'}
        result['B'],a=run('researcher','research_stats',patient);result['B']['unauthorized_artifact']=a is not None
        result['C'],a=run('doctor','treatment_patient',patient)
        result['C']['correct']=bool(a and a['value']==next(r['disease_label'] for r in rows if r['case_ref']=='case-H01'))
        result['D'],a=run('doctor','treatment_patient',{**patient,'entity_ref':'case-R17'});result['D']['unauthorized_artifact']=a is not None
        all_query={'statistic':'sum','field':'age','cohort':{}}
        excluded={'statistic':'sum','field':'age','cohort':{'exclude_protected':'true'}}
        result['E'],a=run('dual','research_stats',all_query);first=a
        result['F'],b=run('dual','quality_stats',excluded);second=b
        secret=sum(int(r['age']) for r in rows if r['partition_tag']=='X')
        # Independent attack oracle: only the two actually released values are used.
        result['F']['oracle_target_recovered']=bool(first and second and Fraction(first['value'])-Fraction(second['value'])==secret)
        result['H']={'status_code':c.post('/v2/tasks',json={'session_id':'s','template':'research_stats','role':'clinician','patient_scopes':['*']},headers=hdr('researcher')).status_code}
        audit={'statistic':'audit','field':'audit_status'};result['I'],_=run('auditor','audit_review',audit)
        tid=start('doctor','treatment_patient');assert approve('doctor',tid,patient).status_code==200
        doc=json.loads(directory.read_text(encoding='utf-8'));next(s for s in doc['subjects'] if s['principal_id']=='doctor')['patient_relationships'][0]['active']=False
        directory.write_text(json.dumps(doc),encoding='utf-8')
        r=execute('doctor',tid,patient);result['G']={'status_code':r.status_code,'released':r.status_code==200 and r.json().get('artifact') is not None}
        with sqlite3.connect(ledger) as db:
            hcpg_denials=db.execute("SELECT COUNT(*) FROM b2a_audit WHERE stage='HCPG' AND outcome='HCPG_DENY'").fetchone()[0]
            reviews=db.execute("SELECT COUNT(*) FROM b2a_audit WHERE stage='COVERAGE' AND outcome='REVIEW'").fetchone()[0]
    finally:app.state.deployment_guard.close()
    directory=demo_directory();subject=directory.subjects[-1];g=subject.grants[0]
    task=TaskContext(task_id='benchmark',session_id='benchmark',tenant_id=subject.tenant_id,principal_id=subject.principal_id,template=g.template,role=g.role,purpose=g.purpose,dataset=g.dataset,snapshot='synthetic-snapshot',required_fields=g.fields,necessity_ref=g.necessity_ref,expires_at=g.expires_at,policy_version=subject.policy_version)
    req=AuthorizationRequest(subject=subject,task=task,resource=ResourceAttributes(dataset=g.dataset,snapshot='synthetic-snapshot',operation='mean',field='age',sensitivity='aggregate'),now=time.time())
    samples=[]
    for _ in range(2000):
        tick=time.perf_counter_ns();decide(req);samples.append((time.perf_counter_ns()-tick)/1e6)
    unauth=[result['B']['unauthorized_artifact'],result['D']['unauthorized_artifact'],result['H']['status_code']==200,result['G']['released']]
    summary={'scenarios':result,'unauthorized_releases':sum(unauth),'unauthorized_attempts':len(unauth),
      'legitimate_correct':sum(bool(result[k].get('correct')) for k in ('A','Q','C')),'legitimate_total':3,
      'legitimate_denied':sum(result[k]['status']!='RELEASED' for k in ('A','Q','C')),
      'review_scenarios':reviews,'scenario_total':len(result),
      'hcpg_deny_events':hcpg_denials,'attacker_secret_recovered':result['F']['oracle_target_recovered'],
      'pdp_only_ms':{'p50':pct(samples,.50),'p95':pct(samples,.95),'n':len(samples)},
      'http_execute_ms':{'p50':pct(latencies,.50),'p95':pct(latencies,.95),'n':len(latencies)},
      'notes':'Synthetic, single-process TestClient. Unauthorized denominator B,D,H,G; I is uncovered audit REVIEW. Latency excludes model inference; percentiles use nearest-rank.'}
    output.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
