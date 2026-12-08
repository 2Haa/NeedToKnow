"""Public plan contracts. No identity, evidence, key, SQL or executable fields."""
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field,model_validator
from medshield3.contracts import Cohort

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True,allow_inf_nan=False)

class DataReference(Strict):
    dataset:Literal['D1']='D1'
    snapshot:str=Field(min_length=8,max_length=128)
    field:Literal['age','glucose_mg_dl','department','age_band','visit_week','disease_label']|None=None
    cohort:Cohort=Field(default_factory=Cohort)
    entity_ref:str|None=Field(default=None,pattern=r'^case-[A-Za-z0-9-]{1,32}$')

class Accuracy(Strict):
    kind:Literal['exact','bounded']='exact'
    max_absolute_error:float=Field(default=0,ge=0,le=1)
    @model_validator(mode='after')
    def exact(self):
        if self.kind=='exact' and self.max_absolute_error!=0:raise ValueError('EXACT_ERROR_MUST_BE_ZERO')
        return self

class TaskPlan(Strict):
    task_type:Literal['aggregate','case_fact','privacy_inference']
    operation:Literal['count','sum','mean','histogram','fact','membership','inference']
    data_reference:DataReference
    purpose:Literal['research','privacy_evaluation','treatment']
    sensitivity:Literal['aggregate','case_qid','sensitive_distribution','encrypted_inference']
    required_security:Literal['trusted_service','two_party_mpc']
    accuracy_requirement:Accuracy=Field(default_factory=Accuracy)
    latency_preference:Literal['balanced','low_latency']='balanced'
    required_approval:Literal[True]=True
    model:Literal['bert','gpt2','unspecified']|None=None
    @model_validator(mode='after')
    def compatible(self):
        op=self.operation;ref=self.data_reference
        if op in ('count','sum','mean'):
            if self.task_type!='aggregate' or self.sensitivity!='aggregate' or ref.field not in ('age','glucose_mg_dl') or ref.entity_ref:raise ValueError('AGGREGATE_CONTRACT')
        elif op=='histogram':
            if self.task_type!='aggregate' or self.sensitivity!='sensitive_distribution' or ref.field!='disease_label' or ref.entity_ref:raise ValueError('DISTRIBUTION_CONTRACT')
        elif op=='membership':
            if (self.task_type!='case_fact' or self.sensitivity!='case_qid' or ref.field!='department'
                    or not ref.entity_ref or not ref.cohort.model_dump(exclude_none=True)):
                raise ValueError('MEMBERSHIP_CONTRACT')
        elif op=='fact':
            if self.task_type!='case_fact' or self.sensitivity!='case_qid' or ref.field not in ('department','age_band','visit_week') or not ref.entity_ref or ref.cohort.model_dump(exclude_none=True):raise ValueError('FACT_CONTRACT')
        elif self.task_type!='privacy_inference' or self.sensitivity!='encrypted_inference' or self.required_security!='two_party_mpc':raise ValueError('INFERENCE_REQUIRES_MPC')
        if op!='inference' and self.model is not None:raise ValueError('MODEL_NOT_APPLICABLE')
        return self
    def proposal(self):
        if self.operation=='inference':raise ValueError('NO_TRUSTED_INFERENCE_OPERATION')
        result={'statistic':self.operation,'field':self.data_reference.field,'cohort':self.data_reference.cohort.model_dump(exclude_none=True)}
        if self.data_reference.entity_ref:result['entity_ref']=self.data_reference.entity_ref
        return result

class SubmitPlan(Strict):
    """Submit all requested metrics and filters; never execute or authorize them."""
    status:Literal['ready','clarify','unsupported']
    tasks:list[TaskPlan]=Field(default_factory=list,max_length=4)
    @model_validator(mode='after')
    def nonempty(self):
        if self.status=='ready' and not self.tasks:raise ValueError('EMPTY_PLAN')
        if self.status!='ready' and self.tasks:raise ValueError('INCOMPLETE_PLAN_NOT_EXECUTABLE')
        return self

def validate_context(plan,snapshot,privacy_required=False):
    for task in plan.tasks:
        if task.data_reference.snapshot!=snapshot:raise ValueError('SNAPSHOT_MISMATCH')
        if privacy_required and task.required_security!='two_party_mpc':raise ValueError('SECURITY_DOWNGRADE_FORBIDDEN')
    return plan
