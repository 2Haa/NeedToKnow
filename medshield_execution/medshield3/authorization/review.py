"""Trusted-only persistent review records; this module never releases data.

The host must authenticate reviewers and evaluate the PDP independently. Never
expose these methods directly to an Agent. An APPROVED record is not a grant:
the host must re-run PDP and the ordinary HCPG release gate.
"""
from contextlib import closing
from dataclasses import dataclass
import hashlib,hmac,json,secrets,sqlite3,time
from pathlib import Path
from typing import Callable
from pydantic import BaseModel,ConfigDict,Field

class ReviewError(Exception):pass

class Binding(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True,allow_inf_nan=False)
    tenant_id:str=Field(min_length=1)
    principal_id:str=Field(min_length=1)
    task_id:str=Field(min_length=1)
    template:str=Field(min_length=1)
    purpose:str=Field(min_length=1)
    plan_digest:str=Field(pattern=r'^[0-9a-f]{64}$')
    evidence_digest:str=Field(pattern=r'^[0-9a-f]{64}$')
    policy_version:str=Field(min_length=1)
    revocation_version:int=Field(ge=1)
    expires_at:float

@dataclass(frozen=True)
class Reviewer:
    """Created by a trusted host, never directly from a model/RPC payload."""
    tenant_id:str
    principal_id:str
    allowed_templates:tuple[str,...]
    allowed_purposes:tuple[str,...]
    active:bool=False

class ReviewStore:
    def __init__(self,path,key,*,clock:Callable[[],float]=time.time,require_existing=False):
        if not isinstance(key,bytes) or len(key)<32:raise ReviewError('KEY_REQUIRED')
        self.path=Path(path);self.key=key;self.clock=clock
        if require_existing:
            try:
                with closing(sqlite3.connect(f'{self.path.resolve().as_uri()}?mode=ro',uri=True)) as db:
                    exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviews'").fetchone()
                if not exists:raise ReviewError('REVIEW_STORE_MISSING')
            except ReviewError:raise
            except Exception as ex:raise ReviewError('REVIEW_STORE_MISSING') from ex
        else:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            with closing(sqlite3.connect(self.path)) as db:
                db.execute('CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY, body TEXT NOT NULL, mac TEXT NOT NULL)');db.commit()
    def _mac(self,body):return hmac.new(self.key,body.encode('utf-8'),hashlib.sha256).hexdigest()
    def _encode(self,record):return json.dumps(record,sort_keys=True,ensure_ascii=False,separators=(',',':'))
    def _load(self,db,rid):
        row=db.execute('SELECT body,mac FROM reviews WHERE id=?',(rid,)).fetchone()
        if not row or not hmac.compare_digest(row[1],self._mac(row[0])):raise ReviewError('REVIEW_UNAVAILABLE')
        try:
            r=json.loads(row[0]);Binding.model_validate(r['binding'])
            if r['id']!=rid:raise ValueError()
            return r
        except Exception as e:raise ReviewError('REVIEW_UNAVAILABLE') from e
    def _save(self,db,r):
        body=self._encode(r);db.execute('UPDATE reviews SET body=?,mac=? WHERE id=?',(body,self._mac(body),r['id']))
    def _tx(self):
        db=sqlite3.connect(f'{self.path.resolve().as_uri()}?mode=rw',uri=True,timeout=30,isolation_level=None);db.execute('BEGIN IMMEDIATE');return db
    def create(self,binding:Binding,*,pdp_decision:str,review_reason:str):
        # The arguments are trusted PDP outputs, not caller-supplied claims.
        if pdp_decision!='REVIEW' or review_reason!='EXTRA_INDEPENDENT_APPROVAL':raise ReviewError('NOT_REVIEWABLE')
        if self.clock()>=binding.expires_at:raise ReviewError('EXPIRED')
        rid=secrets.token_urlsafe(32);r={'id':rid,'binding':binding.model_dump(mode='json'),'state':'PENDING_REVIEW','reviewer':None,'reason':review_reason}
        body=self._encode(r)
        with closing(self._tx()) as db:
            db.execute('INSERT INTO reviews VALUES(?,?,?)',(rid,body,self._mac(body)));db.commit()
        return rid
    def get(self,rid):
        with closing(self._tx()) as db:
            r=self._load(db,rid)
            if r['state'] in ('PENDING_REVIEW','APPROVED') and self.clock()>=r['binding']['expires_at']:
                r['state']='EXPIRED';self._save(db,r)
            db.commit();return {'id':rid,'state':r['state']}
    def decide(self,rid,reviewer:Reviewer,*,approve:bool):
        with closing(self._tx()) as db:
            r=self._load(db,rid);b=Binding.model_validate(r['binding'])
            if self.clock()>=b.expires_at:
                r['state']='EXPIRED';self._save(db,r);db.commit();raise ReviewError('EXPIRED')
            if r['state']!='PENDING_REVIEW':raise ReviewError('INVALID_STATE')
            if not reviewer.active or not reviewer.principal_id or not reviewer.tenant_id or reviewer.tenant_id!=b.tenant_id or reviewer.principal_id==b.principal_id or b.template not in reviewer.allowed_templates or b.purpose not in reviewer.allowed_purposes:raise ReviewError('REVIEWER_DENIED')
            r['state']='APPROVED' if approve else 'REJECTED';r['reviewer']=reviewer.principal_id
            self._save(db,r);db.commit();return r['state']
    def cancel(self,rid,binding:Binding):
        with closing(self._tx()) as db:
            r=self._load(db,rid)
            if r['binding']!=binding.model_dump(mode='json') or r['state'] not in ('PENDING_REVIEW','APPROVED'):raise ReviewError('INVALID_STATE')
            r['state']='CANCELLED';self._save(db,r);db.commit()
    def consume(self,rid,binding:Binding,*,pdp_recheck:Callable[[Binding],str]):
        """Consume once only after fresh PDP ALLOW; this is NOT a release grant."""
        with closing(self._tx()) as db:
            r=self._load(db,rid)
            if r['binding']!=binding.model_dump(mode='json') or r['state']!='APPROVED':raise ReviewError('INVALID_STATE')
            if self.clock()>=binding.expires_at:
                r['state']='EXPIRED';self._save(db,r);db.commit();raise ReviewError('EXPIRED')
            if pdp_recheck(binding)!='ALLOW':raise ReviewError('PDP_NOT_ALLOWED')
            r['state']='CONSUMED';self._save(db,r);db.commit()
        return None
