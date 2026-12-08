"""TEST_ONLY version substitution must fail before input resolution or release."""
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from orchestration.vmware_transport import VmwareBertTransport

MODEL='rbt3-service-v4-d2'
def make(tmp_path,**kw):
    return VmwareBertTransport(tmp_path/'vmrun',tmp_path/'vm.vmx',tmp_path/'private',lambda:('TEST_ONLY','TEST_ONLY'),lambda *a:pytest.fail('must not resolve mismatched inputs'),algorithm_id='bumblebee_lightweight',version=kw.get('version',MODEL+'-exp8-lite'),head_sha256='a'*64,numerical_profile='accurate_exp8',model_id=MODEL)

def test_version_must_name_model(tmp_path):
    with pytest.raises(ValueError,match='CANDIDATE_MODEL_VERSION'):make(tmp_path,version='old-exp8-lite')

def test_mismatch_rejected_before_input_access(tmp_path):
    with pytest.raises(ValueError,match='MODEL_NOT_SUPPORTED'):make(tmp_path).start('test-job',SimpleNamespace(model_id='rbt3-linear-head-v1'))

@pytest.mark.parametrize('model,engine,expected',[(MODEL,'lite','COMPLETED'),('rbt3-service-v4-d3','lite','FAILED'),(MODEL,'original','FAILED'),(None,'lite','FAILED')])
def test_result_binding(tmp_path,monkeypatch,model,engine,expected):
    tr=make(tmp_path);key='candidate-test-job-123';local,_=tr._paths(key)
    request={'job_id':key,'task_id':'candidate-task-123','head_sha256':'a'*64,'model_id':MODEL,'numerical_profile':'accurate_exp8'}
    (local/'dispatched.json').write_text('{}');(local/'request.json').write_text(json.dumps(request))
    def command(operation,*args,**kwargs):
        value={'state':'COMPLETED'} if args[0].endswith('secure_job.json') else {**request,'model_id':model,'engine':engine,'passed':True,'spu_seconds':1}
        Path(args[1]).write_text(json.dumps(value))
    monkeypatch.setattr(tr,'_command',command)
    result=tr.status(key)
    assert result['state']==expected
    assert bool(result.get('result_reference'))==(expected=='COMPLETED')
