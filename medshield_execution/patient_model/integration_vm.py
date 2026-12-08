"""Synthetic end-to-end trusted input -> real VMware runner -> sharing gate test.
Does not enable the production registry or claim independent machine isolation.
"""
import os,sys,json,time,hashlib,secrets
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from tokenizers import Tokenizer
from orchestration.protected_input import ProtectedInputVault,InputBinding
from orchestration.algorithms import OpaqueJob
from orchestration.vmware_transport import VmwareBertTransport
from orchestration.classification_policy import ClassificationPolicy
from orchestration.patient_sharing import ShareRequest,TrustedRecipientContext
from orchestration.recipient_release import RecipientReleaseGate
from experiments.p0_http import load_core,DEFAULT_CORE
load_core(DEFAULT_CORE)
from hcpg import DisclosureLedger
private=Path(os.environ['MEDSHIELD_INTEGRATION_PRIVATE']).resolve();private.mkdir(parents=True,exist_ok=False)
progress=private/'progress.json'
def mark(state,**kw):progress.write_text(json.dumps({'state':state,'pid':os.getpid(),**kw},indent=2))
mark('PREPARING')
manifest=json.loads((ROOT/'config/patient_classification/model_manifest.v1.json').read_text())
model=ROOT.parent/'model_candidates/rbt3';tokenizer=Tokenizer.from_file(str(model/'tokenizer.json'))
assert hashlib.sha256((model/'tokenizer.json').read_bytes()).hexdigest()==manifest['files_sha256']['tokenizer.json']
job_id='job-'+secrets.token_hex(16);task_id='task-'+secrets.token_hex(16)
binding=InputBinding(principal='synthetic-patient-a',task_id=task_id,plan_sha256='a'*64,model_id=manifest['model_id'],tokenizer_sha256=manifest['files_sha256']['tokenizer.json'],snapshot='synthetic-snapshot-v1')
vault=ProtectedInputVault(private/'input-vault',lambda text:tokenizer.encode(text).ids)
prepared=vault.prepare('我想预约明天的门诊',binding,binding.principal)
job=OpaqueJob(task_id=task_id,plan_sha256=binding.plan_sha256,input_handle=prepared['input_handle'],trusted_gate_receipt='SYNTHETIC_INTEGRATION_ONLY',model_id=binding.model_id)
def resolve_parts(key,request):
 assert key==job_id and request==job
 return {party:vault.fetch(request.input_handle,binding,authenticated_party=party) for party in ('P1','P2')}
transport=VmwareBertTransport('D:/soft1/vmrun.exe','D:/VMs/Ubuntu 64 位.vmx',private/'runner',lambda:(os.environ['MEDSHIELD_VM_USER'],os.environ['MEDSHIELD_VM_PASSWORD']),resolve_parts,algorithm_id='bumblebee_baseline',version='rbt3-original-v1',head_sha256=manifest['files_sha256']['linear_head_v1.npz'])
mark('DISPATCHING',job_id=job_id,task_id=task_id)
r=transport.start(job_id,job);deadline=time.monotonic()+1850
while r['state'] in ('RUNNING','EXECUTION_UNCERTAIN') and time.monotonic()<deadline:
 mark('RUNNING',job_id=job_id,receipt_state=r['state']);time.sleep(5);r=transport.status(job_id)
if r['state']!='COMPLETED':mark('FAILED',receipt=r);raise RuntimeError('REAL_RUN_NOT_COMPLETED')
local,_=transport._paths(job_id);raw=json.loads((local/'private_result.json').read_text())
policy=ClassificationPolicy(binding.model_id,manifest['files_sha256']['linear_head_v1.npz'],manifest['threshold'])
category=policy.classify(raw['spu_logits'][0],model_id=binding.model_id,weights_sha256=manifest['files_sha256']['linear_head_v1.npz'])
ledger=DisclosureLedger(private/'disclosure.sqlite');consent=[True]
request=ShareRequest(request_id='share-'+secrets.token_hex(16),patient_pseudonym='patient-'+secrets.token_hex(16),recipient_id='synthetic-registration',purpose='registration',authorization_ref='synthetic-consent-ref-1',session_id='session-1',task_id=task_id,result_reference=r['result_reference'],dataset_snapshot=binding.snapshot,fields=('service_category',))
def authorize(req,ctx):return consent[0] and req==request and ctx.recipient_id==request.recipient_id
def resolve(req):
 assert req.task_id==task_id and req.result_reference==r['result_reference']
 return {'service_category':category['service_category']}
gate=RecipientReleaseGate(ledger,authorize=authorize,resolve=resolve,check=lambda req,values,history:'REVIEW' if values['service_category']=='human_review' else 'ALLOW')
context=TrustedRecipientContext(recipient_id=request.recipient_id,purpose=request.purpose)
result=gate.release(request,context);consent[0]=False
try:gate.release(request,context)
except PermissionError:revocation=True
else:revocation=False
report={'real_engine_receipt':r,'patient_result':category,'sharing_outcome':result.model_dump(mode='json'),'revoked_replay_blocked':revocation,'input_handle_only_in_job':True,'job_id_distinct_from_task_id':job_id!=task_id,'test_scope':'SYNTHETIC_TRUSTED_HOST_INTEGRATION','production_registry_enabled':False,'network_boundary_verified':False}
(private/'report.json').write_text(json.dumps(report,indent=2));mark('COMPLETED',job_id=job_id)
print('Integration completed; report in private directory; production registry unchanged')
