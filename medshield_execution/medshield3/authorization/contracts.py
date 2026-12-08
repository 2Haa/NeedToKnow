from typing import Literal
from pydantic import Field,model_validator,field_validator
from ..contracts import Strict,Cohort,Statistic,CaseFact,CohortMembership,CohortDistribution

class PatientRead(Strict):
    statistic: Literal['patient']='patient'
    field: Literal['disease_label','treatment_label']
    entity_ref: str=Field(pattern=r'^case-[A-Za-z0-9-]{1,32}$')
    cohort: Cohort=Field(default_factory=Cohort)
    @model_validator(mode='after')
    def no_ignored_filters(self):
        if self.cohort.model_dump(exclude_none=True):raise ValueError('Patient filters unsupported')
        return self
    def request(self):return {'statistic':'patient','field':self.field,'entity_ref':self.entity_ref,'cohort':{}}

class AuditRead(Strict):
    statistic: Literal['audit']='audit'
    field: Literal['audit_status']='audit_status'
    def request(self):return {'statistic':'audit','field':'audit_status'}

class TaskCreate(Strict):
    session_id: str=Field(min_length=1,max_length=128)
    template: Literal['research_stats','quality_stats','treatment_patient','audit_review','privacy_evaluation']

Proposal=Statistic|PatientRead|AuditRead|CaseFact|CohortMembership|CohortDistribution

class ApprovalRequest(Strict):
    proposals: list[Proposal]=Field(min_length=1,max_length=8)

class ReviewDecisionRequest(Strict):
    approve: bool

class ExecutionRequest(Strict):
    index: int=Field(ge=0,le=7)
    proposal: Proposal
    request_id: str=Field(min_length=1,max_length=128)



class GeneralizationConfirmation(Strict):
    confirm: Literal[True]
    @field_validator('confirm',mode='before')
    @classmethod
    def explicit_true(cls,value):
        if value is not True:raise ValueError('explicit boolean confirmation required')
        return value
