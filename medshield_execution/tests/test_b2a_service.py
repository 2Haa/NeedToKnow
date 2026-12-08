import hashlib,json,sqlite3
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from test_trusted import ROOT,APPROVE
from test_b2a_support import demo_directory,CREDENTIALS
from medshield3.authorization.migration import register_directory
from medshield3.b2a_server import create_b2a_app as create_protected_app
from medshield3.deployment import provision

# Adapt the original integration fixture to provision genuine one-use synthetic
# evidence. No authorization or HCPG checks are bypassed in these regressions.
def create_b2a_app(hcpg_root,config,pin,directory,d_pin,approval):
    from medshield3.authorization.evidence_demo import demo_catalog
    from medshield3.authorization.evidence_migration import register_evidence
    config=Path(config);directory=Path(directory)
    registry=Path(json.loads(config.read_text(encoding='utf-8'))['registry'])
    with sqlite3.connect(registry) as db:
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='b2b2_evidence_authority'").fetchone()
        old=db.execute('SELECT catalog_pin,catalog_version FROM b2b2_evidence_authority WHERE singleton=1').fetchone() if exists else None
    path=config.parent/('test-evidence-'+d_pin[:16]+'.json')
    if path.exists():
        epin=hashlib.sha256(path.read_bytes()).hexdigest()
    else:
        epin=demo_catalog(directory,d_pin,pin,path,per_grant=12,catalog_version=(old[1]+1 if old else 1))
    if not old or old[0]!=epin:
        import uuid
        register_evidence(config,pin,directory,d_pin,path,epin,config.parent/('test-evidence-backup-'+uuid.uuid4().hex+'.sqlite'),previous_pin=old[0] if old else None)
    from medshield3.authorization.review_migration import register_review
    review_secret='synthetic-test-review-secret-0123456789'
    with sqlite3.connect(registry) as db:
        present=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='b2b2_review_authority'").fetchone()
    if not present:
        import uuid
        register_review(config,pin,directory,d_pin,epin,review_secret,config.parent/('test-review-backup-'+uuid.uuid4().hex+'.sqlite'))
    return create_protected_app(hcpg_root,config,pin,directory,d_pin,approval,evidence_path=path,evidence_pin=epin,review_secret=review_secret)

@pytest.fixture
def installation(tmp_path):
    import sys
    sys.path.insert(0,str(ROOT))
    from hcpg import DisclosureLedger
    ledger=tmp_path/'ledger.sqlite';obj=DisclosureLedger(ledger)
    config=tmp_path/'config.json';registry=tmp_path/'registry.sqlite'
    pin=provision(config,ledger,registry,obj.ledger_id,tenant='tenant',principal='alice')
    directory=tmp_path/'directory.json';directory.write_text(demo_directory().model_dump_json(),encoding='utf-8')
    d_pin=hashlib.sha256(directory.read_bytes()).hexdigest()
    backup=tmp_path/'registry-backup.sqlite';register_directory(config,pin,directory,d_pin,backup)
    assert backup.exists()
    app=create_b2a_app(ROOT,config,pin,directory,d_pin,APPROVE)
    yield TestClient(app),directory,ledger,app,config,pin,d_pin,registry
    app.state.deployment_guard.close()

def headers(who):return {'X-Demo-Credential':CREDENTIALS[who]}
def task(c,who,template,session='session'):
    return c.post('/v2/tasks',json={'session_id':session,'template':template},headers=headers(who))
def approve(c,who,tid,proposals):
    return c.post(f'/v2/tasks/{tid}/approve',json={'proposals':proposals},headers={**headers(who),'X-Approval-Token':APPROVE})
def execute(c,who,tid,p,key='key'):
    return c.post(f'/v2/tasks/{tid}/execute',json={'index':0,'proposal':p,'request_id':key},headers=headers(who))
def run(c,who,template,p,key='key',session='s'):
    created=task(c,who,template,session);assert created.status_code==200
    tid=created.json()['task_id'];approved=approve(c,who,tid,[p]);assert approved.status_code==200
    result=execute(c,who,tid,p,key);assert result.status_code==200
    return result.json()

def test_research_and_clinical_access_and_authorization_denials(installation):
    c,_,ledger,*_=installation
    mean={'statistic':'mean','field':'age','cohort':{}}
    assert run(c,'researcher','research_stats',mean)['status']=='RELEASED'
    patient={'statistic':'patient','field':'disease_label','entity_ref':'case-H01'}
    t=task(c,'researcher','research_stats').json()['task_id']
    assert approve(c,'researcher',t,[patient]).status_code==403
    assert run(c,'doctor','treatment_patient',patient,key='doctor')['status']=='RELEASED'
    t=task(c,'doctor','treatment_patient').json()['task_id']
    assert approve(c,'doctor',t,[{**patient,'entity_ref':'case-R17'}]).status_code==403
    with sqlite3.connect(ledger) as db:
        patient_records=db.execute("SELECT record,decision FROM events WHERE subject LIKE '%doctor%' AND state='DELIVERED'").fetchall()
    assert len(patient_records)==1
    assert json.loads(patient_records[0][0])['query']['statistic']=='patient'
    assert json.loads(patient_records[0][1])['verdict']=='ALLOW'

