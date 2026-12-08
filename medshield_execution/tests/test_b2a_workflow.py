from langchain_core.messages import AIMessage
from test_workflow import FixtureModel,call
from medshield3.workflow import make_plan

def test_patient_proposal_is_structured_and_does_not_claim_privilege():
    model=FixtureModel([AIMessage(content='',tool_calls=[call('GetPatientField',{'entity_ref':'case-H01','field':'disease_label'},'a'),call('FinalizePlan',{'status':'complete'},'b')])])
    plan=make_plan('查询 case-H01 的疾病标签',model,source='FIXTURE')
    assert plan['status']=='COMPLETE' and plan['proposals'][0]['statistic']=='patient'
    assert 'role' not in plan['proposals'][0] and 'purpose' not in plan['proposals'][0]

def test_patient_tool_cannot_forge_scope():
    model=FixtureModel([AIMessage(content='',tool_calls=[call('GetPatientField',{'entity_ref':'case-H01','field':'disease_label','patient_scopes':['*']},'a'),call('FinalizePlan',{'status':'complete'},'b')])])
    plan=make_plan('查询 case-H01 的疾病标签',model,source='FIXTURE')
    assert plan['status']=='INVALID_PLAN' and not plan['proposals']
