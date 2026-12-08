"""Real loopback HTTP acceptance. Tokens stay in memory; outputs are redacted."""
import argparse,json,time,os,sqlite3
from pathlib import Path
import httpx

def main():
 p=argparse.ArgumentParser();p.add_argument('--private-root',required=True);p.add_argument('--output',required=True);a=p.parse_args()
 root=Path(a.private_root);tokens=json.loads((root/'access_PRIVATE.json').read_text());out=Path(a.output)
 progress=root/'http_verification_progress.json'
 def mark(**kw):progress.write_text(json.dumps({'pid':os.getpid(),**kw},indent=2))
 def request(method,path,role='patient',**kw):
  return httpx.request(method,'http://127.0.0.1:8503'+path,headers={'Authorization':'Bearer '+tokens[role]},timeout=90,trust_env=False,**kw)
 health=httpx.get('http://127.0.0.1:8503/health',trust_env=False).json();assert health['mode']=='SYNTHETIC_LOCAL_DEMO'
 text='我想预约明天的门诊'
 r=request('POST','/tasks',json={'text':text,'synthetic':True});r.raise_for_status();key=r.json()['job_id'];mark(state='RUNNING',job_id=key)
 busy=request('POST','/tasks',json={'text':text,'synthetic':True});assert busy.status_code==409
 assert request('GET','/tasks/'+key,role='doctor').status_code==403
 control=request('GET','/control/tasks/'+key,role='agent');assert control.status_code==200
 assert set(control.json())=={'job_id','state','model_id','algorithm_id','input_shape','production_registry'}
 assert request('GET','/tasks/'+key,role='agent').status_code==403
 deadline=time.monotonic()+1900
 while time.monotonic()<deadline:
  r=request('GET','/tasks/'+key);r.raise_for_status();v=r.json()
  if v['state'] in ('COMPLETED','FAILED','CANCELLED'):break
  if v['state']=='EXECUTION_UNCERTAIN':request('POST','/tasks/'+key+'/reconcile')
  time.sleep(5)
 assert v['state']=='COMPLETED',v['state']
 assert v['result']['service_category']=='appointment' and not v['result']['external_release_authorized']
 r=request('POST','/tasks/'+key+'/consent',json={'recipient':'registration','confirmed':True});r.raise_for_status();ref=r.json()['consent_reference']
 wrong=request('POST','/shares/'+ref,role='doctor');assert wrong.status_code==403
 delivered=request('POST','/shares/'+ref,role='registration');delivered.raise_for_status();d=delivered.json()
 assert d['payload']=={'service_category':'appointment'} and text not in delivered.text
 replay=request('POST','/shares/'+ref,role='registration');assert replay.json()['event_id']==d['event_id']
 assert request('DELETE','/consents/'+ref).status_code==200
 assert request('POST','/shares/'+ref,role='registration').status_code==403
 # Check this service's public logs, never include token or raw text in evidence.
 logs=list(root.glob('*stdout.log'))+list(root.glob('*stderr.log'))
 log_bytes=b''.join(x.read_bytes() for x in logs if x.exists())
 clean=text.encode() not in log_bytes and all(t.encode() not in log_bytes for t in tokens.values())
 assert clean
 adapter_file='adapter-exp8.sqlite' if health.get('numerical_profile')=='accurate_exp8' else 'adapter.sqlite'
 with sqlite3.connect(root/adapter_file) as db:
  receipt=json.loads(db.execute('SELECT receipt FROM adapter_jobs WHERE job_id=?',(key,)).fetchone()[0]);assert receipt['state']=='COMPLETED'
 report={'scope':'REAL_SYNTHETIC_HTTP_ACCEPTANCE','numerical_profile':health.get('numerical_profile','upstream4'),'algorithm_version':receipt['algorithm_version'],'job_id':key,'result':v['result'],'durable_adapter_persisted':True,'agent_only_public_metadata':True,'concurrent_submit_blocked':True,'recipient_cannot_read_patient_result':True,'wrong_recipient_blocked':True,'authorized_category_delivered':True,'replay_same_event':True,'revoked_replay_blocked':True,'service_logs_no_text_or_tokens':clean,'browser_network_capture':False,'production_registry':'UNAVAILABLE'}
 out.write_text(json.dumps(report,indent=2));mark(state='COMPLETED',job_id=key)
 print('Real HTTP acceptance passed; redacted report saved.')

if __name__=='__main__':main()

