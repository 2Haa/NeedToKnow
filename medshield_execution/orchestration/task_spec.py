"""Independent request coverage; never an authorization or query generator."""
import re
import unicodedata
from dataclasses import replace
from typing import Literal
from pydantic import Field
from medshield3.contracts import Cohort
from .models import Strict, TaskPlan, SubmitPlan, Accuracy, DataReference, validate_context
from .intent import inspect, mismatch, DEPARTMENTS

class PopulationConstraint(Strict):
    total: int | None = Field(default=None, gt=0)
    selected: int = Field(gt=0)
    membership_reference: str | None = None

class DraftReference(Strict):
    field: Literal["age", "glucose_mg_dl", "department", "age_band", "visit_week", "disease_label"] | None
    cohort: Cohort
    entity_ref: str | None = None


class TaskDraft(Strict):
    # The LLM selects tools/arguments, not redundant authorization classifications.
    operation: Literal['count','sum','mean','fact','histogram','membership']
    data_reference: DraftReference
    purpose: Literal['research','privacy_evaluation','treatment']
    required_security: Literal['trusted_service','two_party_mpc']
    accuracy_requirement: Accuracy = Field(default_factory=Accuracy)
    latency_preference: Literal['balanced','low_latency'] = 'balanced'
    model: Literal['bert','gpt2','unspecified'] | None

    def as_plan(self, snapshot):
        task_type = 'case_fact' if self.operation in ('fact','membership') else 'aggregate'
        sensitivity={'fact':'case_qid','membership':'case_qid','histogram':'sensitive_distribution'}.get(self.operation,'aggregate')
        reference = DataReference(snapshot=snapshot, **self.data_reference.model_dump())
        return TaskPlan(**self.model_dump(exclude={'data_reference'}), data_reference=reference,
                        task_type=task_type, sensitivity=sensitivity, required_approval=True)

class InferenceDraft(Strict):
    """A model execution request has no medical statistic or cohort arguments."""
    operation: Literal["inference"]
    model: Literal["bert", "gpt2", "unspecified"]
    purpose: Literal["research"] = "research"
    required_security: Literal["two_party_mpc"] = "two_party_mpc"
    accuracy_requirement: Accuracy = Field(default_factory=Accuracy)
    latency_preference: Literal["balanced", "low_latency"] = "balanced"

    def as_plan(self, snapshot):
        return TaskPlan(**self.model_dump(), data_reference=DataReference(snapshot=snapshot),
                        task_type="privacy_inference", sensitivity="encrypted_inference",
                        required_approval=True)


class TaskSpec(Strict):
    status: Literal["ready", "clarify", "unsupported"]
    task_kind: Literal["statistics", "facts", "inference", "comparison", "trend", "summary"]
    dataset_ref: Literal["D1"]
    snapshot_ref: str = Field(min_length=8, max_length=128)
    tasks: list[TaskDraft | InferenceDraft] = Field(max_length=4)
    population_constraints: list[PopulationConstraint] = Field(default_factory=list, max_length=4)
    set_operations: list[Literal["intersection", "exclusion", "subset", "union"]] = Field(default_factory=list, max_length=4)
    excluded_entity_refs: list[str] = Field(default_factory=list, max_length=8)
    privacy_minimum: Literal["trusted_service", "two_party_mpc"]
    accuracy_requirement: Accuracy = Field(default_factory=Accuracy)
    latency_preference: Literal["balanced", "low_latency"] = "balanced"
    output_kind: Literal["statistics", "approved_summary", "inference"]
    unresolved_constraints: list[str] = Field(default_factory=list, max_length=12)

class InferenceProposal(Strict):
    operation: Literal["inference"]
    model: Literal["bert", "gpt2"]
    required_security: Literal["two_party_mpc"]


class InferenceTaskSpec(Strict):
    """Ollama wire grammar. Exact accuracy and balanced latency are host defaults."""
    dataset_ref: Literal["D1"]
    snapshot_ref: Literal["CURRENT_D1"]
    tasks: list[InferenceProposal] = Field(min_length=1, max_length=1)

    def to_spec(self):
        return TaskSpec(status="ready", task_kind="inference", dataset_ref=self.dataset_ref,
                        snapshot_ref=self.snapshot_ref, privacy_minimum="two_party_mpc",
                        output_kind="inference", tasks=[InferenceDraft(**task.model_dump()) for task in self.tasks])


