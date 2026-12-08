import hashlib,sqlite3
from contextlib import closing
from pathlib import Path
import pytest
from medshield3.authorization.evidence import EvidenceAuthority,EvidenceCatalog,EvidenceError,TrustedTaskEvidence
from test_b2a_support import demo_directory,build_request
from medshield3.contracts import Cohort

@pytest.fixture
def case(tmp_path):
    subject=demo_directory().subjects[-1];request=build_request(subject,'research_stats','mean','age')
    task=request.task.model_copy(update={'expires_at':180});grant=subject.grants[0]
    evidence=TrustedTaskEvidence(evidence_id='record-1',tenant_id=subject.tenant_id,principal_id=subject.principal_id,
        task_template=task.template,purpose=task.purpose,dataset=task.dataset,permitted_operations=('mean',),necessary_fields=('age',),
        permitted_cohort_scope=(Cohort(),),business_task_reference=grant.necessity_ref,issued_at=1,expires_at=200,
        evidence_version=1,policy_version=subject.policy_version,trusted_issuer='synthetic-host')
    catalog=EvidenceCatalog(deployment_pin='a'*64,directory_pin='b'*64,policy_version=subject.policy_version,records=(evidence,))
    path=tmp_path/'evidence.json';path.write_text(catalog.model_dump_json(),encoding='utf-8')
    digest=hashlib.sha256(path.read_bytes()).hexdigest();registry=tmp_path/'registry.sqlite'
    with closing(sqlite3.connect(registry)) as db:
        db.execute('CREATE TABLE meta(x TEXT)')
        db.execute('CREATE TABLE b2b2_evidence_bindings(evidence_id TEXT PRIMARY KEY,task_id TEXT NOT NULL,subject TEXT NOT NULL,catalog_pin TEXT NOT NULL)')
        db.commit()
    auth=EvidenceAuthority(path,digest,'a'*64,'b'*64,registry)
    return auth,subject,task,grant,request.resource,path,catalog

def test_valid_evidence_is_bound_and_checked(case):
    auth,subject,task,grant,resource,*_=case
    auth.bind('record-1',subject,task,grant,now=100)
    assert auth.check('record-1',subject,task,grant,resource,now=100).trusted_issuer=='synthetic-host'

def test_reuse_across_tasks_is_rejected(case):
    auth,s,t,g,r,*_=case;auth.bind('record-1',s,t,g,now=100)
    with pytest.raises(EvidenceError):auth.bind('record-1',s,t.model_copy(update={'task_id':'different'}),g,now=100)

def test_unknown_and_unbound_evidence_are_denied(case):
    auth,s,t,g,r,*_=case
    with pytest.raises(EvidenceError):auth.bind('forged',s,t,g,now=100)
    with pytest.raises(EvidenceError):auth.check('record-1',s,t,g,r,now=100)

@pytest.mark.parametrize('change',[
 {'principal_id':'other'},{'tenant_id':'other'},{'purpose':'care_quality'},
 {'dataset':'D0'},{'template':'quality_stats'},{'expires_at':201},
 {'necessity_ref':'fake'},{'policy_version':{'value':'B2A-1','revocation_version':2}},
])
def test_mismatched_task_cannot_bind(case,change):
    auth,s,t,g,r,*_=case
    with pytest.raises(EvidenceError):auth.bind('record-1',s,t.model_copy(update=change),g,now=100)

@pytest.mark.parametrize('change',[
 {'field':'glucose_mg_dl'},{'operation':'sum'},{'entity_ref':'case-H01'},
 {'dataset':'D0'},{'snapshot':'other'},{'cohort':Cohort(department='心内科')},
])
def test_out_of_scope_resource_denied(case,change):
    auth,s,t,g,r,*_=case;auth.bind('record-1',s,t,g,now=100)
    with pytest.raises(EvidenceError):auth.check('record-1',s,t,g,r.model_copy(update=change),now=100)

def test_expiry_tampering_and_missing_registry_fail_closed(case):
    auth,s,t,g,r,path,*_=case;auth.bind('record-1',s,t,g,now=100)
    with pytest.raises(EvidenceError):auth.check('record-1',s,t,g,r,now=200)
    path.write_text('{}',encoding='utf-8')
    with pytest.raises(EvidenceError):auth.check('record-1',s,t,g,r,now=100)

def test_host_selects_unused_evidence_without_agent_id(case):
    auth,s,t,g,r,*_=case
    selected=auth.bind_first(s,t,g,now=100)
    assert selected.evidence_id=='record-1'
    with pytest.raises(EvidenceError):auth.bind_first(s,t.model_copy(update={'task_id':'other'}),g,now=100)


def test_concurrent_binding_allows_exactly_one_task(case):
    from concurrent.futures import ThreadPoolExecutor
    auth,s,t,g,r,*_=case
    def bind(task_id):
        try:auth.bind('record-1',s,t.model_copy(update={'task_id':task_id}),g,now=100);return True
        except EvidenceError:return False
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(bind,('task-A','task-B')))
    assert sorted(results)==[False,True]


def test_missing_registry_does_not_create_new_storage(case):
    auth,s,t,g,r,*_=case
    auth.registry.unlink()
    with pytest.raises(EvidenceError):auth.bind('record-1',s,t,g,now=100)
    assert not auth.registry.exists()


def test_suspended_subject_cannot_use_previously_bound_evidence(case):
    auth,s,t,g,r,*_=case;auth.bind('record-1',s,t,g,now=100)
    with pytest.raises(EvidenceError):auth.check('record-1',s.model_copy(update={'account_status':'revoked'}),t,g,r,now=100)


def test_missing_binding_table_is_not_silently_recreated(case):
    auth,*_=case
    with closing(sqlite3.connect(auth.registry)) as db:db.execute('DROP TABLE b2b2_evidence_bindings');db.commit()
    with pytest.raises(EvidenceError,match='EVIDENCE_BINDINGS_MISSING'):
        EvidenceAuthority(auth.path,auth.pin,auth.deployment_pin,auth.directory_pin,auth.registry)
    with closing(sqlite3.connect(auth.registry)) as db:
        assert db.execute("SELECT 1 FROM sqlite_master WHERE name='b2b2_evidence_bindings'").fetchone() is None
