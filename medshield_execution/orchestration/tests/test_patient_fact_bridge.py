"""Synthetic facts and frozen core mathematics; not clinical or deployment proof."""
import hashlib,json,itertools
from types import SimpleNamespace
import pytest
from experiments.p0_http import load_core,DEFAULT_CORE
from orchestration.patient_fact_bridge import FrozenPatientFactBridge,FIELDS

def setup():
    load_core(DEFAULT_CORE)
    # 32 synthetic people: one fact leaves16, two leave8, three leave4 (<k5).
    rows=[dict(patient_id='patient-'+str(i),service_category=str(a),service_subcategory=str(b),visit_window=str(c)) for i,(a,b,c,_,_) in enumerate(itertools.product('01',repeat=5))]
    sha=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return FrozenPatientFactBridge(rows,snapshot_sha256=sha),sha
def request(sha,field,patient='patient-0',recipient='registration'):
    return SimpleNamespace(dataset_snapshot=sha,patient_pseudonym=patient,recipient_id=recipient,fields=(field,))
def history(sha,field,patient='patient-0'):
    return {'patient':patient,'recipient':'registration','snapshot':sha,'state':'DELIVERED','payload_json':json.dumps({field:'0'})}

def test_three_actual_disclosures_compose_using_frozen_math():
    bridge,sha=setup();h=[]
    for field,expected in [('service_category','ALLOW'),('service_subcategory','ALLOW'),('visit_window','DENY')]:
        assert bridge(request(sha,field),{field:'0'},h)==expected
        if expected=='ALLOW':h.append(history(sha,field))

def test_other_patient_similar_description_does_not_inherit_facts():
    bridge,sha=setup()
    assert bridge(request(sha,'visit_window','patient-1'),{'visit_window':'0'},[])=='ALLOW'
    with pytest.raises(ValueError):bridge(request(sha,'visit_window','patient-1'),{'visit_window':'0'},[history(sha,'service_category')])

def test_missing_snapshot_or_unverified_fact_cannot_release():
    bridge,sha=setup()
    assert bridge(request('wrong','service_category'),{'service_category':'0'},[])=='REVIEW'
    assert bridge(request(sha,'service_category'),{'service_category':'1'},[])=='REVIEW'
    assert bridge(request(sha,'service_category'),{'service_category':'0'},[history('older-snapshot','visit_window')])=='REVIEW'

def test_catalogue_pin_prevents_arbitrary_background_injection():
    with pytest.raises(ValueError,match='PIN_MISMATCH'):FrozenPatientFactBridge([],snapshot_sha256='0'*64)
    bridge,sha=setup()
    with pytest.raises(TypeError):bridge.rows[0]['service_category']='mutated'
    bad=history(sha,'service_category');bad['payload_json']='{"service_category":"bad"}'
    assert bridge(request(sha,'visit_window'),{'visit_window':'0'},[bad])=='REVIEW'

def test_actual_gate_ledger_and_independent_observer(tmp_path):
    load_core(DEFAULT_CORE)
    from hcpg import DisclosureLedger
    from orchestration.recipient_release import RecipientReleaseGate
    from orchestration.patient_sharing import ShareRequest,TrustedRecipientContext
    rows=[dict(patient_id=f'patient-synthetic-{i:04d}',service_category=str((i>>4)&1),service_subcategory=str((i>>3)&1),visit_window=str((i>>2)&1)) for i in range(32)]
    sha=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    bridge=FrozenPatientFactBridge(rows,snapshot_sha256=sha)
    active=[True]
    gate=RecipientReleaseGate(DisclosureLedger(tmp_path/'ledger.sqlite'),authorize=lambda r,c:active[0],resolve=lambda r:{f:'0' for f in r.fields},check=bridge)
    observed={};outcomes=[]
    for i,field in enumerate(('service_category','service_subcategory','visit_window')):
        r=ShareRequest(request_id=f'request-synthetic-{i}',patient_pseudonym=rows[0]['patient_id'],recipient_id='registration',purpose='registration' if i<2 else 'treatment',authorization_ref='consent-synthetic-123',session_id=f'session-{i:03d}',task_id='task-synthetic-123',result_reference='result-synthetic-123',dataset_snapshot=sha,fields=(field,))
        c=TrustedRecipientContext(recipient_id=r.recipient_id,purpose=r.purpose)
        outcome=gate.release(r,c);outcomes.append(outcome.state)
        if outcome.payload:observed.update(outcome.payload)
    assert outcomes==['POTENTIALLY_EXPOSED','POTENTIALLY_EXPOSED','DENIED']
    # Independent arithmetic oracle reads returned payload only, no core internals.
    bits={'service_category':4,'service_subcategory':3,'visit_window':2}
    surviving=[n for n in range(32) if all(str((n>>bits[f])&1)==v for f,v in observed.items())]
    assert len(surviving)==8
    assert len([n for n in surviving if ((n>>2)&1)==0])==4 # Ungated third fact breaches k=5.
    different=r.model_copy(update={'request_id':'request-other-patient','patient_pseudonym':rows[1]['patient_id']})
    assert gate.release(different,c).payload=={'visit_window':'0'}
    active[0]=False
    with pytest.raises(PermissionError):gate.release(different,c)
