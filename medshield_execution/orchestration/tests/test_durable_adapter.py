import pytest
from orchestration.durable_adapter import DurableBumbleBeeAdapter
from orchestration.tests.test_stage_one_engine import TestAdapter,binding

class Transport:
 def __init__(self):self.calls=0;self.fail_start=False;self.fail_cancel=False
 def receipt(self,key,state):return dict(job_id=key,algorithm_id='bumblebee_baseline',algorithm_version='TEST_ONLY-v1',state=state,**({'result_reference':'TEST_ONLY-result'} if state=='COMPLETED' else {}))
 def start(self,key,job):
  self.calls+=1
  if self.fail_start:raise TimeoutError()
  return self.receipt(key,'RUNNING')
 def status(self,key):return self.receipt(key,'COMPLETED')
 def cancel(self,key):
  if self.fail_cancel:raise TimeoutError()
  return self.receipt(key,'CANCELLED')

def test_restart_and_uncertain_submit_never_duplicate(tmp_path):
 t=Transport();t.fail_start=True;p=tmp_path/'adapter.sqlite';a=DurableBumbleBeeAdapter(p,TestAdapter().capability(),t);b=binding()
 assert a.submit_bound(b.job_id,b.job)['state']=='EXECUTION_UNCERTAIN'
 a=DurableBumbleBeeAdapter(p,TestAdapter().capability(),t)
 assert a.submit_bound(b.job_id,b.job)['state']=='EXECUTION_UNCERTAIN' and t.calls==1
 assert a.status(b.job_id)['state']=='COMPLETED'
 assert a.cancel(b.job_id)['state']=='COMPLETED'
 with pytest.raises(ValueError):a.submit_bound(b.job_id,b.job.model_copy(update={'input_handle':'different'}))

def test_cancel_requires_confirmation(tmp_path):
 t=Transport();a=DurableBumbleBeeAdapter(tmp_path/'db',TestAdapter().capability(),t);b=binding();a.submit_bound(b.job_id,b.job)
 t.fail_cancel=True;assert a.cancel(b.job_id)['state']=='EXECUTION_UNCERTAIN'
 t.fail_cancel=False;assert a.cancel(b.job_id)['state']=='CANCELLED'
 assert a.status(b.job_id)['state']=='CANCELLED'

def test_wrong_receipt_does_not_release_result(tmp_path):
 t=Transport();a=DurableBumbleBeeAdapter(tmp_path/'db',TestAdapter().capability(),t);b=binding();a.submit_bound(b.job_id,b.job)
 t.status=lambda key:t.receipt('wrong-job-1234567','COMPLETED')
 r=a.status(b.job_id);assert r['state']=='RUNNING' and r['result_reference'] is None
