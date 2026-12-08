import hashlib,json,sqlite3,sys,time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from test_trusted import ROOT,APPROVE
from test_b2a_service import headers,task,approve,execute
from medshield3.deployment import provision
from medshield3.authorization.demo import demo_directory
from medshield3.authorization.evidence_demo import demo_catalog
from medshield3.authorization.evidence_migration import register_evidence
from medshield3.authorization.migration import register_directory
from medshield3.authorization.review_migration import register_review
REVIEW_SECRET='synthetic-test-review-secret-0123456789'
from medshield3.b2a_server import create_b2a_app

@pytest.fixture
def secured(tmp_path):
    sys.path.insert(0,str(ROOT));from hcpg import DisclosureLedger
    ledger=tmp_path/'ledger.sqlite';obj=DisclosureLedger(ledger);config=tmp_path/'deployment.json';registry=tmp_path/'registry.sqlite'
    pin=provision(config,ledger,registry,obj.ledger_id,tenant='tenant',principal='alice')
    directory=tmp_path/'directory.json';directory.write_text(demo_directory().model_dump_json(),encoding='utf-8');dpin=hashlib.sha256(directory.read_bytes()).hexdigest()
    register_directory(config,pin,directory,dpin,tmp_path/'directory-backup.sqlite')
    catalog=tmp_path/'evidence.json';epin=demo_catalog(directory,dpin,pin,catalog,per_grant=8)
    register_evidence(config,pin,directory,dpin,catalog,epin,tmp_path/'evidence-backup.sqlite')
    register_review(config,pin,directory,dpin,epin,REVIEW_SECRET,tmp_path/'review-backup.sqlite')
    app=create_b2a_app(ROOT,config,pin,directory,dpin,APPROVE,evidence_path=catalog,evidence_pin=epin,review_secret=REVIEW_SECRET)
    yield TestClient(app),app,ledger,directory,catalog,config,pin,dpin,epin,registry
    app.state.deployment_guard.close()


def test_valid_evidence_to_hcpg_and_cached_retry(secured):
    c,app,ledger,*_=secured;p={'statistic':'mean','field':'age','cohort':{}}
    t=task(c,'researcher','research_stats').json()['task_id'];assert approve(c,'researcher',t,[p]).status_code==200
    first=execute(c,'researcher',t,p,'one');assert first.status_code==200 and first.json()['status']=='RELEASED'
    assert execute(c,'researcher',t,p,'one').json()==first.json()
    with sqlite3.connect(ledger) as db:
        row=db.execute('SELECT state,decision FROM events WHERE idem=?',('one',)).fetchone()
    assert row[0]=='DELIVERED' and json.loads(row[1])['verdict']=='ALLOW'


def test_tampered_evidence_stops_approved_task_before_tool(secured,monkeypatch):
    import hcpg.trusted
    c,app,ledger,directory,catalog,*_=secured;p={'statistic':'mean','field':'age','cohort':{}}
    t=task(c,'researcher','research_stats').json()['task_id'];assert approve(c,'researcher',t,[p]).status_code==200
    calls=[];original=hcpg.trusted.TrustedData.prepare
    def spy(*a,**kw):calls.append(True);return original(*a,**kw)
    monkeypatch.setattr(hcpg.trusted.TrustedData,'prepare',spy)
    catalog.write_text('{}',encoding='utf-8')
    assert execute(c,'researcher',t,p,'bad').json()=={'status':'NOT_RELEASED','artifact':None}
    assert calls==[]


def test_tampered_evidence_stops_cached_result(secured):
    c,app,ledger,directory,catalog,*_=secured;p={'statistic':'mean','field':'age','cohort':{}}
    t=task(c,'researcher','research_stats').json()['task_id'];assert approve(c,'researcher',t,[p]).status_code==200
    assert execute(c,'researcher',t,p,'cached').json()['status']=='RELEASED'
    catalog.write_text('{}',encoding='utf-8')
    assert execute(c,'researcher',t,p,'cached').json()=={'status':'NOT_RELEASED','artifact':None}


def test_evidence_scope_denies_unlisted_cohort(secured):
    c,*_=secured;p={'statistic':'mean','field':'age','cohort':{'department':'神经内科'}}
    t=task(c,'researcher','research_stats').json()['task_id'];assert approve(c,'researcher',t,[p]).status_code==403


def test_untrusted_evidence_claim_is_schema_rejected(secured):
    c,*_=secured;r=c.post('/v2/tasks',json={'session_id':'s','template':'research_stats','evidence_id':'forged'},headers=headers('researcher'))
    assert r.status_code==422


def test_evidence_configuration_required_before_start(secured):
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=secured;app.state.deployment_guard.close()
    with pytest.raises(ValueError,match='EVIDENCE_CONFIGURATION_REQUIRED'):
        create_b2a_app(ROOT,config,pin,directory,dpin,APPROVE)


def test_registered_evidence_table_loss_fails_closed(secured):
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=secured
    with sqlite3.connect(registry) as db:db.execute('DROP TABLE b2b2_evidence_bindings')
    assert task(c,'researcher','research_stats').status_code==403


