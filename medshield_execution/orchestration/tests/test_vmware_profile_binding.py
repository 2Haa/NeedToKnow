"""TEST_ONLY transport snapshots: reject profile swaps and unpassed numerics."""
import json
from pathlib import Path
import pytest
from orchestration.vmware_transport import VmwareBertTransport

def transport(tmp_path,profile='upstream4',version='rbt3-original-v1'):
 return VmwareBertTransport(tmp_path/'vmrun',tmp_path/'guest.vmx',tmp_path/'private',lambda:('TEST_ONLY','TEST_ONLY'),lambda k,j:{},algorithm_id='bumblebee_baseline',version=version,head_sha256='a'*64,numerical_profile=profile)

def test_candidate_needs_distinct_version(tmp_path):
 with pytest.raises(ValueError,match='VERSION_REQUIRED'):transport(tmp_path,'accurate_exp8')
 with pytest.raises(ValueError,match='UNKNOWN_NUMERICAL'):transport(tmp_path,'forged')

@pytest.mark.parametrize('passed,profile,expected',[(True,'accurate_exp8','FAILED'),(False,'upstream4','FAILED'),(True,'upstream4','COMPLETED')])
def test_result_must_match_numerical_profile_and_guard(tmp_path,monkeypatch,passed,profile,expected):
 tr=transport(tmp_path);key='job-TEST_ONLY-123456';local,remote=tr._paths(key);(local/'dispatched.json').write_text('{}');(local/'request.json').write_text(json.dumps({'job_id':key,'task_id':'task-TEST_ONLY','head_sha256':'a'*64,'numerical_profile':'upstream4'}))
 def command(operation,*args,**kwargs):
  assert operation=='copyFileFromGuestToHost'
  value={'state':'COMPLETED'} if args[0].endswith('secure_job.json') else {'job_id':key,'task_id':'task-TEST_ONLY','head_sha256':'a'*64,'passed':passed,'numerical_profile':profile,'spu_seconds':1.0}
  Path(args[1]).write_text(json.dumps(value))
 monkeypatch.setattr(tr,'_command',command);r=tr.status(key);assert r['state']==expected
 assert (r['result_reference'] is not None)==(expected=='COMPLETED')
