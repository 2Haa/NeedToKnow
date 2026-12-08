from enum import StrEnum
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Verdict(StrEnum):
    ALLOW = "ALLOW"
    GENERALIZE = "GENERALIZE"
    CLARIFY = "CLARIFY"
    REVIEW = "REVIEW"
    DENY = "DENY"


class AuthContext(Strict):
    """Only the trusted authentication adapter may construct this object."""
    tenant_id: str
    principal_id: str
    purposes: tuple[str, ...] = ("research", "care_quality")
    datasets: tuple[str, ...] = ("D0", "D1")
    fields: tuple[str, ...] = ("age", "glucose_mg_dl", "department", "age_band", "visit_week",
                               "visit_date", "disease_label", "treatment_label", "district_bucket")
    patient_scopes: tuple[str, ...] = ()

    @property
    def subject(self):
        # JSON tuple encoding avoids delimiter collisions across tenant/principal.
        import json
        return json.dumps([self.tenant_id, self.principal_id], separators=(",", ":"))


class Query(Strict):
    dataset_id: str
    statistic: str = "sum"
    field: str = "glucose_mg_dl"
    cohort: dict[str, str] = Field(default_factory=dict)
    entity_ref: str | None = None
    precision: Literal["exact", "rounded"] = "exact"


class EvidenceRecord(Strict):
    fact_id: str
    fact_type: Literal["qid", "membership"]
    entity_ref: str
    patient_ref: str | None = None
    cohort_ref: str | None = None
    field: str | None = None
    value: str | None = None
    source: str
    association_basis: str
    confidence: float = Field(ge=0, le=1)
    confirmed: bool = False
    origin: Literal["trusted_tool", "model", "user"] = "model"


class DisclosureIntent(Strict):
    task_id: str = "default-task"
    requester: str
    purpose: str
    session_id: str
    idempotency_key: str = Field(min_length=1, max_length=256)
    dataset_id: str
    snapshot_id: str
    cohort_expression: dict[str, str]
    statistic: str
    candidate_result_ref: str
    output_fields: tuple[str, ...]
    source: str
    channel: Literal["agent_context", "chat", "report", "export"] = "agent_context"


class PrivacyDecision(Strict):
    decision_id: str
    verdict: Verdict
    reason_codes: tuple[str, ...]
    explanation: str
    reservation_id: str | None = None
    policy_version: str = "HCPG-0.2.1"


class ReleaseResponse(Strict):
    decision: PrivacyDecision
    artifact: dict | None = None


class GuardModules(Strict):
    linear: bool = True
    identity: bool = True
    attribute: bool = True
    cross_session: bool = True


class PreviewAssessment(Strict):
    would_allow: bool
    release_authorized: Literal[False] = False
    reason_codes: tuple[str, ...]
