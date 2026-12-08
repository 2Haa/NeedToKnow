"""Deterministic contract fixtures, not real Qwen or cryptographic execution."""
import json
import httpx,pytest
from pydantic import ValidationError
from langchain_core.messages import AIMessage
from frontend.client import Client
from frontend.config import DemoConfig
from frontend.journal import Journal
from orchestration.models import TaskPlan,DataReference,SubmitPlan,validate_context
from orchestration.algorithms import registry,schedule,BackendUnavailable,Capability,Benchmark
from orchestration.planner import make_plan,CompletionCheck,SchemaToolPlan,StatisticStep
from orchestration.runtime import Profile,Orchestrator

SNAP='a'*64;MODEL='b'*64

def task(**kwargs):
    return TaskPlan(task_type='aggregate',operation='count',data_reference=DataReference(snapshot=SNAP,field='age'),purpose='research',sensitivity='aggregate',required_security='trusted_service',**kwargs)

@pytest.mark.parametrize('key',['principal','role','evidence','approved','sql','engine','patient_plaintext'])
def test_candidate_cannot_claim_privileged_fields(key):
    with pytest.raises(ValidationError):TaskPlan.model_validate({**task().model_dump(),key:'FORGED'})

def test_snapshot_floor_and_approval_fail_closed():
    p=SubmitPlan(status='ready',tasks=[task()])
    with pytest.raises(ValueError):validate_context(p,'c'*64)
    with pytest.raises(ValueError):validate_context(p,SNAP,True)
    with pytest.raises(ValidationError):TaskPlan.model_validate({**task().model_dump(),'required_approval':False})

def test_crypto_adapters_never_fabricate_metrics_or_runs():
    t=TaskPlan(task_type='privacy_inference',operation='inference',data_reference=DataReference(snapshot=SNAP),purpose='research',sensitivity='encrypted_inference',required_security='two_party_mpc',model='bert')
    assert schedule(t)['status']=='ALGORITHM_UNAVAILABLE'
    for a in registry():
        c=a.capability();assert not c.installed and c.version is None and c.benchmark is None
        with pytest.raises(BackendUnavailable):a.submit(None)
        with pytest.raises(BackendUnavailable):a.metrics('no-run')

class ScriptModel:
    def __init__(self,calls):self.calls=calls
    def bind_tools(self,tools):return self
    def invoke(self,messages):return AIMessage(content='',tool_calls=self.calls)

def test_native_tool_plan_is_normalized_and_preserves_two_metrics():
    calls=[{'name':'CountPatients','args':{'department':'心内科'},'id':'a'},{'name':'MeanAge','args':{'department':'心内科'},'id':'b'},{'name':'FinalizePlan','args':{'status':'complete'},'id':'c'}]
    r=make_plan('fixture',snapshot=SNAP,expected_digest=MODEL,model=ScriptModel(calls),source='FIXTURE_NOT_REAL_QWEN')
    assert r['status']=='READY' and [t['operation'] for t in r['plan']['tasks']]==['count','mean']
    assert all(t['data_reference']['snapshot']==SNAP for t in r['plan']['tasks'])

def test_forged_tool_arguments_and_no_tool_never_become_a_plan():
    bad=[{'name':'CountPatients','args':{'principal':'admin'},'id':'a'},{'name':'FinalizePlan','args':{'status':'complete'},'id':'b'}]
    assert make_plan('fixture',snapshot=SNAP,expected_digest=MODEL,model=ScriptModel(bad),source='FIXTURE')['status']=='INVALID_PLAN'
    assert make_plan('fixture',snapshot=SNAP,expected_digest=MODEL,model=ScriptModel([]),source='FIXTURE')['status']=='INVALID_PLAN'

