"""Five preselected heldout vectors, one per label; no adaptive cherry-picking."""
import argparse,json,os,hashlib,secrets,time
from pathlib import Path
from tokenizers import Tokenizer
from orchestration.local_demo_adapters import local_demo_adapters
from orchestration.protected_input import ProtectedInputVault,InputBinding
from orchestration.algorithms import OpaqueJob

def main():
 p=argparse.ArgumentParser();p.add_argument('--private-root',required=True);p.add_argument('--output',required=True);p.add_argument('--resume',action='store_true');a=p.parse_args();root=Path(a.private_root).resolve();root.mkdir(parents=True,exist_ok=a.resume);repo=Path(__file__).resolve().parents[1]
 m=json.loads((repo/'config/patient_classification/model_manifest.v1.json').read_text());data=[json.loads(x) for x in (repo/'patient_model/data/service_requests_v1.jsonl').read_text().splitlines()];chosen=[next(r for r in data if r['split']=='heldout' and r['label']==label) for label in m['labels']]
 spec={'selection':'first heldout row for each frozen label, before real evaluation','ids':[r['id'] for r in chosen],'labels':m['labels'],'threshold':m['threshold'],'shape':[1,32],'max_error':.05,'model_id':m['model_id'],'acceptance_policy':'logit_and_abstention_guard_v2'}
 if a.resume:assert json.loads((root/'frozen_spec.json').read_text())==spec
 else:(root/'frozen_spec.json').write_text(json.dumps(spec,indent=2))
 tokenizer=Tokenizer.from_file(str(repo.parent/'model_candidates/rbt3/tokenizer.json'));vault=ProtectedInputVault(root/'inputs',lambda text:tokenizer.encode(text).ids);bound={};records=json.loads(Path(a.output).read_text())['records'] if a.resume else []
 def parts(key,job):
  b,expected=bound[key];assert job==expected
  return {p:vault.fetch(job.input_handle,b,authenticated_party=p) for p in ('P1','P2')}
 adapter=local_demo_adapters(root,m,lambda:(os.environ['MEDSHIELD_VM_USER'],os.environ['MEDSHIELD_VM_PASSWORD']),parts)[0]
 for index,row in enumerate(chosen):
  if index<len(records):continue
  key='job-'+secrets.token_hex(16);b=InputBinding(principal='synthetic-vectors',task_id='task-'+secrets.token_hex(16),plan_sha256=hashlib.sha256(json.dumps(spec,sort_keys=True).encode()).hexdigest(),model_id=m['model_id'],tokenizer_sha256=m['files_sha256']['tokenizer.json'],snapshot='synthetic-vectors-v1');v=vault.prepare(row['text'],b,b.principal,ttl=3600);job=OpaqueJob(task_id=b.task_id,plan_sha256=b.plan_sha256,input_handle=v['input_handle'],trusted_gate_receipt='SYNTHETIC_VECTOR_VALIDATION',model_id=b.model_id);bound[key]=(b,job)
  (root/'progress.json').write_text(json.dumps({'state':'RUNNING','pid':os.getpid(),'index':index,'job_id':key,'completed':len(records)}));r=adapter.submit_bound(key,job);deadline=time.monotonic()+1850
  while r['state'] in ('RUNNING','EXECUTION_UNCERTAIN') and time.monotonic()<deadline:time.sleep(5);r=adapter.status(key)
  local,_=adapter.transport._paths(key);raw=json.loads((local/'private_result.json').read_text()) if (local/'private_result.json').exists() else None
  records.append({'sample_id':row['id'],'ground_truth':row['label'],'receipt':r,'numeric_result':raw});Path(a.output).write_text(json.dumps({'scope':'REAL_ORIGINAL_FIVE_FROZEN_LABEL_VECTORS','spec':spec,'records':records,'all_passed':len(records)==5 and all(x['receipt']['state']=='COMPLETED' for x in records)},indent=2))
 good=len(records)==5 and all(x['receipt']['state']=='COMPLETED' for x in records);(root/'progress.json').write_text(json.dumps({'state':'COMPLETED' if good else 'FAILED','pid':os.getpid(),'completed':len(records)}));print('Five-vector evaluation finished; inspect actual pass/failure report.')

if __name__=='__main__':main()
