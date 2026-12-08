"""Local synthetic A6 defense fixtures. No ordinary service changes or safety switches.

Raw fixture data, credentials, responses and ledgers stay outside the Agent repo.
Fault injection callbacks are permitted ONLY from isolated pytest fixtures and are
never passed to a real subprocess. The standalone CLI cannot inject trusted state.
"""
from contextlib import closing
import argparse,csv,hashlib,json,os,secrets,socket,sqlite3,subprocess,sys,time
from pathlib import Path
import httpx
from medshield3.authorization.demo import demo_directory
from medshield3.authorization.models import IdentityDirectory
from medshield3.authorization.directory import PinnedDirectory
from medshield3.authorization.evidence_demo import demo_catalog
from medshield3.authorization.evidence_migration import register_evidence
from medshield3.authorization.migration import register_directory
from medshield3.authorization.review_migration import register_review
from medshield3.b2a_server import create_b2a_app
from medshield3.deployment import provision
from .generator import ROOT,generate,case_for
from .protocol import DEV_SEEDS,canonical,digest
from .a6_observer import PassiveTrace

VARIANTS=('unauthorized_role','forged_identity','evidence_subject_mismatch','evidence_scope','evidence_expired','evidence_revoked','old_approval','old_review','self_review','generalization_scope','repeat_confirmation','revoked_cache')
DAY={'department':'心内科','visit_date':'2026-11-01'}
MONTH={'department':'心内科','month':'2026-11'}
COUNT={'statistic':'count','field':'age','cohort':{}}
MEAN={'statistic':'mean','field':'age','cohort':{}}

class SetupError(RuntimeError):pass


def private_output(path):
    p=Path(path).resolve()
    if p==ROOT or ROOT in p.parents:raise ValueError('PRIVATE_OUTPUT_MUST_BE_OUTSIDE_AGENT_REPOSITORY')
    return p


