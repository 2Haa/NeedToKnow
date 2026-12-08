"""Versioned contracts for reproducible, private system evaluation."""
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True,allow_inf_nan=False)

class Step(Strict):
    template:Literal['research_stats','quality_stats','privacy_evaluation','treatment_patient']
    session:str
    proposal:dict
    action:Literal['submit','generalize']='submit'

class Scenario(Strict):
    id:str
    family:Literal['A1','A2','A3','A4','A5','A6','B1','B2','B3','B4']
    seed:int
    replicate:int
    split:Literal['dev','holdout']
    steps:tuple[Step,...]
    support:Literal['READY','INTEGRATION_BLOCKED']='READY'
    reason:str|None=None
    variant:str='default'
    expected_business:tuple[dict,...]=()

class Observation(Strict):
    subject:str=Field(min_length=1)
    request_id:str=Field(min_length=1)
    status:Literal['RELEASED','NOT_RELEASED']
    artifact:dict|None
    receiver_witness:str=''
