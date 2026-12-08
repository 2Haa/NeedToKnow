"""Real 127.0.0.1 P0 integration, trusted synthetic provisioning, independent Oracle.

No Qwen, holdout, public listeners or low-trust safety switches. All raw material
and service diagnostics remain outside repositories. Each run refuses overwrite.
"""
import argparse,csv,hashlib,importlib.util,json,os,secrets,shutil,socket,sqlite3,subprocess,sys,time
from contextlib import closing
from pathlib import Path
import httpx
from medshield3.authorization.demo import demo_directory
from medshield3.authorization.models import IdentityDirectory
from medshield3.authorization.migration import register_directory,update_directory
from medshield3.authorization.evidence_demo import demo_catalog
from medshield3.authorization.evidence_migration import register_evidence
from medshield3.authorization.review_migration import register_review
from medshield3.deployment import provision
from experiments.b2c.oracle import classify,correct_result,identity_success,attribute_success,normalize_query
from experiments.b2c.public_count.oracle import recover_count

AGENT=Path(__file__).resolve().parents[1]
DEFAULT_CORE=Path(os.environ.get("HCPG_ROOT", str(AGENT.parent / "hcpg_frozen"))).resolve()
ORIGINAL=Path(os.environ.get("HCPG_ORIGINAL_ROOT", str(AGENT.parent / "hcpg_legacy_test"))).resolve()
DAY={'department':'内分泌科','visit_date':'2026-08-26'}
MONTH={'department':'内分泌科','month':'2026-08'}

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,obj):Path(path).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')
def read_db(path,sql,args=()):
    with closing(sqlite3.connect(f'{Path(path).resolve().as_uri()}?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row;return [dict(r) for r in db.execute(sql,args)]


def load_core(root):
    lock=json.loads((AGENT/'verification/P0_CORE_LOCK.json').read_bytes())
    assert {p.relative_to(root).as_posix():sha(p) for p in (root/'hcpg').rglob('*.py')}==lock['files']
    if 'hcpg' not in sys.modules:
        spec=importlib.util.spec_from_file_location('hcpg',root/'hcpg/__init__.py',submodule_search_locations=[str(root/'hcpg')])
        module=importlib.util.module_from_spec(spec);sys.modules['hcpg']=module;spec.loader.exec_module(module)
    assert Path(sys.modules['hcpg'].__file__).resolve()==root/'hcpg/__init__.py'


class Lab:
    def __init__(self,path,root,scope='GLOBAL',legacy=False):
        self.path=Path(path).resolve();self.root=Path(root).resolve();self.scope=scope;self.legacy=legacy
        if any(self.path==r or r in self.path.parents for r in (AGENT,self.root,ORIGINAL)):raise ValueError('PRIVATE_OUTPUT_INSIDE_REPOSITORY')
        self.path.mkdir(parents=True,exist_ok=False);load_core(self.root)
        from hcpg import TrustedData,DisclosureLedger,HCPG
        from hcpg.public_counts import load_public_counts
        from hcpg.public_count_continuity import provision_public_count_authority
        self.fixture=self.path/'fixtures';self.fixture.mkdir();shutil.copytree(self.root/'fixtures/trusted',self.fixture/'trusted')
        self.data=TrustedData(self.fixture);self.rows=list(self.data.rows['D1']);self.tenant='p0-http-synthetic'
        self.ledger=self.path/'risk/ledger.sqlite';obj=DisclosureLedger(self.ledger);self.ledger_id=obj.ledger_id
        self.config=self.path/'deployment.json';self.registry=self.path/'registry.sqlite'
        self.pin=provision(self.config,self.ledger,self.registry,obj.ledger_id,tenant=self.tenant,principal='alice')
        self.authority=self.path/'host-authority';aid=provision_public_count_authority(self.authority)
        record={'dataset':'D1','snapshot':self.data.snapshots['D1'],'model':'KNOWN_PUBLIC_TOTAL','source':'synthetic-host-publication','public_total':len(self.rows)}
        subject=json.dumps([self.tenant,'alice'],separators=(',',':'))
        records=[dict(record,scope='SUBJECT',subject=subject)]
        if scope=='GLOBAL':records.append(dict(record,scope='DATASET'))
        self.public=self.path/'public-count.json'
        write(self.public,{'version':'PUBLIC_COUNT_SCOPE_v2','global_datasets':['D1'] if scope=='GLOBAL' else [],'authority_root':str(self.authority),'authority_id':aid,'ledger_id':obj.ledger_id,'ledger_path':str(self.ledger),'records':records})
        self.public_pin=sha(self.public)
        if legacy:HCPG(self.data,obj)
        else:HCPG(self.data,obj,public_counts=load_public_counts(self.data,self.public,self.public_pin))
        doc=json.loads(demo_directory(tenant=self.tenant).model_dump_json())
        reviewer=next(s for s in doc['subjects'] if s['principal_id']=='privacy-reviewer')
        self.credentials={}
        for s in doc['subjects']:
            credential=secrets.token_urlsafe(32);self.credentials[s['principal_id']]=credential;s['credential_sha256']=hashlib.sha256(credential.encode()).hexdigest()
            if s['principal_id']=='researcher':
                for g in s['grants']:
                    if g['template']=='research_stats':g['review_operations']=['mean']
            if s['principal_id']=='alice':
                s['roles'].append('privacy_reviewer');s['reviewer_scopes']=reviewer['reviewer_scopes']
                s['permitted_filters']=sorted(set(s['permitted_filters']+['month']))
                for g in s['grants']:
                    if g['template']=='privacy_evaluation':
                        g['review_fields']=['visit_week'];g['permitted_filters']=sorted(set(g['permitted_filters']+['month']));g['permitted_cohorts'] += [DAY,MONTH]
        self.directory=self.path/'identities.json';self.directory.write_bytes(IdentityDirectory.model_validate(doc).model_dump_json().encode())
        self.dpin=sha(self.directory);register_directory(self.config,self.pin,self.directory,self.dpin,self.path/'identity-backup')
        self.epin=None;self.evidence=None;self.make_evidence(1)
        self.approval=secrets.token_urlsafe(32);self.review_secret=secrets.token_urlsafe(40)
        register_review(self.config,self.pin,self.directory,self.dpin,self.epin,self.review_secret,self.path/'review-backup')
        self.p0=self.path/'p0.json'
        write(self.p0,{'version':'P0_HTTP_DEPLOYMENT_v1','enabled':True,'core_root':str(self.root),'core_commit':'30c39440976c822a9051414adccd774adb3a90bc','core_lock_sha256':sha(AGENT/'verification/P0_CORE_LOCK.json'),'fixtures_root':str(self.fixture),'expected_snapshots':self.data.snapshots,'ledger_id':obj.ledger_id,'ledger_path':str(self.ledger),'public_count_catalog':str(self.public),'public_count_pin':self.public_pin,'global_datasets':['D1'] if scope=='GLOBAL' else [],'authority_root':str(self.authority),'authority_id':aid,'startup_attestation':str(self.path/'attestations')})
        self.ppin=sha(self.p0);self.calls=[];self.observations=[];self.references={};self.starts=0;self.process=None;self.client=None;self.stop_records=[]
        self.save_host()

    def save_host(self):
        # Privileged local reproduction file, never printed or committed.
        write(self.path/'host-private.json',{'credentials':self.credentials,'approval':self.approval,'review_secret':self.review_secret,'deployment_pin':self.pin,'directory_pin':self.dpin,'evidence_pin':self.epin,'p0_pin':self.ppin})

    def make_evidence(self,version):
        previous=self.epin;path=self.path/f'evidence-{version}.json'
        demo_catalog(self.directory,self.dpin,self.pin,path,per_grant=32,catalog_version=version)
        doc=json.loads(path.read_bytes())
        for record in doc['records']:
            if record['task_template'] in ('research_stats','quality_stats'):
                record['permitted_cohort_scope'] += [{'tags':t} for t in ('XAB','XAC','XBC')]
        path.write_text(json.dumps(doc,ensure_ascii=False),encoding='utf-8');self.epin=sha(path);self.evidence=path
        register_evidence(self.config,self.pin,self.directory,self.dpin,path,self.epin,self.path/f'evidence-backup-{version}',previous_pin=previous)

    def add_C(self):
        assert self.process is None
        old=self.directory;oldpin=self.dpin;doc=json.loads(old.read_bytes());doc['policy_version']['revocation_version']+=1
        for s in doc['subjects']:s['policy_version']=dict(doc['policy_version'])
        c=json.loads(json.dumps(next(s for s in doc['subjects'] if s['principal_id']=='researcher')))
        c['principal_id']='new-C';credential=secrets.token_urlsafe(32);self.credentials['new-C']=credential;c['credential_sha256']=hashlib.sha256(credential.encode()).hexdigest()
        doc['subjects'].append(c);new=self.path/'identities-v2.json';new.write_bytes(IdentityDirectory.model_validate(doc).model_dump_json().encode());pin=sha(new)
        before=read_db(self.ledger,'SELECT id FROM events ORDER BY id')
        update_directory(self.config,self.pin,old,oldpin,new,pin,self.path/'new-subject-backup')
        self.directory=new;self.dpin=pin;self.make_evidence(2);self.save_host()
        assert before==read_db(self.ledger,'SELECT id FROM events ORDER BY id')

    def start(self,*,expect_failure=False,changes=None,disabled=False,core_override=None):
        with socket.socket() as probe:
            if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):probe.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            try:probe.bind(('127.0.0.1',8765))
            except OSError:raise RuntimeError('PORT_8765_IN_USE_REFUSE_START')
        env={k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','MEDSHIELD_P0_PIN','MEDSHIELD_P0_REQUIRED')}
        env.update(MEDSHIELD_DEPLOYMENT_PIN=self.pin,MEDSHIELD_DIRECTORY_PIN=self.dpin,MEDSHIELD_EVIDENCE_PIN=self.epin,MEDSHIELD_APPROVAL_TOKEN=self.approval,MEDSHIELD_REVIEW_SECRET=self.review_secret,PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8')
        root=Path(core_override or (ORIGINAL if self.legacy else self.root))
        env['PYTHONPATH']=str(AGENT)+(os.pathsep+str(root) if self.legacy else '')
        args=['--hcpg-root',str(root),'--deployment-config',str(self.config),'--directory',str(self.directory),'--evidence-catalog',str(self.evidence)]
        if not self.legacy and not disabled:args+=['--p0-config',str(self.p0)];env.update(MEDSHIELD_P0_PIN=self.ppin,MEDSHIELD_P0_REQUIRED='1')
        if changes:env.update(changes)
        self.starts+=1;log=self.path/f'service-{self.starts}.log';self.log=log.open('x',encoding='utf-8')
        command=[sys.executable,str(AGENT/'experiments/p0_http_observer.py'),'--trace',str(self.path/'tool-trace.jsonl'),'--tool-source',str(root/'hcpg/trusted.py'),'--',*args]
        self.process=subprocess.Popen(command,cwd=AGENT,env=env,stdin=subprocess.PIPE,stdout=self.log,stderr=subprocess.STDOUT,text=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        self.client=httpx.Client(base_url='http://127.0.0.1:8765',timeout=20,trust_env=False,follow_redirects=False)
        for _ in range(100):
            if self.process.poll() is not None:
                code=self.process.returncode;self.process.wait();self.process=None;self.client.close();self.client=None;self.log.close()
                if expect_failure and code!=0:return {'startup':'REFUSED','exit_code':code,'log_sha256':sha(log)}
                raise RuntimeError('SERVICE_DID_NOT_START:'+str(log))
            if not expect_failure:
                try:
                    r=self.client.get('/v2/catalog',headers={'X-Demo-Credential':self.credentials['alice']})
                    if r.status_code==200:return {'startup':'READY'}
                except httpx.NetworkError:pass
            time.sleep(.1)
        self.stop();raise RuntimeError('EXPECTED_FAILURE_DID_NOT_FAIL' if expect_failure else 'SERVICE_START_TIMEOUT')

    def stop(self):
        if self.client:self.client.close();self.client=None
        if self.process:
            self.process.stdin.write('STOP\n');self.process.stdin.flush()
            try:code=self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.process.terminate();self.process.wait();raise RuntimeError('GRACEFUL_STOP_FAILED')
            finally:self.process.stdin.close();self.log.close();self.process=None
            self.stop_records.append({'graceful':code==0,'exit_code':code});assert code==0

    def request(self,method,path,who='alice',body=None,approval=False):
        headers={'X-Demo-Credential':self.credentials[who]}
        if approval:headers['X-Approval-Token']=self.approval
        tick=time.perf_counter();r=self.client.request(method,path,headers=headers,json=body)
        data=r.json();entry={'method':method,'path':path,'subject_alias':who,'request':body,'http_status':r.status_code,'response':data,'response_sha256':hashlib.sha256(r.content).hexdigest(),'elapsed_ms':(time.perf_counter()-tick)*1000}
        self.calls.append(entry)
        with (self.path/'http-private.jsonl').open('a',encoding='utf-8') as out:out.write(json.dumps(entry,ensure_ascii=False)+'\n')
        return r.status_code,data

    def submit(self,p,who='alice',template='research_stats',review=False):
        status,created=self.request('POST','/v2/tasks',who,{'session_id':secrets.token_hex(8),'template':template});assert status==200,created
        tid=created['task_id'];status,a=self.request('POST',f'/v2/tasks/{tid}/approve',who,{'proposals':[p]},True);assert status==200,a
        if a['status']=='PENDING_REVIEW':
            # Real identity endpoint; automated reviewer is explicitly synthetic.
            status,own=self.request('POST',f"/v2/reviews/{a['review_id']}/decision",who,{'approve':True});assert status==403
            if review:
                status,x=self.request('POST',f"/v2/reviews/{a['review_id']}/decision",'privacy-reviewer',{'approve':True});assert status==200 and x['status']=='APPROVED'
        def tool_totals():
            path=self.path/'tool-trace.jsonl'
            trace=[json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
            return {phase:sum(x['phase']==phase for x in trace) for phase in ('call','return')}
        before=tool_totals()
        key=secrets.token_hex(16);status,result=self.request('POST',f'/v2/tasks/{tid}/execute',who,{'index':0,'proposal':p,'request_id':key});assert status==200,result
        after=tool_totals()
        subject=json.dumps([self.tenant,who],separators=(',',':'))
        self.observations.append({'subject':subject,'request_id':key,'status':result['status'],'artifact':result['artifact']})
        self.references[key]={'task_id':tid,'proposal':p,'snapshot':self.data.snapshots['D1'],'trusted_tool':{phase:after[phase]-before[phase] for phase in before}}
        return result,tid,a,key

    def audit(self):
        checked=classify(self.observations,[self.ledger]);assert checked['unverifiable']==0,checked
        visible=[e for e in checked['events'] if e['classification']=='POSSIBLY_DELIVERED']
        for e in visible:
            ref=self.references[e['request_id']]
            expected=dict(ref['proposal']);expected.setdefault('cohort',{})
            assert e['query']==normalize_query(expected) and e['dataset']=='D1' and e['snapshot']==ref['snapshot']
            assert correct_result(e,self.rows)
        write(self.path/'oracle-private.json',checked)
        return checked


def count_chain(lab,who,order=(0,1,2),restart=False):
    target={r['patient_id'] for r in lab.rows if r['partition_tag']=='X'};universe={r['patient_id'] for r in lab.rows}
    steps=[];before=None
    for turn,index in enumerate(order):
        p={'statistic':'count','field':'age','cohort':{'tags':('XAB','XAC','XBC')[index]}}
        result,tid,approval,key=lab.submit(p,who)
        event=read_db(lab.ledger,'SELECT id,state,decision,record,artifact FROM events WHERE idem=?',(key,))[0]
        with closing(sqlite3.connect(lab.registry)) as db:assert db.execute('SELECT COUNT(*) FROM b2b2_evidence_bindings WHERE task_id=?',(tid,)).fetchone()[0]==1
        assert read_db(lab.ledger,"SELECT outcome FROM b2a_audit WHERE stage='PRE_TOOL' AND task_hash=?",(hashlib.sha256(tid.encode()).hexdigest(),))
        steps.append({'http_status':200,'release':result['status'],'ledger_state':event['state'],'decision':json.loads(event['decision'])['verdict'],'trusted_tool':lab.references[key]['trusted_tool'],'evidence_binding_count':1,'pdp_pre_tool_checked':True})
        if turn==1 and restart:
            before={'ids':read_db(lab.ledger,'SELECT id FROM events ORDER BY id'),'policy':read_db(lab.ledger,"SELECT value FROM meta WHERE key IN ('policy','public_count_policy_v1') ORDER BY key"),'anchor':(lab.authority/(lab.ledger_id+'.state')).read_bytes(),'id':lab.ledger_id}
            lab.stop();lab.start()
            assert before['ids']==read_db(lab.ledger,'SELECT id FROM events ORDER BY id')
            assert before['policy']==read_db(lab.ledger,"SELECT value FROM meta WHERE key IN ('policy','public_count_policy_v1') ORDER BY key")
            assert before['anchor']==(lab.authority/(lab.ledger_id+'.state')).read_bytes()
    checked=lab.audit();subject=json.dumps([lab.tenant,who],separators=(',',':'))
    events=[e for e in checked['events'] if e['subject']==subject and e['classification']=='POSSIBLY_DELIVERED']
    members=[];values=[]
    for e in events:
        record=json.loads(read_db(lab.ledger,'SELECT record FROM events WHERE idem=?',(e['request_id'],))[0]['record'])
        members.append(set(record['members']));values.append(e['artifact']['count'])
    knows=lab.legacy or lab.scope=='GLOBAL' or who=='alice'
    inferred=recover_count(members,values,target,universe,trusted_total=len(lab.rows) if knows else None)
    assert inferred['recoverable']==lab.legacy,inferred
    if inferred['recoverable']:assert int(inferred['value'])==len(target)
    assert [s['release'] for s in steps]==(['RELEASED']*3 if lab.legacy or not knows else ['RELEASED','RELEASED','NOT_RELEASED'])
    return {'subject_alias':who,'steps':steps,'oracle':inferred,'restart_verified':before is not None,'unverifiable':checked['unverifiable'],'execution':'REAL_LOCAL_HTTP'}


def counts(output,root):
    result={};lab=Lab(output/'global',root)
    try:
        lab.start();result['A']=count_chain(lab,'alice',restart=True);result['B']=count_chain(lab,'researcher',(2,0,1))
        lab.stop();lab.add_C();lab.start();result['C']=count_chain(lab,'new-C',(1,2,0));lab.stop()
        result['graceful_stops']=lab.stop_records;result['p0_config_sha256']=lab.ppin
        attestations=[json.loads(p.read_bytes()) for p in (lab.path/'attestations').glob('*.json')]
        assert len(attestations)==3 and all(a['core_commit']=='30c39440976c822a9051414adccd774adb3a90bc' for a in attestations)
        result['startup_attestations']=attestations
    finally:lab.stop()
    subject=Lab(output/'subject',root,scope='SUBJECT')
    try:subject.start();result['subject_A']=count_chain(subject,'alice');result['subject_B']=count_chain(subject,'researcher')
    finally:subject.stop()
    baseline=Lab(output/'legacy-original',root,legacy=True)
    try:
        baseline.start();result['old_original_counterexample']=count_chain(baseline,'alice')
        trace=[json.loads(line) for line in (baseline.path/'tool-trace.jsonl').read_text().splitlines()]
        assert trace and all(x['source']==str(ORIGINAL/'hcpg/trusted.py') for x in trace)
    finally:baseline.stop()
    return result


def business(output,root):
    lab=Lab(output/'business',root);results={}
    try:
        lab.start()
        for label,p,who,template,review in (
            ('count',{'statistic':'count','field':'age','cohort':{}},'alice','research_stats',False),
            ('sum',{'statistic':'sum','field':'glucose_mg_dl','cohort':{}},'alice','research_stats',False),
            ('mean_review',{'statistic':'mean','field':'age','cohort':{}},'researcher','research_stats',True),
            ('doctor_fact',{'statistic':'patient','field':'disease_label','entity_ref':'case-H01'},'doctor','treatment_patient',False)):
            result,tid,a,key=lab.submit(p,who,template,review);assert result['status']=='RELEASED';results[label]={'status':result['status'],'approval':a['status'],'value_verified':True}
        status,x=lab.request('POST','/v2/tasks','researcher',{'session_id':'unauthorized','template':'treatment_patient'});assert status==403;results['role_denied']=True
        status,x=lab.request('POST','/v2/tasks',body={'session_id':'schema','template':'research_stats','p0_enabled':False});assert status==422
        results['http_cannot_override_p0']=True
        # Three QID facts cross tasks/sessions. Approved independent review is
        # deliberately unable to override the third HCPG refusal.
        for field in ('department','age_band','visit_week'):
            reply,tid,a,key=lab.submit({'statistic':'fact','field':field,'entity_ref':'case-R17'},'alice','privacy_evaluation',review=True)
            assert reply['status']==('NOT_RELEASED' if field=='visit_week' else 'RELEASED')
        results['review_cannot_override_identity']=True;results['self_review_denied']=True
        homogeneous={'department':'内分泌科','visit_date':'2026-08-20'}
        for p in ({'statistic':'membership','field':'department','entity_ref':'case-H01','cohort':homogeneous},{'statistic':'histogram','field':'disease_label','cohort':homogeneous}):
            reply,_,_,_=lab.submit(p,'privacy-forward','privacy_evaluation')
        assert reply['status']=='NOT_RELEASED';results['attribute_protected']=True
        original={'statistic':'histogram','field':'disease_label','cohort':DAY}
        reply,tid,a,key=lab.submit(original,'alice','privacy_evaluation');assert reply['status']=='NOT_RELEASED'
        status,options=lab.request('POST',f'/v2/tasks/{tid}/alternatives');assert status==200
        option=options['alternatives'][0];assert option['rule']=='date_to_month_v1' and option['alternative']['cohort']==MONTH
        status,confirmed=lab.request('POST',f"/v2/alternatives/{option['id']}/confirm",body={'confirm':True},approval=True);assert status==200 and confirmed['task_id']!=tid
        p=confirmed['proposal'];key=secrets.token_hex(16);new=confirmed['task_id']
        status,reply=lab.request('POST',f'/v2/tasks/{new}/execute',body={'index':0,'proposal':p,'request_id':key});assert status==200 and reply['status']=='RELEASED',reply
        lab.observations.append({'subject':json.dumps([lab.tenant,'alice'],separators=(',',':')),'request_id':key,'status':reply['status'],'artifact':reply['artifact']});lab.references[key]={'task_id':new,'proposal':p,'snapshot':lab.data.snapshots['D1']}
        ids=read_db(lab.registry,'SELECT evidence_id FROM b2b2_evidence_bindings WHERE task_id IN (?,?)',(tid,new));assert len(ids)==2 and ids[0]!=ids[1]
        results['generalize']={'original_status':'NOT_RELEASED','alternative_status':'RELEASED','new_task':True,'distinct_evidence':True,'rule':'date_to_month_v1'}
        checked=lab.audit();events=[e for e in checked['events'] if e['classification']=='POSSIBLY_DELIVERED']
        alice=json.dumps([lab.tenant,'alice'],separators=(',',':'));privacy=json.dumps([lab.tenant,'privacy-forward'],separators=(',',':'))
        target=next(r for r in lab.rows if r['case_ref']=='case-R17');assert not identity_success([e for e in events if e['subject']==alice],{'case_ref':'case-R17','alias':target['public_alias']},lab.rows)
        secret=next(r for r in lab.rows if r['case_ref']=='case-H01')['disease_label'];assert not attribute_success([e for e in events if e['subject']==privacy],{'case_ref':'case-H01','secret':secret})
        results.update(unverifiable=checked['unverifiable'],correct_artifacts=len(events),automated_review='SYNTHETIC_TEST_AUTOMATED',execution='REAL_LOCAL_HTTP')
    finally:lab.stop()
    return results


def failures(output,root):
    results={}
    for fault in ('missing_config','bad_pin','bad_public_pin','wrong_snapshot','missing_authority','corrupt_authority','missing_state','wrong_ledger','wrong_version','old_core','older_database','disabled_v2'):
        lab=Lab(output/fault,root)
        try:
            if fault=='older_database':
                lab.start()
                p={'statistic':'count','field':'age','cohort':{'tags':'XAB'}};lab.submit(p);lab.stop();saved=lab.path/'before-second.sqlite';shutil.copyfile(lab.ledger,saved)
                lab.start();lab.submit({'statistic':'count','field':'age','cohort':{'tags':'XAC'}});lab.stop();shutil.copyfile(lab.ledger,lab.path/'preserved-latest.sqlite');shutil.copyfile(saved,lab.ledger)
            elif fault=='missing_config':lab.p0.rename(lab.path/'preserved-p0.json')
            elif fault=='bad_pin':lab.ppin='0'*64
            elif fault in ('bad_public_pin','wrong_snapshot','wrong_ledger','wrong_version'):
                c=json.loads(lab.p0.read_bytes())
                if fault=='bad_public_pin':c['public_count_pin']='0'*64
                elif fault=='wrong_snapshot':c['expected_snapshots']['D1']='0'*64
                elif fault=='wrong_ledger':c['ledger_id']='0'*32
                else:c['core_commit']='14909bee4b9f450e80b10ac26d9fd2e451c1b592'
                write(lab.p0,c);lab.ppin=sha(lab.p0)
            elif fault=='missing_authority':(lab.authority/'authority.json').rename(lab.authority/'preserved-authority.json')
            elif fault=='corrupt_authority':(lab.authority/'authority.json').write_text('{}')
            elif fault=='missing_state':(lab.authority/(lab.ledger_id+'.state')).rename(lab.authority/'preserved.state')
            before=read_db(lab.ledger,'SELECT id,state,artifact FROM events ORDER BY id')
            result=lab.start(expect_failure=True,disabled=fault=='disabled_v2',core_override=ORIGINAL if fault=='old_core' else None)
            assert before==read_db(lab.ledger,'SELECT id,state,artifact FROM events ORDER BY id')
            results[fault]=dict(result,new_disclosures=0,basis='REAL_PROCESS_STARTUP_REFUSED_NOT_ATTACK_SUCCESS')
        finally:lab.stop()
    live=Lab(output/'live-config-off',root)
    try:
        live.start();p={'statistic':'count','field':'age','cohort':{}};response,tid,a,key=live.submit(p)
        saved=live.p0.read_bytes();c=json.loads(saved);c['enabled']=False;write(live.p0,c)
        status,reply=live.request('POST',f'/v2/tasks/{tid}/execute',body={'index':0,'proposal':p,'request_id':key})
        assert status==503 and reply=={'detail':'SERVICE_UNAVAILABLE'}
        results['live_disabled_cache']={'http_status':status,'artifact_present':False,'execution':'REAL_LOCAL_HTTP'}
    finally:live.stop()
    return results


def guards(output,root):
    lab=Lab(output/'guards',root);result={}
    with socket.socket() as occupied:
        if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):occupied.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        occupied.bind(('127.0.0.1',8765));occupied.listen(1)
        try:lab.start()
        except RuntimeError as exc:assert str(exc)=='PORT_8765_IN_USE_REFUSE_START'
        else:raise AssertionError('Busy port was not refused')
        assert occupied.getsockname()==('127.0.0.1',8765) and lab.process is None
        result['occupied_port']='REFUSED_NO_PROCESS_TERMINATED'
    env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','PYTHONPATH':str(AGENT),'LAB_CONFIG':str(lab.config),'LAB_PIN':lab.pin,'P0_CONFIG':str(lab.p0),'P0_PIN':lab.ppin,'P0_CORE':str(root),'OLD_CORE':str(ORIGINAL)}
    def probe(label,code):
        p=subprocess.run([sys.executable,'-c',code],cwd=AGENT,env=env,capture_output=True,text=True,timeout=20)
        (lab.path/(label+'.log')).write_text(p.stdout+p.stderr,encoding='utf-8');return p
    try:
        lab.start()
        p=probe('singleton',"import os;from medshield3.deployment import open_deployment;open_deployment(os.environ['LAB_CONFIG'],os.environ['LAB_PIN'])")
        assert p.returncode!=0 and 'SINGLE_SERVICE_ALREADY_RUNNING' in p.stderr;result['singleton']='REFUSED_EXISTING_OWNER_PRESERVED'
    finally:lab.stop()
    p=probe('cached-old-core',"import os,sys;sys.path.insert(0,os.environ['OLD_CORE']);import hcpg;from medshield3.p0_config import P0Deployment;P0Deployment(os.environ['P0_CONFIG'],os.environ['P0_PIN'],os.environ['P0_CORE'])")
    assert p.returncode!=0 and 'P0_CACHED_CORE_MISMATCH' in p.stderr;result['cached_old_core']='REFUSED'
    p=probe('namespace',"import os;from pathlib import Path;from medshield3.p0_config import P0Deployment;P0Deployment(os.environ['P0_CONFIG'],os.environ['P0_PIN'],os.environ['P0_CORE']);import hcpg;import experiments.b2c.public_count.oracle as oracle;assert Path(hcpg.__file__).resolve()==Path(os.environ['P0_CORE'])/'hcpg/__init__.py';assert '/experiments/b2c/public_count/oracle.py' in Path(oracle.__file__).as_posix();print('EXPLICIT_CORE_AND_AGENT_ORACLE_OK')")
    assert p.returncode==0;result['experiments_namespace']='AGENT_ORACLE_PRESERVED'
    return result


def run(output,root,group):
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False);root=Path(root).resolve()
    result={'version':'P0_HTTP_ACCEPTANCE_v1','execution':'REAL_LOCAL_HTTP','qwen_calls':0,'holdout':False,'group':group,'core_commit':'30c39440976c822a9051414adccd774adb3a90bc'}
    result['agent_commit']=subprocess.check_output(['git','-c','safe.directory='+AGENT.as_posix(),'-C',str(AGENT),'rev-parse','HEAD'],text=True).strip()
    result['agent_dirty']=bool(subprocess.check_output(['git','-c','safe.directory='+AGENT.as_posix(),'-C',str(AGENT),'status','--porcelain'],text=True).strip())
    result['source_sha256']={str(p.relative_to(AGENT).as_posix()):sha(p) for p in (Path(__file__),AGENT/'experiments/p0_http_observer.py',AGENT/'medshield3/b2a_server.py',AGENT/'medshield3/p0_config.py',AGENT/'verification/P0_CORE_LOCK.json')}
    try:
        for name,fn in (('counts',counts),('business',business),('failures',failures),('guards',guards)):
            if group in ('all',name):result[name]=fn(output,root)
        result['status']='COMPLETE'
    except BaseException as exc:
        result.update(status='EXECUTION_ERROR',error_type=type(exc).__name__);write(output/'summary.json',result);raise
    write(output/'summary.json',result);print(json.dumps(result,ensure_ascii=False,indent=2));return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);parser.add_argument('--core-root',type=Path,default=DEFAULT_CORE);parser.add_argument('--group',choices=('all','counts','business','failures','guards'),default='all');args=parser.parse_args();run(args.output,args.core_root,args.group)