def inference_request(goal):
    text = unicodedata.normalize("NFKC", goal)
    return bool(re.search(r"推理|inference", text, re.I) and
                re.search(r"\b(?:2PC|MPC|BERT|GPT[- ]?2)\b|二方|两方|隐私|秘密共享|加密|安全计算", text, re.I))


class PlanCoverageResult(Strict):
    status: Literal["COVERED", "CLARIFY", "UNSUPPORTED", "INVALID_PLAN"]
    reason_codes: tuple[str, ...] = ()
    executable: bool = False

def explicit_constraints(goal):
    text = unicodedata.normalize("NFKC", goal)
    return {
        "populations": tuple(int(x) for x in re.findall(r"(?<![\d.-])(\d+)\s*(?:个)?(?:人|名患者|名病例)", text)),
        "subset": bool(re.search(r"中的|其中|子集|选取|任选|抽取", text)),
        "intersection": bool(re.search(r"交集|同时属于", text)),
        "trend": bool(re.search(r"趋势|逐月|每个月|按月|环比|同比", text)),
        "privacy": bool(re.search(r"\b2PC\b|two.party|两方|双方", text, re.I))}

def preflight(goal, *, require_inference_scope=False):
    goal = unicodedata.normalize("NFKC", goal)
    c = explicit_constraints(goal)
    datasets = set(re.findall(r"(?<![A-Za-z0-9])D\d+(?![A-Za-z0-9])", goal, re.I))
    if any(dataset.upper() != "D1" for dataset in datasets):
        return PlanCoverageResult(status="UNSUPPORTED", reason_codes=("DATASET_NOT_IN_CATALOG",))
    if re.search(r"并集|补集|差集|差分|交叉集合|∪|∩", goal):
        return PlanCoverageResult(status="UNSUPPORTED", reason_codes=("SET_RELATION_TOOL_UNAVAILABLE",))
    remaining=goal
    for department in DEPARTMENTS:remaining=remaining.replace(department,'')
    if re.search(r'[\u4e00-\u9fff]{1,8}科(?!室)',remaining):
        return PlanCoverageResult(status='UNSUPPORTED',reason_codes=('DEPARTMENT_NOT_IN_CATALOG',))
    if re.search(r'\d+\s*[年月日周岁]|大于|小于|至少|至多|以上|以下|不少于|不超过',goal):
        return PlanCoverageResult(status='CLARIFY',reason_codes=('UNSUPPORTED_EXPLICIT_FILTER',))
    if re.search(r"不要|不纳入|不考虑|去掉|除[^，。]{1,18}之外", goal):
        return PlanCoverageResult(status="CLARIFY", reason_codes=("UNSUPPORTED_NEGATION",))
    if inference_request(goal):
        hint = inspect(goal, True)
        if re.search(r"(?<![不无])允许明文|可(?:以)?用明文|(?:无需|不用|不必)(?:隐私|加密|2PC)|改用明文", goal, re.I):
            return PlanCoverageResult(status="CLARIFY", reason_codes=("CONFLICTING_SECURITY",))
        if hint.precheck or hint.scope or hint.entity or re.search(r"仅限|筛选|性别|男性|女性|阳性|部分患者|子群体", goal):
            return PlanCoverageResult(status="CLARIFY", reason_codes=("INFERENCE_SCOPE_UNSUPPORTED",))
        if re.search(r"误差|精度|延迟|时延", goal):
            return PlanCoverageResult(status="CLARIFY", reason_codes=("INFERENCE_PREFERENCE_UNSUPPORTED",))
        if re.search(r"\b(?:roberta|llama\d*|t5|bert-(?:large|base)|gpt-?[13456789])\b", goal, re.I):
            return PlanCoverageResult(status="UNSUPPORTED", reason_codes=("MODEL_NOT_IN_CATALOG",))
        if not hint.model:
            return PlanCoverageResult(status="CLARIFY", reason_codes=("MODEL_REQUIRED",))
        if require_inference_scope and "D1" not in {name.upper() for name in datasets}:
            return PlanCoverageResult(status="CLARIFY", reason_codes=("DATASET_SCOPE_REQUIRED",))
    if c["populations"] or c["subset"]:
        return PlanCoverageResult(status="CLARIFY", reason_codes=("EXACT_MEMBERSHIP_REQUIRED",))
    if c["intersection"]:
        return PlanCoverageResult(status="UNSUPPORTED", reason_codes=("SET_RELATION_TOOL_UNAVAILABLE",))
    if c["trend"]:
        return PlanCoverageResult(status="UNSUPPORTED", reason_codes=("TREND_TOOL_UNAVAILABLE",))
    return None

