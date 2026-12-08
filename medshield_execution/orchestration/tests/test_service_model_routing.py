"""TEST_ONLY evidence fixtures for the HTTP model lifecycle and fail-closed release."""
import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from patient_model.candidate_runtime import read_verified_candidate
from patient_model.patient_demo import Demo,create_app


REPO=Path(__file__).resolve().parents[2]
MODEL='rbt3-service-v4-d3'

def synthetic_evidence(tmp_path):
    evidence=tmp_path/'TEST_ONLY_evidence';evidence.mkdir()
    manifest=(REPO/'config/patient_classification/candidate_v4.json').read_bytes()
    (evidence/'resident_smoke_spec.json').write_text(json.dumps({'namespace':hashlib.sha256(manifest).hexdigest()}))
    rows=[{'sample':i,'depth':d,'passed':True,'label_equal':True,'decision_equal':True,'max_abs_error':0.01} for i in range(7) for d in (2,3)]
    (evidence/'resident_smoke_results.json').write_text(json.dumps(rows))
    return evidence

def test_incomplete_or_changed_evidence_cannot_enable_candidate(tmp_path):
    e=synthetic_evidence(tmp_path)
    (e/'resident_smoke_results.json').write_text('[]')
    with pytest.raises(ValueError,match='INCOMPLETE'):read_verified_candidate(REPO,e,MODEL)
    (e/'resident_smoke_spec.json').write_text(json.dumps({'namespace':'0'*64}))
    with pytest.raises(ValueError,match='DIGEST'):read_verified_candidate(REPO,e,MODEL)

def test_old_job_identity_survives_switch_and_unmapped_fact_is_withheld(tmp_path,monkeypatch):
    root=tmp_path/'private';demo=Demo(root,REPO,evidence=synthetic_evidence(tmp_path),candidate=MODEL)
    monkeypatch.setattr(demo.pool,'submit',lambda *args:None)
    try:
        key=demo.submit('我想预约明天的门诊')['job_id'];demo.slot.release()
        demo.active_model=demo.manifest['model_id']
        app=TestClient(create_app(demo),base_url='http://127.0.0.1:8503')
        headers=lambda role:{'Authorization':'Bearer '+demo.tokens[role]}
        meta=app.get('/control/tasks/'+key,headers=headers('agent')).json()
        assert (meta['model_id'],meta['algorithm_id'])==(MODEL,'bumblebee_baseline')
        # TEST_ONLY controlled result for policy assertions, no fake inference receipt exposed as real.
        with demo.db() as db:
            db.execute("UPDATE tasks SET state='COMPLETED',result=?,receipt=? WHERE id=?",(json.dumps({'service_category':'appointment'}),json.dumps({'result_reference':'TEST_ONLY_REFERENCE'}),key))
        ref=app.post('/tasks/'+key+'/consent',json={'recipient':'registration','confirmed':True},headers=headers('patient')).json()['consent_reference']
        outcome=app.post('/shares/'+ref,headers=headers('registration')).json()
        assert outcome['state']=='REVIEW' and outcome['payload'] is None
    finally:demo.pool.shutdown(wait=False)

def test_retired_model_cannot_start_even_with_initial_smoke_evidence(tmp_path):
    with pytest.raises(ValueError,match='UNAVAILABLE_NUMERICAL'):
        Demo(tmp_path/'private',REPO,candidate='rbt3-service-v4-d2',evidence=synthetic_evidence(tmp_path))

def test_native_version_is_bound_to_each_job(tmp_path,monkeypatch):
    evidence=synthetic_evidence(tmp_path);pilot=tmp_path/'TEST_ONLY_native';pilot.mkdir()
    row=dict(variant='native_words',model_id=MODEL,passed=True,exit_code=0,protocol='CHEETAH',field='FM64',fxp_fraction_bits=16,exp_iters=8,IEQUAL_bits=16,cpu_logits=[[1,0,0,0,0,0]],spu_logits=[[1,0,0,0,0,0]])
    (pilot/'results.json').write_text(json.dumps([row]));d=Demo(tmp_path/'private',REPO,candidate=MODEL,evidence=evidence,native_evidence=pilot,use_native=True)
    try:
        monkeypatch.setattr(d.pool,'submit',lambda *args:None)
        key=d.submit('查报告',defer_to_agent=True)['job_id'];d.word_profile='token_ids'
        assert d.route(d.task(key))==MODEL+'-native'
        assert d.transports[d.route(d.task(key))].version.endswith('-native-words-v2')
    finally:d.pool.shutdown(wait=False)
    row['spu_logits'][0][-1]=.23;row['cpu_logits'][0][-1]=.22
    (pilot/'results.json').write_text(json.dumps([row]))
    from patient_model.candidate_runtime import verify_native_pilot
    with pytest.raises(ValueError,match='NATIVE_PILOT_NOT_VERIFIED'):verify_native_pilot(pilot,{'rejection_cutoff':.222})
