import pytest
from medshield3.authorization.audit import AuditSummaryGateway
from test_b2a_support import demo_directory,build_request
from test_trusted import ROOT

@pytest.fixture
def setup(tmp_path):
    import sys
    sys.path.insert(0,str(ROOT))
    from hcpg import DisclosureLedger
    ledger=DisclosureLedger(tmp_path/'ledger.sqlite');subject=demo_directory().subjects[3]
    task=build_request(subject,'audit_review','audit','audit_status').task
    sessions={'auditor':(subject,task)}
    def resolve(token):return sessions[token]
    gateway=AuditSummaryGateway(ledger,resolve,lambda:None,audit_key=b'a'*32,limit=2)
    return gateway,sessions,ledger

def test_static_artifact_contains_no_events_counts_or_identifiers(setup):
    gateway,_,_=setup;artifact=gateway.release('auditor')
    assert artifact.model_dump()=={'artifact_type':'audit_static_status','policy_version':'B2A-1','scope':'static_status_only','authorization_enforcement':'CHECKED'}
    assert 'alice' not in artifact.model_dump_json()

@pytest.mark.parametrize('kind',['counts','events','window','sql','raw','histogram','patient'])
def test_uncovered_audit_requests_fail_closed(setup,kind):
    assert setup[0].release('auditor',request_kind=kind) is None

def test_unauthenticated_and_wrong_role_cannot_read(setup):
    gateway,sessions,_=setup
    assert gateway.release('unknown') is None
    subject=demo_directory().subjects[-1];task=build_request(subject,'research_stats','mean','age').task
    sessions['researcher']=(subject,task)
    assert gateway.release('researcher') is None

def test_revocation_and_policy_change_are_rechecked(setup):
    gateway,sessions,_=setup;subject,task=sessions['auditor']
    sessions['auditor']=(subject.model_copy(update={'account_status':'revoked'}),task)
    assert gateway.release('auditor') is None
    sessions['auditor']=(subject,task.model_copy(update={'tenant_id':'other'}))
    assert gateway.release('auditor') is None

def test_rate_limit_is_persisted_in_same_ledger(setup):
    gateway,sessions,ledger=setup
    assert gateway.release('auditor') and gateway.release('auditor')
    other=AuditSummaryGateway(ledger,lambda token:sessions[token],lambda:None,audit_key=b'a'*32,limit=2)
    assert other.release('auditor') is None
    with ledger.tx() as db:assert db.execute('SELECT COUNT(*) FROM audit_summary_disclosures').fetchone()[0]==2

def test_lost_continuity_fails_closed(setup):
    _,sessions,ledger=setup
    def fail():raise ValueError('internal secret')
    gateway=AuditSummaryGateway(ledger,lambda token:sessions[token],fail,audit_key=b'a'*32)
    assert gateway.release('auditor') is None

def test_invalid_budget_or_key_rejected(setup):
    _,sessions,ledger=setup
    with pytest.raises(ValueError):AuditSummaryGateway(ledger,lambda t:sessions[t],lambda:None,audit_key=b'short')
    with pytest.raises(ValueError):AuditSummaryGateway(ledger,lambda t:sessions[t],lambda:None,audit_key=b'a'*32,window_seconds=1)


def test_after_debit_session_revocation_returns_no_output(setup):
    _,sessions,ledger=setup
    calls=[]
    def continuity():
        calls.append(1)
        if len(calls)==2:sessions.clear()
    gateway=AuditSummaryGateway(ledger,lambda token:sessions[token],continuity,audit_key=b'z'*32)
    assert gateway.release('auditor') is None
    with ledger.tx() as db:assert db.execute('SELECT COUNT(*) FROM audit_summary_disclosures').fetchone()[0]==1

def test_concurrent_requests_do_not_exceed_budget(setup):
    from concurrent.futures import ThreadPoolExecutor
    gateway,_,_=setup
    with ThreadPoolExecutor(max_workers=6) as pool:results=list(pool.map(lambda _:gateway.release('auditor'),range(6)))
    assert sum(x is not None for x in results)==2

def test_expired_task_and_mismatched_purpose_are_denied(setup):
    gateway,sessions,_=setup;subject,task=sessions['auditor']
    sessions['auditor']=(subject,task.model_copy(update={'expires_at':1.0}))
    assert gateway.release('auditor') is None
    sessions['auditor']=(subject,task.model_copy(update={'purpose':'research'}))
    assert gateway.release('auditor') is None
