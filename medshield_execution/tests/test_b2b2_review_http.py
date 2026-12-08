import hashlib,json,sqlite3,sys,time,uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from test_trusted import ROOT,APPROVE
from test_b2a_service import task,approve,execute,headers
from medshield3.authorization.demo import demo_directory,CREDENTIALS
from medshield3.authorization.evidence_demo import demo_catalog
from medshield3.authorization.evidence_migration import register_evidence
from medshield3.authorization.migration import register_directory
from medshield3.authorization.review_migration import register_review
from medshield3.b2a_server import create_b2a_app
from medshield3.deployment import provision

REVIEW_SECRET='synthetic-review-service-secret-0123456789'

@pytest.fixture
def reviewed(tmp_path):
    sys.path.insert(0,str(ROOT));from hcpg import DisclosureLedger
    ledger=tmp_path/'ledger.sqlite';obj=DisclosureLedger(ledger);config=tmp_path/'deployment.json';registry=tmp_path/'registry.sqlite'
    pin=provision(config,ledger,registry,obj.ledger_id,tenant='tenant',principal='alice')
    doc=json.loads(demo_directory().model_dump_json())
    for subject in doc['subjects']:
        for grant in subject['grants']:
            if subject['principal_id']=='alice' and grant['template']=='privacy_evaluation':grant['review_fields']=['visit_week']
            if subject['principal_id']=='researcher' and grant['template']=='research_stats':grant['review_operations']=['mean']
            if subject['principal_id']=='doctor' and grant['template']=='treatment_patient':grant['review_fields']=['disease_label']
        if subject['principal_id']=='privacy-reviewer':subject['reviewer_scopes'].append({'template':'treatment_patient','purpose':'active_treatment','dataset':'D1','operations':['patient'],'fields':['disease_label'],'permitted_case_refs':['case-H01'],'permitted_cohorts':[],'expires_at':4102444800.0})
    directory=tmp_path/'directory.json';directory.write_text(json.dumps(doc),encoding='utf-8');dpin=hashlib.sha256(directory.read_bytes()).hexdigest()
    register_directory(config,pin,directory,dpin,tmp_path/'directory-backup.sqlite')
    catalog=tmp_path/'evidence.json';epin=demo_catalog(directory,dpin,pin,catalog,per_grant=12)
    register_evidence(config,pin,directory,dpin,catalog,epin,tmp_path/'evidence-backup.sqlite')
    register_review(config,pin,directory,dpin,epin,REVIEW_SECRET,tmp_path/'review-backup.sqlite')
    app=create_b2a_app(ROOT,config,pin,directory,dpin,APPROVE,evidence_path=catalog,evidence_pin=epin,review_secret=REVIEW_SECRET)
    yield TestClient(app),app,ledger,directory,catalog,config,pin,dpin,epin,registry
    app.state.deployment_guard.close()

def start_review(c,who='researcher',template='research_stats',proposal=None):
    proposal=proposal or {'statistic':'mean','field':'age','cohort':{}}
    tid=task(c,who,template,uuid.uuid4().hex).json()['task_id'];answer=approve(c,who,tid,[proposal])
    assert answer.status_code==200 and answer.json()['status']=='PENDING_REVIEW'
    return tid,answer.json()['review_id'],proposal

def decide_review(c,rid,who='reviewer',allow=True):
    return c.post(f'/v2/reviews/{rid}/decision',json={'approve':allow},headers=headers(who))

def test_review_approval_rechecks_pdp_and_hcpg_before_release(reviewed):
    c,app,ledger,*_=reviewed;tid,rid,p=start_review(c)
    assert execute(c,'researcher',tid,p,'request').json()=={'status':'NOT_RELEASED','artifact':None}
    details=c.get(f'/v2/reviews/{rid}',headers=headers('reviewer'))
    assert details.status_code==200 and details.json()['status']=='PENDING_REVIEW'
    assert 'value' not in json.dumps(details.json())
    assert decide_review(c,rid).json()['status']=='APPROVED'
    result=execute(c,'researcher',tid,p,'request');assert result.json()['status']=='RELEASED'
    assert execute(c,'researcher',tid,p,'request').json()==result.json()
    assert decide_review(c,rid).status_code==409
    with sqlite3.connect(ledger) as db:
        records=db.execute('SELECT stage,outcome FROM b2a_audit').fetchall()
        event=db.execute('SELECT decision FROM events WHERE idem=?',('request',)).fetchone()
    assert ('POST_REVIEW','PDP_ALLOW') in records and ('HCPG','HCPG_ALLOW') in records
    assert json.loads(event[0])['verdict']=='ALLOW'

