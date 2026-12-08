"""Streamlit AppTest fixtures; real browser acceptance is executed separately."""
import json
from pathlib import Path
import pytest
from streamlit.testing.v1 import AppTest
from frontend.client import Client,ClientError

ROOT=Path(__file__).resolve().parents[2]

@pytest.fixture
def app(tmp_path,monkeypatch):
    cfg={'version':'MEDSHIELD_FRONTEND_v1','synthetic_only':True,'display_name':'UI fixture user','role_label':'科研账号','purpose_label':'research','deployment_label':'FIXTURE_NOT_REAL_HTTP','credential':'ui-fixture-user-secret-0123456789','approval_token':'ui-fixture-approval-secret-0123456','history_path':str(tmp_path/'records.json')}
    path=tmp_path/'client.json';path.write_text(json.dumps(cfg));monkeypatch.setenv('MEDSHIELD_FRONTEND_CONFIG',str(path))
    monkeypatch.setattr(Client,'catalog',lambda self:{'connected':True,'release_gate':'HCPG'})
    return AppTest.from_file(str(ROOT/'frontend/app.py')),cfg

def test_overview_empty_history_real_model_disabled_and_no_secrets(app):
    at,cfg=app;at.run();assert not at.exception
    assert '暂无任务记录' in '\n'.join(c.value for c in at.caption)
    rendered=str(at)
    assert cfg['credential'] not in rendered and cfg['approval_token'] not in rendered
    at.button(key='go_legal').click().run();assert not at.exception
    assert at.toggle[0].disabled and not at.toggle[0].value
    assert any(b.disabled and b.label=='确认方案并申请执行' for b in at.button)

def test_offline_is_not_a_fake_online_state(app,monkeypatch):
    at,cfg=app
    def offline(self):raise ClientError('OFFLINE')
    monkeypatch.setattr(Client,'catalog',offline)
    at.run();assert not at.exception
    assert at.session_state['connection']=='OFFLINE'

def test_missing_configuration_does_not_start_or_fake_backend(monkeypatch):
    monkeypatch.delenv('MEDSHIELD_FRONTEND_CONFIG',raising=False)
    at=AppTest.from_file(str(ROOT/'frontend/app.py')).run()
    assert not at.exception and any('尚未加载' in x.value for x in at.info)

def test_reviewer_form_submits_buffered_id_and_rerun_does_not_approve(app,tmp_path,monkeypatch):
    _,cfg=app;cfg={**cfg,'mode':'reviewer'};cfg.pop('approval_token')
    path=tmp_path/'reviewer.json';path.write_text(json.dumps(cfg));monkeypatch.setenv('MEDSHIELD_FRONTEND_CONFIG',str(path))
    calls=[]
    def details(self,rid):
        calls.append(rid)
        return {'status':'PENDING_REVIEW','request':{'proposal':{'statistic':'mean','field':'age'},'expires_at':4102444800}}
    monkeypatch.setattr(Client,'review',details)
    at=AppTest.from_file(str(ROOT/'frontend/app.py')).run();assert not at.exception
    at.text_input(key='review_input').set_value('fixture-review-id')
    next(b for b in at.button if b.label=='读取复核请求').click().run()
    assert not at.exception and calls==['fixture-review-id']
    assert all(b.disabled for b in at.button if b.label in ('批准复核','拒绝复核'))
    at.run();assert calls==['fixture-review-id']
