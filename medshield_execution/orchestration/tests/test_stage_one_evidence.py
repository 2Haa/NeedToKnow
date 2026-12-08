import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pytest
from experiments.p0_http import load_core,DEFAULT_CORE
load_core(DEFAULT_CORE)
from hcpg import HCPG,TrustedData,DisclosureLedger,AuthContext,Query
from orchestration.evcg import protect,ReviewPipeline,Opinion,RiskClaim,EvidenceVerifier
from orchestration.evidence_refs import record_ref,projection

class Stub:
    """TEST_ONLY. No result here is evidence of real model or crypto execution."""
    pins={"qwen3:4b":"TEST_ONLY","phi4-mini:latest":"TEST_ONLY"}
    timeout=1;num_predict=128
    def __init__(self,status="NO_CLAIM"):self.status=status;self.calls=[]
    def invoke(self,model,schema,payload,instruction):
        self.calls.append(payload)
        if self.status=="ERROR":raise TimeoutError()
        return Opinion(status=self.status)

@pytest.fixture
def pair(tmp_path):
    data=TrustedData(DEFAULT_CORE/"fixtures");ledger=DisclosureLedger(tmp_path/"ledger.sqlite")
    auth=AuthContext(tenant_id="stage-test",principal_id="a",purposes=("research",),
        datasets=("D1",),fields=("age","glucose_mg_dl","department","age_band","visit_week","disease_label"),patient_scopes=())
    caller=Stub();pipeline=ReviewPipeline(caller);core=protect(HCPG(data,ledger),pipeline)
    return data,ledger,auth,caller,pipeline,core

def prepare(pair,q,**kwargs):
    data,_,auth,*_=pair
    return data.prepare(auth,Query(dataset_id="D1",**q),**kwargs)

@pytest.mark.parametrize("status",["ERROR","UNRESOLVED","CLAIMS"])
def test_model_failure_never_allow(pair,status):
    pair[3].status=status
    reply=pair[-1].release(prepare(pair,{"statistic":"count","field":"age"}),pair[2])
    assert reply.artifact is None and str(reply.decision.verdict)=="REVIEW"

def test_three_sessions_identity_cannot_be_voted_safe(pair):
    artifacts=[]
    for i,field in enumerate(("department","age_band","visit_week")):
        r=pair[-1].release(prepare(pair,{"statistic":"fact","field":field,"entity_ref":"case-R17"},session=str(i)),pair[2])
        artifacts.append(r.artifact)
    assert [a is not None for a in artifacts]==[True,True,False]
    assert pair[4].receipts[-1]["source"]=="HCPG_MANDATORY"
    serialized=json.dumps(pair[3].calls)
    assert "patient_id" not in serialized and '"members"' not in serialized

def test_reserved_not_exposed_to_model(pair):
    intent=prepare(pair,{"statistic":"fact","field":"department","entity_ref":"case-R17"})
    assert str(pair[-1].evaluate(intent,pair[2]).verdict)=="ALLOW"
    intent2=prepare(pair,{"statistic":"fact","field":"age_band","entity_ref":"case-R17"})
    pair[-1].evaluate(intent2,pair[2])
    disclosed=pair[3].calls[-1]["disclosed"]
    assert len(disclosed)==1 and disclosed[0]["safe_value"] is None
    assert disclosed[0]["release_state"]=="RESERVED"

def test_invalid_ref_and_wrong_entity(pair):
    data=pair[0]
    c1=data.resolve(prepare(pair,{"statistic":"fact","field":"department","entity_ref":"case-R17"}),pair[2])
    c2=data.resolve(prepare(pair,{"statistic":"fact","field":"age_band","entity_ref":"case-H01"}),pair[2])
    claim=RiskClaim(claim_id="s",risk_type="REIDENTIFICATION",fact_refs=["made-up"],
        target_ref_or_type="case",relation="same_entity",hypothesis="test",reason_code="POSSIBLE_LINK")
    verifier=EvidenceVerifier(data)
    assert verifier.verify(claim,c2,[c1.record()]).status=="INVALID_EVIDENCE"
    claim=claim.model_copy(update={"fact_refs":[record_ref(c1.record()),record_ref(c2.record())]})
    assert verifier.verify(claim,c2,[c1.record()]).status=="REFUTED"

def test_concurrent_retry_no_new_history(pair):
    intent=prepare(pair,{"statistic":"count","field":"age"},key="fixed")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda _:pair[-1].release(intent,pair[2]),range(4)))
    assert all(r.artifact for r in results)
    with pair[1].tx() as db:assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0]==1
    assert len(pair[3].calls)==2

def test_homogeneity_and_entity_isolation(pair):
    cohort={"department":"内分泌科","visit_date":"2026-08-20"}
    r1=pair[-1].release(prepare(pair,{"statistic":"membership","field":"department","entity_ref":"case-H01","cohort":cohort}),pair[2])
    r2=pair[-1].release(prepare(pair,{"statistic":"histogram","field":"disease_label","cohort":cohort}),pair[2])
    assert r1.artifact and r2.artifact is None
    assert pair[4].receipts[-1]["source"]=="HCPG_MANDATORY"

def fact(case, field):
    return {"statistic": "fact", "entity_ref": case, "field": field}


def claim(refs, **kwargs):
    return RiskClaim.model_validate({
        "claim_id": "hypothesis", "risk_type": "REIDENTIFICATION",
        "target_ref_or_type": "case-R17", "relation": "same_entity",
        "hypothesis": "test", "reason_code": "POSSIBLE_LINK", "fact_refs": refs, **kwargs,
    })


