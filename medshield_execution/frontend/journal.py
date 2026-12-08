"""Client metadata only, never an authoritative risk ledger or medical cache."""
from contextlib import contextmanager
import json,os,secrets,threading,time
from pathlib import Path
from .config import require_external

_LOCK=threading.RLock()

class Journal:
    def __init__(self,path,scope):self.path=require_external(path);self.scope=scope
    @contextmanager
    def transaction(self,*,write=True):
        with _LOCK:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            with Path(str(self.path)+'.lock').open('a+b') as lock:
                if os.name=='nt':
                    import msvcrt
                    # Windows byte-range locks may extend past EOF. Acquire
                    # before any write: initializing byte zero races another
                    # process that already holds that byte in a new lock file.
                    lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_LOCK,1)
                try:
                    data=json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {'scope':self.scope,'operations':[]}
                    if data['scope']!=self.scope:raise ValueError('CLIENT_SCOPE_MISMATCH')
                    yield data
                    if write:
                        pending=self.path.with_name(self.path.name+'.'+secrets.token_hex(6)+'.pending')
                        with pending.open('x',encoding='utf-8') as f:json.dump(data,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
                        os.replace(pending,self.path)
                finally:
                    if os.name=='nt':lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
    def operations(self):
        # Readers use the same thread/process lock and scope validation, but
        # never create/replace the JSON. The coordination .lock may be created.
        with self.transaction(write=False) as d:return json.loads(json.dumps(d['operations']))
    def get(self,oid):return next(x for x in self.operations() if x['id']==oid)
    def update(self,oid,**fields):
        if 'artifact' in fields:raise ValueError('MEDICAL_CACHE_FORBIDDEN')
        with self.transaction() as d:
            row=next(x for x in d['operations'] if x['id']==oid);row.update(fields);row['updated']=time.time()
    def event(self,oid,stage,state,**fields):
        with self.transaction() as d:
            row=next(x for x in d['operations'] if x['id']==oid);row.update(fields);row['status']=state;row['updated']=time.time()
            row['events'].append({'stage':stage,'state':state,'at':time.time()})
    def begin(self,oid,plan,session):
        with self.transaction() as d:
            if any(x['id']==oid for x in d['operations']):return False
            d['operations'].append({'id':oid,'plan':plan,'session':session,'request_id':secrets.token_hex(16),'created':time.time(),'updated':time.time(),'status':'PLANNED','events':[]})
            return True
    def claim_execution(self,oid):
        with self.transaction() as d:
            row=next(x for x in d['operations'] if x['id']==oid)
            allowed=row['status'] in ('APPROVED','PENDING_REVIEW') or row['status']=='NOT_RELEASED' and row.get('review_id') or row['status']=='UNCERTAIN' and row.get('pending_stage')=='execute'
            if not allowed or not row.get('task_id') or time.time()-row.get('last_execute',0)<1:return None
            snapshot=json.loads(json.dumps(row))
            row.update(status='EXECUTING',pending_stage='execute',last_execute=time.time(),updated=time.time())
            row['events'].append({'stage':'可信执行与 HCPG 释放','state':'EXECUTING','at':time.time()})
            return snapshot
    def export(self):
        # No patient values, credential, result payload or internal error text.
        return json.dumps({'kind':'CLIENT_RECEIPT_METADATA_NOT_TRUSTED_AUDIT','operations':self.operations()},ensure_ascii=False,indent=2)
