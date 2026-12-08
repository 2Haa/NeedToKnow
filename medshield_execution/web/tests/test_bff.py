"""In-process boundary tests. Browser and trusted HTTP evidence lives in edge_acceptance.py."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from frontend.config import DemoConfig
from orchestration.models import DataReference, SubmitPlan, TaskPlan
from orchestration.runtime import Profile
from web.server import PORTS, create_app

SNAP = "snapshot-bound"
BASE = "http://127.0.0.1:8501"
BODY = {"goal": "统计人数", "synthetic": True, "privacy_required": False,
        "trusted_statistics": True, "alternatives_allowed": False}
SECRET = bytes(range(32))
assert len(SECRET) == 32


class TrustedClient:
    def __init__(self, tmp_path, mode):
        self.calls = []
        self.config = DemoConfig(
            version="MEDSHIELD_FRONTEND_v1", synthetic_only=True, mode=mode, display_name="test local identity",
            role_label="test", purpose_label="research", deployment_label="test",
            credential=("test-secret-" + mode) * 2,
            approval_token="test-only-approval-token-x" if mode == "workspace" else None,
            history_path=str(tmp_path / (mode + ".json")),
        )

    def catalog(self):
        return {"connected": True}

    def task(self, session, template):
        self.calls.append(("create", session, template))
        return "trusted-task-id"

    def approve(self, task, proposal):
        self.calls.append(("approve", task))
        return {"status": "APPROVED"}

    def execute(self, task, proposal, request_id):
        self.calls.append(("execute", task, request_id))
        return {"status": "RELEASED", "artifact": {"statistic": "count", "count": 731, "value": "731"}}

    def review(self, reference):
        self.calls.append(("read-review", reference))
        return {"status": "PENDING_REVIEW", "request": {"purpose": "research", "dataset": "D1",
                "expires_at": 1700000000, "proposal": {"statistic": "mean", "field": "age", "cohort": {}},
                "plan_digest": "private-digest"}}

    def review_decision(self, reference, allow):
        self.calls.append(("decide", reference, allow))
        return {"status": "APPROVED" if allow else "REJECTED"}


def planner(goal, *, snapshot, expected_digest, privacy_required):
    task = TaskPlan(task_type="aggregate", operation="count",
                    data_reference=DataReference(snapshot=snapshot, field="age"), purpose="research",
                    sensitivity="aggregate", required_security="two_party_mpc" if privacy_required else "trusted_service")
    return {"status": "READY", "plan": SubmitPlan(status="ready", tasks=[task]).model_dump(),
            "source": "FIXTURE", "goal_sha256": "fixture", "events": []}


def setup(tmp_path, mode="workspace"):
    client = TrustedClient(tmp_path, mode)
    profile = Profile(version="MEDSHIELD_ORCHESTRATION_V2", synthetic_only=True, snapshot=SNAP, model_digest="b" * 64)
    app = create_app(mode, client, profile, SECRET, plan_task=planner, model_check=lambda _: None)
    origin = f"http://127.0.0.1:{PORTS[mode]}"
    browser = TestClient(app, base_url=origin, headers={"X-MedShield-UI": "1"})
    session = browser.get("/api/session")
    assert session.status_code == 200 and "HttpOnly" in session.headers["set-cookie"]
    assert "SameSite=strict" in session.headers["set-cookie"]
    headers = {"Origin": origin, "X-MedShield-CSRF": session.json()["csrf"]}
    return app, client, browser, headers


def draft(browser, headers, body=BODY):
    response = browser.post("/api/plans", json=body, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_host_origin_cookie_and_csrf_reject_before_execution(tmp_path):
    app, client, browser, headers = setup(tmp_path)
    assert browser.get("/api/status", headers={"Host": "attacker.test"}).status_code == 400
    assert browser.post("/api/plans", json=BODY, headers={**headers, "Origin": "http://127.0.0.1:8502"}).status_code == 403
    assert browser.post("/api/plans", json=BODY, headers={"Origin": BASE}).status_code == 403
    assert browser.post("/api/plans", json=BODY, headers={"X-MedShield-CSRF": headers["X-MedShield-CSRF"]}).status_code == 403
    assert TestClient(app, base_url=BASE).get("/api/session").status_code == 403
    anonymous = TestClient(app, base_url=BASE, headers={"X-MedShield-UI": "1"})
    assert anonymous.get("/api/status").status_code == 401
    assert client.calls == []


def test_strict_body_limits_and_safe_errors(tmp_path):
    _, client, browser, headers = setup(tmp_path)
    response = browser.post("/api/plans", json={**BODY, "principal": "private-unexpected-value"}, headers=headers)
    assert response.status_code == 422 and "private-unexpected-value" not in response.text
    assert browser.post("/api/plans", json={**BODY, "goal": "a" * 13000}, headers=headers).status_code == 413
    assert browser.post("/api/plans", json={**BODY, "synthetic": False}, headers=headers).status_code == 422
    assert browser.get("/api/proxy?target=http://127.0.0.1:8765").status_code == 403
    assert client.calls == []


def test_propose_confirm_history_and_repeated_confirmation(tmp_path):
    _, client, browser, headers = setup(tmp_path)
    plan = draft(browser, headers)
    assert plan["status"] == "WAITING_CONFIRMATION" and client.calls == []
    endpoint = f'/api/plans/{plan["id"]}/confirm'
    assert browser.post(endpoint, json={"confirmed": False}, headers=headers).status_code == 422
    response = browser.post(endpoint, json={"confirmed": True}, headers=headers)
    assert response.json()["task"]["status"] == "RELEASED"
    assert response.json()["results"][plan["id"] + "-0"]["value"] == "731"
    assert response.headers["Cache-Control"] == "no-store"
    assert len(client.calls) == 3
    for resource in ("/api/history", "/api/plans/" + plan["id"]):
        value = browser.get(resource).json()
        assert "731" not in str(value) and "trusted-task-id" not in str(value)
        assert "test-only-approval-token" not in str(value)
    assert browser.post(endpoint, json={"confirmed": True}, headers=headers).json()["results"] == {}
    assert len(client.calls) == 3
    assert '"artifact":' not in Path(client.config.history_path).read_text(encoding="utf-8")


def test_cross_browser_plan_and_step_ownership(tmp_path):
    app, client, browser, headers = setup(tmp_path)
    plan = draft(browser, headers)
    other = TestClient(app, base_url=BASE, headers={"X-MedShield-UI": "1"})
    csrf = other.get("/api/session").json()["csrf"]
    other_headers = {"Origin": BASE, "X-MedShield-CSRF": csrf}
    assert other.get("/api/plans/" + plan["id"]).status_code == 404
    assert other.post("/api/plans/" + plan["id"] + "/confirm", json={"confirmed": True}, headers=other_headers).status_code == 404
    assert other.get("/api/history").json()["items"] == []
    second = draft(browser, headers)
    assert browser.post(f'/api/plans/{second["id"]}/steps/{plan["id"]}-0/resume',
                        json={"confirmed": True}, headers=headers).status_code == 404
    assert client.calls == []


@pytest.mark.parametrize("flags", [{"privacy_required": True}, {"trusted_statistics": False}])
def test_unavailable_private_route_never_calls_trusted_tools(tmp_path, flags):
    _, client, browser, headers = setup(tmp_path)
    plan = draft(browser, headers, {**BODY, **flags})
    assert plan["steps"][0]["plan"]["security"] == "two_party_mpc"
    result = browser.post("/api/plans/" + plan["id"] + "/confirm", json={"confirmed": True}, headers=headers).json()
    assert result["task"]["status"] == "ALGORITHM_UNAVAILABLE"
    assert result["results"] == {} and client.calls == []
    assert [item["availability"] for item in browser.get("/api/capabilities").json()["items"]] == ["READY", "UNAVAILABLE", "UNAVAILABLE"]


def test_concurrent_confirmation_is_single_dispatch(tmp_path):
    _, client, browser, headers = setup(tmp_path)
    plan = draft(browser, headers)
    endpoint = "/api/plans/" + plan["id"] + "/confirm"
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda _: browser.post(endpoint, json={"confirmed": True}, headers=headers), range(2)))
    assert all(response.status_code == 200 for response in replies)
    assert len(client.calls) == 3 and sum(bool(response.json()["results"]) for response in replies) == 1


def test_reviewer_role_is_separate_and_whitelisted(tmp_path):
    _, client, browser, headers = setup(tmp_path, "reviewer")
    assert browser.get("/api/history").status_code == 404
    assert browser.post("/api/plans", json=BODY, headers=headers).status_code == 404
    review = browser.get("/api/reviewer/opaque_review_ref").json()
    assert review["status"] == "PENDING_REVIEW" and "plan_digest" not in review
    assert browser.post("/api/reviewer/opaque_review_ref", json={"confirmed": True, "allow": True}, headers=headers).json() == {"status": "APPROVED"}
    assert client.calls == [("read-review", "opaque_review_ref"), ("decide", "opaque_review_ref", True)]
    _, _, workspace, _ = setup(tmp_path)
    assert workspace.get("/api/reviewer/opaque_review_ref").status_code == 404
