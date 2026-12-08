"""Deterministic client/UI fixtures. These are not real HTTP evidence."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import httpx,pytest
from pydantic import ValidationError
from frontend.config import DemoConfig
from frontend.client import Client,ClientError,approved_payload
from frontend.controller import Controller
from frontend.journal import Journal
from frontend.scenarios import plan

@pytest.fixture
def cfg(tmp_path):
    return DemoConfig(version='MEDSHIELD_FRONTEND_v1',synthetic_only=True,display_name='Fixture user',role_label='Fixture researcher',purpose_label='research',deployment_label='FIXTURE_NOT_REAL_HTTP',credential='fixture-secret-user-0123456789',approval_token='fixture-approval-token-0123456789',history_path=str(tmp_path/'receipts.json'))

@pytest.mark.parametrize('status',[401,403,409,422,429,503])
def test_error_body_and_headers_never_escape(cfg,status):
    c=Client(cfg,httpx.MockTransport(lambda r:httpx.Response(status,json={'candidate':'PRIVATE_CANDIDATE','token':cfg.credential.get_secret_value()})))
    with pytest.raises(ClientError) as e:c.catalog()
    assert e.value.code=='HTTP_'+str(status)
    assert 'PRIVATE_CANDIDATE' not in str(e.value) and cfg.credential.get_secret_value() not in str(e.value)

@pytest.mark.parametrize('error,code',[(httpx.ConnectError('raw secret'),'OFFLINE'),(httpx.ReadTimeout('raw secret'),'TIMEOUT')])
def test_transport_failures_are_minimized(cfg,error,code):
    def handler(r):raise error
    with pytest.raises(ClientError) as e:Client(cfg,httpx.MockTransport(handler)).catalog()
    assert e.value.code==code and 'raw secret' not in str(e.value)

def test_denied_payload_discarded_and_released_fields_whitelisted():
    p={'statistic':'count','field':'age','cohort':{}}
    assert approved_payload({'status':'NOT_RELEASED','artifact':{'value':'PRIVATE_CANDIDATE'}},p) is None
    a=approved_payload({'status':'RELEASED','artifact':{'statistic':'count','count':20,'value':'20','patient_ids':['PRIVATE']}},p)
    assert set(a)=={'statistic','count','value'}
    with pytest.raises(ClientError):approved_payload({'status':'RELEASED','artifact':{'statistic':'sum','field':'age','count':20,'value':'20'}},p)

def test_no_external_service_or_reviewer_signing_secret(cfg):
    body=cfg.model_dump()
    with pytest.raises(ValidationError):DemoConfig.model_validate({**body,'base_url':'http://external.invalid'})
    with pytest.raises(ValidationError):DemoConfig.model_validate({**body,'mode':'reviewer'})
    with pytest.raises(ValidationError):DemoConfig.model_validate({**body,'review_secret':'unexpected'})

@pytest.mark.parametrize('op',('sum','mean'))
def test_correct_number_with_wrong_field_is_not_a_valid_result(op):
    q={'statistic':op,'field':'glucose_mg_dl','cohort':{}}
    a={'statistic':op,'field':'glucose_mg_dl','count':12,'value':'553/6'}
    assert approved_payload({'status':'RELEASED','artifact':a},q)['value']=='553/6'
    with pytest.raises(ClientError):approved_payload({'status':'RELEASED','artifact':{**a,'field':'age'}},q)

def client_fixture(cfg,calls,execute_error=None):
    def handler(r):
        calls.append((r.method,r.url.path,r.content))
        if r.url.path=='/v2/tasks':return httpx.Response(200,json={'task_id':'fixture-task'})
        if r.url.path.endswith('/approve'):return httpx.Response(200,json={'status':'APPROVED','steps':1})
        if r.url.path.endswith('/execute'):
            if execute_error:raise execute_error
            return httpx.Response(200,json={'status':'RELEASED','artifact':{'statistic':'count','value':'20','count':20}})
        return httpx.Response(200,json={'release_gate':'HCPG','operations':['count']})
    return Client(cfg,httpx.MockTransport(handler))

def test_double_submit_and_concurrency_claim_one_task(cfg):
    calls=[];j=Journal(cfg.history_path,'fixture-scope');controller=Controller(client_fixture(cfg,calls),j)
    with ThreadPoolExecutor(5) as pool:answers=list(pool.map(lambda _:controller.start('one',plan('legal'),'s1'),range(5)))
    assert sum(a is not None for a in answers)==1 and len(calls)==3
    assert controller.start('one',plan('legal'),'s1') is None
    assert controller.execute('one') is None
    assert j.get('one')['status']=='RELEASED'
    exported=j.export();assert '20' not in json.dumps(json.loads(exported)['operations'][0].get('artifact'))
    assert 'artifact' not in j.get('one') and cfg.credential.get_secret_value() not in exported
    # Reconstructing the journal/controller after a page refresh dispatches nothing.
    restored=Controller(client_fixture(cfg,calls),Journal(cfg.history_path,'fixture-scope'))
    restored.journal.operations();assert len(calls)==3

def test_timeout_does_not_recreate_task_and_keeps_execution_key(cfg):
    calls=[];j=Journal(cfg.history_path,'s');c=Controller(client_fixture(cfg,calls,httpx.ReadTimeout('PRIVATE')),j)
    assert c.start('one',plan('legal'),'s1') is None
    row=j.get('one');assert row['status']=='UNCERTAIN' and row['pending_stage']=='execute'
    first=json.loads(calls[-1][2])['request_id'];assert len(calls)==3
    c.start('one',plan('legal'),'s1');assert len(calls)==3
    j.update('one',last_execute=0)
    retry=[];fresh=Controller(client_fixture(cfg,retry),j);assert fresh.execute('one')['count']==20
    assert len(retry)==1 and json.loads(retry[0][2])['request_id']==first
    assert 'PRIVATE' not in j.export()

def test_refused_result_is_not_a_success_or_cached_value(cfg):
    calls=[]
    def h(r):
        calls.append(r.url.path)
        if r.url.path=='/v2/tasks':return httpx.Response(200,json={'task_id':'t'})
        if r.url.path.endswith('approve'):return httpx.Response(200,json={'status':'APPROVED','steps':1})
        return httpx.Response(200,json={'status':'NOT_RELEASED','artifact':{'value':'PRIVATE_CANDIDATE'}})
    j=Journal(cfg.history_path,'s');c=Controller(Client(cfg,httpx.MockTransport(h)),j)
    assert c.start('op',plan('legal'),'s') is None and j.get('op')['status']=='NOT_RELEASED'
    assert 'PRIVATE_CANDIDATE' not in j.export()

def test_frontend_runtime_has_no_privileged_imports():
    import ast
    root=Path(__file__).resolve().parents[1]
    banned={'hcpg','sqlite3','experiments','demo','medshield3','subprocess'}
    for p in root.glob('*.py'):
        for node in ast.walk(ast.parse(p.read_text(encoding='utf-8'))):
            if isinstance(node,ast.Import):assert not {n.name.split('.')[0] for n in node.names}&banned
            elif isinstance(node,ast.ImportFrom) and node.module:assert node.module.split('.')[0] not in banned
