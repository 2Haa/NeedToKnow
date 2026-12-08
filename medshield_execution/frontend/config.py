"""Server-side, external demo credentials. Never rendered or exported."""
from pathlib import Path
from typing import Literal
from pydantic import BaseModel,ConfigDict,SecretStr,Field,model_validator

ROOT=Path(__file__).resolve().parents[1]

class DemoConfig(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True)
    version:Literal['MEDSHIELD_FRONTEND_v1']
    synthetic_only:Literal[True]
    mode:Literal['workspace','reviewer']='workspace'
    base_url:Literal['http://127.0.0.1:8765']='http://127.0.0.1:8765'
    display_name:str=Field(min_length=1,max_length=80)
    role_label:str=Field(min_length=1,max_length=80)
    purpose_label:str=Field(min_length=1,max_length=80)
    deployment_label:str=Field(min_length=1,max_length=100)
    credential:SecretStr
    approval_token:SecretStr|None=None
    history_path:str
    @model_validator(mode='after')
    def credentials(self):
        if len(self.credential.get_secret_value())<24:raise ValueError('credential required')
        if self.mode=='reviewer' and self.approval_token is not None:raise ValueError('Reviewer must not receive general approval token')
        if self.mode=='workspace' and (self.approval_token is None or len(self.approval_token.get_secret_value())<24):raise ValueError('Explicit host approval configuration required')
        require_external(self.history_path)
        return self

def require_external(path):
    p=Path(path).resolve()
    if p==ROOT or ROOT in p.parents:raise ValueError('Configuration and client records must be outside repository')
    return p

def load_config(path):
    path=require_external(path)
    return DemoConfig.model_validate_json(path.read_bytes())
