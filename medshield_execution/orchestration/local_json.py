"""Bounded local Ollama JSON Schema calls. Prompts and model prose are not logged."""
import hashlib
import json
import time
import httpx
MODEL_NAMES = {"qwen3:4b", "phi4-mini:latest", "granite4:3b"}

class ModelFailure(Exception):
    def __init__(self,code):self.code=code;super().__init__(code)

class LocalJSON:
    def __init__(self, pins, *, timeout=45.0, num_predict=1800, diagnostics=None):
        if not pins or set(pins) - MODEL_NAMES or not 1 <= timeout <= 120 or not 64 <= num_predict <= 4096:
            raise ValueError("INVALID_MODEL_CONFIGURATION")
        self.pins = dict(pins)
        self.timeout = timeout
        self.num_predict = num_predict
        self.events = []
        self.diagnostics = None
        if diagnostics is not None:
            from frontend.config import require_external
            self.diagnostics = require_external(diagnostics)
            self.diagnostics.mkdir(parents=True, exist_ok=True)

    def invoke(self, model, schema, payload, instruction):
        tick = time.perf_counter()
        event = {"model": model, "source": "REAL_LOCAL_OLLAMA", "format": "NATIVE_JSON_SCHEMA"}
        try:
            if model not in self.pins: raise ModelFailure("MODEL_NOT_PINNED")
            with httpx.Client(timeout=httpx.Timeout(self.timeout, connect=3), trust_env=False,
                              follow_redirects=False) as client:
                r = client.get("http://127.0.0.1:11434/api/tags"); r.raise_for_status()
                actual = next((m["digest"] for m in r.json()["models"] if m["name"] == model), None)
                if actual is None: raise ModelFailure('MODEL_NOT_INSTALLED')
                if actual != self.pins[model]: raise ModelFailure("MODEL_PIN_MISMATCH")
                r = client.post("http://127.0.0.1:11434/api/chat", json={
                    "model": model, "stream": False, "think": False,
                    "format": schema.model_json_schema(),
                    "options": {"temperature": 0.0, "num_predict": self.num_predict, "seed": 0},
                    "messages": [{"role": "system", "content": instruction},
                                 {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
                    "keep_alive": "10m"})
                if self.diagnostics is not None:
                    import uuid
                    (self.diagnostics / (uuid.uuid4().hex + '.json')).write_text(json.dumps({
                        'model': model, 'http_status': r.status_code,
                        'request_sha256': hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest(),
                        'response': r.text},ensure_ascii=False), encoding='utf-8')
                r.raise_for_status(); body = r.json()
                if body.get("done_reason") == "length": raise ModelFailure("MODEL_OUTPUT_TRUNCATED")
                parsed = schema.model_validate_json(body["message"]["content"])
                event.update(status="VALID", model_digest=actual,
                    response_sha256=hashlib.sha256(body["message"]["content"].encode()).hexdigest(),
                    eval_count=body.get("eval_count"))
                return parsed
        except Exception as exc:
            from pydantic import ValidationError
            if isinstance(exc,ValidationError):
                event['field_errors']=[{'field':'.'.join(map(str,e['loc'])),'type':e['type']} for e in exc.errors()]
            event["status"] = "FAILED"
            code=exc.code if isinstance(exc,ModelFailure) else ('NETWORK' if isinstance(exc,httpx.RequestError) else 'INVALID_OUTPUT')
            raise ModelFailure(code) from None
        finally:
            event["elapsed_ms"] = round((time.perf_counter() - tick) * 1000, 3)
            self.events.append(event)
            del self.events[:-512]

def plan_task(goal, *, snapshot, expected_digest, privacy_required=False, caller=None):
    from .task_spec import TaskSpec, TaskDraft, DraftReference, InferenceTaskSpec, coverage, inference_request, preflight
    from .intent import inspect, DEPARTMENTS, PURPOSES
    from .models import SubmitPlan
    base = {"goal_sha256": hashlib.sha256(goal.encode()).hexdigest(),
            "source": "REAL_LOCAL_QWEN", "plan": None, "events": []}
    if not goal.strip() or len(goal) > 2000: return {**base, "status": "INVALID_INPUT"}
    issue = preflight(goal, require_inference_scope=True)
    if issue: return {**base, "source": "DETERMINISTIC_PREFLIGHT", "status": issue.status, "coverage": issue.model_dump(mode="json")}
    caller = caller or LocalJSON({"qwen3:4b": expected_digest})
    instruction = """你是合成医疗工具规划器。读取 request 和 required_conditions，只输出 TaskSpec JSON。
可支持的明确任务使用 status=ready。tasks 至少一条，每个要求的指标和科室各一条，保持所有范围条件。
人数使用 operation=count 和 field=age，平均值用 mean，求和用 sum。data_reference 的 field 是指标，cohort 只填写用户明确指定的筛选，没有就用 {}。科室在 cohort.department 中。不得补写日期或标签。
病例事实 fact、疾病分布 histogram、群体成员关系 membership 用 purpose=privacy_evaluation。membership 的 field=department，并须逐项保留明确的 entity_ref 和 cohort。普通统计和推理用 research。非推理 model=null。
推理用独立 InferenceDraft，只填 operation=inference、指定的 model、purpose=research 和 two_party_mpc。推理没有 data_reference。
顶层 output_kind、privacy_minimum、snapshot_ref 必须保留输入要求。只选工具，不输出值、身份或权限。
范围不明确用 clarify，工具不支持用 unsupported，此时 tasks=[]。/no_think"""
    inference = inference_request(goal)
    schema = InferenceTaskSpec if inference else TaskSpec
    if inference:
        instruction = ("Return the JSON proposal for the explicitly requested computation. "
                       "The tasks array contains one object with operation=inference, model "
                       "copied from required_conditions.explicit_model, and required_security=two_party_mpc. "
                       "Copy dataset and snapshot into dataset_ref and snapshot_ref. /no_think")
    # Host-owned short catalog alias. The model cannot choose the real snapshot.
    alias = "CURRENT_D1"
    import re
    hints = inspect(goal, privacy_required or bool(re.search(r"\b2PC\b|两方|双方", goal, re.I)))
    departments = [name for name in DEPARTMENTS if name in goal]
    if not inference and (hints.scope or hints.entity) and not hints.precheck:
        # Ollama still proposes the task. Constrain only already explicit,
        # independently recognized fields so it cannot add or drop scope.
        from typing import Literal
        from pydantic import Field, create_model
        from .models import Strict
        scope = create_model("ExplicitCohort", __base__=Strict, **{
            name: (Literal[value], ...) for name, value in hints.scope.items()
        })
        reference_fields = {"cohort": (scope, ...)}
        draft_fields = {}
        if hints.entity:
            reference_fields["entity_ref"] = (Literal[hints.entity], ...)
        if len(hints.metrics) == 1:
            operation, field = next(iter(hints.metrics))
            reference_fields["field"] = (Literal[field], ...)
            draft_fields = {
                "operation": (Literal[operation], ...),
                "purpose": (Literal[PURPOSES[operation]], ...),
                "required_security": (Literal["two_party_mpc" if hints.privacy else "trusted_service"], ...),
                "model": (Literal[None], ...),
            }
        reference = create_model("ExplicitDataReference", __base__=DraftReference, **reference_fields)
        draft = create_model("ExplicitTaskDraft", __base__=TaskDraft,
                             data_reference=(reference, ...), **draft_fields)
        schema = create_model("ExplicitScopeTaskSpec", __base__=TaskSpec,
                              tasks=(list[draft], Field(max_length=4)))
    expected_output = ("inference" if ("inference", "") in hints.metrics
                       else "approved_summary" if re.search(r"摘要|报告", goal) else "statistics")
    guidance = {
        "PURPOSE_NOT_IN_TASK_CATALOG": "Choose purpose from required_conditions.purpose_by_operation. Count, sum, mean and inference use research.",
        "DUPLICATE_METRIC": "Use exactly one step per explicit operation and cohort.",
        "INVALID_EXECUTION_CONTRACT": "For a supported ready plan, tasks must list every requested step.",
    }
    feedback = []
    first_event = len(caller.events)
    last_coverage = None
    for attempt in range(2):
        try:
            proposed = caller.invoke("qwen3:4b", schema, {
                "request": goal, "dataset": "D1", "snapshot": alias,
                "required_conditions": {
                    **hints.hints(),
                    "explicit_departments": departments,
                    "expected_step_count": len(hints.metrics) * max(1, len(departments)),
                    "output_kind": expected_output,
                    "purpose_by_operation": {op: PURPOSES[op] for op, _ in hints.metrics},
                },
                "previous_errors": feedback,
            }, instruction)
            spec = proposed.to_spec() if inference else proposed
            checked = coverage(goal, spec, alias, privacy_required)
            last_coverage = checked.model_dump(mode="json")
            feedback = [guidance.get(code, code) for code in checked.reason_codes]
            if checked.executable:
                # Resolve only an exact host-supplied alias, after independent coverage.
                spec = spec.model_copy(update={"snapshot_ref": snapshot})
                return {**base, "status": "READY", "coverage": checked.model_dump(mode="json"),
                        "task_spec": spec.model_dump(mode="json"), "events": list(caller.events[first_event:]),
                        "plan": SubmitPlan(status="ready", tasks=[t.as_plan(snapshot) for t in spec.tasks]).model_dump(mode="json")}
            if checked.status in ("CLARIFY", "UNSUPPORTED"):
                return {**base, "status": checked.status, "coverage": checked.model_dump(mode="json"), "events": list(caller.events[first_event:])}
        except ModelFailure: feedback = caller.events[-1].get("field_errors", ["INVALID_SCHEMA"])
    return {**base, "status": "INVALID_PLAN", "coverage": last_coverage,
            "events": list(caller.events[first_event:])}
