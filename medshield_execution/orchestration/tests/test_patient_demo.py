"""TEST_ONLY HTTP/lifecycle checks; no fake transport is registered as real."""
import json
from pathlib import Path
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from patient_model.patient_demo import Demo,create_app

@pytest.fixture
def demo(tmp_path,monkeypatch):
 d=Demo(tmp_path/'private',Path(__file__).resolve().parents[2])
 monkeypatch.setattr(d.pool,'submit',lambda *args:None)
 yield d
 d.pool.shutdown(wait=False)

def client(d):return TestClient(create_app(d),base_url='http://127.0.0.1:8503')
def auth(d,role='patient'):return {'Authorization':'Bearer '+d.tokens[role]}

def test_auth_and_validation_do_not_echo_private_text(demo):
 c=client(demo);secret='SYNTHETIC_SENTINEL_NOT_FOR_LOGS'
 assert c.get('/').status_code==200
 assert c.get('/health',headers={'Host':'evil.example'}).status_code==400
 for headers in ({},auth(demo,'doctor')):
  r=c.post('/tasks',json={'text':secret,'synthetic':True},headers=headers)
  assert r.status_code in (403,422) and secret not in r.text
 for body in ({'text':secret,'synthetic':False},{'text':secret,'synthetic':True,'recipient':'doctor'},{'text':secret*100,'synthetic':True}):
  r=c.post('/tasks',json=body,headers=auth(demo));assert r.status_code==422 and secret not in r.text
 assert c.get('/').headers['cache-control']=='no-store'

def test_uncertain_task_keeps_capacity_after_restart(demo,monkeypatch):
 job=demo.submit('我想预约明天的门诊')['job_id']
 # TEST_ONLY: worker has not started. Simulate a host restart after persistence.
 demo.slot.release()
 with demo.db() as db:db.execute("UPDATE tasks SET state='EXECUTION_UNCERTAIN' WHERE id=?",(job,))
 with pytest.raises(HTTPException) as err:demo.submit('我要查询报告')
 assert err.value.detail=='RECONCILIATION_REQUIRED'
 monkeypatch.setattr(demo.adapter,'status',lambda key:{'job_id':key,'state':'RUNNING'})
 assert demo.reconcile(job)['state']=='RUNNING'
 with pytest.raises(HTTPException):demo.submit('我要查询报告')

def test_cancel_must_be_acknowledged_and_terminal_is_monotonic(demo,monkeypatch):
 key=demo.submit('我想预约明天的门诊')['job_id'];demo.slot.release()
 monkeypatch.setattr(demo.adapter,'cancel',lambda key:(_ for _ in ()).throw(RuntimeError('disconnected')))
 with pytest.raises(HTTPException) as err:demo.cancel(key)
 assert err.value.detail=='CANCELLATION_UNCONFIRMED' and demo.task(key)['state']=='QUEUED'
 monkeypatch.setattr(demo.adapter,'cancel',lambda key:{'job_id':key,'state':'CANCELLED'})
 assert demo.cancel(key)['state']=='CANCELLED'
 demo.record(key,{'job_id':key,'state':'RUNNING'})
 assert demo.task(key)['state']=='CANCELLED'

def test_sharing_requires_correct_recipient_and_current_consent(demo):
 key=demo.submit('我想预约明天的门诊')['job_id'];demo.slot.release()
 # Explicit TEST_ONLY result for HTTP policy assertions, not an inference claim.
 with demo.db() as db:db.execute("UPDATE tasks SET state='COMPLETED',result=?,receipt=? WHERE id=?",(json.dumps({'service_category':'appointment'}),json.dumps({'result_reference':'TEST_ONLY_RESULT'}),key))
 c=client(demo)
 ref=c.post('/tasks/'+key+'/consent',json={'recipient':'registration','confirmed':True},headers=auth(demo)).json()['consent_reference']
 assert c.post('/shares/'+ref,headers=auth(demo,'doctor')).status_code==403
 assert c.post('/shares/'+ref,headers=auth(demo)).status_code==403
 shared=c.post('/shares/'+ref,headers=auth(demo,'registration')).json()
 assert shared['payload']=={'service_category':'appointment'}
 assert c.post('/shares/'+ref,headers=auth(demo,'registration')).json()['event_id']==shared['event_id']
 assert c.delete('/consents/'+ref,headers=auth(demo)).status_code==200
 assert c.post('/shares/'+ref,headers=auth(demo,'registration')).status_code==403
 with demo.ledger.tx() as db:assert db.execute('SELECT COUNT(*) FROM patient_shares').fetchone()[0]==1

def test_agent_only_reads_public_control_metadata(demo):
 key=demo.submit('我想预约明天的门诊')['job_id'];demo.slot.release();c=client(demo)
 r=c.get('/control/tasks/'+key,headers=auth(demo,'agent'));assert r.status_code==200
 assert set(r.json())=={'job_id','state','model_id','algorithm_id','input_shape','production_registry'}
 assert c.get('/tasks/'+key,headers=auth(demo,'agent')).status_code==403
 assert c.get('/control/tasks/'+key,headers=auth(demo)).status_code==403
 assert c.post('/tasks',json={'text':'合成句子','synthetic':True},headers=auth(demo,'agent')).status_code==403

