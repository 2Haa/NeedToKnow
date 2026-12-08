"""Real restart/cancel exercise; restart the dedicated demo between phases."""
import argparse,json,time,hashlib
from pathlib import Path
import httpx

p=argparse.ArgumentParser();p.add_argument('phase',choices=['start','finish']);p.add_argument('--private-root',required=True);p.add_argument('--output',required=True);a=p.parse_args()
root=Path(a.private_root);tokens=json.loads((root/'access_PRIVATE.json').read_text());statefile=root/'recovery_verification.json'
def call(method,path,**kw):return httpx.request(method,'http://127.0.0.1:8503'+path,headers={'Authorization':'Bearer '+tokens['patient']},trust_env=False,timeout=90,**kw)
if a.phase=='start':
 health=httpx.get('http://127.0.0.1:8503/health',trust_env=False).json()
 runner='runner-exp8' if health.get('numerical_profile')=='accurate_exp8' else 'runner'
 r=call('POST','/tasks',json={'text':'我想预约明天的门诊','synthetic':True});r.raise_for_status();key=r.json()['job_id']
 statefile.write_text(json.dumps({'job_id':key,'runner':runner,'state':'WAITING_FOR_BOUND_WORKER'}))
 for _ in range(45):
  s=root/runner/hashlib.sha256(key.encode()).hexdigest()/'status.json'
  try:
   if s.exists() and json.loads(s.read_text()).get('pid'):break
  except (json.JSONDecodeError,PermissionError):pass
  time.sleep(1)
 else:raise RuntimeError('WORKER_NOT_OBSERVED')
 statefile.write_text(json.dumps({'job_id':key,'runner':runner,'state':'READY_FOR_DEDICATED_SERVICE_RESTART'}))
 print('Bound VM worker observed; ready for dedicated service restart.')
else:
 progress=json.loads(statefile.read_text());key=progress['job_id'];runner=progress.get('runner','runner');r=call('GET','/tasks/'+key);r.raise_for_status();initial=r.json()['state'];assert initial=='EXECUTION_UNCERTAIN',initial
 busy=call('POST','/tasks',json={'text':'我想预约明天的门诊','synthetic':True});assert busy.status_code==409
 reconcile=call('POST','/tasks/'+key+'/reconcile');reconcile.raise_for_status();assert reconcile.json()['state']=='RUNNING'
 cancel=call('POST','/tasks/'+key+'/cancel');cancel.raise_for_status();assert cancel.json()['state']=='CANCELLED'
 time.sleep(3);r=call('GET','/tasks/'+key);assert r.json()['state']=='CANCELLED' and r.json()['result'] is None
 assert call('POST','/tasks/'+key+'/consent',json={'recipient':'registration','confirmed':True}).status_code==409
 repeated=call('POST','/tasks/'+key+'/cancel');assert repeated.json()['state']=='CANCELLED'
 local=root/runner/hashlib.sha256(key.encode()).hexdigest();ack=json.loads((local/'cancel_ack.json').read_text());assert ack=={'state':'CANCELLED','job_id':key}
 report={'scope':'REAL_VM_RESTART_AND_CONFIRMED_CANCEL','job_id':key,'restart_state':initial,'uncertain_capacity_retained':True,'status_reconciled_without_resubmit':True,'guest_process_identity_verified':True,'guest_group_cancel_ack':ack,'no_result_on_cancel':True,'share_after_cancel_blocked':True,'repeat_cancel_idempotent':True}
 Path(a.output).write_text(json.dumps(report,indent=2));statefile.write_text(json.dumps({'state':'COMPLETED','job_id':key}));print('Real restart/cancel acceptance passed.')
