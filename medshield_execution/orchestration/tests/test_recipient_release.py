"""Synthetic-only recipient gate tests using the real anchored P0 ledger."""
import json,os,sys
from pathlib import Path
from experiments.p0_http import load_core, DEFAULT_CORE
load_core(DEFAULT_CORE)
import pytest
from hcpg import DisclosureLedger
from orchestration.patient_sharing import ShareRequest,TrustedRecipientContext
from orchestration.recipient_release import RecipientReleaseGate
FIELDS=['service_category','service_subcategory','visit_window']
# An explicit synthetic catalogue; no inference about real disease is made.
CATALOGUE=[dict(zip(FIELDS,map(str,(a,b,c)))) for a in range(2) for b in range(2) for c in range(2)]
def request(i,field,patient='patient-123456789',recipient='registration-service',purpose='registration'):
 return ShareRequest(request_id=f'request-number-{i:04d}',patient_pseudonym=patient,recipient_id=recipient,purpose=purpose,authorization_ref='consent-reference-123',session_id=f'session-{i}',task_id='task-123456789012',result_reference='result-12345678901',dataset_snapshot='snapshot-1',fields=(field,))
def context(r):return TrustedRecipientContext(recipient_id=r.recipient_id,purpose=r.purpose)
def fixture(tmp_path):
 ledger=DisclosureLedger(tmp_path/'ledger.sqlite');active=[True]
 def check(r,values,history):
  known={}
  for h in history:known.update(json.loads(h['payload_json']))
  known.update(values)
  survivors=[row for row in CATALOGUE if all(row[k]==v for k,v in known.items())]
  return 'DENY' if len(survivors)<2 else 'ALLOW'
 gate=RecipientReleaseGate(ledger,authorize=lambda r,c:active[0],resolve=lambda r:{f:'0' for f in r.fields},check=check)
 return gate,active

def test_third_actual_disclosure_blocked_across_sessions_and_purposes(tmp_path):
 g,_=fixture(tmp_path);observed={}
 for i,f in enumerate(FIELDS):
  r=request(i,f,purpose='registration' if i<2 else 'treatment');result=g.release(r,context(r))
  if result.payload:observed.update(result.payload)
  assert result.state==('POTENTIALLY_EXPOSED' if i<2 else 'DENIED')
 # Independent observer uses only actually returned fields, not internal candidates.
 possible=set(range(8))
 for field,value in observed.items():
  bit=FIELDS.index(field)
  possible={n for n in possible if str((n>>(2-bit))&1)==value}
 assert len(possible)==2

def test_patient_and_recipient_separation(tmp_path):
 g,_=fixture(tmp_path)
 for i,f in enumerate(FIELDS[:2]):
  r=request(i,f);g.release(r,context(r))
 for i,(patient,recipient) in enumerate([('different-patient-123','registration-service'),('patient-123456789','doctor-service')],10):
  r=request(i,FIELDS[2],patient,recipient);assert g.release(r,context(r)).payload is not None

def test_revoke_blocks_replay_and_ack(tmp_path):
 g,active=fixture(tmp_path);r=request(1,FIELDS[0]);g.release(r,context(r));active[0]=False
 with pytest.raises(PermissionError):g.release(r,context(r))
 with pytest.raises(PermissionError):g.acknowledge(r,context(r))

def test_wrong_recipient_and_idempotency_conflict(tmp_path):
 g,_=fixture(tmp_path);r=request(1,FIELDS[0])
 with pytest.raises(PermissionError):g.release(r,TrustedRecipientContext(recipient_id='attacker',purpose=r.purpose))
 first=g.release(r,context(r));assert g.release(r,context(r))==first
 with pytest.raises(ValueError,match='IDEMPOTENCY'):g.release(r.model_copy(update={'fields':(FIELDS[1],)}),context(r))
 assert g.acknowledge(r,context(r))['state']=='DELIVERED'

def test_ledger_continuity_is_not_bypassed(tmp_path):
 g,_=fixture(tmp_path);g.ledger.anchor.write_text('wrong')
 with pytest.raises(Exception,match='LEDGER_ID_MISMATCH'):g.release(request(1,FIELDS[0]),context(request(1,FIELDS[0])))


