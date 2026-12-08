"""TEST_ONLY policy: real worker is stopped at a short startup deadline.
This does not claim a full inference exceeded its ordinary 1800s deadline.
"""
import argparse,json,os,secrets,time
from pathlib import Path
from tokenizers import Tokenizer
from orchestration.algorithms import OpaqueJob
from orchestration.protected_input import ProtectedInputVault,InputBinding
from orchestration.vmware_transport import VmwareBertTransport

class StartupTimeoutTransport(VmwareBertTransport):
 def _command(self,operation,*args,timeout=45):
  if operation=='runProgramInGuest' and '-noWait' in args:
   args=list(args);where=args.index('/usr/bin/env')+1;args[where:where]=['BB_TEST_ONLY=1','BB_TEST_TIMEOUT_SECONDS=1']
  return super()._command(operation,*args,timeout=timeout)

def main():
 p=argparse.ArgumentParser();p.add_argument('--private-root',required=True);p.add_argument('--output',required=True);a=p.parse_args();root=Path(a.private_root).resolve();root.mkdir(parents=True,exist_ok=False);repo=Path(__file__).resolve().parents[1]
 m=json.loads((repo/'config/patient_classification/model_manifest.v1.json').read_text());t=Tokenizer.from_file(str(repo.parent/'model_candidates/rbt3/tokenizer.json'));vault=ProtectedInputVault(root/'input',lambda s:t.encode(s).ids);key='job-'+secrets.token_hex(16)
 b=InputBinding(principal='synthetic-timeout',task_id='task-'+secrets.token_hex(16),plan_sha256='f'*64,model_id=m['model_id'],tokenizer_sha256=m['files_sha256']['tokenizer.json'],snapshot='synthetic-timeout-v1');v=vault.prepare('我想预约明天的门诊',b,b.principal);job=OpaqueJob(task_id=b.task_id,plan_sha256=b.plan_sha256,input_handle=v['input_handle'],trusted_gate_receipt='TEST_ONLY_STARTUP_TIMEOUT',model_id=b.model_id)
 def parts(k,j):
  assert k==key and j==job
  return {p:vault.fetch(j.input_handle,b,authenticated_party=p) for p in ('P1','P2')}
 tr=StartupTimeoutTransport('D:/soft1/vmrun.exe','D:/VMs/Ubuntu 64 位.vmx',root/'runner',lambda:(os.environ['MEDSHIELD_VM_USER'],os.environ['MEDSHIELD_VM_PASSWORD']),parts,algorithm_id='bumblebee_baseline',version='rbt3-original-v1',head_sha256=m['files_sha256']['linear_head_v1.npz'])
 (root/'progress.json').write_text(json.dumps({'state':'RUNNING','pid':os.getpid(),'job_id':key}));r=tr.start(key,job);deadline=time.monotonic()+60
 while r['state'] in ('RUNNING','EXECUTION_UNCERTAIN') and time.monotonic()<deadline:time.sleep(1);r=tr.status(key)
 assert r['state']=='FAILED' and r['result_reference'] is None
 local,remote=tr._paths(key);status=json.loads((local/'status.json').read_text());assert status['state']=='TIMEOUT' and status['test_timeout_override'] is True
 tr._command('runProgramInGuest','/home/lee/miniconda3/bin/python','/home/lee/inspect_cancel.py',remote)
 tr._command('copyFileFromGuestToHost',remote+'/cancel_inspection.json',local/'inspection.json');inspection=json.loads((local/'inspection.json').read_text());assert not [x for x in inspection['group_members'] if x['state']!='Z']
 again=tr.start(key,job);assert again['state']=='FAILED' and again['result_reference'] is None
 report={'scope':'TEST_ONLY_POLICY_REAL_WORKER_STARTUP_TIMEOUT','job_id':key,'actual_vm_worker_started':True,'test_deadline_seconds':1,'ordinary_deadline_seconds':1800,'supervisor_state':status,'live_group_members_after_cleanup':0,'no_result_reference':True,'same_job_retry_did_not_restart':True,'limitations':['Tests a real startup timeout, not a full inference running for 1800 seconds.']}
 Path(a.output).write_text(json.dumps(report,indent=2));(root/'progress.json').write_text(json.dumps({'state':'COMPLETED','pid':os.getpid(),'job_id':key}));print('Real worker startup-timeout test passed; no result released.')

if __name__=='__main__':main()
