"""Regression for terminal alternative confirmation and bounded candidate state."""
import json,sqlite3
import pytest
from test_b2b3_http import day_only_lab,lab,review_lab,original,alternatives,confirm,ORIGINAL
from test_b2b2_review_http import reviewed
from test_b2a_service import execute


def binding_count(registry):
    with sqlite3.connect(registry) as db:return db.execute('SELECT COUNT(*) FROM b2b2_evidence_bindings').fetchone()[0]


def test_unauthorized_confirmation_ten_retries_do_not_bind_more_evidence(day_only_lab,monkeypatch):
    import hcpg.trusted
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=day_only_lab
    tid=original(c);aid=alternatives(c,tid).json()['alternatives'][0]['id']
    calls=[]
    def forbidden(*a,**kw):calls.append(True);raise AssertionError('sensitive tool must not run')
    monkeypatch.setattr(hcpg.trusted.TrustedData,'prepare',forbidden)
    counts=[binding_count(registry)];responses=[]
    for _ in range(10):
        r=confirm(c,aid);responses.append(r);counts.append(binding_count(registry))
    print(json.dumps({'scenario':'unauthorized_month','transport':'FASTAPI_TESTCLIENT','confirmation_attempts':10,'binding_counts':counts,'http_statuses':[r.status_code for r in responses],'sensitive_tool_calls':len(calls)}))
    assert [r.status_code for r in responses]==[403]*10
    assert all(r.json()=={'detail':'NOT_AUTHORIZED'} for r in responses)
    assert counts==[1]*11
    assert not calls


def test_final_evidence_failure_is_terminal_and_discards_live_task(lab,monkeypatch):
    from hcpg.facts import HostAuthority
    from medshield3.authorization.evidence import EvidenceError
    from test_b2b3_http import MONTH
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=lab
    tid=original(c);aid=alternatives(c,tid).json()['alternatives'][0]['id']
    issued=[];old_issue=HostAuthority.issue
    def issue(self,*args,**kwargs):issued.append(kwargs['task_id']);return old_issue(self,*args,**kwargs)
    monkeypatch.setattr(HostAuthority,'issue',issue)
    old_check=app.state.evidence_authority.check
    def check(*args,**kwargs):
        if args[4].cohort.model_dump(exclude_none=True)==MONTH:raise EvidenceError('EVIDENCE_INACTIVE')
        return old_check(*args,**kwargs)
    monkeypatch.setattr(app.state.evidence_authority,'check',check)
    responses=[confirm(c,aid) for _ in range(10)]
    assert [r.status_code for r in responses]==[403]*10
    assert binding_count(registry)==2 and len(issued)==1
    # Never delete the bound evidence; the failed task has no executable capability.
    with sqlite3.connect(registry) as db:assert db.execute('SELECT COUNT(*) FROM b2b2_evidence_bindings WHERE task_id=?',(issued[0],)).fetchone()[0]==1
    with sqlite3.connect(ledger) as db:assert db.execute("SELECT COUNT(*) FROM b2a_audit WHERE stage='TASK' AND outcome='ABORTED'").fetchone()[0]==1
    proposal={'statistic':'histogram','field':'disease_label','cohort':MONTH}
    assert execute(c,'dual',issued[0],proposal,'aborted').status_code==403
    assert alternatives(c,tid).json()['alternatives'][0]['id']==aid
    assert confirm(c,aid).status_code==403 and binding_count(registry)==2


def test_evidence_exhaustion_is_not_retried_by_confirmation(lab,monkeypatch):
    from medshield3.authorization.evidence import EvidenceError
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=lab
    tid=original(c);aid=alternatives(c,tid).json()['alternatives'][0]['id'];calls=[]
    def exhausted(*a,**kw):calls.append(True);raise EvidenceError('EVIDENCE_NOT_AVAILABLE')
    monkeypatch.setattr(app.state.evidence_authority,'bind_first_bounded',exhausted)
    responses=[confirm(c,aid) for _ in range(10)]
    assert [r.status_code for r in responses]==[403]*10
    assert calls==[True] and binding_count(registry)==1
    assert all(r.json()=={'detail':'NOT_AUTHORIZED'} for r in responses)


def test_creation_exception_after_binding_stops_future_attempts(lab,monkeypatch):
    from hcpg.facts import HostAuthority
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=lab
    tid=original(c);aid=alternatives(c,tid).json()['alternatives'][0]['id'];calls=[]
    def unavailable(*a,**kw):calls.append(kw['task_id']);raise RuntimeError('private issuance diagnostic')
    monkeypatch.setattr(HostAuthority,'issue',unavailable)
    responses=[confirm(c,aid) for _ in range(10)]
    assert [r.status_code for r in responses]==[503]*10
    assert len(calls)==1 and binding_count(registry)==2
    assert all(r.json()=={'detail':'SERVICE_UNAVAILABLE'} for r in responses)
    assert execute(c,'dual',calls[0],ORIGINAL,'unavailable').status_code==403