def test_audit_exception_is_task_specific(secured):
    c,*_=secured;t=task(c,'auditor','audit_review').json()['task_id']
    assert approve(c,'auditor',t,[{'statistic':'audit','field':'audit_status'}]).status_code==200
    assert c.get(f'/v2/tasks/{t}/audit-summary',headers=headers('auditor')).json()['status']=='RELEASED'


def test_preissued_evidence_is_one_use_across_repeated_tasks(secured):
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=secured
    ids=[]
    for _ in range(8):
        response=task(c,'researcher','research_stats');assert response.status_code==200
        ids.append(response.json()['task_id'])
    assert len(set(ids))==8
    assert task(c,'researcher','research_stats').status_code==403
    with sqlite3.connect(registry) as db:
        rows=db.execute("SELECT evidence_id,task_id FROM b2b2_evidence_bindings WHERE subject=?",(json.dumps(['tenant','researcher'],separators=(',',':')),)).fetchall()
    assert len(rows)==8 and len({r[0] for r in rows})==8


def test_evidence_registration_has_backup_and_pin_mismatch_stops_start(secured):
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=secured
    backup=config.parent/'evidence-backup.sqlite'
    for suffix in ('','.ledger.sqlite','.deployment.json','.ledger.anchor','.directory.json','.evidence.json'):
        assert Path(str(backup)+suffix).is_file()
    app.state.deployment_guard.close()
    with pytest.raises(Exception):create_b2a_app(ROOT,config,pin,directory,dpin,APPROVE,evidence_path=catalog,evidence_pin='0'*64,review_secret=REVIEW_SECRET)


def test_scope_denies_unlisted_field_even_if_role_allows_it(secured):
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=secured
    # All records are already pinned; a replacement cannot be silently accepted.
    data=json.loads(catalog.read_text(encoding='utf-8'))
    for record in data['records']:
        if record['principal_id']=='researcher' and record['task_template']=='research_stats':record['necessary_fields']=['age']
    catalog.write_text(json.dumps(data),encoding='utf-8')
    assert task(c,'researcher','research_stats').status_code==403


def test_fixed_audit_does_not_allow_other_audit_operations(secured):
    c,*_=secured;t=task(c,'auditor','audit_review').json()['task_id']
    assert approve(c,'auditor',t,[{'statistic':'mean','field':'age','cohort':{}}]).status_code==403


def test_trusted_evidence_narrows_fields_without_changing_role_grants(secured):
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=secured
    app.state.deployment_guard.close();doc=json.loads(catalog.read_text(encoding='utf-8'));doc['catalog_version']=2
    for record in doc['records']:
        if record['principal_id']=='researcher' and record['task_template']=='research_stats':record['necessary_fields']=['age']
    narrow=config.parent/'evidence-v2.json';narrow.write_text(json.dumps(doc),encoding='utf-8');newpin=hashlib.sha256(narrow.read_bytes()).hexdigest()
    register_evidence(config,pin,directory,dpin,narrow,newpin,config.parent/'evidence-v2-backup.sqlite',previous_pin=epin)
    second=create_b2a_app(ROOT,config,pin,directory,dpin,APPROVE,evidence_path=narrow,evidence_pin=newpin,review_secret=REVIEW_SECRET)
    try:
        client=TestClient(second);tid=task(client,'researcher','research_stats').json()['task_id']
        denied={'statistic':'mean','field':'glucose_mg_dl','cohort':{}}
        assert approve(client,'researcher',tid,[denied]).status_code==403
        allowed={'statistic':'mean','field':'age','cohort':{}}
        assert approve(client,'researcher',tid,[allowed]).status_code==200
        assert execute(client,'researcher',tid,allowed,'narrow').json()['status']=='RELEASED'
    finally:second.state.deployment_guard.close()


def test_evidence_version_rollback_cannot_reenable_old_catalog(secured):
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=secured
    app.state.deployment_guard.close();doc=json.loads(catalog.read_text(encoding='utf-8'));doc['catalog_version']=2
    for record in doc['records']:
        if record['principal_id']=='researcher':record['revoked']=True
    new=config.parent/'revoked-v2.json';new.write_text(json.dumps(doc),encoding='utf-8');newpin=hashlib.sha256(new.read_bytes()).hexdigest()
    register_evidence(config,pin,directory,dpin,new,newpin,config.parent/'revoked-backup.sqlite',previous_pin=epin)
    with pytest.raises(Exception,match='EVIDENCE_VERSION_NOT_INCREASED'):
        register_evidence(config,pin,directory,dpin,catalog,epin,config.parent/'rollback-backup.sqlite',previous_pin=newpin)
    second=create_b2a_app(ROOT,config,pin,directory,dpin,APPROVE,evidence_path=new,evidence_pin=newpin,review_secret=REVIEW_SECRET)
    try:assert task(TestClient(second),'researcher','research_stats').status_code==403
    finally:second.state.deployment_guard.close()


def test_expired_preissued_evidence_blocks_task_before_tool(secured,monkeypatch):
    import medshield3.b2a_server as server
    c,app,ledger,*_=secured
    future=server.time.time()+86401;monkeypatch.setattr(server.time,'time',lambda:future)
    assert task(c,'researcher','research_stats').status_code==403
    with sqlite3.connect(ledger) as db:assert db.execute('SELECT COUNT(*) FROM events').fetchone()[0]==0
