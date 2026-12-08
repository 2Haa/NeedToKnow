"""Real Original/Lite durable adapters, sequential synthetic acceptance only."""
import argparse,hashlib,json,os,secrets,time
from pathlib import Path
from tokenizers import Tokenizer
from orchestration.algorithms import OpaqueJob
from orchestration.local_demo_adapters import local_demo_adapters
from orchestration.protected_input import ProtectedInputVault,InputBinding
from orchestration.classification_policy import ClassificationPolicy

def main():
 p=argparse.ArgumentParser();p.add_argument('--private-root',required=True);p.add_argument('--output',required=True);a=p.parse_args()
 root=Path(a.private_root).resolve();root.mkdir(parents=True,exist_ok=False);repo=Path(__file__).resolve().parents[1]
 m=json.loads((repo/'config/patient_classification/model_manifest.v1.json').read_text());tokenizer=Tokenizer.from_file(str(repo.parent/'model_candidates/rbt3/tokenizer.json'));vault=ProtectedInputVault(root/'input-vault',lambda t:tokenizer.encode(t).ids)
 bound={};records=[]
 def parts(key,job):
  binding,expected=bound[key];assert job==expected
  return {party:vault.fetch(job.input_handle,binding,authenticated_party=party) for party in ('P1','P2')}
 creds=lambda:(os.environ['MEDSHIELD_VM_USER'],os.environ['MEDSHIELD_VM_PASSWORD'])
 policy=ClassificationPolicy(m['model_id'],m['files_sha256']['linear_head_v1.npz'],m['threshold'])
 for index in range(2):
  adapter=local_demo_adapters(root,m,creds,parts)[index];key='job-'+secrets.token_hex(16);task='task-'+secrets.token_hex(16)
  b=InputBinding(principal='synthetic-patient',task_id=task,plan_sha256='e'*64,model_id=m['model_id'],tokenizer_sha256=m['files_sha256']['tokenizer.json'],snapshot='synthetic-pair-v1')
  prepared=vault.prepare('我想预约明天的门诊',b,b.principal,ttl=3600);job=OpaqueJob(task_id=task,plan_sha256=b.plan_sha256,input_handle=prepared['input_handle'],trusted_gate_receipt='SYNTHETIC_PAIR_ONLY',model_id=b.model_id);bound[key]=(b,job)
  (root/'progress.json').write_text(json.dumps({'state':'RUNNING','pid':os.getpid(),'job_id':key,'engine':adapter.profile.algorithm_id,'completed':len(records)}))
  receipt=adapter.submit_bound(key,job)
  # New adapter object opens the same persistent job; submit does not run again.
  adapter=local_demo_adapters(root,m,creds,parts)[index];assert adapter.submit_bound(key,job)==receipt
  try:adapter.submit_bound(key,job.model_copy(update={'input_handle':'forged-handle'}))
  except ValueError:pass
  else:raise AssertionError('IDEMPOTENCY_CONFLICT_NOT_REJECTED')
  deadline=time.monotonic()+1850
  while receipt['state'] in ('RUNNING','EXECUTION_UNCERTAIN') and time.monotonic()<deadline:
   time.sleep(5);receipt=adapter.status(key)
  assert receipt['state']=='COMPLETED',receipt['state'];local,_=adapter.transport._paths(key);raw=json.loads((local/'private_result.json').read_text());result=policy.classify(raw['spu_logits'][0],model_id=m['model_id'],weights_sha256=m['files_sha256']['linear_head_v1.npz']);assert result['service_category']=='appointment'
  records.append({'receipt':receipt,'patient_result':result,'max_abs_error':raw['max_abs_error'],'label_equal':raw['label_equal'],'restart_idempotency_passed':True,'changed_binding_rejected':True,'job_id_distinct_from_task_id':key!=task})
  Path(a.output).write_text(json.dumps({'scope':'REAL_DURABLE_PAIR_SYNTHETIC_ONLY','records':records,'production_registry':'UNAVAILABLE'},indent=2))
 (root/'progress.json').write_text(json.dumps({'state':'COMPLETED','pid':os.getpid(),'completed':len(records)}));print('Both real durable adapters passed; no production qualification claimed.')

if __name__=='__main__':main()
