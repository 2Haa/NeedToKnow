import json
import pytest
from orchestration.protected_input import InputBinding,ProtectedInputVault

def binding():return InputBinding(principal='patient-a',task_id='task-123456789012',plan_sha256='a'*64,model_id='rbt3-linear-v1',tokenizer_sha256='b'*64,snapshot='snapshot-1')
def test_shares_reconstruct_and_do_not_store_raw_text(tmp_path):
 v=ProtectedInputVault(tmp_path,lambda text:[101,1234,102]);b=binding();r=v.prepare('合成隐私内容',b,'patient-a')
 a=v.fetch(r['input_handle'],b,authenticated_party='P1');c=v.fetch(r['input_handle'],b,authenticated_party='P2')
 ids=[(x+y)%(1<<16) for x,y in zip(a['input_ids'],c['input_ids'])]
 assert ids==[101,1234,102]+[0]*29
 assert a!=c
 for p in tmp_path.rglob('*'):
  if p.is_file():assert '合成隐私内容'.encode() not in p.read_bytes()

def test_binding_expiry_party_and_path_rejection(tmp_path):
 now=[100.];v=ProtectedInputVault(tmp_path,lambda text:[101,102],clock=lambda:now[0]);b=binding();r=v.prepare('test',b,'patient-a',ttl=5)
 with pytest.raises(PermissionError):v.prepare('test',b,'other')
 with pytest.raises(PermissionError):v.fetch(r['input_handle'],b,authenticated_party='Agent')
 with pytest.raises(PermissionError):v.fetch(r['input_handle'],b.model_copy(update={'task_id':'different-task-123'}),authenticated_party='P1')
 with pytest.raises(PermissionError):v.fetch('../../secret',b,authenticated_party='P1')
 now[0]=106
 with pytest.raises(PermissionError):v.fetch(r['input_handle'],b,authenticated_party='P1')

def test_overflow_is_not_truncated(tmp_path):
 v=ProtectedInputVault(tmp_path,lambda text:list(range(33)))
 with pytest.raises(ValueError,match='UNSUPPORTED_TOKEN_INPUT'):v.prepare('test',binding(),'patient-a')
 with v.db() as db:assert db.execute('SELECT count(*) FROM inputs').fetchone()[0]==0