def test_profile_switch_reconciles_old_job_with_original_adapter(demo,monkeypatch):
 key=demo.submit('我想预约明天的门诊')['job_id'];demo.slot.release()
 old_profile=demo.task(key)['numerical_profile']
 with demo.db() as db:db.execute("UPDATE tasks SET state='EXECUTION_UNCERTAIN' WHERE id=?",(key,))
 other='accurate_exp8' if old_profile=='upstream4' else 'upstream4'
 demo.numerical_profile=other;demo.adapter=demo.adapters[other]
 calls=[]
 monkeypatch.setattr(demo.adapters[old_profile],'status',lambda run:(calls.append(run) or {'job_id':run,'state':'RUNNING'}))
 monkeypatch.setattr(demo.adapter,'status',lambda run:pytest.fail('Old job must not change numerical profile'))
 assert demo.reconcile(key)['state']=='RUNNING'
 assert calls==[key]

def test_schema_upgrade_preserves_old_tasks_and_defaults_profile(tmp_path):
 import sqlite3
 root=tmp_path/'legacy';root.mkdir()
 with sqlite3.connect(root/'tasks.sqlite') as db:
  db.execute('CREATE TABLE tasks(id TEXT PRIMARY KEY,task_id TEXT,binding TEXT,job TEXT,state TEXT,result TEXT,receipt TEXT)')
  db.execute("INSERT INTO tasks VALUES('old-job','old-task','{}','{}','CANCELLED',NULL,NULL)")
 d=Demo(root,Path(__file__).resolve().parents[2])
 try:
  assert d.task('old-job')['numerical_profile']=='upstream4'
  assert d.task('old-job')['state']=='CANCELLED'
  assert d.cancel('old-job')=={'state':'CANCELLED'}
 finally:d.pool.shutdown(wait=False)

def test_public_dispatch_requires_patient_grant_and_starts_once(demo,monkeypatch):
 c=client(demo);calls=[];monkeypatch.setattr(demo.pool,'submit',lambda fn,k,j:calls.append(k))
 prepared=c.post('/tasks/prepare',headers=auth(demo),json={'synthetic':True,'text':'我想查报告'}).json()
 key=prepared['job_id'];url='/control/tasks/'+key+'/dispatch'
 assert prepared['state']=='AUTHORIZED' and not calls
 assert c.post(url,headers=auth(demo,'doctor')).status_code==403
 assert c.post(url,headers=auth(demo,'agent')).json()=={'job_id':key,'state':'QUEUED'}
 assert c.post(url,headers=auth(demo,'agent')).status_code==409
 demo.slot.release()  # TEST_ONLY worker stub never finishes the job.
 assert c.post(url,headers=auth(demo,'agent')).json()['state']=='QUEUED'
 assert calls==[key]

@pytest.mark.parametrize('case',['expired','cancelled','mismatched','missing'])
def test_dispatch_negative_grants_never_run(demo,monkeypatch,case):
 calls=[];monkeypatch.setattr(demo.pool,'submit',lambda *args:calls.append(1));key=demo.submit('查报告',defer_to_agent=True)['job_id']
 with demo.db() as db:
  if case=='expired':db.execute('UPDATE dispatch_grants SET expires=0')
  if case=='mismatched':db.execute("UPDATE dispatch_grants SET job_sha256='invalid'")
  if case=='missing':db.execute('DELETE FROM dispatch_grants')
 if case=='cancelled':assert demo.cancel(key)['state']=='CANCELLED'
 r=client(demo).post('/control/tasks/'+key+'/dispatch',headers=auth(demo,'agent'))
 assert r.status_code==(200 if case=='cancelled' else 403) and not calls

def test_finals_ui_assets_and_classic_fallback(demo):
 c=client(demo)
 home=c.get('/');assert home.status_code==200 and 'NeedToKnow' in home.text and './assets/tailwindcss.js' in home.text
 classic=c.get('/classic');assert classic.status_code==200 and '患者可信输入端' in classic.text
 assert c.get('/assets/tailwindcss.js').status_code==200
 assert c.get('/assets/echarts.min.js').status_code==200
 assert c.get('/assets/nonexistent.js').status_code==404

def test_acknowledge_ledger_and_per_job_embedding_fail_closed(demo):
 c=client(demo)
 assert c.post('/tasks/prepare',headers=auth(demo),json={'text':'我想查报告','synthetic':True,'allow_public_embedding':True}).status_code==422
 prep=c.post('/tasks/prepare',headers=auth(demo),json={'text':'我想查报告','synthetic':True,'allow_public_embedding':False})
 assert prep.status_code==200 and demo.task(prep.json()['job_id'])['word_profile']=='token_ids'
 key=prep.json()['job_id']
 with demo.db() as db:db.execute("UPDATE tasks SET state='COMPLETED',result=?,receipt=? WHERE id=?",(json.dumps({'service_category':'lab_report'}),json.dumps({'result_reference':'TEST_ONLY_RESULT'}),key))
 ref=c.post('/tasks/'+key+'/consent',json={'recipient':'registration','confirmed':True},headers=auth(demo)).json()['consent_reference']
 shared=c.post('/shares/'+ref,headers=auth(demo,'registration'))
 assert shared.status_code==200 and shared.json()['state']=='POTENTIALLY_EXPOSED'
 ack=c.post('/shares/'+ref+'/acknowledge',headers=auth(demo,'registration'))
 assert ack.status_code==200 and ack.json()['state']=='DELIVERED'
 assert c.get('/ledger/shares',headers=auth(demo,'agent')).status_code==403
 led=c.get('/ledger/shares',headers=auth(demo))
 assert led.status_code==200 and led.json()['events'][0]['state']=='DELIVERED'
