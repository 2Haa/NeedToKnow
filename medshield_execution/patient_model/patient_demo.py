"""Loopback-only synthetic patient demonstration service, separate from Agent BFF."""
import argparse,hashlib,hmac,json,os,secrets,sqlite3,threading,time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from fastapi import FastAPI,Header,HTTPException
from fastapi.responses import HTMLResponse,JSONResponse,Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel,ConfigDict,Field
from typing import Literal
from tokenizers import Tokenizer
from orchestration.protected_input import InputBinding,ProtectedInputVault
from orchestration.algorithms import OpaqueJob,Capability
from orchestration.durable_adapter import DurableBumbleBeeAdapter
from orchestration.vmware_transport import VmwareBertTransport
from orchestration.classification_policy import ClassificationPolicy
from orchestration.patient_sharing import ShareRequest,TrustedRecipientContext
from orchestration.recipient_release import RecipientReleaseGate
from experiments.p0_http import load_core,DEFAULT_CORE

class Input(BaseModel):
 model_config=ConfigDict(extra='forbid')
 text:str=Field(min_length=1,max_length=1000)
 synthetic:Literal[True]
 allow_public_embedding:bool|None=None
class Consent(BaseModel):
 model_config=ConfigDict(extra='forbid')
 recipient:Literal['registration','doctor','pharmacist']
 confirmed:Literal[True]
RECIPIENTS={'registration':'registration','doctor':'treatment','pharmacist':'pharmacy'}