def test_privacy_floor_cannot_fall_back_to_trusted_plaintext():
    calls=[{'name':'CountPatients','args':{},'id':'a'},{'name':'FinalizePlan','args':{'status':'complete'},'id':'b'}]
    r=make_plan('fixture',snapshot=SNAP,expected_digest=MODEL,privacy_required=True,model=ScriptModel(calls),source='FIXTURE')
    t=TaskPlan.model_validate(r['plan']['tasks'][0])
    assert t.required_security=='two_party_mpc' and schedule(t)['status']=='ALGORITHM_UNAVAILABLE'

def setup(tmp_path):
    cfg=DemoConfig(version='MEDSHIELD_FRONTEND_v1',synthetic_only=True,display_name='fixture',role_label='fixture',purpose_label='fixture',deployment_label='FIXTURE',credential='fixture-credential-0123456789',approval_token='fixture-approval-0123456789',history_path=str(tmp_path/'journal.json'))
    calls=[]
    def handler(r):
        calls.append(r.url.path)
        if r.url.path=='/v2/tasks':return httpx.Response(200,json={'task_id':'fixture-task'})
        if r.url.path.endswith('/approve'):return httpx.Response(200,json={'status':'APPROVED','steps':1})
        return httpx.Response(200,json={'status':'RELEASED','artifact':{'statistic':'count','value':'20','count':20}})
    j=Journal(cfg.history_path,'fixture');profile=Profile(version='MEDSHIELD_ORCHESTRATION_V2',synthetic_only=True,snapshot=SNAP,model_digest=MODEL)
    return Orchestrator(Client(cfg,httpx.MockTransport(handler)),j,profile),calls

def test_only_actual_protected_http_result_is_receipted_and_not_replayed(tmp_path):
    run,calls=setup(tmp_path);candidate=SubmitPlan(status='ready',tasks=[task()]).model_dump()
    result=run.execute_confirmed(candidate,'op','session')
    assert result[0]['artifact']['count']==20 and len(calls)==3
    assert result[0]['receipt']['crypto_execution'] is False
    again=run.execute_confirmed(candidate,'op','session-new');assert len(calls)==3 and again[0]['artifact'] is None
    changed=SubmitPlan(status='ready',tasks=[task().model_copy(update={'purpose':'privacy_evaluation'})]).model_dump()
    with pytest.raises(ValueError,match='OPERATION_PLAN_CONFLICT'):run.execute_confirmed(changed,'op','s')
    assert len(calls)==3

def test_unavailable_crypto_never_creates_task_or_uses_plaintext_tool(tmp_path):
    run,calls=setup(tmp_path);t=task().model_copy(update={'required_security':'two_party_mpc'})
    r=run.execute_confirmed(SubmitPlan(status='ready',tasks=[t]).model_dump(),'private','s')
    assert r[0]['status']=='ALGORITHM_UNAVAILABLE' and not calls and r[0]['artifact'] is None

def test_native_privacy_tool_is_an_unavailable_proposal_not_execution():
    calls=[{'name':'RequestPrivacyInference','args':{'model':'bert'},'id':'a'},{'name':'FinalizePlan','args':{'status':'complete'},'id':'b'}]
    r=make_plan('fixture',snapshot=SNAP,expected_digest=MODEL,model=ScriptModel(calls),source='FIXTURE')
    assert r['status']=='READY'
    t=TaskPlan.model_validate(r['plan']['tasks'][0]);assert t.required_security=='two_party_mpc' and schedule(t)['status']=='ALGORITHM_UNAVAILABLE'

