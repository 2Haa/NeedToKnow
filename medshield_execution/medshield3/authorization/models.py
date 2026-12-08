"""Trusted B2-A policy contracts. Never construct these from Agent claims."""
from enum import StrEnum
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from ..contracts import Cohort

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid', frozen=True, allow_inf_nan=False)

class Verdict(StrEnum):
    ALLOW='ALLOW'
    DENY='DENY'
    CLARIFY='CLARIFY'
    REVIEW='REVIEW'
    GENERALIZE='GENERALIZE'

class PolicyVersion(Strict):
    value: Literal['B2A-1']='B2A-1'
    revocation_version: int=Field(ge=1)

class PatientRelationship(Strict):
    case_ref: str=Field(pattern=r'^case-[A-Za-z0-9-]{1,32}$')
    permitted_fields: tuple[str,...]
    expires_at: float
    active: bool=False
    consent: bool=False

class TaskGrant(Strict):
    template: Literal['research_stats','quality_stats','treatment_patient','audit_review','privacy_evaluation']
    role: Literal['researcher','quality_analyst','clinician','auditor']
    purpose: Literal['research','care_quality','active_treatment','security_audit']
    dataset: Literal['D0','D1']
    operations: tuple[str,...]
    fields: tuple[str,...]
    permitted_filters: tuple[str,...]=()
    allow_implicit_count: bool=False
    permitted_case_refs: tuple[str,...]=()
    permitted_cohorts: tuple[Cohort,...]=()
    review_fields: tuple[str,...]=()
    review_operations: tuple[str,...]=()
    necessity_ref: str=Field(min_length=1,max_length=128)
    expires_at: float
    @model_validator(mode='after')
    def review_within_grant(self):
        if set(self.review_fields)-set(self.fields) or set(self.review_operations)-set(self.operations):raise ValueError('review scope outside grant')
        return self

class ReviewerScope(Strict):
    template: Literal['research_stats','quality_stats','treatment_patient','privacy_evaluation']
    purpose: Literal['research','care_quality','active_treatment']
    dataset: Literal['D0','D1']
    operations: tuple[str,...]
    fields: tuple[str,...]
    permitted_case_refs: tuple[str,...]=()
    permitted_cohorts: tuple[Cohort,...]=()
    expires_at: float

class TrustedSubject(Strict):
    tenant_id: str=Field(min_length=1,max_length=80)
    principal_id: str=Field(min_length=1,max_length=80)
    roles: tuple[Literal['clinician','researcher','quality_analyst','auditor','privacy_reviewer'],...]
    credential_sha256: str=Field(pattern=r'^[0-9a-f]{64}$',repr=False)
    authorized_purposes: tuple[str,...]
    permitted_datasets: tuple[str,...]
    permitted_operations: tuple[str,...]
    permitted_fields: tuple[str,...]
    permitted_filters: tuple[str,...]=()
    patient_relationships: tuple[PatientRelationship,...]=()
    reviewer_scopes: tuple[ReviewerScope,...]=()
    grants: tuple[TaskGrant,...]
    account_status: Literal['active','suspended','revoked']
    policy_version: PolicyVersion
    @model_validator(mode='after')
    def unique_grants(self):
        if len({g.template for g in self.grants})!=len(self.grants):raise ValueError('duplicate task grant')
        if len({r.case_ref for r in self.patient_relationships})!=len(self.patient_relationships):raise ValueError('duplicate relationship')
        return self

class IdentityDirectory(Strict):
    version: Literal[1]=1
    policy_version: PolicyVersion
    subjects: tuple[TrustedSubject,...]=Field(min_length=1,max_length=64)
    @model_validator(mode='after')
    def unique_bindings(self):
        if len({(s.tenant_id,s.principal_id) for s in self.subjects})!=len(self.subjects):raise ValueError('duplicate subject')
        if len({s.credential_sha256 for s in self.subjects})!=len(self.subjects):raise ValueError('duplicate credential')
        if any(s.policy_version!=self.policy_version for s in self.subjects):raise ValueError('policy mismatch')
        return self

class TaskContext(Strict):
    task_id: str
    session_id: str
    tenant_id: str
    principal_id: str
    template: str
    role: str
    purpose: str
    dataset: str
    snapshot: str
    required_fields: tuple[str,...]
    necessity_ref: str
    expires_at: float
    policy_version: PolicyVersion

class ResourceAttributes(Strict):
    dataset: str
    snapshot: str
    operation: str
    field: str
    sensitivity: Literal['aggregate','patient_sensitive','audit_redacted','case_qid','cohort_membership','sensitive_distribution']
    entity_ref: str|None=None
    filter_fields: tuple[str,...]=()
    cohort: Cohort=Field(default_factory=Cohort)

class AuthorizationRequest(Strict):
    subject: TrustedSubject
    task: TaskContext
    resource: ResourceAttributes
    now: float

class AuthorizationDecision(Strict):
    verdict: Verdict
    reason: str
    policy_version: PolicyVersion