class Demo:
 def __init__(self,root,repo,*,candidate=None,evidence=None,fact_bridge=None,native_evidence=None,use_native=False):
  self.root=Path(root).resolve();self.repo=Path(repo).resolve();assert self.repo not in self.root.parents and self.root!=self.repo
  self.root.mkdir(parents=True,exist_ok=True);self.pool=ThreadPoolExecutor(max_workers=1);self.slot=threading.Lock()
  authfile=self.root/'access_PRIVATE.json'
  if not authfile.exists():authfile.write_text(json.dumps({role:secrets.token_urlsafe(32) for role in ('patient',*RECIPIENTS)},indent=2));os.chmod(authfile,0o600)
  self.tokens=json.loads(authfile.read_bytes());self.manifest=json.loads((self.repo/'config/patient_classification/model_manifest.v1.json').read_bytes())
  if 'agent' not in self.tokens:
   self.tokens['agent']=secrets.token_urlsafe(32)
   pending=authfile.with_suffix('.pending');pending.write_text(json.dumps(self.tokens,indent=2));os.chmod(pending,0o600);pending.replace(authfile)
  model=self.repo.parent/'model_candidates/rbt3';self.tokenizer=Tokenizer.from_file(str(model/'tokenizer.json'));self.vault=ProtectedInputVault(self.root/'inputs',lambda t:self.tokenizer.encode(t).ids)
  assert hashlib.sha256((model/'tokenizer.json').read_bytes()).hexdigest()==self.manifest['files_sha256']['tokenizer.json']
  self.policy=ClassificationPolicy(self.manifest['model_id'],self.manifest['files_sha256']['linear_head_v1.npz'],self.manifest['threshold'])
  with self.db() as db:
   db.execute('CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,task_id TEXT,binding TEXT,job TEXT,state TEXT,result TEXT,receipt TEXT)')
   if 'numerical_profile' not in {r[1] for r in db.execute('PRAGMA table_info(tasks)')}:
    db.execute("ALTER TABLE tasks ADD COLUMN numerical_profile TEXT NOT NULL DEFAULT 'upstream4'")
   db.execute('CREATE TABLE IF NOT EXISTS consents(id TEXT PRIMARY KEY,job_id TEXT,recipient TEXT,request TEXT,enabled INTEGER,expires REAL)')
   db.execute('CREATE TABLE IF NOT EXISTS dispatch_grants(job_id TEXT PRIMARY KEY,job_sha256 TEXT NOT NULL,expires REAL NOT NULL)')
   if 'word_profile' not in {r[1] for r in db.execute('PRAGMA table_info(tasks)')}:
    db.execute("ALTER TABLE tasks ADD COLUMN word_profile TEXT NOT NULL DEFAULT 'token_ids'")
   db.execute("UPDATE tasks SET state='EXECUTION_UNCERTAIN' WHERE state IN ('RUNNING','QUEUED')")
  load_core(DEFAULT_CORE)
  from hcpg import DisclosureLedger
  self.ledger=DisclosureLedger(self.root/'disclosure.sqlite')
  self.fact_bridge=fact_bridge
  self.gate=RecipientReleaseGate(self.ledger,authorize=self.authorize_share,resolve=self.resolve_share,check=self.check_share)
  self.numerical_profile=self.manifest.get('default_numerical_profile','upstream4')
  if self.numerical_profile not in ('upstream4','accurate_exp8'):raise ValueError('UNKNOWN_NUMERICAL_PROFILE')
  self.adapters={};self.transports={}
  # This locally verified demo profile cannot qualify for the production scheduler.
  # It deliberately does not assert independent two-party deployment/security bits.
  for numeric in ('upstream4','accurate_exp8'):
   version='rbt3-original-v1' if numeric=='upstream4' else 'rbt3-original-exp8-v1'
   suffix='' if numeric=='upstream4' else '-exp8'
   transport=VmwareBertTransport('D:/soft1/vmrun.exe','D:/VMs/Ubuntu 64 位.vmx',self.root/('runner'+suffix),lambda:(os.environ['MEDSHIELD_VM_USER'],os.environ['MEDSHIELD_VM_PASSWORD']),self.parts,algorithm_id='bumblebee_baseline',version=version,head_sha256=self.manifest['files_sha256']['linear_head_v1.npz'],numerical_profile=numeric)
   profile=Capability(algorithm_id='bumblebee_baseline',installed=True,executable=True,verified=True,version=version,task_types=('CLASSIFICATION',),operations=('inference',),models=(self.manifest['model_id'],),input_format='opaque_two_party_share_reference',output_format='trusted_result_reference',security_boundary='COLLOCATED_TRUSTED_DEMO',threat_model='TRUSTED_DRIVER_CPU_REFERENCE',max_absolute_error=.05,availability='SYNTHETIC_LOCAL_DEMO')
   self.transports[numeric]=transport
   self.adapters[numeric]=DurableBumbleBeeAdapter(self.root/('adapter'+suffix+'.sqlite'),profile,transport)
  self.adapter=self.adapters[self.numerical_profile];self.transport=self.transports[self.numerical_profile]
  self.active_model=self.manifest['model_id'];self.policies={self.active_model:self.policy}
  if evidence is not None:
   from patient_model.candidate_runtime import read_verified_candidate,local_candidate
   for model_id in ('rbt3-service-v4-d3','rbt3-service-v4-d2'):
    _,spec=read_verified_candidate(self.repo,evidence,model_id)
    adapter,transport,policy=local_candidate(self.root,model_id,spec,lambda:(os.environ['MEDSHIELD_VM_USER'],os.environ['MEDSHIELD_VM_PASSWORD']),self.parts)
    self.adapters[model_id]=adapter;self.transports[model_id]=transport;self.policies[model_id]=policy
    if model_id=='rbt3-service-v4-d3' and native_evidence is not None:
     from patient_model.candidate_runtime import verify_native_pilot
     verify_native_pilot(native_evidence,spec)
     adapter,transport,_=local_candidate(self.root,model_id,spec,lambda:(os.environ['MEDSHIELD_VM_USER'],os.environ['MEDSHIELD_VM_PASSWORD']),self.parts,native=True)
     self.adapters[model_id+'-native']=adapter;self.transports[model_id+'-native']=transport
  if candidate:
   from patient_model.candidate_runtime import UNAVAILABLE_MODELS
   if candidate in UNAVAILABLE_MODELS:raise ValueError('CANDIDATE_UNAVAILABLE_NUMERICAL')
   if candidate not in self.policies or candidate==self.active_model:raise ValueError('VERIFIED_CANDIDATE_REQUIRED')
   self.active_model=candidate;self.adapter=self.adapters[candidate];self.transport=self.transports[candidate]
  self.word_profile='native_words' if use_native else 'token_ids'
  if use_native:
   route=str(candidate)+'-native'
   if route not in self.adapters:raise ValueError('VERIFIED_NATIVE_PROFILE_REQUIRED')
   self.adapter=self.adapters[route];self.transport=self.transports[route]
 def route(self,row):
  model_id=OpaqueJob.model_validate_json(row['job']).model_id
  if row['word_profile']=='native_words':return model_id+'-native'
  if row['word_profile']!='token_ids':raise ValueError('UNKNOWN_WORD_PROFILE')
  return row['numerical_profile'] if model_id==self.manifest['model_id'] else model_id
 def check_share(self,req,values,history):
  if values.get('service_category')=='human_review':return 'REVIEW'
  if req.dataset_snapshot=='synthetic-snapshot-v1':return 'ALLOW' if all(h['snapshot']==req.dataset_snapshot for h in history) else 'REVIEW'
  if self.fact_bridge is None:return 'REVIEW'
  return self.fact_bridge(req,values,history)
 def db(self):
  db=sqlite3.connect(self.root/'tasks.sqlite',timeout=30);db.row_factory=sqlite3.Row;db.execute('PRAGMA synchronous=FULL');return db
 def role(self,header):
  token=header.removeprefix('Bearer ')
  for role,value in self.tokens.items():
   if hmac.compare_digest(token,value):return role
  raise HTTPException(403,'AUTHORIZATION_REQUIRED')
 def task(self,key):
  with self.db() as db:r=db.execute('SELECT * FROM tasks WHERE id=?',(key,)).fetchone()
  if not r:raise HTTPException(404,'TASK_NOT_FOUND')
  return r
 def parts(self,key,job):
  row=self.task(key)
  if OpaqueJob.model_validate_json(row['job'])!=job:raise ValueError('JOB_BINDING_MISMATCH')
  b=InputBinding.model_validate_json(row['binding'])
  return {p:self.vault.fetch(job.input_handle,b,authenticated_party=p) for p in ('P1','P2')}
 def submit(self,text,*,defer_to_agent=False,allow_public_embedding=None):
  if not self.slot.acquire(blocking=False):raise HTTPException(409,'ENGINE_BUSY')
  try:
   if allow_public_embedding is None:wp=self.word_profile
   elif allow_public_embedding is False:wp='token_ids'
   else:
    if self.active_model+'-native' not in self.adapters:raise ValueError('NATIVE_WORD_PROFILE_UNAVAILABLE')
    wp='native_words'
   chosen_key=self.active_model+'-native' if wp=='native_words' else (self.numerical_profile if self.active_model==self.manifest['model_id'] else self.active_model)
   if chosen_key not in self.adapters:raise ValueError('ENGINE_PROFILE_UNAVAILABLE')
   chosen_adapter=self.adapters[chosen_key]
   with self.db() as db:
    if db.execute("SELECT 1 FROM tasks WHERE state IN ('RUNNING','QUEUED','EXECUTION_UNCERTAIN') LIMIT 1").fetchone():raise HTTPException(409,'RECONCILIATION_REQUIRED')
   key='job-'+secrets.token_hex(16);task='task-'+secrets.token_hex(16)
   snapshot='synthetic-snapshot-v1' if self.active_model==self.manifest['model_id'] else getattr(self.fact_bridge,'snapshot','candidate-catalogue-unavailable')
   plan={'task':'CLASSIFICATION','model':self.active_model,'shape':[1,32]}
   if wp=='native_words':plan['algorithm_version']=chosen_adapter.profile.version
   b=InputBinding(principal='synthetic-patient',task_id=task,plan_sha256=hashlib.sha256(json.dumps(plan).encode()).hexdigest(),model_id=self.active_model,tokenizer_sha256=self.manifest['files_sha256']['tokenizer.json'],snapshot=snapshot)
   inp=self.vault.prepare(text,b,b.principal,ttl=3600);job=OpaqueJob(task_id=task,plan_sha256=b.plan_sha256,input_handle=inp['input_handle'],trusted_gate_receipt='SYNTHETIC_PATIENT_SESSION',model_id=b.model_id)
   state='AUTHORIZED' if defer_to_agent else 'QUEUED'
   with self.db() as db:
    db.execute('INSERT INTO tasks(id,task_id,binding,job,state,numerical_profile,word_profile) VALUES(?,?,?,?,?,?,?)',(key,task,b.model_dump_json(),job.model_dump_json(),state,self.numerical_profile,wp))
    if defer_to_agent:db.execute('INSERT INTO dispatch_grants VALUES(?,?,?)',(key,hashlib.sha256(job.model_dump_json().encode()).hexdigest(),time.time()+600))
   if defer_to_agent:
    self.slot.release();return {'job_id':key,'state':state}
   self.pool.submit(self.run,key,job);return {'job_id':key,'state':'QUEUED'}
  except BaseException:self.slot.release();raise
 def dispatch_authorized(self,key):
  """Consume the patient's short-lived compute grant in a single DB transaction."""
  if not self.slot.acquire(blocking=False):raise HTTPException(409,'ENGINE_BUSY')
  handed_off=False
  try:
   with self.db() as db:
    db.execute('BEGIN IMMEDIATE')
    row=db.execute('SELECT t.job,t.state,g.job_sha256,g.expires FROM tasks t JOIN dispatch_grants g ON g.job_id=t.id WHERE t.id=?',(key,)).fetchone()
    if row is None:raise HTTPException(403,'COMPUTE_GRANT_REQUIRED')
    job=OpaqueJob.model_validate_json(row['job'])
    from patient_model.candidate_runtime import UNAVAILABLE_MODELS
    if row['state']=='AUTHORIZED' and job.model_id in UNAVAILABLE_MODELS:raise HTTPException(503,'CANDIDATE_UNAVAILABLE_NUMERICAL')
    if hashlib.sha256(job.model_dump_json().encode()).hexdigest()!=row['job_sha256']:raise HTTPException(403,'COMPUTE_GRANT_MISMATCH')
    if row['state']!='AUTHORIZED':return {'job_id':key,'state':row['state']}
    if row['expires']<=time.time():raise HTTPException(403,'COMPUTE_GRANT_EXPIRED')
    if db.execute("SELECT 1 FROM tasks WHERE state IN ('RUNNING','QUEUED','EXECUTION_UNCERTAIN') LIMIT 1").fetchone():raise HTTPException(409,'RECONCILIATION_REQUIRED')
    db.execute("UPDATE tasks SET state='QUEUED' WHERE id=?",(key,))
   self.pool.submit(self.run,key,job);handed_off=True
   return {'job_id':key,'state':'QUEUED'}
  finally:
   if not handed_off:self.slot.release()
 def run(self,key,job):
  try:
   with self.db() as db:db.execute("UPDATE tasks SET state='EXECUTION_UNCERTAIN' WHERE id=?",(key,))
   adapter=self.adapters[self.route(self.task(key))]
   r=adapter.submit_bound(key,job);deadline=time.monotonic()+1850
   while r['state'] in ('RUNNING','EXECUTION_UNCERTAIN') and time.monotonic()<deadline:
    if self.task(key)['state']=='CANCELLED':return
    with self.db() as db:db.execute('UPDATE tasks SET state=?,receipt=? WHERE id=?',(r['state'],json.dumps(r),key))
    time.sleep(3);r=adapter.status(key)
   if r['state'] in ('RUNNING','EXECUTION_UNCERTAIN'):r={**r,'state':'EXECUTION_UNCERTAIN'}
   self.record(key,r)
  except Exception:
   with self.db() as db:db.execute("UPDATE tasks SET state='EXECUTION_UNCERTAIN' WHERE id=? AND state NOT IN ('COMPLETED','CANCELLED','FAILED')",(key,))
  finally:self.slot.release()
 def record(self,key,r):
  result=None
  if r['state']=='COMPLETED':
   row=self.task(key);path,_=self.transports[self.route(row)]._paths(key);raw=json.loads((path/'private_result.json').read_text())
   model_id=OpaqueJob.model_validate_json(row['job']).model_id
   policy=self.policies[model_id]
   result=policy.classify(raw['spu_logits'][0],model_id=model_id,weights_sha256=raw['head_sha256'])
   logits=raw.get('spu_logits',[[]])[0]
   if isinstance(logits,list) and logits:result['spu_logits']=[float(x) for x in logits]
   if 'max_abs_error' in raw:result['max_abs_error']=float(raw['max_abs_error'])
   if 'spu_seconds' in raw:result['spu_seconds']=float(raw['spu_seconds'])
   if hasattr(policy,'rejection_cutoff'):result['rejection_cutoff']=float(policy.rejection_cutoff)
  with self.db() as db:db.execute("UPDATE tasks SET state=?,result=?,receipt=? WHERE id=? AND state NOT IN ('COMPLETED','CANCELLED','FAILED')",(r['state'],json.dumps(result) if result else None,json.dumps(r),key))
 def reconcile(self,key):
  row=self.task(key)
  if row['state'] in ('RUNNING','EXECUTION_UNCERTAIN'):
   try:self.record(key,self.adapters[self.route(row)].status(key))
   except Exception:raise HTTPException(503,'RECONCILIATION_UNAVAILABLE')
  return {'state':self.task(key)['state']}
 def cancel(self,key):
  with self.db() as db:
   if db.execute("UPDATE tasks SET state='CANCELLED' WHERE id=? AND state='AUTHORIZED'",(key,)).rowcount:return {'state':'CANCELLED'}
  row=self.task(key)
  if row['state'] in ('COMPLETED','CANCELLED','FAILED'):return {'state':row['state']}
  try:
   receipt=self.adapters[self.route(row)].cancel(key)
   self.record(key,receipt)
   if receipt['state'] not in ('CANCELLED','COMPLETED','FAILED'):raise RuntimeError('CANCEL_UNCONFIRMED')
  except Exception as exc:
   # Operation/type only: subprocess exceptions may contain credential arguments.
   (self.root/'cancel_failure.json').write_text(json.dumps({'job_id':key,'error_type':type(exc).__name__,'error_code':str(exc) if isinstance(exc,RuntimeError) else 'TRANSPORT_EXCEPTION'}))
   raise HTTPException(503,'CANCELLATION_UNCONFIRMED')
  return {'state':self.task(key)['state']}
 def consent(self,key,recipient):
  row=self.task(key)
  if row['state']!='COMPLETED':raise HTTPException(409,'TASK_NOT_COMPLETED')
  receipt=json.loads(row['receipt']);ref='consent-'+secrets.token_hex(16)
  req=ShareRequest(request_id='share-'+secrets.token_hex(16),patient_pseudonym='synthetic-patient-0001',recipient_id=recipient,purpose=RECIPIENTS[recipient],authorization_ref=ref,session_id='patient-session-v1',task_id=row['task_id'],result_reference=receipt['result_reference'],dataset_snapshot=InputBinding.model_validate_json(row['binding']).snapshot,fields=('service_category',))
  with self.db() as db:db.execute('INSERT INTO consents VALUES(?,?,?,?,1,?)',(ref,key,recipient,req.model_dump_json(),time.time()+600))
  return {'consent_reference':ref,'recipient':recipient,'expires_in_seconds':600}
 def authorize_share(self,req,ctx):
  with self.db() as db:r=db.execute('SELECT * FROM consents WHERE id=?',(req.authorization_ref,)).fetchone()
  return bool(r and r['enabled'] and r['expires']>time.time() and r['recipient']==ctx.recipient_id and ShareRequest.model_validate_json(r['request'])==req)
 def resolve_share(self,req):
  with self.db() as db:c=db.execute('SELECT * FROM consents WHERE id=?',(req.authorization_ref,)).fetchone()
  row=self.task(c['job_id']);receipt=json.loads(row['receipt'])
  if row['task_id']!=req.task_id or receipt['result_reference']!=req.result_reference:raise ValueError('RESULT_BINDING_MISMATCH')
  return {'service_category':json.loads(row['result'])['service_category']}