def test_successful_confirmation_ten_retries_reuse_task_and_binding(lab):
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=lab
    tid=original(c);aid=alternatives(c,tid).json()['alternatives'][0]['id']
    responses=[confirm(c,aid) for _ in range(10)]
    assert [r.status_code for r in responses]==[200]*10
    assert len({r.json()['task_id'] for r in responses})==1 and binding_count(registry)==2
    result=responses[0].json()
    assert execute(c,'dual',result['task_id'],result['proposal'],'approved-month').json()['status']=='RELEASED'


def test_concurrent_unauthorized_confirmation_never_binds(day_only_lab):
    from concurrent.futures import ThreadPoolExecutor
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=day_only_lab
    tid=original(c);aid=alternatives(c,tid).json()['alternatives'][0]['id']
    with ThreadPoolExecutor(max_workers=6) as pool:responses=list(pool.map(lambda _:confirm(c,aid),range(10)))
    assert [r.status_code for r in responses]==[403]*10 and binding_count(registry)==1


def test_concurrent_valid_confirmation_creates_one_task(lab):
    from concurrent.futures import ThreadPoolExecutor
    c,app,ledger,directory,catalog,config,pin,dpin,epin,registry=lab
    tid=original(c);aid=alternatives(c,tid).json()['alternatives'][0]['id']
    with ThreadPoolExecutor(max_workers=6) as pool:responses=list(pool.map(lambda _:confirm(c,aid),range(10)))
    assert [r.status_code for r in responses]==[200]*10
    assert len({r.json()['task_id'] for r in responses})==1 and binding_count(registry)==2


def test_candidate_requests_are_deduplicated_and_rate_bounded(lab):
    from medshield3.b2a_server import ALTERNATIVE_LIST_LIMIT
    c,*_=lab;tid=original(c)
    responses=[alternatives(c,tid) for _ in range(ALTERNATIVE_LIST_LIMIT+3)]
    assert [r.status_code for r in responses]==[200]*ALTERNATIVE_LIST_LIMIT+[429]*3
    assert len({r.json()['alternatives'][0]['id'] for r in responses if r.status_code==200})==1


def test_candidate_budget_is_per_subject(lab,monkeypatch):
    import medshield3.b2a_server as server
    from test_b2a_service import task,approve
    c,*_=lab;tid=original(c);monkeypatch.setattr(server,'ALTERNATIVE_LIST_LIMIT',1)
    assert alternatives(c,tid).status_code==200
    assert alternatives(c,tid).status_code==429
    another=task(c,'researcher','research_stats').json()['task_id']
    assert approve(c,'researcher',another,[{'statistic':'count','field':'age','cohort':{}}]).status_code==200
    assert alternatives(c,another,who='researcher').status_code==200


def test_subject_active_candidate_cap(lab,monkeypatch):
    import medshield3.b2a_server as server
    c,*_=lab;first=original(c);second=original(c)
    monkeypatch.setattr(server,'ALTERNATIVE_SUBJECT_LIMIT',1)
    assert alternatives(c,first).status_code==200
    assert alternatives(c,first).status_code==200
    assert alternatives(c,second).status_code==429


def test_wrong_caller_or_token_cannot_poison_confirmation(lab):
    c,*_=lab;tid=original(c);aid=alternatives(c,tid).json()['alternatives'][0]['id']
    assert confirm(c,aid,who='researcher').status_code==403
    assert confirm(c,aid,token='wrong-token-012345678901234').status_code==403
    assert confirm(c,aid).status_code==200


def test_revoked_evidence_blocks_actual_cached_release(lab,monkeypatch):
    from medshield3.authorization.evidence import EvidenceError
    c,app,ledger,*_=lab;tid=original(c);aid=alternatives(c,tid).json()['alternatives'][0]['id']
    new=confirm(c,aid).json()
    assert execute(c,'dual',new['task_id'],new['proposal'],'revoked-cache').json()['status']=='RELEASED'
    old_check=app.state.evidence_authority.check
    def revoked(*a,**kw):
        if a[2].task_id==new['task_id']:raise EvidenceError('EVIDENCE_INACTIVE')
        return old_check(*a,**kw)
    monkeypatch.setattr(app.state.evidence_authority,'check',revoked)
    assert execute(c,'dual',new['task_id'],new['proposal'],'revoked-cache').json()=={'status':'NOT_RELEASED','artifact':None}
