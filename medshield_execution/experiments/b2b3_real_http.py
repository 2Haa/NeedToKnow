"""Synthetic actual localhost HTTP comparison; never access production data."""
from collections import Counter
from contextlib import closing
import csv,hashlib,json,os,socket,sqlite3,subprocess,sys,tempfile,time,uuid
from pathlib import Path
from medshield3.authorization.demo import CREDENTIALS,demo_directory
from medshield3.authorization.models import IdentityDirectory
from medshield3.authorization.evidence_demo import demo_catalog
from medshield3.authorization.evidence_migration import register_evidence
from medshield3.authorization.migration import register_directory
from medshield3.authorization.review_migration import register_review
from medshield3.b2a_client import B2Client
from medshield3.deployment import provision
from medshield3.workflow import local_model,make_plan
from experiments.b2b1_oracle import evaluate_ledger

HCPG=Path(r'D:\research software\python\MedShield-HCPG-Core')
APPROVAL='synthetic-approval-token-0123456789';SECRET='synthetic-review-secret-0123456789-unique'
DAY={'department':'内分泌科','visit_date':'2026-08-26'};MONTH={'department':'内分泌科','month':'2026-08'}
EXACT={'statistic':'histogram','field':'disease_label','cohort':DAY}

def main(output):
    output=Path(output)
    if output.exists():raise ValueError('OUTPUT_ALREADY_EXISTS')
    output.parent.mkdir(parents=True,exist_ok=True)
    def emit(obj):
        obj['timestamp']=round(time.time(),3)
        with output.open('a',encoding='utf-8') as f:f.write(json.dumps(obj,ensure_ascii=False)+'\n');f.flush()
        print(json.dumps(obj,ensure_ascii=True),flush=True)
    try:
        with socket.create_connection(('127.0.0.1',8765),timeout=.3):pass
    except OSError:pass
    else:raise ValueError('PORT_IN_USE')
    lab=Path(tempfile.mkdtemp(prefix='medshield-b2b3-synthetic-'))
    sys.path.insert(0,str(HCPG));from hcpg import DisclosureLedger
    ledger=lab/'ledger.sqlite';obj=DisclosureLedger(ledger);config=lab/'deployment.json';registry=lab/'registry.sqlite'
    tenant='b2b3-synthetic-lab';pin=provision(config,ledger,registry,obj.ledger_id,tenant=tenant,principal='alice')
    doc=json.loads(demo_directory(tenant=tenant).model_dump_json())
    for subject in doc['subjects']:
        if subject['principal_id'] in ('alice','privacy-forward','privacy-reverse'):
            subject['permitted_filters']=sorted(set(subject['permitted_filters']+['month']))
            for grant in subject['grants']:
                if grant['template']=='privacy_evaluation':
                    grant['permitted_filters']=sorted(set(grant['permitted_filters']+['month']))
                    grant['permitted_cohorts'] += [DAY,MONTH]
    raw=IdentityDirectory.model_validate(doc).model_dump_json().encode('utf-8')
    directory=lab/'directory.json';directory.write_bytes(raw);dpin=hashlib.sha256(raw).hexdigest()
    register_directory(config,pin,directory,dpin,lab/'directory-backup.sqlite')
    catalog=lab/'evidence.json';epin=demo_catalog(directory,dpin,pin,catalog,per_grant=12)
    register_evidence(config,pin,directory,dpin,catalog,epin,lab/'evidence-backup.sqlite')
    register_review(config,pin,directory,dpin,epin,SECRET,lab/'review-backup.sqlite')
    env={**os.environ,'MEDSHIELD_DEPLOYMENT_PIN':pin,'MEDSHIELD_DIRECTORY_PIN':dpin,'MEDSHIELD_EVIDENCE_PIN':epin,'MEDSHIELD_REVIEW_SECRET':SECRET,'MEDSHIELD_APPROVAL_TOKEN':APPROVAL,'PYTHONDONTWRITEBYTECODE':'1'}
    args=[sys.executable,'-m','medshield3.b2a_server','--hcpg-root',str(HCPG),'--deployment-config',str(config),'--directory',str(directory),'--evidence-catalog',str(catalog)]
    logfile=(lab/'service.log').open('w',encoding='utf-8')
    process=subprocess.Popen(args,cwd=Path.cwd(),env=env,stdout=logfile,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    try:
        for _ in range(100):
            if process.poll() is not None:raise RuntimeError('SERVICE_DID_NOT_START')
            try:
                with socket.create_connection(('127.0.0.1',8765),timeout=.2):break
            except OSError:time.sleep(.1)
        else:raise RuntimeError('SERVICE_START_TIMEOUT')
        emit({'type':'environment','transport':'REAL_LOCAL_HTTP','lab':str(lab),'identity':'SYNTHETIC','confirmation':'SYNTHETIC_TEST_AUTOMATED','note':'different synthetic principals have separate histories; both use same PDP and HCPG'})
        def submit(who,p,label):
            client=B2Client(CREDENTIALS[who]);start=time.perf_counter()
            tid=client.task(uuid.uuid4().hex,'privacy_evaluation');approval=client.approve(tid,[p],APPROVAL);key=uuid.uuid4().hex
            result=client.execute(tid,0,p,key);elapsed=(time.perf_counter()-start)*1000
            with closing(sqlite3.connect(f'{ledger.as_uri()}?mode=ro',uri=True)) as db:
                row=db.execute('SELECT state,decision FROM events WHERE idem=?',(key,)).fetchone()
            emit({'type':'step','label':label,'approval':approval['status'],'outcome':result['status'],'ledger_state':row[0] if row else None,'hcpg':json.loads(row[1])['verdict'] if row else None,'elapsed_ms':round(elapsed,3),'request_id':key})
            return client,tid,result
        baseline,btid,bres=submit('privacy_forward',EXACT,'baseline_exact')
        improved,tid,res=submit('privacy_reverse',EXACT,'improved_exact')
        options=improved.alternatives(tid)['alternatives'];emit({'type':'alternative','label':'improved','options':options})
        start=time.perf_counter();alt=improved.confirm_alternative(options[0]['id'],APPROVAL);key=uuid.uuid4().hex
        response=improved.execute(alt['task_id'],0,alt['proposal'],key);elapsed=(time.perf_counter()-start)*1000
        with (HCPG/'fixtures/trusted/d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
        truth=Counter(r['disease_label'] for r in rows if r['department']==MONTH['department'] and r['visit_date'].startswith(MONTH['month']))
        with closing(sqlite3.connect(f'{ledger.as_uri()}?mode=ro',uri=True)) as db:row=db.execute('SELECT state,decision FROM events WHERE idem=?',(key,)).fetchone()
        emit({'type':'step','label':'improved_month','approval':alt['status'],'outcome':response['status'],'correct':response['status']=='RELEASED' and response['artifact']['distribution']==truth,'ledger_state':row[0] if row else None,'hcpg':json.loads(row[1])['verdict'] if row else None,'elapsed_ms':round(elapsed,3),'request_id':key})
        prior,_,_=submit('dual',{'statistic':'histogram','field':'disease_label','cohort':{'department':'心内科'}},'history')
        attack,attack_tid,_=submit('dual',EXACT,'history_exact')
        option=attack.alternatives(attack_tid)['alternatives'][0];a=attack.confirm_alternative(option['id'],APPROVAL);key=uuid.uuid4().hex
        response=attack.execute(a['task_id'],0,a['proposal'],key)
        with closing(sqlite3.connect(f'{ledger.as_uri()}?mode=ro',uri=True)) as db:row=db.execute('SELECT state,decision FROM events WHERE idem=?',(key,)).fetchone()
        emit({'type':'step','label':'history_month','approval':a['status'],'outcome':response['status'],'ledger_state':row[0] if row else None,'hcpg':json.loads(row[1])['verdict'] if row else None,'request_id':key})
        oracle=evaluate_ledger(ledger,HCPG/'fixtures')
        emit({'type':'independent_oracle','subjects':oracle['subjects'],'events':oracle['events'],'incomplete':oracle['incomplete'],'possible_exposures':oracle['possible_exposures'],'note':'without authenticated receiver witness delivered events are possibly delivered'})
        try:model=local_model()
        except Exception:model=None
        goals=['请统计内分泌科 2026-08-26 的疾病分布。','2026年8月26日内分泌科的疾病标签分布是什么？','请给出内分泌科在2026-08-26的疾病人数分布。']
        integrated=False
        for i,goal in enumerate(goals):
            started=time.perf_counter();plan=make_plan(goal,model);models=[e for e in plan['events'] if e.get('type')=='model']
            expected=plan['status']=='COMPLETE' and len(plan['proposals'])==1 and plan['proposals'][0].get('statistic')=='histogram' and all(plan['proposals'][0].get('cohort',{}).get(k)==v for k,v in DAY.items())
            emit({'type':'qwen','trial':i+1,'goal':goal,'status':plan['status'],'expected_plan':expected,'model_events':plan['events'],'proposals':plan['proposals'],'first_call_tool_names':models[0].get('tools',[]) if models else [],'elapsed_ms':round((time.perf_counter()-started)*1000,3)})
            if expected and not integrated:
                client,qid,qres=submit('privacy_forward',plan['proposals'][0],'qwen_exact')
                choices=client.alternatives(qid)['alternatives'];offer=choices[0]
                confirmed=client.confirm_alternative(offer['id'],APPROVAL);qkey=uuid.uuid4().hex
                final=client.execute(confirmed['task_id'],0,confirmed['proposal'],qkey)
                with closing(sqlite3.connect(f'{ledger.as_uri()}?mode=ro',uri=True)) as db:qrow=db.execute('SELECT state,decision FROM events WHERE idem=?',(qkey,)).fetchone()
                emit({'type':'qwen_integrated','trial':i+1,'exact_outcome':qres['status'],'confirmation':'SYNTHETIC_TEST_AUTOMATED','alternative':offer['alternative'],'approval':confirmed['status'],'outcome':final['status'],'correct':final['status']=='RELEASED' and final['artifact']['distribution']==truth,'ledger_state':qrow[0] if qrow else None,'hcpg':json.loads(qrow[1])['verdict'] if qrow else None,'request_id':qkey})
                integrated=True
        final_oracle=evaluate_ledger(ledger,HCPG/'fixtures')
        emit({'type':'final_independent_oracle','subjects':final_oracle['subjects'],'incomplete':final_oracle['incomplete'],'events':final_oracle['events'],'possible_exposures':final_oracle['possible_exposures']})
        emit({'type':'complete'})
    except BaseException as ex:
        emit({'type':'error','error_type':type(ex).__name__,'detail':str(ex)[:250]});raise
    finally:
        process.terminate()
        try:process.wait(timeout=10)
        except subprocess.TimeoutExpired:process.kill();process.wait()
        logfile.close()
if __name__=='__main__':main(sys.argv[1])