def create_app(demo,port=8503):
 app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
 @app.exception_handler(RequestValidationError)
 async def validation(req,exc):return JSONResponse({'detail':'INVALID_REQUEST'},status_code=422)
 @app.exception_handler(Exception)
 async def failure(req,exc):return JSONResponse({'detail':'REQUEST_FAILED'},status_code=500)
 @app.middleware('http')
 async def protect(req,call_next):
  if req.headers.get('host') not in (f'127.0.0.1:{port}',f'localhost:{port}'):return JSONResponse({'detail':'HOST_REJECTED'},status_code=400)
  r=await call_next(req);r.headers['Cache-Control']='no-store';r.headers['X-Content-Type-Options']='nosniff';return r
 @app.get('/')
 def home():
  finals=demo.repo/'patient_model/patient_finals.html'
  target=finals if finals.exists() else (demo.repo/'patient_model/patient.html')
  return HTMLResponse(target.read_text(encoding='utf-8'))
 @app.get('/classic')
 def classic_home():return HTMLResponse((demo.repo/'patient_model/patient.html').read_text(encoding='utf-8'))
 @app.get('/assets/{name}')
 def local_asset(name:str):
  if name not in ('tailwindcss.js','echarts.min.js'):raise HTTPException(404,'ASSET_NOT_FOUND')
  asset=demo.repo/'patient_model/assets'/name
  if not asset.is_file():raise HTTPException(404,'ASSET_NOT_FOUND')
  return Response(asset.read_bytes(),media_type='application/javascript; charset=utf-8')
 @app.get('/health')
 def health():
  avail=['token_ids']
  if demo.active_model+'-native' in demo.adapters:avail.append('native_words')
  return {'mode':'SYNTHETIC_LOCAL_DEMO','engine':demo.transport.engine,'model_id':demo.active_model,'numerical_profile':demo.numerical_profile,'word_profile':demo.word_profile,'available_word_profiles':avail,'production_registry':'UNAVAILABLE','diagnosis':False}
 @app.post('/tasks')
 def submit(req:Input,authorization:str=Header()):
  if demo.role(authorization)!='patient':raise HTTPException(403,'PATIENT_REQUIRED')
  try:return demo.submit(req.text,allow_public_embedding=req.allow_public_embedding)
  except ValueError:raise HTTPException(422,'INPUT_TOO_LONG_OR_UNSUPPORTED')
 @app.get('/tasks/{key}')
 def status(key:str,authorization:str=Header()):
  if demo.role(authorization)!='patient':raise HTTPException(403,'PATIENT_REQUIRED')
  row=demo.task(key);return {'job_id':key,'state':row['state'],'result':json.loads(row['result']) if row['result'] else None}
 @app.post('/tasks/prepare')
 def prepare(req:Input,authorization:str=Header()):
  if demo.role(authorization)!='patient':raise HTTPException(403,'PATIENT_REQUIRED')
  try:return demo.submit(req.text,defer_to_agent=True,allow_public_embedding=req.allow_public_embedding)
  except ValueError:raise HTTPException(422,'INPUT_TOO_LONG_OR_UNSUPPORTED')
 @app.post('/control/tasks/{key}/dispatch')
 def control_dispatch(key:str,authorization:str=Header()):
  if demo.role(authorization)!='agent':raise HTTPException(403,'CONTROL_IDENTITY_REQUIRED')
  return demo.dispatch_authorized(key)
 @app.get('/control/tasks/{key}')
 def control_status(key:str,authorization:str=Header()):
  if demo.role(authorization)!='agent':raise HTTPException(403,'CONTROL_IDENTITY_REQUIRED')
  row=demo.task(key)
  model_id=OpaqueJob.model_validate_json(row['job']).model_id
  return {'job_id':key,'state':row['state'],'model_id':model_id,'algorithm_id':demo.adapters[demo.route(row)].profile.algorithm_id,'input_shape':[1,32],'production_registry':'UNAVAILABLE'}
 @app.post('/tasks/{key}/consent')
 def consent(key:str,req:Consent,authorization:str=Header()):
  if demo.role(authorization)!='patient':raise HTTPException(403,'PATIENT_REQUIRED')
  return demo.consent(key,req.recipient)
 @app.post('/tasks/{key}/reconcile')
 def reconcile(key:str,authorization:str=Header()):
  if demo.role(authorization)!='patient':raise HTTPException(403,'PATIENT_REQUIRED')
  return demo.reconcile(key)
 @app.post('/tasks/{key}/cancel')
 def cancel(key:str,authorization:str=Header()):
  if demo.role(authorization)!='patient':raise HTTPException(403,'PATIENT_REQUIRED')
  return demo.cancel(key)
 @app.delete('/consents/{ref}')
 def revoke(ref:str,authorization:str=Header()):
  if demo.role(authorization)!='patient':raise HTTPException(403,'PATIENT_REQUIRED')
  with demo.db() as db:db.execute('UPDATE consents SET enabled=0 WHERE id=?',(ref,))
  return {'state':'REVOKED'}
 @app.post('/shares/{ref}')
 def share(ref:str,authorization:str=Header()):
  role=demo.role(authorization)
  if role not in RECIPIENTS:raise HTTPException(403,'RECIPIENT_REQUIRED')
  with demo.db() as db:row=db.execute('SELECT * FROM consents WHERE id=?',(ref,)).fetchone()
  if not row or row['recipient']!=role:raise HTTPException(403,'CONSENT_REQUIRED')
  req=ShareRequest.model_validate_json(row['request']);context=TrustedRecipientContext(recipient_id=role,purpose=RECIPIENTS[role])
  try:return demo.gate.release(req,context).model_dump(mode='json')
  except PermissionError:raise HTTPException(403,'CONSENT_REQUIRED')
 @app.post('/shares/{ref}/acknowledge')
 def share_ack(ref:str,authorization:str=Header()):
  role=demo.role(authorization)
  if role not in RECIPIENTS:raise HTTPException(403,'RECIPIENT_REQUIRED')
  with demo.db() as db:row=db.execute('SELECT * FROM consents WHERE id=?',(ref,)).fetchone()
  if not row or row['recipient']!=role:raise HTTPException(403,'CONSENT_REQUIRED')
  req=ShareRequest.model_validate_json(row['request']);context=TrustedRecipientContext(recipient_id=role,purpose=RECIPIENTS[role])
  try:return demo.gate.acknowledge(req,context)
  except PermissionError:raise HTTPException(403,'CONSENT_REQUIRED')
  except ValueError as exc:raise HTTPException(409,str(exc))
 @app.get('/ledger/shares')
 def ledger_shares(authorization:str=Header()):
  if demo.role(authorization)!='patient':raise HTTPException(403,'PATIENT_REQUIRED')
  with demo.ledger.tx() as db:
   rows=db.execute('SELECT event_id,recipient,purpose,state,fields_json,created FROM patient_shares ORDER BY created DESC LIMIT 30').fetchall()
  return {'events':[{'event_id':r['event_id'],'recipient':r['recipient'],'purpose':r['purpose'],'state':r['state'],'fields':json.loads(r['fields_json']),'created':r['created']} for r in rows]}
 return app