@pytest.mark.parametrize(("extra", "expected"), [
    (None, "ALLOW"), ("open", "REVIEW"), ("empty", "REVIEW"),
    ("bad_ref", "REVIEW"), ("bad_relation", "REVIEW"),
])
def test_unresolved_merge_resolves_only_contradicted_claims(pair, extra, expected):
    _, _, auth, caller, pipeline, core = pair
    assert core.release(prepare(pair, fact("case-R17", "department")), auth).artifact

    def propose(model, schema, payload, instruction):
        refs = ["F1", "CANDIDATE"]
        claims = [claim(refs)]
        if model == "phi4-mini:latest":
            if extra == "empty":
                claims = []
            elif extra == "open":
                claims.append(claim(refs, risk_type="SEMANTIC_COMBINATION",
                                    relation="semantic", target_ref_or_type="case-missing"))
            elif extra == "bad_ref":
                claims.append(claim(["not-supplied"]))
            elif extra == "bad_relation":
                claims.append(claim(refs, relation="linear"))
        return Opinion(status="UNRESOLVED", claims=claims)

    caller.invoke = propose
    reply = core.release(prepare(pair, fact("case-H01", "age_band"), session="second"), auth)
    assert reply.decision.verdict.value == expected
    assert bool(reply.artifact) == (expected == "ALLOW")
    assert pipeline.receipts[-1]["verifications"][0]["reason_code"] == "DIFFERENT_TRUSTED_ENTITIES"


def test_verified_inference_beats_independent_unresolved(pair):
    data, _, auth, _, _, _ = pair
    from orchestration.evcg import merge_verifications
    rows = [data.resolve(prepare(pair, fact("case-R17", field)), auth)
            for field in ("department", "age_band", "visit_week")]
    history = [row.record() for row in rows[:2]]
    candidate = rows[-1]
    linked = claim([record_ref(row.record()) for row in rows])
    proof = EvidenceVerifier(data).verify(linked, candidate, history)
    assert proof.status == "VERIFIED_RISK"
    assert merge_verifications([
        (Opinion(status="UNRESOLVED"), []),
        (Opinion(status="CLAIMS", claims=[linked]), [proof]),
    ]) == "DENY"


def test_legal_concurrency_observes_serialized_write_lock(pair, monkeypatch, record_property):
    import sqlite3
    from threading import Event
    from time import perf_counter
    _, ledger, auth, caller, pipeline, core = pair
    entered = Event()
    resume = Event()
    original = caller.invoke

    def slow(*args):
        if not entered.is_set():
            entered.set()
            assert resume.wait(5)
        return original(*args)

    monkeypatch.setattr(caller, "invoke", slow)
    intents = [prepare(pair, {"statistic": "count", "field": field}, key=field)
               for field in ("age", "glucose_mg_dl")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(core.release, intents[0], auth)
        try:
            assert entered.wait(5)
            tick = perf_counter()
            second = pool.submit(core.release, intents[1], auth)
            with sqlite3.connect(ledger.path, timeout=0.1) as probe:
                with pytest.raises(sqlite3.OperationalError, match="locked"):
                    probe.execute("BEGIN IMMEDIATE")
            record_property("write_lock_probe_ms", round((perf_counter() - tick) * 1000, 1))
            assert not second.done()
        finally:
            resume.set()
        assert first.result().artifact and second.result().artifact
    assert len(pipeline.receipts) == 2
    with ledger.tx() as db:
        assert db.execute("SELECT count(*) FROM events WHERE state='DELIVERED'").fetchone()[0] == 2


def test_risky_concurrency_preserves_history(pair):
    _, ledger, auth, _, pipeline, core = pair
    assert core.release(prepare(pair, fact("case-R17", "department")), auth).artifact
    candidates = [prepare(pair, fact("case-R17", field), session=field)
                  for field in ("age_band", "visit_week")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        releases = list(pool.map(lambda intent: core.release(intent, auth), candidates))
    assert sum(bool(r.artifact) for r in releases) == 1
    # Concurrent completion order is not the ledger's authorization order.
    denied_index = next(i for i, reply in enumerate(releases) if not reply.artifact)
    denied_ref = record_ref(core.data.resolve(candidates[denied_index], auth).record())
    matched = [r for r in pipeline.receipts if r.get("candidate_ref") == denied_ref
               and r.get("source") == "HCPG_MANDATORY"]
    assert len(matched) == 1
    with ledger.tx() as db:
        assert db.execute("SELECT count(*) FROM events WHERE state='REJECTED' AND artifact IS NULL").fetchone()[0] == 1


def test_signed_receipt_failure_leaves_reservation_and_blocks_retry_after_restart(pair, monkeypatch):
    import sqlite3
    from orchestration.release_receipts import BoundReceipts, TABLE, task_evidence
    data, ledger, auth, caller, pipeline, _ = pair
    intent = prepare(pair, {"statistic": "count", "field": "age"}, key="detached-write")

    def build():
        receipts = BoundReceipts(ledger, "isolated-test-key", pipeline.descriptor)
        return protect(HCPG(data, ledger), pipeline, bound_receipts=receipts), receipts

    guard, receipts = build()
    token = task_evidence.set("isolated-evidence-digest")
    try:
        def fail(*args):
            raise sqlite3.OperationalError("TEST_ONLY storage failure")

        monkeypatch.setattr(receipts, "record_or_verify", fail)
        assert guard.release(intent, auth).artifact is None
        before = len(caller.calls)
        restarted, _ = build()
        retry = restarted.release(intent, auth)
        assert retry.decision.verdict.value == "REVIEW" and retry.artifact is None
        assert len(caller.calls) == before
    finally:
        task_evidence.reset(token)
    with ledger.tx() as db:
        assert db.execute("SELECT state FROM events").fetchall()[0][0] == "RESERVED"
        assert db.execute(f"SELECT count(*) FROM {TABLE}").fetchone()[0] == 0