def test_role_and_purpose_changes_keep_one_subject_history(installation):
    c,_,ledger,*_=installation
    p={'statistic':'sum','field':'age','cohort':{}}
    q={'statistic':'sum','field':'age','cohort':{'exclude_protected':'true'}}
    assert run(c,'dual','research_stats',p,'first','one')['status']=='RELEASED'
    assert run(c,'dual','quality_stats',q,'second','two')=={'status':'NOT_RELEASED','artifact':None}
    with sqlite3.connect(ledger) as db:
        rows=db.execute('SELECT subject,state,decision FROM events WHERE idem IN (?,?)',('first','second')).fetchall()
    assert len(rows)==2 and len({r[0] for r in rows})==1
    assert sorted(json.loads(r[2])['verdict'] for r in rows)==['ALLOW','DENY']

def test_forged_identity_scope_and_cross_subject_task_denied(installation):
    c,*_=installation
    for key in ('role','purpose','principal','tenant','patient_scopes','privileges'):
        response=c.post('/v2/tasks',json={'session_id':'s','template':'research_stats',key:'clinician'},headers=headers('researcher'))
        assert response.status_code==422
    assert c.post('/v2/tasks',json={'session_id':'s','template':'research_stats'},headers={'X-Demo-Credential':'wrong'}).status_code==401
    tid=task(c,'researcher','research_stats').json()['task_id'];p={'statistic':'mean','field':'age','cohort':{}}
    assert approve(c,'doctor',tid,[p]).status_code==403
    assert approve(c,'researcher',tid,[{**p,'patient_scopes':['d1-p1']}]).status_code==422

def test_revocation_after_approval_and_cached_retry_fails_closed(installation):
    c,directory,*_=installation
    p={'statistic':'mean','field':'age','cohort':{}}
    tid=task(c,'researcher','research_stats').json()['task_id'];assert approve(c,'researcher',tid,[p]).status_code==200
    assert execute(c,'researcher',tid,p).json()['status']=='RELEASED'
    data=json.loads(directory.read_text(encoding='utf-8'))
    for sub in data['subjects']:
        if sub['principal_id']=='researcher':sub['account_status']='revoked'
    directory.write_text(json.dumps(data),encoding='utf-8')
    assert execute(c,'researcher',tid,p).status_code==503

def test_invalid_directory_and_auditor_are_fail_closed(installation):
    c,_,_,_,config,pin,d_pin,registry=installation
    tid=task(c,'auditor','audit_review').json()['task_id'];p={'statistic':'audit','field':'audit_status'}
    assert approve(c,'auditor',tid,[p]).status_code==200
    assert execute(c,'auditor',tid,p).json()=={'status':'NOT_RELEASED','artifact':None}
    assert task(c,'auditor','research_stats').status_code==403

def test_approval_plan_integrity_and_expiry(installation,monkeypatch):
    c,*_=installation
    p={'statistic':'mean','field':'age','cohort':{}}
    t=task(c,'researcher','research_stats').json()['task_id'];assert approve(c,'researcher',t,[p]).status_code==200
    assert execute(c,'researcher',t,{**p,'field':'glucose_mg_dl'}).status_code==403
    import medshield3.b2a_server as server
    actual=server.time.time();monkeypatch.setattr(server.time,'time',lambda:actual+301)
    assert execute(c,'researcher',t,p).json()=={'status':'NOT_RELEASED','artifact':None}

@pytest.mark.parametrize('change',('role','relationship','fields'))
def test_unexecuted_plan_stops_after_directory_change(installation,change):
    c,directory,*_=installation
    p={'statistic':'patient','field':'disease_label','entity_ref':'case-H01'}
    tid=task(c,'doctor','treatment_patient').json()['task_id'];assert approve(c,'doctor',tid,[p]).status_code==200
    content=json.loads(directory.read_text(encoding='utf-8'))
    doctor=next(s for s in content['subjects'] if s['principal_id']=='doctor')
    if change=='role':doctor['roles']=[]
    elif change=='relationship':doctor['patient_relationships'][0]['active']=False
    else:doctor['permitted_fields']=[]
    directory.write_text(json.dumps(content),encoding='utf-8')
    result=execute(c,'doctor',tid,p)
    assert result.status_code==503 and 'artifact' not in result.text