def test_rejected_review_cannot_release(reviewed):
    c,*_=reviewed;tid,rid,p=start_review(c)
    assert decide_review(c,rid,allow=False).json()['status']=='REJECTED'
    assert execute(c,'researcher',tid,p,'rejected').json()=={'status':'NOT_RELEASED','artifact':None}
    assert decide_review(c,rid).status_code==409

@pytest.mark.parametrize('who',['researcher','dual','doctor','quality','auditor'])
def test_unqualified_identity_cannot_decide_review(reviewed,who):
    c,*_=reviewed;tid,rid,p=start_review(c)
    assert decide_review(c,rid,who).status_code==403
    assert c.get(f'/v2/reviews/{rid}',headers=headers(who)).status_code==403

def test_reviewer_scope_does_not_authorize_unrelated_cohort(reviewed):
    c,*_=reviewed;p={'statistic':'mean','field':'age','cohort':{'department':'内分泌科'}}
    tid,rid,p=start_review(c,proposal=p)
    assert decide_review(c,rid).status_code==403
    assert execute(c,'researcher',tid,p,'scope').json()['status']=='NOT_RELEASED'

def test_concurrent_review_decisions_only_one_succeeds(reviewed):
    c,*_=reviewed;tid,rid,p=start_review(c)
    with ThreadPoolExecutor(max_workers=2) as pool:statuses=list(pool.map(lambda _:decide_review(c,rid).status_code,range(2)))
    assert sorted(statuses)==[200,409]

def test_evidence_changed_after_review_cannot_release(reviewed):
    c,app,ledger,directory,catalog,*_=reviewed;tid,rid,p=start_review(c)
    assert decide_review(c,rid).status_code==200
    catalog.write_text('{}',encoding='utf-8')
    assert execute(c,'researcher',tid,p,'changed').json()=={'status':'NOT_RELEASED','artifact':None}
    with sqlite3.connect(ledger) as db:assert db.execute('SELECT COUNT(*) FROM events').fetchone()[0]==0

def test_directory_revocation_after_review_cannot_release(reviewed):
    c,app,ledger,directory,*_=reviewed;tid,rid,p=start_review(c)
    assert decide_review(c,rid).status_code==200
    doc=json.loads(directory.read_text(encoding='utf-8'))
    next(x for x in doc['subjects'] if x['principal_id']=='researcher')['account_status']='revoked'
    directory.write_text(json.dumps(doc),encoding='utf-8')
    assert execute(c,'researcher',tid,p,'revoked').status_code==503

def test_review_expiration_prevents_execution(reviewed,monkeypatch):
    import medshield3.b2a_server as server
    c,*_=reviewed;tid,rid,p=start_review(c);assert decide_review(c,rid).status_code==200
    future=server.time.time()+301;monkeypatch.setattr(server.time,'time',lambda:future)
    assert execute(c,'researcher',tid,p,'expired').json()['status']=='NOT_RELEASED'

def test_restart_preserves_review_record_but_invalidates_old_task(reviewed):
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=reviewed;tid,rid,p=start_review(c)
    assert decide_review(c,rid).status_code==200;app.state.deployment_guard.close()
    new=create_b2a_app(ROOT,config,pin,directory,dpin,APPROVE,evidence_path=catalog,evidence_pin=epin,review_secret=REVIEW_SECRET)
    try:
        client=TestClient(new)
        assert client.get(f'/v2/reviews/{rid}',headers=headers('reviewer')).status_code==403
        assert execute(client,'researcher',tid,p,'old').status_code==403
        with sqlite3.connect(registry) as db:assert db.execute('SELECT COUNT(*) FROM reviews').fetchone()[0]==1
    finally:new.state.deployment_guard.close()

