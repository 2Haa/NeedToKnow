from langchain_core.messages import AIMessage
from medshield3.workflow import make_plan
from test_workflow import FixtureModel,call

def test_audit_planner_only_proposes_fixed_metadata():
    model=FixtureModel([AIMessage(content='',tool_calls=[call('GetAuditStatus',{},'a'),call('FinalizePlan',{'status':'complete'},'b')])])
    plan=make_plan('查询脱敏安全状态',model,source='FIXTURE')
    assert plan['status']=='COMPLETE' and plan['proposals']==[{'statistic':'audit','field':'audit_status'}]

def test_audit_planner_rejects_window_and_sql_parameters():
    model=FixtureModel([AIMessage(content='',tool_calls=[call('GetAuditStatus',{'window':'today','sql':'select'},'a'),call('FinalizePlan',{'status':'complete'},'b')])])
    plan=make_plan('查询脱敏安全状态',model,source='FIXTURE')
    assert plan['status']=='INVALID_PLAN' and not plan['proposals']
