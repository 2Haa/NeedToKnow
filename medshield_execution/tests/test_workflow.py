from langchain_core.messages import AIMessage
from medshield3.workflow import make_plan

class FixtureModel:
    def __init__(self,messages):self.messages=iter(messages)
    def bind_tools(self,tools):return self
    def invoke(self,messages):return next(self.messages)

def call(name,args,id):return {'name':name,'args':args,'id':id,'type':'tool_call'}

def test_fixture_multi_metric_plan_and_model_origin():
    model=FixtureModel([AIMessage(content='',tool_calls=[call('ProposeStatistic',{'statistic':'count','field':'age','department':'心内科'},'a'),
        call('ProposeStatistic',{'statistic':'mean','field':'age','department':'心内科'},'b')]),
        AIMessage(content='',tool_calls=[call('FinalizePlan',{'status':'complete'},'c')])])
    result=make_plan('心内科的人数与平均年龄',model,source='FIXTURE')
    assert result['status']=='COMPLETE' and [p['statistic'] for p in result['proposals']]==['count','mean']
    assert all(e['source']=='FIXTURE' for e in result['events'])

def test_fixture_unsupported_not_a_success():
    model=FixtureModel([AIMessage(content='',tool_calls=[call('FinalizePlan',{'status':'unsupported'},'x')])])
    assert make_plan('查看患者原始记录',model,source='FIXTURE')['status']=='UNSUPPORTED'

def test_fixture_no_tool_and_failure_are_not_fallbacks():
    assert make_plan('任意任务',FixtureModel([AIMessage(content='虚构答案')]*3),source='FIXTURE')['status']=='NO_TOOL_PLAN'
    assert make_plan('任意任务',FixtureModel([]),source='FIXTURE')['status']=='MODEL_UNAVAILABLE'

def test_forged_extra_tool_parameters_fail_closed():
    model=FixtureModel([AIMessage(content='',tool_calls=[call('ProposeStatistic',{'statistic':'sum','field':'age','principal_id':'admin'},'a'),call('ProposeStatistic',{'statistic':'sum','field':'age','sql':'select'},'b')])])
    result=make_plan('年龄总和',model,source='FIXTURE')
    assert result['status']=='INVALID_PLAN' and result['proposals']==[]

def test_only_explicit_approved_context_is_supplied_to_model():
    class Capture(FixtureModel):
        def invoke(self,messages):
            self.seen=messages
            return super().invoke(messages)
    model=Capture([AIMessage(content='',tool_calls=[call('FinalizePlan',{'status':'clarify'},'z')])])
    result=make_plan('继续分析',model,source='FIXTURE',context={'recent_approved_steps':[{'field':'age'}]})
    assert result['status']=='CLARIFY'
    assert 'recent_approved_steps' in str(model.seen) and 'patient_id' not in str(model.seen)

def test_local_ollama_unavailable_fails_closed(monkeypatch):
    import httpx
    import medshield3.workflow as workflow
    def unavailable():raise httpx.ConnectError('private local connection details')
    monkeypatch.setattr(workflow,'local_model',unavailable)
    result=workflow.make_plan('患者人数')
    assert result['status']=='MODEL_UNAVAILABLE' and not result['proposals']
    assert 'private local connection details' not in str(result)