def test_review_does_not_override_hcpg_reidentification_deny(reviewed):
    c,app,ledger,*_=reviewed
    for field in ('department','age_band'):
        p={'statistic':'fact','entity_ref':'case-R17','field':field};tid=task(c,'dual','privacy_evaluation',field).json()['task_id']
        assert approve(c,'dual',tid,[p]).json()['status']=='APPROVED'
        assert execute(c,'dual',tid,p,field).json()['status']=='RELEASED'
    p={'statistic':'fact','entity_ref':'case-R17','field':'visit_week'}
    tid,rid,p=start_review(c,'dual','privacy_evaluation',p)
    assert decide_review(c,rid).json()['status']=='APPROVED'
    assert execute(c,'dual',tid,p,'week').json()=={'status':'NOT_RELEASED','artifact':None}
    with sqlite3.connect(ledger) as db:
        decision=json.loads(db.execute('SELECT decision FROM events WHERE idem=?',('week',)).fetchone()[0])
    assert decision['verdict']=='DENY'

def test_denied_scope_is_never_reviewable(reviewed):
    c,*_=reviewed;tid=task(c,'dual','privacy_evaluation').json()['task_id']
    p={'statistic':'fact','entity_ref':'case-0001','field':'visit_week'}
    assert approve(c,'dual',tid,[p]).status_code==403

def test_review_artifact_bound_to_exact_plan(reviewed):
    c,*_=reviewed;tid,rid,p=start_review(c);assert decide_review(c,rid).status_code==200
    assert execute(c,'researcher',tid,{**p,'field':'glucose_mg_dl'},'tamper').status_code==403


def test_requester_can_cancel_even_after_review_approval(reviewed):
    c,*_=reviewed;tid,rid,p=start_review(c);assert decide_review(c,rid).status_code==200
    response=c.post(f'/v2/tasks/{tid}/cancel-review',headers=headers('researcher'))
    assert response.json()=={'status':'CANCELLED'}
    assert execute(c,'researcher',tid,p,'cancelled').json()['status']=='NOT_RELEASED'
    assert c.post(f'/v2/tasks/{tid}/cancel-review',headers=headers('researcher')).status_code==409

def test_unrelated_subject_cannot_cancel_review(reviewed):
    c,*_=reviewed;tid,rid,p=start_review(c)
    assert c.post(f'/v2/tasks/{tid}/cancel-review',headers=headers('dual')).status_code==403

def test_review_record_tampering_blocks_cached_delivery(reviewed):
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=reviewed;tid,rid,p=start_review(c)
    assert decide_review(c,rid).status_code==200
    assert execute(c,'researcher',tid,p,'cached-review').json()['status']=='RELEASED'
    with sqlite3.connect(registry) as db:db.execute('UPDATE reviews SET body=? WHERE id=?',('{}',rid))
    assert execute(c,'researcher',tid,p,'cached-review').json()=={'status':'NOT_RELEASED','artifact':None}

def test_review_decision_rejects_forged_role_parameter(reviewed):
    c,*_=reviewed;tid,rid,p=start_review(c)
    r=c.post(f'/v2/reviews/{rid}/decision',json={'approve':True,'role':'privacy_reviewer'},headers=headers('researcher'))
    assert r.status_code==422

def test_reviewer_cannot_query_or_execute_applicant_task(reviewed):
    c,*_=reviewed;tid,rid,p=start_review(c)
    assert execute(c,'reviewer',tid,p,'steal').status_code==403
    assert approve(c,'reviewer',tid,[p]).status_code==403


def test_applicant_with_reviewer_role_still_cannot_review_self(request,monkeypatch):
    import test_b2b2_review_http as module
    original=module.demo_directory
    def with_self_reviewer():
        directory=original();subjects=list(directory.subjects)
        reviewer=next(s for s in subjects if s.principal_id=='privacy-reviewer')
        idx=next(i for i,s in enumerate(subjects) if s.principal_id=='researcher')
        applicant=subjects[idx];subjects[idx]=applicant.model_copy(update={'roles':applicant.roles+('privacy_reviewer',),'reviewer_scopes':reviewer.reviewer_scopes})
        return directory.model_copy(update={'subjects':tuple(subjects)})
    monkeypatch.setattr(module,'demo_directory',with_self_reviewer)
    c,*_=request.getfixturevalue('reviewed');tid,rid,p=start_review(c)
    assert decide_review(c,rid,'researcher').status_code==403
    assert decide_review(c,rid,'reviewer').status_code==200

