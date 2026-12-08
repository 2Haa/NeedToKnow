"""Public shape declaration; never silently derives routing metadata from raw text."""
import hashlib,json
from dataclasses import dataclass

@dataclass(frozen=True)
class PublicWorkload:
    model_id:str
    shape:int=32
    explicitly_declared:bool=False
    def __post_init__(self):
        if type(self.shape) is not int or self.shape not in (16,32):raise ValueError('UNSUPPORTED_PUBLIC_SHAPE')
        if self.shape!=32 and not self.explicitly_declared:raise PermissionError('PUBLIC_SHAPE_DECLARATION_REQUIRED')
        if not self.model_id:raise ValueError('MODEL_REQUIRED')
    def digest(self):
        return hashlib.sha256(json.dumps({'model_id':self.model_id,'shape':[1,self.shape],'policy':'declared-shape-v1'},sort_keys=True).encode()).hexdigest()
    def validate_tokens(self,ids):
        if not ids or len(ids)>self.shape:raise ValueError('INPUT_EXCEEDS_DECLARED_SHAPE')
        if any(type(x) is not int or not 0<=x<21128 for x in ids):raise ValueError('INVALID_TOKEN')
        return list(ids)+[0]*(self.shape-len(ids))
