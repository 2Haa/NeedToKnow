"""V2 AppTest fixtures; real Qwen/Edge acceptance is separately identified."""
import hashlib,json
from pathlib import Path
import pytest
from streamlit.testing.v1 import AppTest
from frontend.client import Client
from orchestration.models import TaskPlan,DataReference,SubmitPlan

ROOT=Path(__file__).resolve().parents[2]

@pytest.fixture
def v2(tmp_path,monkeypatch):
    cfg={'version':'MEDSHIELD_FRONTEND_v1','synthetic_only':True,'display_name':'V2 fixture','role_label':'fixture','purpose_label':'research','deployment_label':'FIXTURE_NOT_REAL_HTTP','credential':'fixture-user-secret-0123456789','approval_token':'fixture-approval-secret-0123456789','history_path':str(tmp_path/'history.json')}
    config=tmp_path/'client.json';config.write_text(json.dumps(cfg));monkeypatch.setenv('MEDSHIELD_FRONTEND_CONFIG',str(config))
    profile=tmp_path/'profile.json';profile.write_text(json.dumps({'version':'MEDSHIELD_ORCHESTRATION_V2','synthetic_only':True,'snapshot':'a'*64,'model_digest':'b'*64}))
    monkeypatch.setenv('MEDSHIELD_V2_PROFILE',str(profile));monkeypatch.setenv('MEDSHIELD_V2_PROFILE_PIN',hashlib.sha256(profile.read_bytes()).hexdigest())
    monkeypatch.setattr(Client,'catalog',lambda self:{'connected':True,'release_gate':'HCPG'})
    return AppTest.from_file(str(ROOT/'frontend/v2_app.py')),tmp_path

def test_main_input_is_natural_language_and_does_not_autoplan(v2):
    at,tmp=v2;at.run();assert not at.exception
    assert any(x.label=='你希望完成什么医疗数据任务？' for x in at.text_area)
    assert 'v2_planning' not in at.session_state and not (tmp/'history.json').exists()
    at.run();assert 'v2_planning' not in at.session_state

def test_model_plan_waits_for_explicit_confirmation_and_rerun_does_not_invoke(v2,monkeypatch):
    at,tmp=v2;calls=[]
    task=TaskPlan(task_type='aggregate',operation='count',data_reference=DataReference(snapshot='a'*64,field='age'),purpose='research',sensitivity='aggregate',required_security='trusted_service')
    def fake(*a,**kw):
        calls.append(1);return {'status':'READY','plan':SubmitPlan(status='ready',tasks=[task]).model_dump(mode='json'),'events':[{'source':'FIXTURE_NOT_REAL_QWEN'}],'source':'FIXTURE_NOT_REAL_QWEN','goal_sha256':'c'*64}
    monkeypatch.setattr('orchestration.planner.make_plan',fake)
    at.run();at.text_area[0].set_value('synthetic fixture')
    next(c for c in at.checkbox if c.key=='v2_synthetic_consent').set_value(True)
    next(b for b in at.button if b.label=='让 Agent 规划任务').click().run()
    assert not at.exception and calls==[1]
    assert next(b for b in at.button if b.label=='确认计划并执行').disabled
    at.run();assert calls==[1]
    journal=json.loads((tmp/'history.json').read_bytes());assert journal['operations']==[] and len(journal['planning_events'])==1
    assert 'synthetic fixture' not in (tmp/'history.json').read_text()

def test_bad_profile_pin_does_not_load_an_untrusted_or_fallback_service(v2,monkeypatch):
    at,_=v2;monkeypatch.setenv('MEDSHIELD_V2_PROFILE_PIN','0'*64);at.run()
    assert not at.exception and any('受信配置未加载' in e.value for e in at.error)