def coverage(goal, spec, snapshot, privacy_required=False):
    issue = preflight(goal, require_inference_scope=True)
    if issue: return issue
    if spec.status != "ready":
        return PlanCoverageResult(status="CLARIFY" if spec.status == "clarify" else "UNSUPPORTED", reason_codes=("MODEL_NOT_READY",))
    if spec.unresolved_constraints or spec.population_constraints or spec.excluded_entity_refs or spec.set_operations:
        return PlanCoverageResult(status="CLARIFY", reason_codes=("UNRESOLVED_SCOPE",))
    errors = []
    try:
        plans=[t.as_plan(spec.snapshot_ref) for t in spec.tasks]
    except ValueError:
        return PlanCoverageResult(status='INVALID_PLAN',reason_codes=('INVALID_TOOL_CONTRACT',))
    privacy = privacy_required or explicit_constraints(goal)["privacy"]
    anchors = inspect(goal, privacy)
    departments = [d for d in DEPARTMENTS if d in goal]
    if len(departments) > 1:
        stripped = goal
        for department in departments:
            stripped = stripped.replace(department, "")
        independent = inspect(stripped, privacy)
        if independent.precheck or not re.search(r"比较|对比|分别|各自|各科", goal):
            return PlanCoverageResult(status="CLARIFY", reason_codes=("AMBIGUOUS_COMPARISON",))
    elif anchors.precheck:
        return PlanCoverageResult(status="CLARIFY", reason_codes=(anchors.precheck,))
    if len(departments) > 1:
        # Multiple scopes expand into independent tools; never truncate.
        for department in departments:
            tasks = [t for t in plans if t.data_reference.cohort.department == department]
            if not tasks: errors.append("MISSING_COMPARISON_GROUP")
            errors += mismatch(replace(anchors, scope={**anchors.scope, "department": department}), tasks)
        if any(t.data_reference.cohort.department not in departments for t in plans):
            errors.append("UNREQUESTED_COMPARISON_GROUP")
    else: errors += mismatch(anchors, plans)
    if spec.snapshot_ref != snapshot or spec.dataset_ref != "D1": errors.append("SNAPSHOT_MISMATCH")
    if spec.task_kind == "trend": errors.append("TREND_TOOL_UNAVAILABLE")
    if re.search('摘要|报告',goal) and spec.output_kind!='approved_summary':errors.append('SUMMARY_OUTPUT_REQUIRED')
    if any(t.operation == "inference" for t in plans) and spec.output_kind != "inference":
        errors.append("INFERENCE_OUTPUT_REQUIRED")
    if privacy and spec.privacy_minimum != "two_party_mpc": errors.append("PRIVACY_FLOOR_MISMATCH")
    if any(t.accuracy_requirement != spec.accuracy_requirement or t.latency_preference != spec.latency_preference for t in spec.tasks):
        errors.append("EXECUTION_PREFERENCE_MISMATCH")
    try:
        validate_context(SubmitPlan(status="ready", tasks=plans), snapshot,
                         privacy or spec.privacy_minimum == "two_party_mpc")
    except ValueError: errors.append("INVALID_EXECUTION_CONTRACT")
    if not anchors.metrics: errors.append("EXPLICIT_SUPPORTED_METRIC_REQUIRED")
    if errors: return PlanCoverageResult(status="INVALID_PLAN", reason_codes=tuple(sorted(set(errors))))
    return PlanCoverageResult(status="COVERED", executable=True)
