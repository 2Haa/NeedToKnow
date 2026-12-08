"""Browser projections for trusted HTTP receipts and public capability metadata."""
from frontend.client import MESSAGES
from orchestration.algorithms import registry
from orchestration.runtime import schedule
from orchestration.public_receipt import PublicPrivacyReceipt

OPERATIONS = {
    "count": "患者人数", "sum": "求和统计", "mean": "平均值", "histogram": "疾病分布",
    "fact": "病例事实", "patient": "诊疗字段", "membership": "群体成员关系", "inference": "二方隐私推理",
}
FILTERS = ("department", "month", "visit_date", "tags", "exclude_protected")
ARTIFACT_FIELDS = {
    "count": ("statistic", "count", "value"),
    "sum": ("statistic", "field", "count", "value"),
    "mean": ("statistic", "field", "count", "value"),
    "histogram": ("statistic", "field", "count", "distribution"),
    "fact": ("statistic", "field", "value"),
    "patient": ("statistic", "field", "value"),
    "membership": ("statistic", "member"),
}


def selection(query):
    cohort = query.get("cohort") or {}
    return {
        "operation": query.get("statistic"),
        "field": query.get("field"),
        "filters": {name: cohort[name] for name in FILTERS if cohort.get(name) is not None},
        "entity": query.get("entity_ref"),
    }


def approved(artifact):
    if artifact is None:
        return None
    fields = ARTIFACT_FIELDS.get(artifact.get("statistic"), ())
    return {name: artifact[name] for name in fields} if fields else None


def safe_route(route):
    return {
        "status": route["status"],
        "algorithm_id": route.get("algorithm_id"),
        "checks": [{"algorithm_id": item["algorithm_id"], "reasons": item["reasons"]}
                   for item in route.get("checks", [])],
    }


def draft_step(task):
    data = task.data_reference
    return {
        "operation": task.operation, "field": data.field, "dataset": data.dataset,
        "filters": data.cohort.model_dump(exclude_none=True), "entity": data.entity_ref,
        "model": task.model, "purpose": task.purpose, "security": task.required_security,
        "route": safe_route(schedule(task)), "approval": task.required_approval,
    }


def row_view(row, *, controls=False):
    query = row["plan"]["proposal"]
    status = row["status"]
    review = row.get("review_id")
    # History never includes artifacts, raw audit data, backend task keys or original prompts.
    result = {
        "title": OPERATIONS.get(query.get("statistic"), "任务步骤"), "status": status,
        "created": row["created"], "events": [{k: event[k] for k in ("stage", "state", "at")}
                                             for event in row["events"]],
        "elapsed_ms": row.get("elapsed_ms"), "review": bool(review),
        "error": MESSAGES.get(row.get("error_code")),
    }
    if row.get("privacy"):
        result["privacy"] = PublicPrivacyReceipt.model_validate(row["privacy"]).model_dump()
    if row.get("routing"):
        result["route"] = safe_route(row["routing"])
    if controls:
        result.update(
            id=row["id"],
            review_ref=review if status in ("PENDING_REVIEW", "NOT_RELEASED", "UNCERTAIN") else None,
            can_resume=(status == "PENDING_REVIEW" or status == "NOT_RELEASED" and bool(review)
                        or status == "UNCERTAIN" and row.get("pending_stage") == "execute"),
            can_request_alternative=(status == "NOT_RELEASED" and row["plan"].get("scenario") == "alternative"
                                     and bool(row.get("task_id"))),
            alternatives=[{"id": item["id"], "rule": item["rule"], "original": selection(item["original"]),
                           "alternative": selection(item["alternative"])}
                          for item in row.get("alternatives", [])],
        )
    return result


def capability_rows(trusted_online, profile):
    rows = [{
        "algorithm_id": "trusted_http_statistics", "availability": "READY" if trusted_online else "OFFLINE",
        "version": "P0 " + profile.hcpg_commit[:7], "operations": ["count", "sum", "mean", "histogram", "fact"],
        "models": [], "security_boundary": "TRUSTED_HTTP_HCPG", "threat_model": None,
        "security_bits": None, "max_absolute_error": 0, "benchmark": None,
        "installed": True, "verified": trusted_online, "executable": trusted_online,
        "task_types": ["aggregate", "case_fact"], "input_format": "AUTHORIZED_DATA_REFERENCE",
        "output_format": "APPROVED_ARTIFACT",
    }]
    for adapter in registry():
        cap = adapter.capability()
        ready = cap.installed and cap.executable and cap.verified
        item = cap.model_dump(include={
            "algorithm_id", "version", "operations", "models", "task_types", "security_boundary", "threat_model",
            "security_bits", "max_absolute_error", "installed", "verified", "executable", "input_format", "output_format",
        })
        item["availability"] = cap.availability if ready else "UNAVAILABLE"
        benchmark = cap.benchmark
        item["benchmark"] = benchmark.model_dump() if ready and benchmark and benchmark.algorithm_version == cap.version else None
        rows.append(item)
    return rows
