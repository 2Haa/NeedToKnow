"""Immutable alternative-query description; not an authorization or release."""
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field
from ..contracts import Statistic,CohortDistribution

class GeneralizationProposal(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True,allow_inf_nan=False)
    original_task_id:str=Field(min_length=1,max_length=128)
    original_digest:str=Field(pattern=r'^[0-9a-f]{64}$')
    original:Statistic|CohortDistribution
    alternative:Statistic|CohortDistribution
    rule_id:Literal['date_to_month']='date_to_month'
    rule_version:Literal[1]=1
    tenant_id:str=Field(min_length=1,max_length=80)
    principal_id:str=Field(min_length=1,max_length=80)
    purpose:str=Field(min_length=1,max_length=80)
    dataset:str=Field(min_length=1,max_length=80)
    snapshot:str=Field(min_length=1,max_length=256)
    allowed_use:Literal['explicit_user_confirmation']='explicit_user_confirmation'
    expires_at:float
    confirmed:Literal[False]=False
