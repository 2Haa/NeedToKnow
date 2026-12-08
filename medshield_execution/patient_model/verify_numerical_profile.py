"""Candidate numerical profile experiment; never changes the default registry."""
import argparse,hashlib,json,os,secrets,time
from pathlib import Path
from tokenizers import Tokenizer
from orchestration.algorithms import OpaqueJob
from orchestration.protected_input import ProtectedInputVault,InputBinding
from orchestration.vmware_transport import VmwareBertTransport

def main():
 p=argparse.ArgumentParser();p.add_argument('--private-root',required=True);p.add_argument('--output',required=True);p.add_argument('--selection',choices=['failing_lab','original_five','new_five'],required=True);p.add_argument('--engine',choices=['original','lite','both'],default='original');a=p.parse_args();root=Path(a.private_root).resolve();root.mkdir(parents=True,exist_ok=False);repo=Path(__file__).resolve().parents[1]
 m=json.loads((repo/'config/patient_classification/model_manifest.v1.json').read_text());rows=[json.loads(x) for x in (repo/'patient_model/data/service_requests_v1.jsonl').read_text(encoding='utf-8').splitlines()]
 chosen=[]
 for label in (['lab_report'] if a.selection=='failing_lab' else m['labels']):
  candidates=[r for r in rows if r['split']=='heldout' and r['label']==label];chosen.append(candidates[-4] if a.selection=='new_five' else candidates[0])
 engines=['original','lite'] if a.engine=='both' else [a.engine]
 cases=[(row,engine) for row in chosen for engine in engines]
 spec={'selection':a.selection,'ids':[r['id'] for r in chosen],'order':[{'id':r['id'],'engine':e} for r,e in cases],'numerical_profile':'accurate_exp8','fxp_exp_iters':8,'engine':a.engine,'protocol':'CHEETAH','field':'FM64','fxp_fraction_bits':16,'iequal_bits':16,'threshold':m['threshold'],'max_error':.05,'model_id':m['model_id'],'acceptance_policy':'logit_and_abstention_guard_v2','scope':'CANDIDATE_NUMERICAL_VALIDATION_NOT_MODEL_GENERALIZATION'}
 (root/'frozen_spec.json').write_text(json.dumps(spec,indent=2));t=Tokenizer.from_file(str(repo.parent/'model_candidates/rbt3/tokenizer.json'));vault=ProtectedInputVault(root/'input',lambda s:t.encode(s).ids);bound={};records=[]
 def parts(key,job):
  b,expected=bound[key];assert job==expected
  return {p:vault.fetch(job.input_handle,b,authenticated_party=p) for p in ('P1','P2')}
 transports={engine:VmwareBertTransport('D:/soft1/vmrun.exe','D:/VMs/Ubuntu 64 位.vmx',root/(engine+'-runner'),lambda:(os.environ['MEDSHIELD_VM_USER'],os.environ['MEDSHIELD_VM_PASSWORD']),parts,algorithm_id='bumblebee_baseline' if engine=='original' else 'bumblebee_lightweight',version=f'rbt3-{engine}-exp8-v1',head_sha256=m['files_sha256']['linear_head_v1.npz'],numerical_profile='accurate_exp8') for engine in engines}
 for index,(row,engine) in enumerate(cases):
  tr=transports[engine]
  key='job-'+secrets.token_hex(16);b=InputBinding(principal='synthetic-candidate',task_id='task-'+secrets.token_hex(16),plan_sha256=hashlib.sha256(json.dumps(spec,sort_keys=True).encode()).hexdigest(),model_id=m['model_id'],tokenizer_sha256=m['files_sha256']['tokenizer.json'],snapshot='synthetic-numerics-v1');prepared=vault.prepare(row['text'],b,b.principal,ttl=3600);job=OpaqueJob(task_id=b.task_id,plan_sha256=b.plan_sha256,input_handle=prepared['input_handle'],trusted_gate_receipt='CANDIDATE_NUMERICAL_VALIDATION',model_id=b.model_id);bound[key]=(b,job)
  (root/'progress.json').write_text(json.dumps({'state':'RUNNING','pid':os.getpid(),'index':index,'engine':engine,'job_id':key,'completed':len(records)}));r=tr.start(key,job);deadline=time.monotonic()+1850
  while r['state'] in ('RUNNING','EXECUTION_UNCERTAIN') and time.monotonic()<deadline:time.sleep(5);r=tr.status(key)
  local,_=tr._paths(key);raw=json.loads((local/'private_result.json').read_text()) if (local/'private_result.json').exists() else None
  records.append({'sample_id':row['id'],'engine':engine,'ground_truth':row['label'],'receipt':r,'numeric_result':raw});Path(a.output).write_text(json.dumps({'spec':spec,'records':records,'all_passed':len(records)==len(cases) and all(x['receipt']['state']=='COMPLETED' for x in records)},indent=2))
 good=len(records)==len(cases) and all(x['receipt']['state']=='COMPLETED' for x in records);(root/'progress.json').write_text(json.dumps({'state':'COMPLETED' if good else 'FAILED','pid':os.getpid(),'completed':len(records)}));print('Candidate numerical profile experiment finished; inspect unchanged-threshold results.')

if __name__=='__main__':main()
