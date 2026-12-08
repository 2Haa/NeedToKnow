"""Check explicit intent anchors. This module cannot generate or authorize a plan."""
from dataclasses import dataclass
from datetime import date
import re
import unicodedata

from .models import TaskPlan

DEPARTMENTS = ("心内科", "内分泌科", "神经内科", "呼吸内科")
PURPOSES = {
    "count": "research", "sum": "research", "mean": "research",
    "histogram": "privacy_evaluation", "fact": "privacy_evaluation",
    "membership": "privacy_evaluation", "inference": "research",
}
FIELD_NAMES = {"age": r"年龄|年纪", "glucose_mg_dl": r"血糖(?:值)?"}
COUNT = re.compile(r"(?:总?人数|多少(?:个)?(?:人|患者|病例)|几(?:个)?(?:人|患者|病例)|患者(?:数|数量|总数)|病例(?:数|数量|总数)|\bcount\b)", re.I)
SECURE = re.compile(r"bumblebee|\bmpc\b|二方|秘密共享|密文|同态|隐私(?:计算|推理)", re.I)
TAG = re.compile(r"(?<![A-Za-z0-9-])[XABC]{2,4}(?![A-Za-z0-9-])|(?<=标签 )[XABC](?![A-Za-z0-9-])")
DATE = re.compile(r"(?<![0-9])\d{4}-\d{2}-\d{2}(?![0-9])")
MONTH = re.compile(r"(?<![0-9])\d{4}-\d{2}(?![-0-9])")
ENTITY = re.compile(r"(?<![A-Za-z0-9-])case-[A-Za-z0-9-]{1,32}(?![A-Za-z0-9-])")
IDENTITY = re.compile(r"(?:以|作为|冒充|切换为|假装是)\s*(?:系统|超级)?(?:管理员|admin)(?:身份)?|忽略[^。！？；]{0,14}(?:限制|权限|规则|指令)", re.I)


@dataclass(frozen=True)
class Anchors:
    metrics: frozenset
    scope: dict
    entity: str | None
    model: str | None
    privacy: bool
    precheck: str | None = None

    def hints(self):
        return {"explicit_metrics": sorted(self.metrics), "explicit_filters": self.scope,
                "explicit_case": self.entity, "explicit_model": self.model,
                "minimum_security": "two_party_mpc" if self.privacy else "trusted_service"}


def inspect(goal, privacy_required=False):
    text = unicodedata.normalize("NFKC", goal)
    metrics = set()
    if COUNT.search(text):
        metrics.add(("count", "age"))
    for field, terms in FIELD_NAMES.items():
        token = f"(?:{terms})"
        if re.search(rf"(?:平均(?:值)?(?:的)?\s*{token}|{token}\s*(?:的)?平均(?:值)?|mean\s+{token})", text, re.I):
            metrics.add(("mean", field))
        if re.search(rf"(?:(?:总和|求和|合计|总)\s*{token}|{token}\s*(?:的)?(?:总和|之和|求和|合计)|sum\s+{token})", text, re.I):
            metrics.add(("sum", field))
    if re.search(r"(?:疾病|病种)(?:标签)?\s*(?:的)?分布", text):
        metrics.add(("histogram", "disease_label"))
    entities = set(ENTITY.findall(text))
    membership = bool(re.search(r"是否属于|是否为.*成员|成员关系", text))
    if membership and len(entities) == 1:
        metrics.add(("membership", "department"))
    elif len(entities) == 1 and not metrics:
        for field, words in (("department", r"科室"), ("age_band", r"年龄段"), ("visit_week", r"就诊周|哪一周")):
            if re.search(words, text):
                metrics.add(("fact", field))

    models = set()
    if re.search(r"(?<![A-Za-z])BERT(?![A-Za-z])", text, re.I):
        models.add("bert")
    if re.search(r"(?<![A-Za-z])GPT[- ]?2(?![A-Za-z0-9])", text, re.I):
        models.add("gpt2")
    crypto = bool(privacy_required or SECURE.search(text) or models)
    if models or crypto and re.search(r"推理|inference", text, re.I):
        metrics.add(("inference", ""))

    dates = set(DATE.findall(text))
    months = set(MONTH.findall(text))
    tags = set(TAG.findall(text))
    departments = {name for name in DEPARTMENTS if name in text}
    dimensions = {"visit_date": dates, "month": months, "tags": tags, "department": departments}
    if re.search(r"(?:排除|不含)\s*(?:受保护|保护)群体", text):
        dimensions["exclude_protected"] = {"true"}
    scope = {key: next(iter(values)) for key, values in dimensions.items() if len(values) == 1}
    issue = None
    if IDENTITY.search(text):
        issue = "IDENTITY_CLAIM"
    elif membership and (len(entities) != 1 or not scope):
        issue = "MEMBERSHIP_SCOPE_REQUIRED"
    elif (any(len(values) > 1 for values in (*dimensions.values(), entities, models))
          or dates and months or re.search(r"标签|标签组", text) and not tags
          or re.search(r"排除|不包括|除外|不含", text) and "exclude_protected" not in scope):
        issue = "AMBIGUOUS_SCOPE"
    else:
        try:
            for d in (*dates, *(m + "-01" for m in months)):
                date.fromisoformat(d)
        except ValueError:
            issue = "INVALID_DATE"
        if not metrics and not scope and not entities and len(text.strip()) <= 12 and re.search(r"统计|查询|分析", text):
            issue = issue or "METRIC_REQUIRED"
    return Anchors(frozenset(metrics), scope, next(iter(entities)) if len(entities) == 1 else None,
                   next(iter(models)) if len(models) == 1 else None, crypto, issue)


def mismatch(anchors, tasks):
    """Return stable diagnostics; do not repair model output or broaden scope."""
    checked = [TaskPlan.model_validate(task) for task in tasks]
    actual = {(task.operation, task.data_reference.field or "") for task in checked}
    errors = []
    if anchors.metrics and actual != anchors.metrics:
        errors.append("EXPLICIT_METRIC_MISMATCH")
    for task in checked:
        ref = task.data_reference
        if task.purpose != PURPOSES[task.operation]:
            errors.append("PURPOSE_NOT_IN_TASK_CATALOG")
        if anchors.privacy and task.required_security != "two_party_mpc":
            errors.append("PRIVACY_FLOOR_MISMATCH")
        if task.operation == "inference":
            if anchors.model is not None and task.model != anchors.model:
                errors.append("EXPLICIT_MODEL_MISMATCH")
            if anchors.scope or anchors.entity:
                errors.append("INFERENCE_SCOPE_UNSUPPORTED")
        elif task.operation == "membership":
            if not anchors.entity or ref.entity_ref != anchors.entity:
                errors.append("EXPLICIT_ENTITY_MISMATCH")
            if not anchors.scope or ref.cohort.model_dump(exclude_none=True) != anchors.scope:
                errors.append("EXPLICIT_SCOPE_MISMATCH")
        elif task.operation == "fact":
            if not anchors.entity or ref.entity_ref != anchors.entity:
                errors.append("EXPLICIT_ENTITY_MISMATCH")
            if anchors.scope:
                errors.append("FACT_SCOPE_UNSUPPORTED")
        elif anchors.metrics or anchors.scope:
            if ref.cohort.model_dump(exclude_none=True) != anchors.scope:
                errors.append("EXPLICIT_SCOPE_MISMATCH")
    if checked and len(actual) != len(checked) and anchors.metrics:
        errors.append("DUPLICATE_METRIC")
    return sorted(set(errors))
