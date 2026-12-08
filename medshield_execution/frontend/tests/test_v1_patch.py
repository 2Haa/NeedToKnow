"""V1 patch regressions. MockTransport/UI fixtures are not real HTTP evidence."""
from concurrent.futures import ProcessPoolExecutor,ThreadPoolExecutor
import json,multiprocessing,os,traceback
from pathlib import Path
import httpx,pytest
from frontend.client import Client,ClientError
from frontend.config import DemoConfig
from frontend.controller import Controller
from frontend.journal import Journal
from frontend.scenarios import plan

@pytest.fixture
def cfg(tmp_path):
    return DemoConfig(version='MEDSHIELD_FRONTEND_v1',synthetic_only=True,display_name='Patch fixture',role_label='fixture',purpose_label='research',deployment_label='FIXTURE_NOT_REAL_HTTP',credential='fixture-user-secret-0123456789',approval_token='fixture-approval-secret-0123456789',history_path=str(tmp_path/'receipts.json'))

@pytest.mark.parametrize('error_type',[httpx.RemoteProtocolError,httpx.LocalProtocolError,httpx.RequestError])
def test_request_errors_are_controlled_without_raw_traceback(cfg,error_type):
    def handler(request):raise error_type('PRIVATE_PROTOCOL_TEXT '+cfg.credential.get_secret_value(),request=request)
    with pytest.raises(ClientError) as error:Client(cfg,httpx.MockTransport(handler)).catalog()
    assert error.value.code=='REQUEST_ERROR'
    rendered=''.join(traceback.format_exception(error.value))
    assert 'PRIVATE_PROTOCOL_TEXT' not in rendered and cfg.credential.get_secret_value() not in rendered

@pytest.mark.parametrize('error_type',[httpx.RemoteProtocolError,httpx.LocalProtocolError])
def test_uncertain_execution_preserves_task_and_idempotency_key(cfg,error_type):
    calls=[]
    def handler(request):
        calls.append((request.url.path,json.loads(request.content)))
        if request.url.path=='/v2/tasks':return httpx.Response(200,json={'task_id':'fixture-task'})
        if request.url.path.endswith('/approve'):return httpx.Response(200,json={'status':'APPROVED','steps':1})
        raise error_type('PRIVATE_PROTOCOL_TEXT',request=request)
    journal=Journal(cfg.history_path,'fixture-scope');controller=Controller(Client(cfg,httpx.MockTransport(handler)),journal)
    assert controller.start('one',plan('legal'),'session') is None
    row=journal.get('one');key=row['request_id']
    assert row['status']=='UNCERTAIN' and row['pending_stage']=='execute'
    assert row['task_id']=='fixture-task' and row['error_code']=='REQUEST_ERROR'
    assert calls[-1][1]['request_id']==key and len(calls)==3
    controller.start('one',plan('legal'),'session');journal.operations();journal.export()
    assert len(calls)==3 and 'PRIVATE_PROTOCOL_TEXT' not in journal.export()
    # Explicit retry only; reuses the original task and backend idempotency key.
    journal.update('one',last_execute=0);retry=[]
    def success(request):
        retry.append((request.url.path,json.loads(request.content)))
        return httpx.Response(200,json={'status':'RELEASED','artifact':{'statistic':'count','count':20,'value':'20'}})
    resumed=Controller(Client(cfg,httpx.MockTransport(success)),Journal(cfg.history_path,'fixture-scope'))
    assert resumed.execute('one')['count']==20
    assert retry==[('/v2/tasks/fixture-task/execute',{'index':0,'proposal':plan('legal')['proposal'],'request_id':key})]

def test_uncertain_creation_never_recreates_task(cfg):
    calls=[]
    def handler(request):
        calls.append(request.url.path);raise httpx.RemoteProtocolError('PRIVATE_PROTOCOL_TEXT',request=request)
    journal=Journal(cfg.history_path,'scope');controller=Controller(Client(cfg,httpx.MockTransport(handler)),journal)
    controller.start('one',plan('legal'),'session');original=journal.get('one')['request_id']
    assert journal.get('one')['status']=='UNCERTAIN'
    controller.start('one',plan('legal'),'session');controller.execute('one')
    assert calls==['/v2/tasks'] and journal.get('one')['request_id']==original

def test_read_only_missing_journal_does_not_create_json(cfg):
    path=Path(cfg.history_path);journal=Journal(path,'scope')
    for _ in range(3):
        assert journal.operations()==[]
        assert json.loads(journal.export())['operations']==[]
    assert not path.exists() and not list(path.parent.glob('*.pending'))