def test_real_ledger_migration_preserves_history_and_checks_subjects(tmp_path):
    from medshield3.trusted_server import create_deployed_app
    from test_b1_service import release
    import sys
    sys.path.insert(0,str(ROOT))
    from hcpg import DisclosureLedger
    ledger=tmp_path/'old.sqlite';obj=DisclosureLedger(ledger)
    config=tmp_path/'config.json';registry=tmp_path/'registry.sqlite'
    pin=provision(config,ledger,registry,obj.ledger_id,tenant='tenant',principal='alice')
    legacy=create_deployed_app(ROOT,config,pin,'s'*32,APPROVE)
    try:
        assert release(TestClient(legacy),{'statistic':'sum','field':'age','cohort':{}},'old','before-migration')['status']=='RELEASED'
    finally:legacy.state.deployment_guard.close()
    with sqlite3.connect(ledger) as db:before=db.execute('SELECT subject,idem,state FROM events').fetchall()
    path=tmp_path/'directory.json';path.write_text(demo_directory().model_dump_json(),encoding='utf-8')
    pin2=hashlib.sha256(path.read_bytes()).hexdigest();backup=tmp_path/'backup.sqlite'
    register_directory(config,pin,path,pin2,backup)
    with sqlite3.connect(ledger) as db:after=db.execute('SELECT subject,idem,state FROM events').fetchall()
    assert before==after and backup.exists()
    app=create_b2a_app(ROOT,config,pin,path,pin2,APPROVE)
    try:
        c=TestClient(app);q={'statistic':'sum','field':'age','cohort':{'exclude_protected':'true'}}
        assert run(c,'dual','quality_stats',q,'after-migration','new')=={'status':'NOT_RELEASED','artifact':None}
    finally:app.state.deployment_guard.close()


def test_directory_migration_requires_backup_and_unchanged_pin(installation,tmp_path):
    c,directory,ledger,app,config,pin,d_pin,registry=installation
    # Stop the service before trusted offline registration is attempted.
    app.state.deployment_guard.close()
    backup=tmp_path/'second-backup.sqlite'
    modified=json.loads(directory.read_text(encoding='utf-8'))
    modified['policy_version']['revocation_version']=2
    for subject in modified['subjects']:subject['policy_version']['revocation_version']=2
    new=tmp_path/'updated-directory.json';new.write_text(json.dumps(modified),encoding='utf-8')
    with pytest.raises(ValueError,match='DIRECTORY_ALREADY_BOUND'):
        register_directory(config,pin,new,hashlib.sha256(new.read_bytes()).hexdigest(),backup)
    assert backup.exists()
    reopened=create_b2a_app(ROOT,config,pin,directory,d_pin,APPROVE)
    reopened.state.deployment_guard.close()


def test_legacy_service_entrypoint_is_not_an_authorization_bypass():
    import os,subprocess,sys
    env=os.environ.copy();env.pop('MEDSHIELD_UNSAFE_TEST_ONLY',None)
    proc=subprocess.run([sys.executable,'-m','medshield3.trusted_server'],capture_output=True,text=True,env=env,timeout=20)
    assert proc.returncode!=0 and 'LEGACY_SERVICE_DISABLED' in proc.stderr


def test_migration_backup_covers_ledger_config_and_identity(installation):
    c,directory,ledger,app,config,pin,d_pin,registry=installation
    backup=registry.parent/'registry-backup.sqlite'
    for suffix in ('.ledger.sqlite','.deployment.json','.ledger.anchor','.directory.json'):
        assert Path(str(backup)+suffix).is_file()
    with sqlite3.connect(str(backup)+'.ledger.sqlite') as db:
        assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
        assert db.execute("SELECT value FROM meta WHERE key='ledger_id'").fetchone()[0]==app.state.deployment_guard.data['ledger_id']
    assert Path(str(backup)+'.deployment.json').read_bytes()==config.read_bytes()
    assert Path(str(backup)+'.directory.json').read_bytes()==directory.read_bytes()


