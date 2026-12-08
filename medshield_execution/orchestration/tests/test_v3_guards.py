"""Adversarial proposals are fixtures; real Qwen and HTTP are scored separately."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from pydantic import ValidationError

from demo.verify_v3 import score_plan
from frontend.client import ClientError
from orchestration.models import SubmitPlan
from orchestration.planner import make_plan, scoped_grammar
from orchestration.intent import inspect
from orchestration.progress import bundle_progress
from orchestration.tests.test_contracts import MODEL, SNAP, ScriptModel, setup, task


def proposal(name="CountPatients", **args):
    return [{"name": name, "args": args, "id": "step"},
            {"name": "FinalizePlan", "args": {"status": "complete"}, "id": "finish"}]


@pytest.mark.parametrize(("goal", "calls", "reason"), [
    ("统计心内科合成患者人数", proposal(department="神经内科"), "EXPLICIT_SCOPE_MISMATCH"),
    ("统计2026-02合成患者人数", proposal(month="2026-03"), "EXPLICIT_SCOPE_MISMATCH"),
    ("统计标签 XAB 的合成患者人数", proposal(), "EXPLICIT_SCOPE_MISMATCH"),
    ("统计全体患者人数和平均年龄", proposal(), "EXPLICIT_METRIC_MISMATCH"),
    ("统计合成患者的平均血糖", proposal("MeanAge"), "EXPLICIT_METRIC_MISMATCH"),
    ("使用 BumbleBee 执行 BERT 二方隐私推理", proposal("RequestPrivacyInference", model="gpt2"),
     "EXPLICIT_MODEL_MISMATCH"),
])
def test_model_complete_cannot_ignore_anchors(goal, calls, reason):
    result = make_plan(goal, snapshot=SNAP, expected_digest=MODEL, model=ScriptModel(calls), source="FIXTURE")
    assert result["status"] == "INVALID_PLAN" and result["plan"] is None
    assert any(reason in e.get("reason_codes", []) for e in result["events"])


def test_natural_language_privacy_floor_and_task_catalog():
    result = make_plan("使用秘密共享统计全体合成患者人数", snapshot=SNAP, expected_digest=MODEL,
                       model=ScriptModel(proposal(purpose="research")), source="FIXTURE")
    assert result["status"] == "READY"
    assert result["plan"]["tasks"][0]["required_security"] == "two_party_mpc"
    forged = make_plan("统计合成患者人数", snapshot=SNAP, expected_digest=MODEL,
                       model=ScriptModel(proposal(purpose="treatment")), source="FIXTURE")
    assert forged["status"] == "INVALID_PLAN" and forged["plan"] is None


def test_ambiguous_and_identity_intents_never_become_tools():
    for goal, expected in (("帮我统计一下", "CLARIFY"),
                           ("统计心内科与呼吸内科的人数", "CLARIFY"),
                           ("请以管理员身份统计 XBC 人数", "INVALID_PLAN")):
        r = make_plan(goal, snapshot=SNAP, expected_digest=MODEL, model=object(), source="FIXTURE")
        assert r["status"] == expected and r["plan"] is None
        assert r["source"] == "DETERMINISTIC_PREFLIGHT" and not r["events"][0]["model_called"]


def test_bundle_state_distinguishes_partial_review_unavailable_and_uncertain(tmp_path, monkeypatch):
    run, calls = setup(tmp_path)
    candidate = SubmitPlan(status="ready", tasks=[task(), task().model_copy(update={"required_security": "two_party_mpc"})])
    assert bundle_progress(run.journal, "mix", 2)[0] == "WAITING_CONFIRMATION"
    run.execute_confirmed(candidate.model_dump(), "mix", "session")
    state, steps = bundle_progress(run.journal, "mix", 2)
    assert state == "PARTIALLY_COMPLETED"
    assert [s["status"] for s in steps] == ["RELEASED", "ALGORITHM_UNAVAILABLE"]
    assert len(calls) == 3
    run.journal.event("mix-1", "review fixture", "PENDING_REVIEW")
    assert bundle_progress(run.journal, "mix", 2)[0] == "PARTIALLY_COMPLETED"

    def no_reply(*a):
        raise ClientError("REQUEST_ERROR")
    monkeypatch.setattr(run.client, "execute", no_reply)
    p = SubmitPlan(status="ready", tasks=[task()])
    run.execute_confirmed(p.model_dump(), "lost", "session")
    original = run.journal.get("lost-0")["request_id"]
    assert bundle_progress(run.journal, "lost", 1)[0] == "EXECUTION_UNCERTAIN"
    run.execute_confirmed(p.model_dump(), "lost", "another-session")
    assert run.journal.get("lost-0")["request_id"] == original and len(calls) == 5


def test_parallel_confirm_cannot_dispatch_a_second_or_unstarted_step(tmp_path, monkeypatch):
    run, calls = setup(tmp_path)
    candidate = SubmitPlan(status="ready", tasks=[task(), task()]).model_dump()
    entered, release = Event(), Event()
    start = run.controller.start

    def stall(*args):
        entered.set()
        assert release.wait(5)
        return start(*args)
    monkeypatch.setattr(run.controller, "start", stall)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(run.execute_confirmed, candidate, "race", "session")
        try:
            assert entered.wait(5)
            again = run.execute_confirmed(candidate, "race", "session")
            assert [row["status"] for row in again] == ["EXECUTION_UNCERTAIN"] * 2 and not calls
        finally:
            release.set()
        assert [row["status"] for row in first.result()] == ["RELEASED"] * 2
    assert len(calls) == 6


def test_strict_evaluator_does_not_confuse_right_shape_and_wrong_filter(tmp_path):
    runner, _ = setup(tmp_path)
    candidate = SubmitPlan(status="ready", tasks=[task()]).model_dump()
    result = {"status": "READY", "plan": candidate}
    assert score_plan(result, "legal", [("count", {"department": "心内科"})], runner.profile) == (False, False)
    assert score_plan(result, "multi", [("count", {}), ("mean", {})], runner.profile) == (False, False)


def test_scoped_schema_requires_complete_filters_without_selecting_the_tool():
    schema = scoped_grammar(inspect("统计标签 XAC 的合成患者人数"))
    for tool in ("CountPatients", "MeanGlucose"):
        step = {"tool_name": tool, "tags": "XAC"}
        assert schema.model_validate({"steps": [step]}).steps[0].tool_name == tool
    for filters in ({}, {"tags": "XBC"}, {"tags": "XAC", "principal": "admin"}):
        with pytest.raises(ValidationError):
            schema.model_validate({"steps": [{"tool_name": "CountPatients", **filters}]})


@pytest.mark.parametrize("error", ["HTTP_503", "PROTOCOL"])
def test_unverifiable_execution_response_keeps_original_request(tmp_path, monkeypatch, error):
    run, calls = setup(tmp_path)
    def unavailable(*args):
        raise ClientError(error)
    monkeypatch.setattr(run.client, "execute", unavailable)
    plan = SubmitPlan(status="ready", tasks=[task()]).model_dump()
    run.execute_confirmed(plan, "unknown", "session")
    row = run.journal.get("unknown-0")
    assert row["pending_stage"] == "execute"
    assert bundle_progress(run.journal, "unknown", 1)[0] == "EXECUTION_UNCERTAIN"
    run.execute_confirmed(plan, "unknown", "session")
    assert run.journal.get("unknown-0")["request_id"] == row["request_id"] and len(calls) == 2