def test_read_only_existing_journal_preserves_mtime_and_bytes(cfg):
    path=Path(cfg.history_path);journal=Journal(path,'scope');journal.begin('one',plan('legal'),'session')
    os.utime(path,ns=(1600000000000000000,1600000000000000000))
    before=path.stat().st_mtime_ns;body=path.read_bytes()
    for _ in range(8):
        rows=journal.operations();rows[0]['status']='MUTATED_SNAPSHOT'
        assert journal.get('one')['status']=='PLANNED'
        assert json.loads(journal.export())['operations'][0]['status']=='PLANNED'
    assert path.stat().st_mtime_ns==before and path.read_bytes()==body
    assert not list(path.parent.glob('*.pending'))

def test_read_only_scope_and_corruption_fail_without_rewrite(cfg):
    path=Path(cfg.history_path);Journal(path,'scope').begin('one',plan('legal'),'session')
    body=path.read_bytes();mtime=path.stat().st_mtime_ns
    for method in ('operations','export'):
        with pytest.raises(ValueError,match='CLIENT_SCOPE_MISMATCH'):getattr(Journal(path,'other'),method)()
    assert path.read_bytes()==body and path.stat().st_mtime_ns==mtime
    path.write_text('{broken',encoding='utf-8');mtime=path.stat().st_mtime_ns
    with pytest.raises(ValueError):Journal(path,'scope').export()
    assert path.read_text()=='{broken' and path.stat().st_mtime_ns==mtime

def test_concurrent_readers_and_writers_preserve_operations(cfg):
    journal=Journal(cfg.history_path,'scope')
    def worker(index):
        for _ in range(15):journal.operations();journal.export()
        return journal.begin('thread-'+str(index),plan('legal'),'session')
    with ThreadPoolExecutor(8) as pool:assert all(pool.map(worker,range(16)))
    assert len(journal.operations())==16

def test_concurrent_readers_preserve_mtime_and_bytes(cfg):
    path=Path(cfg.history_path);journal=Journal(path,'scope');journal.begin('one',plan('legal'),'session')
    before=path.stat().st_mtime_ns;body=path.read_bytes()
    def reader(_):
        for _ in range(15):
            assert journal.operations()[0]['id']=='one'
            assert json.loads(journal.export())['operations'][0]['id']=='one'
    with ThreadPoolExecutor(8) as pool:list(pool.map(reader,range(16)))
    assert path.stat().st_mtime_ns==before and path.read_bytes()==body

def _process_journal_worker(path):
    journal=Journal(path,'scope');created=0
    for index in range(12):
        oid='shared-'+str(index);created+=journal.begin(oid,plan('legal'),'session')
        journal.event(oid,'fixture-process','PLANNED');journal.operations();journal.export()
    return created

def test_process_lock_and_duplicate_begin_are_preserved(cfg):
    with ProcessPoolExecutor(3,mp_context=multiprocessing.get_context('spawn')) as pool:
        created=list(pool.map(_process_journal_worker,[cfg.history_path]*3))
    rows=Journal(cfg.history_path,'scope').operations()
    assert sum(created)==12 and len(rows)==12
    assert sum(len(row['events']) for row in rows)==36
    assert all(len(row['events'])==3 for row in rows)

@pytest.mark.parametrize('size',[6,9])
def test_histogram_uses_static_small_table_without_changing_values(monkeypatch,size):
    from frontend import app
    distribution={f'fixture-category-{i}':i+1 for i in range(size)}
    artifact={'statistic':'histogram','distribution':distribution,'count':sum(distribution.values())}
    captured=[]
    monkeypatch.setattr(app.st,'html',captured.append)
    monkeypatch.setattr(app.st,'caption',lambda *a,**k:None)
    app.render_artifact(artifact)
    assert len(captured)==1 and captured[0].count('<tbody>')==1
    assert all(f'<td>{k}</td><td>{v}</td>' in captured[0] for k,v in distribution.items())
    assert artifact['distribution']==distribution


def test_composition_display_uses_only_recorded_matching_chain(monkeypatch):
    from frontend import app
    captured=[]
    monkeypatch.setattr(app,'show_dicts',captured.extend)
    monkeypatch.setattr(app.st,'caption',lambda *a,**kw:None)
    rows=[{'plan':{**plan('composition',i),'scenario':'composition','chain_id':'chain-a'},'status':status} for i,status in enumerate(('RELEASED','RELEASED','UNCERTAIN'))]
    other={'plan':{**plan('composition'),'scenario':'composition','chain_id':'chain-b'},'status':'NOT_RELEASED'}
    class ReadOnly:
        def operations(self):return [*rows,other]
    app.composition_receipts(rows[-1],ReadOnly())
    assert [r['实际回执'] for r in captured]==['RELEASED','RELEASED','UNCERTAIN']
    assert [r['查询群体'] for r in captured]==['XAB','XAC','XBC']
