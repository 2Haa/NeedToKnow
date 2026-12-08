"""Synthetic host recovery tests; no cryptographic engine is certified here."""
import pytest
from orchestration.tests.test_stage_one_engine import TestAdapter, binding
from orchestration.engine_host import AdapterHost

class PollAdapter(TestAdapter):
    def submit(self,job):
        self.calls+=1
        return {'job_id':job.task_id,'algorithm_id':self.name,'algorithm_version':'TEST_ONLY-v1','state':'RUNNING'}
    def status(self,key):
        return {'job_id':key,'algorithm_id':self.name,'algorithm_version':'TEST_ONLY-v1','state':'COMPLETED','result_reference':'TEST_ONLY-result'}

def test_restart_reconciles_without_resubmission(tmp_path):
    a=PollAdapter();p=tmp_path/'jobs.sqlite'
    first=AdapterHost(p,[a],lambda b:True)
    assert first.submit(binding())['state']=='RUNNING'
    first.pool.shutdown()
    restored=AdapterHost(p,[a],lambda b:True)
    assert restored.status(binding())['state']=='COMPLETED'
    assert restored.submit(binding())['state']=='COMPLETED'
    assert a.calls==1
    restored.pool.shutdown()

@pytest.mark.parametrize('field,value',[('job_id','wrong-job-1234567890'),('algorithm_version','wrong'),('algorithm_id','bumblebee_lightweight'),('state','READY')])
def test_bad_poll_does_not_change_durable_state(tmp_path,field,value):
    a=PollAdapter();original=a.status
    def bad(key):
        r=original(key);r[field]=value;return r
    a.status=bad
    h=AdapterHost(tmp_path/'jobs.sqlite',[a],lambda b:True)
    h.submit(binding())
    assert h.status(binding())['state']=='RUNNING'
    assert a.calls==1
    h.pool.shutdown()

def test_revocation_during_poll(tmp_path):
    a=PollAdapter();allowed=[True];original=a.status
    def revoke(key):
        allowed[0]=False;return original(key)
    a.status=revoke
    h=AdapterHost(tmp_path/'jobs.sqlite',[a],lambda b:allowed[0]);h.submit(binding())
    with pytest.raises(PermissionError):h.status(binding())
    with h.db() as db:assert db.execute('SELECT state FROM jobs').fetchone()[0]=='RUNNING'
    h.pool.shutdown()

def test_distinct_job_id_requires_explicit_dispatch(tmp_path):
    a=PollAdapter();h=AdapterHost(tmp_path/'jobs.sqlite',[a],lambda b:True)
    b=binding().model_copy(update={'job_id':'different-job-123456'})
    with pytest.raises(ValueError,match='EXPLICIT_JOB_BINDING_REQUIRED'):h.submit(b)
    assert a.calls==0
    with h.db() as db:assert db.execute('SELECT count(*) FROM jobs').fetchone()[0]==0
    h.pool.shutdown()

def test_bound_dispatch_preserves_task_id(tmp_path):
    a=PollAdapter();seen=[]
    def bound(job_id,job):
        seen.append((job_id,job.task_id));a.calls+=1
        return {'job_id':job_id,'algorithm_id':a.name,'algorithm_version':'TEST_ONLY-v1','state':'COMPLETED','result_reference':'TEST_ONLY-result'}
    a.submit_bound=bound
    h=AdapterHost(tmp_path/'jobs.sqlite',[a],lambda b:True)
    b=binding().model_copy(update={'job_id':'different-job-123456'})
    assert h.submit(b)['state']=='COMPLETED'
    assert seen==[(b.job_id,b.job.task_id)]
    assert h.submit(b)['state']=='COMPLETED' and a.calls==1
    h.pool.shutdown()