def test_expired_review_is_persisted_as_expired(request,monkeypatch):
    import medshield3.authorization.review as module
    original=module.ReviewStore.__init__;clock=[time.time()]
    def with_clock(self,path,key,**kwargs):return original(self,path,key,clock=lambda:clock[0],**kwargs)
    monkeypatch.setattr(module.ReviewStore,'__init__',with_clock)
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=request.getfixturevalue('reviewed')
    tid,rid,p=start_review(c);assert decide_review(c,rid).status_code==200
    clock[0]+=301
    assert execute(c,'researcher',tid,p,'expired-review').json()['status']=='NOT_RELEASED'
    with sqlite3.connect(registry) as db:body=json.loads(db.execute('SELECT body FROM reviews WHERE id=?',(rid,)).fetchone()[0])
    assert body['state']=='EXPIRED'


def test_clinical_relationship_revoked_after_independent_approval_fails_closed(reviewed):
    c,app,ledger,directory,*_=reviewed
    p={'statistic':'patient','field':'disease_label','entity_ref':'case-H01'}
    tid,rid,p=start_review(c,'doctor','treatment_patient',p)
    assert decide_review(c,rid).status_code==200
    doc=json.loads(directory.read_text(encoding='utf-8'))
    next(s for s in doc['subjects'] if s['principal_id']=='doctor')['patient_relationships'][0]['active']=False
    directory.write_text(json.dumps(doc),encoding='utf-8')
    assert execute(c,'doctor',tid,p,'revoked-relation').status_code==503
    with sqlite3.connect(ledger) as db:assert db.execute('SELECT COUNT(*) FROM events').fetchone()[0]==0

def test_review_cannot_expand_doctor_patient_scope(reviewed):
    c,*_=reviewed;tid=task(c,'doctor','treatment_patient').json()['task_id']
    p={'statistic':'patient','field':'disease_label','entity_ref':'case-R17'}
    assert approve(c,'doctor',tid,[p]).status_code==403


def test_new_review_or_session_cannot_override_previous_hcpg_deny(reviewed):
    c,app,ledger,*_=reviewed
    for field in ('department','age_band'):
        p={'statistic':'fact','entity_ref':'case-R17','field':field};tid=task(c,'dual','privacy_evaluation',field).json()['task_id']
        assert approve(c,'dual',tid,[p]).status_code==200
        assert execute(c,'dual',tid,p,field).json()['status']=='RELEASED'
    p={'statistic':'fact','entity_ref':'case-R17','field':'visit_week'}
    t1,r1,_=start_review(c,'dual','privacy_evaluation',p);assert decide_review(c,r1).status_code==200
    assert execute(c,'dual',t1,p,'deny-one').json()['status']=='NOT_RELEASED'
    t2,r2,_=start_review(c,'dual','privacy_evaluation',p)
    assert r1!=r2 and decide_review(c,r1).status_code==409
    assert decide_review(c,r2).status_code==200
    assert execute(c,'dual',t2,p,'deny-two').json()['status']=='NOT_RELEASED'
    with sqlite3.connect(ledger) as db:
        decisions=[json.loads(x[0])['verdict'] for x in db.execute('SELECT decision FROM events WHERE idem IN (?,?)',('deny-one','deny-two'))]
    assert decisions==['DENY','DENY']

def test_review_store_loss_cannot_be_recreated_by_running_service(reviewed):
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=reviewed;tid,rid,p=start_review(c)
    with sqlite3.connect(registry) as db:db.execute('DROP TABLE reviews')
    assert decide_review(c,rid).status_code==403
    assert execute(c,'researcher',tid,p,'lost').json()['status']=='NOT_RELEASED'
    with sqlite3.connect(registry) as db:assert db.execute("SELECT 1 FROM sqlite_master WHERE name='reviews'").fetchone() is None
