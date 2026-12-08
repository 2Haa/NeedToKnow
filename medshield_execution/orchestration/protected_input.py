"""Trusted patient-side input preparation. Never instantiate in Agent/BFF.
Two additive uint16 shares; actual two-party transport remains a separate boundary.
"""
from pathlib import Path
import hashlib,json,os,secrets,sqlite3,time
from .models import Strict
from pydantic import Field

class InputBinding(Strict):
    principal: str = Field(min_length=1,max_length=128)
    task_id: str = Field(min_length=16,max_length=128)
    plan_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    model_id: str = Field(min_length=1,max_length=128)
    tokenizer_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    snapshot: str = Field(min_length=8,max_length=128)

class ProtectedInputVault:
    def __init__(self,root,tokenize,*,clock=time.time,max_tokens=32):
        self.root=Path(root).resolve();self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.tokenize=tokenize;self.clock=clock;self.max_tokens=max_tokens
        for p in ('P1','P2'):(self.root/p).mkdir(exist_ok=True,mode=0o700)
        with self.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS inputs(handle TEXT PRIMARY KEY,binding TEXT,expires REAL,p1 TEXT,p2 TEXT)')
        os.chmod(self.root/'inputs.sqlite',0o600)
    def db(self):return sqlite3.connect(self.root/'inputs.sqlite')
    def prepare(self,text,binding,authenticated_principal,*,ttl=600):
        b=InputBinding.model_validate(binding)
        if b.principal!=authenticated_principal:raise PermissionError('SUBJECT_MISMATCH')
        if not isinstance(text,str) or not text.strip() or len(text)>1000:raise ValueError('INVALID_INPUT')
        if not 1<=ttl<=3600:raise ValueError('INVALID_TTL')
        ids=list(self.tokenize(text))
        if not ids or len(ids)>self.max_tokens or any(type(i)!=int or not 0<=i<21128 for i in ids):raise ValueError('UNSUPPORTED_TOKEN_INPUT')
        mask=[1]*len(ids)+[0]*(self.max_tokens-len(ids));ids += [0]*(self.max_tokens-len(ids))
        left={};right={}
        for name,values in [('input_ids',ids),('attention_mask',mask)]:
            share=[secrets.randbits(16) for _ in values]
            left[name]=share;right[name]=[(x-a)%(1<<16) for x,a in zip(values,share)]
        handle=secrets.token_urlsafe(32);names=[secrets.token_hex(24)+'.json' for _ in range(2)]
        written=[]
        try:
            for party,name,content in zip(('P1','P2'),names,(left,right)):
                p=self.root/party/name
                with p.open('x',encoding='utf-8') as f:json.dump(content,f)
                os.chmod(p,0o600);written.append(p)
            with self.db() as db:db.execute('INSERT INTO inputs VALUES(?,?,?,?,?)',(handle,b.model_dump_json(),self.clock()+ttl,*names))
        except BaseException:
            for p in written:p.unlink(missing_ok=True)
            raise
        return {'input_handle':handle,'shape':[1,self.max_tokens],'format':'additive_uint16_shares_v1'}
    def fetch(self,handle,binding,*,authenticated_party):
        if authenticated_party not in ('P1','P2'):raise PermissionError('PARTY_AUTHENTICATION_REQUIRED')
        b=InputBinding.model_validate(binding)
        if not isinstance(handle,str) or len(handle)>128:raise ValueError('INVALID_HANDLE')
        with self.db() as db:row=db.execute('SELECT binding,expires,p1,p2 FROM inputs WHERE handle=?',(handle,)).fetchone()
        if row is None or row[0]!=b.model_dump_json() or row[1]<=self.clock():raise PermissionError('INPUT_BINDING_OR_EXPIRY')
        name=row[2 if authenticated_party=='P1' else 3]
        path=(self.root/authenticated_party/name).resolve()
        if path.parent!=self.root/authenticated_party:raise PermissionError('INVALID_STORAGE_PATH')
        return json.loads(path.read_text())
