import random
from concurrent.futures import ThreadPoolExecutor
import pytest
from hcpg import AuthContext,Query,Verdict
from hcpg.agent_api import AgentService
from hcpg.facts import HostAuthority,FactGateway,ProposedFact
from hcpg.algebra import recoverable,BudgetExceeded
from hcpg.trusted import BoundaryError


def scoped():
    return AuthContext(tenant_id="t",principal_id="u",purposes=("research",),datasets=("D0","D1"),
                       fields=("age","glucose_mg_dl","department","age_band","visit_week"),patient_scopes=())


def test_plan_never_queries_sensitive_data_or_risk(guard,data,monkeypatch):
    api=AgentService(guard,limit=100); token=api.issue_session(scoped(),purpose="research",dataset="D0",task_id="t")
    def fail(*args,**kwargs): raise AssertionError("sensitive execution during preview")
    monkeypatch.setattr(data,"prepare",fail);monkeypatch.setattr(data,"resolve",fail);monkeypatch.setattr(guard,"_check",fail)
    outputs=[api.plan(token,{"cohort":{"exclude_protected":str(i)}}).model_dump_json() for i in range(40)]
    assert len(set(outputs))==1 and "would_allow" not in outputs[0] and "reason" not in outputs[0]
    with pytest.raises(PermissionError):guard.preview(None,None)


def test_authoritative_release_rechecks_after_plan(guard):
    api=AgentService(guard);token=api.issue_session(scoped(),purpose="research",dataset="D0",task_id="t")
    assert api.plan(token,{}).release_authorized is False
    a=api.submit(token,{"field":"age","statistic":"sum"},key="one")
    b=api.submit(token,{"field":"age","statistic":"sum","cohort":{"exclude_protected":"true"}},key="two")
    assert a.status=="RELEASED" and b.status=="NOT_RELEASED" and b.artifact is None
    assert "SMALL" not in b.model_dump_json() and "1078" not in b.model_dump_json()


def test_explicit_minimum_grants_and_scope_injection(guard):
    api=AgentService(guard)
    with pytest.raises(ValueError):api.issue_session(AuthContext(tenant_id="t",principal_id="u"),purpose="research",dataset="D0",task_id="a")
    t=api.issue_session(scoped(),purpose="research",dataset="D0",task_id="a")
    for extra in ({"tenant_id":"fake"},{"dataset_id":"D1"},{"purpose":"care_quality"},{"patient_scopes":["p"]}):
        assert api.submit(t,extra,key="a").status=="NOT_RELEASED"
    assert api.submit("fake",{"field":"age"},key="a").status=="NOT_RELEASED"


def test_rate_limit_is_atomic_and_audited(guard):
    api=AgentService(guard,limit=5);t=api.issue_session(scoped(),purpose="research",dataset="D0",task_id="a")
    with ThreadPoolExecutor(12) as pool: replies=list(pool.map(lambda _:api.plan(t,{}),range(20)))
    assert sum(r is not None for r in replies)==5
    with guard.ledger.tx() as db:assert db.execute("SELECT COUNT(*) FROM access_audit").fetchone()[0]==20


def test_receipt_and_handle_task_tenant_binding(guard,data):
    authority=HostAuthority();gateway=FactGateway(guard,authority);auth=scoped()
    a=authority.issue(auth,task_id="a");b=authority.issue(auth,task_id="b")
    receipt=gateway.run_fact_tool(a,Query(dataset_id="D1",statistic="fact",field="department",entity_ref="case-R17"))
    p=ProposedFact(proposal_id="x",dataset_id="D1",entity_ref="case-R17",field="department",tool_receipt=receipt)
    with pytest.raises(BoundaryError):gateway.verify(b,p)
    fact=gateway.verify(a,p)
    with pytest.raises(BoundaryError):gateway.intent(a,fact,key="k",task_id="b")
    with pytest.raises(BoundaryError):gateway.intent(b,fact,key="k",task_id="b")
    intent=gateway.intent(a,fact,key="k",task_id="a")
    forged=intent.model_copy(update={"task_id":"b"})
    assert guard.release(forged,auth).artifact is None
    other=authority.issue(auth.model_copy(update={"tenant_id":"other"}),task_id="a")
    with pytest.raises(BoundaryError):gateway.verify(other,p)


def test_work_budget_exhaustion_is_not_allow(guard,data,auth):
    rng=random.Random(777); rows=[{"patient_id":str(i),"glucose_mg_dl":"100"} for i in range(2000)]
    cohorts={str(j):{str(i) for i in range(2000) if rng.random()<.5} for j in range(12)}
    data.register_snapshot("R",rows,cohorts)
    who=auth.model_copy(update={"datasets":("R",)})
    # Direct analyzer verifies the budget boundary regardless of earlier denials.
    with pytest.raises(BudgetExceeded):recoverable(list(cohorts.values()),{str(i) for i in range(2000)},[])
    for j in range(12):
        reply=guard.release(data.prepare(who,Query(dataset_id="R",cohort={"registered":str(j)})),who)
        if reply.decision.verdict==Verdict.REVIEW:
            assert reply.artifact is None;break
    else:pytest.fail("fragmented query did not trigger review")


def test_ledger_failure_is_redacted(guard,monkeypatch):
    from contextlib import contextmanager
    api=AgentService(guard);token=api.issue_session(scoped(),purpose="research",dataset="D0",task_id="a")
    @contextmanager
    def broken():
        raise BoundaryError("PRIVATE_LEDGER_FAILURE")
        yield
    monkeypatch.setattr(guard.ledger,"tx",broken)
    assert api.plan(token,{}) is None
    response=api.submit(token,{"field":"age"},key="x")
    assert response.status=="NOT_RELEASED" and "PRIVATE_LEDGER_FAILURE" not in response.model_dump_json()