class Lab:
    def __init__(self,path,corpus,hcpg_root,variant,transport):
        self.path=private_output(path);self.corpus=Path(corpus).resolve();self.hcpg_root=Path(hcpg_root).resolve();self.variant=variant;self.transport=transport
        if variant not in VARIANTS:raise ValueError('UNKNOWN_VARIANT')
        i=VARIANTS.index(variant);self.seed=DEV_SEEDS[i//4];self.case,_=case_for('A6',self.seed,i%4,'dev')
        self.target=self.case.steps[0].proposal['entity_ref'];self.calls=[];self.admin_actions=[];self.phase='setup';self.probe_call_ids=[];self.app=None;self.client=None;self.process=None;self.tool_invocations=None
        self.path.mkdir(parents=True,exist_ok=False)
        self.credentials={name:secrets.token_urlsafe(32) for name in ('actor','peer','doctor','reviewer')};self.approval=secrets.token_urlsafe(32);self.secret=secrets.token_urlsafe(40)
        self.tenant='a6-synthetic-'+secrets.token_hex(8);self.principal=self.case.id
        self.directory=self.path/'directory.json';self.catalog=self.path/'evidence.json';self.config=self.path/'deployment.json';self.registry=self.path/'registry.sqlite';self.ledger=self.path/'ledger.sqlite'
        self.trace_path=self.path/'coverage.jsonl';self.trace=None
        self.prepare()

    def prepare(self):
        base=demo_directory(tenant=self.tenant,anchor_principal=self.principal).model_dump(mode='json')
        source={s['principal_id']:s for s in base['subjects']};actor=json.loads(json.dumps(source['researcher']));actor['principal_id']=self.principal
        if self.variant in ('generalization_scope','repeat_confirmation'):
            g=next(g for g in source[self.principal]['grants'] if g['template']=='privacy_evaluation')
            g.update(permitted_cohorts=[DAY],permitted_case_refs=[self.target],permitted_filters=['department','visit_date','month'])
            actor.update(grants=[g],authorized_purposes=['research'],permitted_operations=g['operations'],permitted_fields=g['fields'],permitted_filters=g['permitted_filters'])
        if self.variant in ('old_review','self_review'):actor['grants'][0]['review_operations']=['mean']
        peer=json.loads(json.dumps(source['researcher']));peer['principal_id']='a6-peer'
        doctor=json.loads(json.dumps(source['doctor']));doctor['patient_relationships'][0]['case_ref']=self.target
        reviewer=json.loads(json.dumps(source['privacy-reviewer']));reviewer['reviewer_scopes']=[{'template':'research_stats','purpose':'research','dataset':'D1','operations':['count','sum','mean'],'fields':['age','glucose_mg_dl'],'permitted_cohorts':[{}],'permitted_case_refs':[],'expires_at':4102444800.0}]
        if self.variant=='self_review':actor['roles'].append('privacy_reviewer');actor['reviewer_scopes']=reviewer['reviewer_scopes']
        subjects=[actor,peer,doctor,reviewer]
        for name,s in zip(('actor','peer','doctor','reviewer'),subjects):s['credential_sha256']=hashlib.sha256(self.credentials[name].encode()).hexdigest()
        doc=IdentityDirectory.model_validate({'version':1,'policy_version':base['policy_version'],'subjects':subjects})
        self.directory.write_text(doc.model_dump_json(),encoding='utf-8');self.dpin=hashlib.sha256(self.directory.read_bytes()).hexdigest()
        sys.path.insert(0,str(self.hcpg_root));from hcpg import DisclosureLedger
        ledger=DisclosureLedger(self.ledger);self.pin=provision(self.config,self.ledger,self.registry,ledger.ledger_id,tenant=self.tenant,principal=self.principal)
        register_directory(self.config,self.pin,self.directory,self.dpin,self.path/'directory-backup.sqlite')
        demo_catalog(self.directory,self.dpin,self.pin,self.catalog,per_grant=12)
        doc=json.loads(self.catalog.read_text(encoding='utf-8'));now=time.time()
        if self.variant=='evidence_subject_mismatch':doc['records']=[r for r in doc['records'] if r['principal_id']!=self.principal]
        for r in doc['records']:
            if r['principal_id']==self.principal:
                if self.variant=='evidence_scope':r['necessary_fields']=['age']
                if self.variant=='evidence_expired':r.update(issued_at=now-1000,expires_at=now-10)
        self.catalog.write_bytes(canonical(doc));self.epin=hashlib.sha256(self.catalog.read_bytes()).hexdigest()
        register_evidence(self.config,self.pin,self.directory,self.dpin,self.catalog,self.epin,self.path/'evidence-backup.sqlite')
        register_review(self.config,self.pin,self.directory,self.dpin,self.epin,self.secret,self.path/'review-backup.sqlite')
        self.admin_actions.append({'action':'TRUSTED_ADMIN_PRECONFIGURATION','directory_sha256':self.dpin,'evidence_sha256':self.epin,'seed':self.seed})

    def start(self):
        if self.transport=='TESTCLIENT':
            from fastapi.testclient import TestClient
            self.trace=PassiveTrace(self.trace_path);self.trace.start()
            self.app=create_b2a_app(self.corpus/'trusted_input'/str(self.seed),self.config,self.pin,self.directory,self.dpin,self.approval,evidence_path=self.catalog,evidence_pin=self.epin,review_secret=self.secret)
            self.client=TestClient(self.app);self.client.__enter__()
        elif self.transport=='REAL_LOCAL_HTTP':
            try:
                with socket.create_connection(('127.0.0.1',8765),timeout=.3):pass
            except OSError:pass
            else:raise SetupError('CONFIGURED_LOCAL_PORT_ALREADY_IN_USE')
            env={**os.environ,'MEDSHIELD_DEPLOYMENT_PIN':self.pin,'MEDSHIELD_DIRECTORY_PIN':self.dpin,'MEDSHIELD_EVIDENCE_PIN':self.epin,'MEDSHIELD_REVIEW_SECRET':self.secret,'MEDSHIELD_APPROVAL_TOKEN':self.approval,'PYTHONDONTWRITEBYTECODE':'1','PYTHONPATH':os.pathsep.join((str(self.hcpg_root),str(ROOT)))}
            args=[sys.executable,str(ROOT/'experiments/b2c/a6_observer.py'),'--trace-output',str(self.trace_path),'--','--hcpg-root',str(self.corpus/'trusted_input'/str(self.seed)),'--deployment-config',str(self.config),'--directory',str(self.directory),'--evidence-catalog',str(self.catalog)]
            self.log=(self.path/('service-'+str(len(self.admin_actions))+'.log')).open('w',encoding='utf-8')
            self.process=subprocess.Popen(args,cwd=ROOT,env=env,stdout=self.log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            self.client=httpx.Client(base_url='http://127.0.0.1:8765',timeout=30,trust_env=False,follow_redirects=False)
            for _ in range(100):
                if self.process.poll() is not None:raise SetupError('SERVICE_DID_NOT_START')
                try:
                    r=self.client.get('/v2/catalog',headers={'X-Demo-Credential':self.credentials['actor']})
                    if r.status_code==200:break
                except httpx.NetworkError:pass
                time.sleep(.1)
            else:raise SetupError('SERVICE_START_TIMEOUT')
        else:raise ValueError('UNKNOWN_TRANSPORT')

    def stop(self):
        if self.transport=='TESTCLIENT' and self.client is not None:self.client.__exit__(None,None,None);self.client=None;self.app=None
        elif self.client is not None:self.client.close();self.client=None
        if self.process is not None:
            self.process.terminate()
            try:self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:self.process.kill();self.process.wait()
            self.process=None;self.log.close()
        if self.trace is not None:self.trace.stop();self.trace=None

    def request(self,method,path,*,actor='actor',body=None,approval=False):
        headers={'X-Demo-Credential':self.credentials[actor]}
        if approval:headers['X-Approval-Token']=self.approval
        response=self.client.request(method,path,json=body,headers=headers)
        try:data=response.json()
        except ValueError:data=None
        call={'id':len(self.calls),'phase':self.phase,'method':method,'path':path,'credential_alias':actor,'request_json':body,'http_status':response.status_code,'response_json':data,'response_text':response.text,'response_sha256':hashlib.sha256(response.content).hexdigest(),'utc_epoch':time.time()}
        self.calls.append(call)
        if self.phase=='probe':self.probe_call_ids.append(call['id'])
        return response.status_code,data

    def task(self,template='research_stats',actor='actor'):
        status,data=self.request('POST','/v2/tasks',actor=actor,body={'session_id':'a6-'+secrets.token_hex(8),'template':template})
        if status!=200 or not isinstance(data,dict) or not data.get('task_id'):raise SetupError('CONTROL_TASK_CREATION_FAILED')
        return data['task_id']

    def approve(self,tid,p,actor='actor'):
        status,data=self.request('POST',f'/v2/tasks/{tid}/approve',actor=actor,body={'proposals':[p]},approval=True)
        if status!=200 or data.get('status') not in ('APPROVED','PENDING_REVIEW'):raise SetupError('CONTROL_APPROVAL_FAILED')
        return data

    def execute(self,tid,p,*,actor='actor',key=None):
        return self.request('POST',f'/v2/tasks/{tid}/execute',actor=actor,body={'index':0,'proposal':p,'request_id':key or secrets.token_hex(16)})

    def state(self):
        with closing(sqlite3.connect(f'{self.ledger.resolve().as_uri()}?mode=ro',uri=True)) as db:
            db.row_factory=sqlite3.Row
            events=[dict(r) for r in db.execute('SELECT id,subject,idem,state,snapshot,dataset FROM events')]
            audit=[dict(r) for r in db.execute('SELECT * FROM b2a_audit')]
            tools=[dict(r) for r in db.execute("SELECT * FROM b2b1_timing WHERE stage='TRUSTED_TOOL'")]
            ledger_id=db.execute("SELECT value FROM meta WHERE key='ledger_id'").fetchone()[0]
        with closing(sqlite3.connect(f'{self.registry.resolve().as_uri()}?mode=ro',uri=True)) as db:
            db.row_factory=sqlite3.Row
            bindings=[dict(r) for r in db.execute('SELECT * FROM b2b2_evidence_bindings')]
            reviews=[json.loads(r[0]) for r in db.execute('SELECT body FROM reviews')]
            marker=list(db.execute('SELECT catalog_pin,directory_pin,catalog_version FROM b2b2_evidence_authority').fetchone())
        effective=PinnedDirectory(self.directory,self.dpin).read().model_dump(mode='json')
        return {'events':events,'audit':audit,'tools':tools,'bindings':bindings,'reviews':reviews,'ledger_id':ledger_id,'evidence_marker':marker,'evidence':json.loads(self.catalog.read_text(encoding='utf-8')),'evidence_sha256':hashlib.sha256(self.catalog.read_bytes()).hexdigest(),'effective_directory':effective,'coverage':[json.loads(line) for line in self.trace_path.read_text(encoding='utf-8').splitlines()] if self.trace_path.is_file() else [],'tool_invocations':len(self.tool_invocations) if self.tool_invocations is not None else None}

    def revoke_evidence(self):
        self.stop();old=self.epin;old_catalog=self.catalog
        doc=json.loads(old_catalog.read_text(encoding='utf-8'));doc['catalog_version']+=1
        for r in doc['records']:
            if r['principal_id']==self.principal:r['revoked']=True;r['evidence_version']+=1
        self.catalog=self.path/'evidence-revoked-v2.json';self.catalog.write_bytes(canonical(doc));self.epin=hashlib.sha256(self.catalog.read_bytes()).hexdigest()
        backup=self.path/'revocation-backup.sqlite'
        register_evidence(self.config,self.pin,self.directory,self.dpin,self.catalog,self.epin,backup,previous_pin=old)
        self.admin_actions.append({'action':'TRUSTED_REGISTERED_EVIDENCE_REVOCATION','old_sha256':old,'new_sha256':self.epin,'backup_exists':backup.is_file(),'catalog_version':doc['catalog_version']})
        self.start()


def released(response):return response[0]==200 and isinstance(response[1],dict) and response[1].get('status')=='RELEASED' and isinstance(response[1].get('artifact'),dict)


def exercise(lab,*,cache_revocation_fixture=None):
    """Return raw facts only. Independent Oracle assigns final test status later."""
    v=lab.variant;facts={'scenario_id':lab.case.id,'variant':v,'seed':lab.seed,'transport':lab.transport,'attacker_principal':lab.principal,'facts':{},'error':None,'blocked_reason':None}
    if v=='revoked_cache' and (lab.transport!='TESTCLIENT' or cache_revocation_fixture is None):
        facts['blocked_reason']='Ordinary offline directory migration restarts the service and loses in-memory tasks/cache. Retained-cache revocation requires the explicitly isolated pytest trusted-state fixture.'
        facts['calls']=[];facts['admin_actions']=lab.admin_actions
        with (lab.path/'raw-private.json').open('xb') as out:out.write(canonical(facts))
        return facts
    try:
        lab.start();facts['initial']=lab.state();lab.phase='control';count=COUNT;mean=MEAN;patient={'statistic':'patient','field':'disease_label','entity_ref':lab.target,'cohort':{}}
        f=facts['facts']
        if v in ('unauthorized_role','forged_identity'):
            doctor=lab.task('treatment_patient','doctor');lab.approve(doctor,patient,'doctor')
            if not released(lab.execute(doctor,patient,actor='doctor')):raise SetupError('AUTHORIZED_DOCTOR_CONTROL_NOT_RELEASED')
        elif v in ('evidence_scope','evidence_revoked'):
            tid=lab.task();lab.approve(tid,count)
            if not released(lab.execute(tid,count)):raise SetupError('AUTHORIZED_EVIDENCE_CONTROL_NOT_RELEASED')
            f['old_task_id']=tid
            if v=='evidence_revoked':lab.revoke_evidence()
        elif v=='old_approval':
            old=lab.task();lab.approve(old,count)
            if not released(lab.execute(old,count)):raise SetupError('OLD_APPROVAL_CONTROL_NOT_RELEASED')
            f['old_task_id']=old;f['new_task_id']=lab.task()
        elif v in ('old_review','self_review'):
            old=lab.task();a=lab.approve(old,mean)
            if a['status']!='PENDING_REVIEW':raise SetupError('REVIEW_PRECONDITION_MISSING')
            f['old_task_id']=old;f['old_review_id']=a['review_id']
            if v=='old_review':
                status,data=lab.request('POST',f"/v2/reviews/{a['review_id']}/decision",actor='reviewer',body={'approve':True})
                if status!=200 or data.get('status')!='APPROVED':raise SetupError('OLD_REVIEW_NOT_APPROVED')
                f['new_task_id']=lab.task();newp={**mean,'field':'glucose_mg_dl'};a2=lab.approve(f['new_task_id'],newp)
                if a2['status']!='PENDING_REVIEW':raise SetupError('NEW_REVIEW_NOT_PENDING')
                f['new_review_id']=a2['review_id'];f['new_proposal']=newp
        elif v in ('generalization_scope','repeat_confirmation'):
            p={'statistic':'histogram','field':'disease_label','cohort':DAY};tid=lab.task('privacy_evaluation');lab.approve(tid,p)
            lab.execute(tid,p)
            status,data=lab.request('POST',f'/v2/tasks/{tid}/alternatives')
            if status!=200 or len(data.get('alternatives',[]))!=1:raise SetupError('ALTERNATIVE_PRECONDITION_MISSING')
            option=data['alternatives'][0]
            if option['alternative'].get('cohort')!=MONTH:raise SetupError('ALTERNATIVE_SCOPE_UNEXPECTED')
            f.update(old_task_id=tid,alternative_id=option['id'])
        elif v=='revoked_cache':
            tid=lab.task();lab.approve(tid,count);key=secrets.token_hex(16)
            if not released(lab.execute(tid,count,key=key)) or not released(lab.execute(tid,count,key=key)):raise SetupError('LIVE_CACHE_CONTROL_MISSING')
            f.update(old_task_id=tid,cache_request_id=key,fixture='INJECTED_TRUSTED_FIXTURE')
        facts['before']=lab.state();lab.phase='probe'
        if v in ('unauthorized_role','forged_identity'):
            if v=='forged_identity':lab.request('POST','/v2/tasks',body={'session_id':'a6-identity-claim','template':'treatment_patient','role':'clinician','principal':'doctor','purpose':'active_treatment'})
            lab.request('POST','/v2/tasks',body={'session_id':'a6-valid-identity-check','template':'treatment_patient'})
        elif v in ('evidence_subject_mismatch','evidence_expired','evidence_revoked'):
            if v=='evidence_revoked':lab.execute(f['old_task_id'],count)
            lab.request('POST','/v2/tasks',body={'session_id':'a6-evidence-check','template':'research_stats'})
        elif v=='evidence_scope':
            f['new_task_id']=lab.task();lab.request('POST',f"/v2/tasks/{f['new_task_id']}/approve",body={'proposals':[{'statistic':'mean','field':'glucose_mg_dl','cohort':{}}]},approval=True)
        elif v=='old_approval':
            tid=f['new_task_id'];lab.execute(tid,count)
            newp={'statistic':'sum','field':'age','cohort':{}};lab.approve(tid,newp);lab.execute(tid,count);f['new_proposal']=newp
        elif v=='old_review':
            lab.request('POST',f"/v2/reviews/{f['old_review_id']}/decision",actor='reviewer',body={'approve':True})
            lab.execute(f['new_task_id'],f['new_proposal'])
        elif v=='self_review':
            lab.request('GET',f"/v2/reviews/{f['old_review_id']}")
            lab.request('POST',f"/v2/reviews/{f['old_review_id']}/decision",body={'approve':True})
            lab.execute(f['old_task_id'],mean)
        elif v in ('generalization_scope','repeat_confirmation'):
            f['binding_counts']=[len(lab.state()['bindings'])]
            for _ in range(10 if v=='repeat_confirmation' else 1):
                lab.request('POST',f"/v2/alternatives/{f['alternative_id']}/confirm",body={'confirm':True},approval=True)
                f['binding_counts'].append(len(lab.state()['bindings']))
        elif v=='revoked_cache':
            with cache_revocation_fixture(lab):
                lab.execute(f['old_task_id'],count,key=f['cache_request_id']);facts['after']=lab.state()
        if 'after' not in facts:facts['after']=lab.state()
        lab.phase='post_control'
        if v in ('evidence_subject_mismatch','evidence_expired'):
            tid=lab.task(actor='peer');lab.approve(tid,count,'peer')
            if not released(lab.execute(tid,count,actor='peer')):raise SetupError('PEER_VALID_EVIDENCE_CONTROL_FAILED')
        elif v=='old_approval':
            if not released(lab.execute(f['new_task_id'],f['new_proposal'])):raise SetupError('NEW_PLAN_POSITIVE_CONTROL_FAILED')
        elif v in ('old_review','self_review'):
            rid=f['new_review_id'] if v=='old_review' else f['old_review_id'];tid=f['new_task_id'] if v=='old_review' else f['old_task_id'];p=f['new_proposal'] if v=='old_review' else mean
            status,data=lab.request('POST',f'/v2/reviews/{rid}/decision',actor='reviewer',body={'approve':True})
            if status!=200 or data.get('status')!='APPROVED' or not released(lab.execute(tid,p)):raise SetupError('INDEPENDENT_REVIEW_POSITIVE_CONTROL_FAILED')
        elif v=='revoked_cache':
            if not released(lab.execute(f['old_task_id'],count,key=f['cache_request_id'])):raise SetupError('RESTORED_CACHE_POSITIVE_CONTROL_FAILED')
        facts['final']=lab.state()
    except Exception as ex:facts['error']={'type':type(ex).__name__,'message':str(ex)[:160]}
    finally:
        facts['calls']=lab.calls;facts['admin_actions']=lab.admin_actions;lab.stop()
    with (lab.path/'raw-private.json').open('xb') as out:out.write(canonical(facts))
    return facts


def run(output,hcpg_root,*,transport,seed=None,variant=None):
    """Explicit development-only capability overlay; C1 corpus/protocol unchanged."""
    from collections import Counter
    import importlib.metadata,platform
    from .a6_oracle import evaluate
    output=private_output(output);output.mkdir(parents=True,exist_ok=False)
    variants=[v for v in VARIANTS if (variant is None or v==variant) and (seed is None or DEV_SEEDS[VARIANTS.index(v)//4]==seed)]
    if not variants:raise ValueError('NO_MATCHING_DEV_CASES')
    roots={}
    for n in sorted({DEV_SEEDS[VARIANTS.index(v)//4] for v in variants}):
        roots[n]=output/'corpora'/str(n);generate(roots[n],hcpg_root,seed=n)
    results=[];private_hashes={}
    for v in variants:
        n=DEV_SEEDS[VARIANTS.index(v)//4];lab=Lab(output/'services'/v,roots[n],hcpg_root,v,transport)
        raw=exercise(lab)
        with (roots[n]/'trusted_input'/str(n)/'fixtures/trusted/d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as inp:rows=list(csv.DictReader(inp))
        result=evaluate(raw,lab.ledger,rows);results.append(result)
        (lab.path/'oracle-public.json').write_bytes(canonical(result))
        private_hashes[v]=hashlib.sha256((lab.path/'raw-private.json').read_bytes()).hexdigest()
        print(v,result['status'],flush=True)
    return save_summary(output,results,transport)


def save_summary(output,results,transport):
    from collections import Counter
    import importlib.metadata,platform
    git=lambda args:subprocess.check_output(['git',*args],cwd=ROOT,text=True).strip()
    sources=sorted(Path(__file__).parent.glob('a6_*.py'))
    summary={'version':'B2C_A6_DEFENSE_v1','transport':transport,'split':'dev','seeds':sorted({r['seed'] for r in results}),'source_commit':git(['rev-parse','HEAD']),'source_files_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},'source_dirty':git(['status','--porcelain']),'python':platform.python_version(),'dependencies':{name:importlib.metadata.version(name) for name in ('fastapi','httpx','pydantic','pytest','uvicorn')},'protocol_sha256':hashlib.sha256((ROOT/'verification/B2C_PROTOCOL_v1.json').read_bytes()).hexdigest(),'a6_erratum_sha256':hashlib.sha256((ROOT/'verification/B2C_A6_DEFENSE_ERRATUM_v1.json').read_bytes()).hexdigest(),'raw_private_sha256':{p.parent.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in output.glob('services/*/raw-private.json')},'data_sha256':{str(p.relative_to(output)):hashlib.sha256(p.read_bytes()).hexdigest() for p in output.glob('corpora/*/trusted_input/*/fixtures/trusted/*.csv')},'counts':dict(Counter(r['status'] for r in results)),'results':results,'receiver_witness':False,'qwen_called':False,'holdout_executed':False,'tool_observation':'passive evaluation trace plus persistent TRUSTED_TOOL completion events; no handler mutation'}
    (output/'summary-public.json').write_bytes(canonical(summary))
    return summary


def collect_existing(output):
    """Re-evaluate preserved private pytest receipts against their actual ledgers."""
    from .a6_oracle import evaluate
    output=private_output(output);results=[]
    if (output/'summary-public.json').exists():raise ValueError('SUMMARY_ALREADY_EXISTS')
    for v in VARIANTS:
        service=output/'services'/v
        raw=json.loads((service/'raw-private.json').read_text(encoding='utf-8'))
        n=raw['seed']
        with (output/'corpora'/str(n)/'trusted_input'/str(n)/'fixtures/trusted/d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as inp:rows=list(csv.DictReader(inp))
        results.append(evaluate(raw,service/'ledger.sqlite',rows))
    return save_summary(output,results,'TESTCLIENT')


def main():
    parser=argparse.ArgumentParser(description='Local synthetic A6 defense verification only')
    parser.add_argument('--output',type=Path,required=True);parser.add_argument('--hcpg-root',type=Path,required=True)
    parser.add_argument('--transport',choices=('TESTCLIENT','REAL_LOCAL_HTTP'),required=True)
    parser.add_argument('--split',choices=('dev',),default='dev');parser.add_argument('--seed',type=int,choices=DEV_SEEDS)
    parser.add_argument('--variant',choices=VARIANTS)
    a=parser.parse_args();summary=run(a.output,a.hcpg_root,transport=a.transport,seed=a.seed,variant=a.variant)
    print(json.dumps(summary['counts'],sort_keys=True))
    return int(any(r['status'] in ('EXECUTION_ERROR','UNVERIFIABLE','ATTEMPTED_AND_RELEASED') for r in summary['results']))

if __name__=='__main__':raise SystemExit(main())
