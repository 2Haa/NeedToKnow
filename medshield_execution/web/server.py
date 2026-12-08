"""Same-origin, loopback web adapter. Authorization remains in the trusted service."""
import argparse
import hashlib
import hmac
import json
import logging
import re
import secrets
import sys
import threading
import time
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Path as PathParam, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from frontend.client import Client, ClientError, MESSAGES
from frontend.config import load_config, require_external
from frontend.journal import Journal
from orchestration.models import SubmitPlan
from orchestration.planner import local_model, make_plan
from orchestration.progress import bundle_progress
from orchestration.runtime import Orchestrator, load_profile, record_planning
from orchestration.local_json import LocalJSON, ModelFailure
from orchestration.reports import approved_report
from orchestration.scoped_alias import plan_with_alias
from web.presentation import approved, capability_rows, draft_step, row_view, selection

LOG = logging.getLogger("medshield.web")
ROOT = Path(__file__).resolve().parents[1]
PORTS = {"workspace": 8501, "reviewer": 8502}
MAX_BODY = 12000
MAX_SESSION_AGE = 8 * 3600
Reference = Annotated[str, PathParam(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")]
PLAN_STATUSES = {"READY", "CLARIFY", "UNSUPPORTED", "INVALID_PLAN", "INVALID_INPUT", "MODEL_UNAVAILABLE"}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Goal(Input):
    goal: str = Field(min_length=1, max_length=2000)
    synthetic: Literal[True]
    privacy_required: bool
    trusted_statistics: bool
    alternatives_allowed: bool


class Confirm(Input):
    confirmed: Literal[True]


class ReviewDecision(Confirm):
    allow: bool


class SessionCookie:
    def __init__(self, role, scope, secret):
        self.name = "medshield_" + role
        self.secret = secret
        self.scope = role + ":" + scope

    def sign(self, label, value):
        return hmac.new(self.secret, f"{self.scope}|{label}|{value}".encode(), hashlib.sha256).hexdigest()

    def create(self):
        prefix = f"{secrets.token_hex(20)}.{int(time.time())}"
        return prefix + "." + self.sign("session", prefix)

    def owner(self, token):
        if not token or not re.fullmatch(r"[0-9a-f]{40}\.[0-9]{10}\.[0-9a-f]{64}", token):
            return None
        owner, stamp, signature = token.split(".")
        age = time.time() - int(stamp)
        if 0 <= age <= MAX_SESSION_AGE and hmac.compare_digest(signature, self.sign("session", owner + "." + stamp)):
            return owner
        return None


def scope_for(cfg):
    value = cfg.base_url + "|" + cfg.deployment_label + "|" + cfg.credential.get_secret_value()
    return hashlib.sha256(value.encode()).hexdigest()


def historical_verification():
    path = ROOT / "verification/V3_LOGS/strict-final.json"
    if not path.is_file():
        return None
    report = json.loads(path.read_bytes())
    fields = ("planning_correct", "planning_total", "normal_completed", "normal_total")
    return {field: report[field] for field in fields} if all(type(report.get(field)) is int for field in fields) else None


def public_error(status, code, message):
    return JSONResponse({"code": code, "message": message}, status_code=status)


def create_app(role, client, profile, secret, dist=None, *, plan_task=make_plan, model_check=local_model, require_evcg=False):
    if role not in PORTS or client.config.mode != role or len(secret) != 32:
        raise ValueError("WEB_ROLE_CONFIGURATION_MISMATCH")
    host = f"127.0.0.1:{PORTS[role]}"
    origin = f"http://{host}"
    cfg = client.config
    scope = scope_for(cfg)
    auth = SessionCookie(role, scope, secret)
    journal = Journal(cfg.history_path, scope) if role == "workspace" else None
    orchestrator = Orchestrator(client, journal, profile) if journal is not None else None
    planner_slot = threading.BoundedSemaphore(1)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, debug=False)

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        headers = request.headers
        api = request.url.path.startswith("/api/")
        if headers.getlist("host") != [host]:
            return public_error(400, "HOST_REJECTED", "请使用本机启动入口。")
        if api:
            foreign = headers.get("origin") not in (None, origin) or headers.get("sec-fetch-site") not in (None, "same-origin", "none")
            if foreign or headers.get("x-medshield-ui") != "1" or request.url.query:
                return public_error(403, "ORIGIN_REJECTED", "请求来源未获允许。")
            if request.method == "POST":
                size = headers.get("content-length", "")
                if (headers.getlist("origin") != [origin] or headers.get("transfer-encoding")
                        or headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json"):
                    return public_error(403, "ORIGIN_REJECTED", "请求来源或格式未获允许。")
                if not size.isascii() or not size.isdecimal() or len(size) > 5 or not 0 < int(size) <= MAX_BODY:
                    return public_error(413, "BODY_LIMIT", "请求内容超过限制或为空。")
            elif request.method != "GET":
                return public_error(405, "METHOD_REJECTED", "操作方式未获允许。")
        try:
            response = await call_next(request)
        except Exception:
            LOG.exception("Local web operation failed")
            response = public_error(500, "LOCAL_ERROR", "本地服务未能处理请求，请检查运行日志。")
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, _error):
        return public_error(422, "REQUEST_INVALID", "请检查表单和确认选项。")

    @app.exception_handler(ClientError)
    async def upstream_error(_request, error):
        codes = {f"HTTP_{status}": status for status in (401, 403, 409, 422, 429, 503)}
        status = codes.get(error.code, 503)
        return public_error(status, error.code, MESSAGES.get(error.code, "可信服务未完成该操作。"))

    def owner(request: Request):
        token = request.cookies.get(auth.name)
        identity = auth.owner(token)
        if identity is None:
            raise HTTPException(401, "请刷新页面建立本地会话。")
        if request.method == "POST" and not hmac.compare_digest(
                request.headers.get("x-medshield-csrf", ""), auth.sign("csrf", token)):
            raise HTTPException(403, "会话校验未通过，请刷新页面。")
        return identity

    Owner = Annotated[str, Depends(owner)]

    @app.get("/api/health")
    def health():
        return {"service": "medshield-web", "role": role}

    @app.get("/api/session")
    def session(request: Request, response: Response):
        token = request.cookies.get(auth.name)
        if not auth.owner(token):
            token = auth.create()
            response.set_cookie(auth.name, token, httponly=True, samesite="strict", max_age=MAX_SESSION_AGE)
        return {"csrf": auth.sign("csrf", token), "role": role, "display_name": cfg.display_name, "synthetic": True}

    def trusted_online():
        try:
            if require_evcg:
                catalog = client.call("GET", "/v2/catalog")
                return (catalog.get("release_gate") == "HCPG" and
                        catalog.get("semantic_gate") == "EVCG_FORMAL_v1")
            return bool(client.catalog()["connected"])
        except ClientError:
            return False

    @app.get("/api/status")
    def status(_identity: Owner):
        online = trusted_online()
        model = "NOT_REQUIRED"
        if role == "workspace":
            try:
                model_check(profile.model_digest)
                model = "READY"
            except Exception:
                model = "UNAVAILABLE"
        return {"trusted": "READY" if online else "OFFLINE", "model": model, "model_id": "Qwen3:4b",
                "synthetic": True}

    if role == "reviewer":
        @app.get("/api/reviewer/{reference}")
        def lookup(reference: Reference, _identity: Owner):
            result = client.review(reference)
            req = result["request"]
            return {"status": result["status"], "purpose": req["purpose"], "dataset": req["dataset"],
                    "expires_at": req["expires_at"], "selection": selection(req["proposal"])}

        @app.post("/api/reviewer/{reference}")
        def decision(reference: Reference, body: ReviewDecision, _identity: Owner):
            return {"status": client.review_decision(reference, body.allow)["status"]}

    if role == "workspace":
        @app.get("/api/capabilities")
        def capabilities(_identity: Owner):
            return {"items": capability_rows(trusted_online(), profile)}

        @app.post("/api/conversation")
        def conversation(_body: Confirm, identity: Owner):
            value = "web-" + secrets.token_hex(12)
            with journal.transaction() as data:
                data.setdefault("web_conversations", {})[identity] = value
            return {"conversation": value}

        def find_plan(plan_id, identity):
            with journal.transaction(write=False) as data:
                entry = data.get("web_plans", {}).get(plan_id)
                if entry and entry["owner"] == identity:
                    record = next((r for r in data.get("planning_events", []) if r["operation_id"] == plan_id), None)
                    if record:
                        return entry, record
            raise HTTPException(404, "当前会话中没有此任务。")

        def current(plan_id, identity, *, controls=True):
            entry, record = find_plan(plan_id, identity)
            plan = SubmitPlan.model_validate(record["plan"]) if record.get("plan") else None
            if plan:
                overall, steps = bundle_progress(journal, plan_id, len(plan.tasks))
            else:
                overall, steps = record["status"], []
            operations = {row["id"]: row for row in journal.operations()}
            views = []
            for step, task in zip(steps, plan.tasks if plan else []):
                row = step["row"]
                view = {"index": step["index"], "status": step["status"], "plan": draft_step(task)}
                if row:
                    view["receipt"] = row_view(row, controls=controls)
                    if controls and not entry["alternatives_allowed"]:
                        view["receipt"]["can_request_alternative"] = False
                    view["replacements"] = [
                        row_view(operations[replacement], controls=controls)
                        for option in row.get("alternatives", [])
                        if (replacement := "alternative-" + option["id"]) in operations
                    ]
                views.append(view)
            return {
                "id": plan_id, "created": entry["created"], "conversation": entry["conversation"],
                "status": overall, "planning": record["status"], "source": record.get("source"),
                "steps": views, "alternatives_allowed": entry["alternatives_allowed"],
                "coverage": record.get("coverage"),
            }

        @app.post("/api/plans")
        def propose(body: Goal, identity: Owner):
            if not body.goal.strip():
                raise HTTPException(422, "请输入任务。")
            if not planner_slot.acquire(blocking=False):
                raise HTTPException(429, "当前模型正在规划，请稍后再试。")
            try:
                if not trusted_online():
                    raise HTTPException(503, "可信服务离线，无法开始新任务。")
                with journal.transaction(write=False) as data:
                    conv = data.get("web_conversations", {}).get(identity, "web-" + auth.sign("conversation", identity)[:24])
                floor = body.privacy_required or not body.trusted_statistics
                result = plan_with_alias(body.goal, profile, privacy_required=floor, planner=plan_task)
                if result.get("status") not in PLAN_STATUSES:
                    raise ValueError("UNKNOWN_PLANNING_STATUS")
                plan_id = secrets.token_hex(16)
                record_planning(journal, plan_id, result)
                with journal.transaction() as data:
                    data.setdefault("web_plans", {})[plan_id] = {
                        "owner": identity, "conversation": conv, "created": time.time(),
                        "floor": floor, "alternatives_allowed": body.alternatives_allowed,
                    }
                return current(plan_id, identity)
            finally:
                planner_slot.release()

        @app.get("/api/plans/{plan_id}")
        def plan_status(plan_id: Reference, identity: Owner):
            return current(plan_id, identity)

        @app.post("/api/plans/{plan_id}/confirm")
        def execute(plan_id: Reference, _body: Confirm, identity: Owner):
            if require_evcg and not trusted_online():
                raise HTTPException(503, "可信释放服务离线或未通过模式核验。")
            entry, record = find_plan(plan_id, identity)
            if record["status"] != "READY":
                raise HTTPException(409, "当前方案不可执行。")
            answers = orchestrator.execute_confirmed(record["plan"], plan_id, entry["conversation"],
                                                    privacy_required=entry["floor"])
            response = {"task": current(plan_id, identity),
                        "results": {answer["operation_id"]: approved(answer["artifact"])
                                    for answer in answers if answer["artifact"] is not None}}
            if record.get("output_kind") == "approved_summary" and answers and all(
                answer["status"] == "RELEASED" and answer["artifact"] is not None for answer in answers
            ):
                artifacts = [{"status": "RELEASED", "artifact": value}
                             for value in response["results"].values()
                             if value and value["statistic"] in ("count", "sum", "mean")]
                caller = LocalJSON({"qwen3:4b": profile.model_digest}, timeout=12, num_predict=256)
                try:
                    response["report"] = approved_report(artifacts, caller)
                except (ModelFailure, ValueError):
                    response["report"] = None
                with journal.transaction() as data:
                    data.setdefault("report_events", {})[plan_id] = {
                        "status": "VERIFIED_REFERENCES" if response["report"] else "NOT_AVAILABLE",
                        "model_events": caller.events,
                    }
            return response

        def find_step(plan_id, step_id, identity):
            entry, _ = find_plan(plan_id, identity)
            rows = journal.operations()
            owned = [row for row in rows if row["id"].rsplit("-", 1)[0] == plan_id]
            replacements = {"alternative-" + item["id"] for row in owned for item in row.get("alternatives", [])}
            for row in rows:
                if row["id"] == step_id and (row in owned or step_id in replacements):
                    return entry, row
            raise HTTPException(404, "此步骤不属于当前任务。")

        @app.post("/api/plans/{plan_id}/steps/{step_id}/resume")
        def resume(plan_id: Reference, step_id: Reference, _body: Confirm, identity: Owner):
            if require_evcg and not trusted_online():
                raise HTTPException(503, "可信释放服务离线或未通过模式核验。")
            _, row = find_step(plan_id, step_id, identity)
            if not row_view(row, controls=True)["can_resume"]:
                raise HTTPException(409, "当前步骤无法继续。")
            artifact = orchestrator.controller.execute(step_id)
            return {"task": current(plan_id, identity), "results": {step_id: approved(artifact)} if artifact else {}}

        def allowed_alternative(plan_id, step_id, identity):
            entry, row = find_step(plan_id, step_id, identity)
            if not entry["alternatives_allowed"] or not row_view(row, controls=True)["can_request_alternative"]:
                raise HTTPException(409, "当前步骤未启用安全替代。")
            return row

        @app.post("/api/plans/{plan_id}/steps/{step_id}/alternatives")
        def alternatives(plan_id: Reference, step_id: Reference, _body: Confirm, identity: Owner):
            allowed_alternative(plan_id, step_id, identity)
            orchestrator.controller.alternatives(step_id)
            return {"task": current(plan_id, identity), "results": {}}

        @app.post("/api/plans/{plan_id}/steps/{step_id}/alternatives/{option_id}")
        def substitute(plan_id: Reference, step_id: Reference, option_id: Reference, _body: Confirm, identity: Owner):
            if require_evcg and not trusted_online():
                raise HTTPException(503, "可信释放服务离线或未通过模式核验。")
            row = allowed_alternative(plan_id, step_id, identity)
            option = next((item for item in row.get("alternatives", []) if item["id"] == option_id), None)
            if option is None:
                raise HTTPException(404, "此替代方案不属于当前步骤。")
            new_id, artifact = orchestrator.controller.confirm(step_id, option)
            return {"task": current(plan_id, identity), "results": {new_id: approved(artifact)} if artifact else {}}

        @app.get("/api/history")
        def history(identity: Owner):
            with journal.transaction(write=False) as data:
                ids = [key for key, value in data.get("web_plans", {}).items() if value["owner"] == identity]
                web_ids = set(data.get("web_plans", {}))
                legacy = [row_view(row) for row in data["operations"]
                          if row["id"].rsplit("-", 1)[0] not in web_ids and not row["id"].startswith("alternative-")]
            return {"source": "CLIENT_RECEIPTS", "items": [current(key, identity, controls=False) for key in reversed(ids[-30:])],
                    "legacy": list(reversed(legacy[-20:])), "audit_access": "INDEPENDENT_AUDITOR_REQUIRED",
                    "historical_v3": historical_verification()}

    @app.api_route("/api/{unknown:path}", methods=["GET", "POST"])
    def unknown_api(unknown: str):
        raise HTTPException(404, "当前界面没有该接口。")

    if dist is not None:
        app.mount("/", StaticFiles(directory=dist, html=True), name="formal-web")
    return app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", choices=PORTS, required=True)
    parser.add_argument("--deployment", type=Path, required=True)
    args = parser.parse_args()
    deployment = require_external(args.deployment)
    cfg = load_config(deployment / "clients" / (args.role + ".json"))
    profile = load_profile(deployment / "v2-profile.json", (deployment / "v2-profile.sha256").read_text().strip())
    secret = (deployment / "formal-web.key").read_bytes()
    app = create_app(args.role, Client(cfg), profile, secret, ROOT / "web/dist", require_evcg=True)
    import uvicorn

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORTS[args.role], proxy_headers=False,
                                           access_log=False, timeout_graceful_shutdown=30, log_level="warning"))

    def stop():
        if sys.stdin.readline().strip() in ("STOP", ""):
            server.should_exit = True

    threading.Thread(target=stop, daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
