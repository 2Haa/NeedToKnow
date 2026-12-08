"""Generate a report outline locally and render only checked statistical artifacts."""
from fractions import Fraction
from typing import Literal

from pydantic import Field, ValidationError, create_model

from .models import Strict


class ReportOutline(Strict):
    order: list[str] = Field(min_length=1, max_length=4)


class ReleasedStatistic(Strict):
    statistic: Literal["count", "sum", "mean"]
    field: Literal["age", "glucose_mg_dl"] | None = None
    value: str = Field(min_length=1, max_length=128)
    count: int = Field(ge=0)


def approved_report(receipts, caller):
    """The caller supplies authenticated tool responses, never browser/model claims."""
    facts = {}
    for i, receipt in enumerate(receipts, 1):
        if receipt.get("status") != "RELEASED" or receipt.get("artifact") is None:
            continue
        facts[f"F{i}"] = ReleasedStatistic.model_validate(receipt["artifact"])
    if not facts:
        return None
    reference = Literal[tuple(facts)]
    schema = create_model("ApprovedReportOutline", __base__=ReportOutline,
                          order=(list[reference], Field(min_length=len(facts), max_length=len(facts))))
    try:
        outline = caller.invoke(
            "qwen3:4b", schema,
            {"approved_statistics": {ref: fact.model_dump() for ref, fact in facts.items()},
             "valid_fact_refs": list(facts)},
            "Return the JSON object with order containing each valid_fact_refs entry once. "
            "Do not output values, conclusions or other references. /no_think",
        )
    except ValidationError:
        raise ValueError("REPORT_REFERENCE_MISMATCH") from None
    if len(outline.order) != len(facts) or set(outline.order) != set(facts):
        raise ValueError("REPORT_REFERENCE_MISMATCH")
    lines = []
    for ref in outline.order:
        fact = facts[ref]
        if fact.statistic == "count":
            label = "患者人数"
        else:
            field = {"age": "年龄", "glucose_mg_dl": "血糖"}[fact.field]
            label = ("平均" if fact.statistic == "mean" else "求和") + field
        lines.append({"fact_ref": ref, "label": label, "value": str(Fraction(fact.value))})
    return {"kind": "APPROVED_STATISTICS", "facts": lines}