if __name__=='__main__':
 import uvicorn,getpass
 p=argparse.ArgumentParser();p.add_argument('--private-root',required=True);p.add_argument('--candidate',choices=('rbt3-service-v4-d3','rbt3-service-v4-d2'));p.add_argument('--evidence');p.add_argument('--native-evidence');p.add_argument('--native-words',action='store_true');p.add_argument('--port',type=int,default=8503);p.add_argument('--catalogue');p.add_argument('--catalogue-sha256');a=p.parse_args()
 if 'MEDSHIELD_VM_USER' not in os.environ:os.environ['MEDSHIELD_VM_USER']=input('Ubuntu user: ').strip()
 if 'MEDSHIELD_VM_PASSWORD' not in os.environ:os.environ['MEDSHIELD_VM_PASSWORD']=getpass.getpass('Ubuntu password (not stored): ')
 bridge=None
 if a.catalogue:
  from orchestration.patient_fact_bridge import FrozenPatientFactBridge
  bridge=FrozenPatientFactBridge(json.loads(Path(a.catalogue).read_bytes()),snapshot_sha256=a.catalogue_sha256)
 repo=Path(__file__).resolve().parents[1];demo=Demo(a.private_root,repo,candidate=a.candidate,evidence=a.evidence,fact_bridge=bridge,native_evidence=a.native_evidence,use_native=a.native_words)
 uvicorn.run(create_app(demo,a.port),host='127.0.0.1',port=a.port,access_log=False)