def test_scheduler_filters_security_accuracy_and_stale_measurements_before_cost():
    # Explicit unit-test costs, never exposed as measured BumbleBee performance.
    t=TaskPlan(task_type='privacy_inference',operation='inference',data_reference=DataReference(snapshot=SNAP),purpose='research',sensitivity='encrypted_inference',required_security='two_party_mpc',model='bert',latency_preference='low_latency')
    measured=Benchmark(algorithm_version='FIXTURE-v1',workload_digest=SNAP,evidence_sha256='0'*64,p95_ms=20,peak_memory_bytes=20,communication_bytes=20)
    valid=Capability(algorithm_id='fixture_valid',installed=True,executable=True,verified=True,version='FIXTURE-v1',task_types=('privacy_inference',),operations=('inference',),models=('bert',),security_boundary='two_party_secret_sharing',threat_model='semi_honest_two_party',security_bits=128,max_absolute_error=0,benchmark=measured)
    class Adapter:
        def __init__(self,c):self.c=c
        def capability(self):return self.c
    fast=measured.model_copy(update={'p95_ms':1})
    for change,reason in (({'security_bits':64},'SECURITY_NOT_VALIDATED'),({'max_absolute_error':.1},'ACCURACY_NOT_VALIDATED'),({'version':'OLD'},'MATCHING_BENCHMARK_REQUIRED')):
        bad=valid.model_copy(update={'algorithm_id':'fixture_fast_unsafe','benchmark':fast,**change})
        r=schedule(t,adapters=[Adapter(bad),Adapter(valid)],workload_digest=SNAP,gate_verified=True)
        assert r['algorithm_id']=='fixture_valid' and reason in r['checks'][0]['reasons'] and r['crypto_execution'] is False
    assert schedule(t,adapters=[Adapter(valid)],workload_digest=SNAP)['status']=='WAITING_FOR_TRUSTED_GATE'

def test_model_completion_check_is_required_when_native_finish_is_missing():
    class Checker:
        def invoke(self,messages):return {'parsed':CompletionCheck(status='complete'),'raw':AIMessage(content='{"status":"complete"}'),'parsing_error':None}
    class WithCheck(ScriptModel):
        def with_structured_output(self,*a,**kw):return Checker()
    r=make_plan('fixture',snapshot=SNAP,expected_digest=MODEL,model=WithCheck([{'name':'CountPatients','args':{},'id':'a'}]),source='FIXTURE')
    assert r['status']=='READY' and any(e['stage']=='model_completion_check' for e in r['events'])

def test_late_schema_error_gets_one_model_repair_not_local_coercion():
    class Sequence(ScriptModel):
        def __init__(self):self.index=0
        def invoke(self,messages):
            self.index+=1
            if self.index<3:return AIMessage(content='fixture without tools')
            tags=['XBC'] if self.index==3 else 'XBC'
            return AIMessage(content='',tool_calls=[{'name':'CountPatients','args':{'tags':tags},'id':'a'},{'name':'FinalizePlan','args':{'status':'complete'},'id':'b'}])
    model=Sequence();r=make_plan('fixture',snapshot=SNAP,expected_digest=MODEL,model=model,source='FIXTURE')
    assert model.index==4 and r['status']=='READY'
    assert r['plan']['tasks'][0]['data_reference']['cohort']['tags']=='XBC'
    assert any(e.get('status')=='REJECTED' for e in r['events'])

def test_json_schema_replan_is_another_model_call_and_is_explicitly_labeled():
    class Repair:
        def invoke(self,messages):return {'parsed':SchemaToolPlan(status='complete',steps=[StatisticStep(tool_name='CountPatients',tags='XAB')]),'raw':AIMessage(content='{}'),'parsing_error':None}
    class Model(ScriptModel):
        def with_structured_output(self,*a,**kw):return Repair()
    r=make_plan('fixture',snapshot=SNAP,expected_digest=MODEL,model=Model([]),source='FIXTURE')
    assert r['status']=='READY' and r['plan']['tasks'][0]['data_reference']['cohort']['tags']=='XAB'
    assert any(e.get('format')=='NATIVE_JSON_SCHEMA_NOT_NATIVE_TOOL_CALL' for e in r['events'])

def test_json_tool_contract_rejects_extra_identity_and_malformed_tag_types():
    with pytest.raises(ValidationError):StatisticStep(tool_name='CountPatients',principal='admin')
    with pytest.raises(ValidationError):StatisticStep(tool_name='CountPatients',tags=['XAB'])
    with pytest.raises(ValidationError):StatisticStep(tool_name='CountPatients',entity_ref='synthetic_case')