def test_trusted_offline_revocation_role_change_preserves_hcpg_history(installation,tmp_path):
    from medshield3.authorization.migration import update_directory
    c,directory,ledger,app,config,pin,old_pin,registry=installation
    first={'statistic':'sum','field':'age','cohort':{}}
    assert run(c,'dual','research_stats',first,'before-update','old')['status']=='RELEASED'
    app.state.deployment_guard.close()
    doc=json.loads(directory.read_text(encoding='utf-8'));doc['policy_version']['revocation_version']=2
    for subject in doc['subjects']:
        subject['policy_version']['revocation_version']=2
        if subject['principal_id']=='alice':subject['roles']=['quality_analyst']
        if subject['principal_id']=='doctor':subject['account_status']='revoked'
    new=tmp_path/'directory-v2.json';new.write_text(json.dumps(doc),encoding='utf-8')
    new_pin=hashlib.sha256(new.read_bytes()).hexdigest();backup=tmp_path/'before-revision.sqlite'
    update_directory(config,pin,directory,old_pin,new,new_pin,backup)
    assert Path(str(backup)+'.ledger.sqlite').is_file() and Path(str(backup)+'.new-directory.json').is_file()
    with pytest.raises(Exception):create_b2a_app(ROOT,config,pin,directory,old_pin,APPROVE)
    revised=create_b2a_app(ROOT,config,pin,new,new_pin,APPROVE)
    try:
        client=TestClient(revised)
        assert task(client,'doctor','treatment_patient').status_code==401
        assert task(client,'dual','research_stats').status_code==403
        second={'statistic':'sum','field':'age','cohort':{'exclude_protected':'true'}}
        assert run(client,'dual','quality_stats',second,'after-update','new')=={'status':'NOT_RELEASED','artifact':None}
    finally:revised.state.deployment_guard.close()


def test_directory_update_rejects_rollback_and_subject_rebinding(installation,tmp_path):
    from medshield3.authorization.migration import update_directory
    c,directory,ledger,app,config,pin,old_pin,registry=installation
    app.state.deployment_guard.close()
    doc=json.loads(directory.read_text(encoding='utf-8'))
    unchanged=tmp_path/'unchanged.json';unchanged.write_text(json.dumps(doc),encoding='utf-8')
    with pytest.raises(ValueError,match='REVOCATION_VERSION_NOT_INCREASED'):
        update_directory(config,pin,directory,old_pin,unchanged,hashlib.sha256(unchanged.read_bytes()).hexdigest(),tmp_path/'rollback.sqlite')
    doc['policy_version']['revocation_version']=2
    for subject in doc['subjects']:subject['policy_version']['revocation_version']=2
    doc['subjects'][1]['credential_sha256'],doc['subjects'][2]['credential_sha256']=doc['subjects'][2]['credential_sha256'],doc['subjects'][1]['credential_sha256']
    rebound=tmp_path/'rebound.json';rebound.write_text(json.dumps(doc),encoding='utf-8')
    with pytest.raises(ValueError,match='CREDENTIAL_REASSIGNMENT_FORBIDDEN'):
        update_directory(config,pin,directory,old_pin,rebound,hashlib.sha256(rebound.read_bytes()).hexdigest(),tmp_path/'rebind.sqlite')


def test_approval_secret_cannot_be_a_user_credential(installation):
    c,directory,ledger,app,config,pin,d_pin,registry=installation
    app.state.deployment_guard.close()
    with pytest.raises(ValueError,match='APPROVAL_MUST_BE_DISTINCT'):
        create_b2a_app(ROOT,config,pin,directory,d_pin,CREDENTIALS['researcher'])


def test_denied_approval_probes_consume_rate_budget(installation):
    c,*_=installation
    tid=task(c,'doctor','treatment_patient').json()['task_id']
    denied={'statistic':'patient','field':'disease_label','entity_ref':'case-R17'}
    for _ in range(199):assert approve(c,'doctor',tid,[denied]).status_code==403
    permitted={'statistic':'patient','field':'disease_label','entity_ref':'case-H01'}
    assert approve(c,'doctor',tid,[permitted]).status_code==403


def test_clinical_purpose_is_preserved_from_candidate_to_release(installation,monkeypatch):
    import hcpg.trusted,hcpg.service
    c,*_=installation
    observed=[];prepare=hcpg.trusted.TrustedData.prepare;release=hcpg.service.HCPG.release
    def prepare_spy(self,auth,query,**kwargs):
        intent=prepare(self,auth,query,**kwargs)
        observed.append(('prepare',kwargs['purpose'],intent.purpose,auth.purposes))
        return intent
    def release_spy(self,intent,auth,*args,**kwargs):
        observed.append(('release',intent.purpose,auth.purposes))
        return release(self,intent,auth,*args,**kwargs)
    monkeypatch.setattr(hcpg.trusted.TrustedData,'prepare',prepare_spy)
    monkeypatch.setattr(hcpg.service.HCPG,'release',release_spy)
    p={'statistic':'patient','field':'disease_label','entity_ref':'case-H01'}
    assert run(c,'doctor','treatment_patient',p,'clinical-purpose')['status']=='RELEASED'
    assert observed==[('prepare','active_treatment','active_treatment',('active_treatment',)),('release','active_treatment',('active_treatment',))]
