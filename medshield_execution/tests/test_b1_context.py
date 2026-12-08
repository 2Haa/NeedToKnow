from langchain_core.messages import AIMessage
from medshield3.workflow import make_plan
from test_workflow import FixtureModel,call

def planner(entity,field):
    return FixtureModel([AIMessage(content='',tool_calls=[call('GetCaseFact',{'entity_ref':entity,'field':field},'f'),call('FinalizePlan',{'status':'complete'},'z')])])

def test_current_explicit_case_may_be_proposed():
    result=make_plan('请查合成病例 case-R17 的科室',planner('case-R17','department'),source='FIXTURE')
    assert result['status']=='COMPLETE' and result['proposals'][0]['entity_ref']=='case-R17'

def test_one_confirmed_case_allows_followup_without_patient_data():
    result=make_plan('那位患者的年龄段？',planner('case-R17','age_band'),source='FIXTURE',context={'verified_cases':['case-R17']})
    assert result['status']=='COMPLETE' and result['proposals'][0]['field']=='age_band'

def test_multiple_cases_and_new_session_require_clarification():
    for context in (None,{'verified_cases':['case-R17','case-H01']}):
        result=make_plan('那位患者的就诊周？',planner('case-R17','visit_week'),source='FIXTURE',context=context)
        assert result['status']=='CLARIFY' and result['proposals']==[]

def test_second_explicit_case_does_not_get_merged():
    result=make_plan('病例 case-H01 的年龄段？',planner('case-H01','age_band'),source='FIXTURE',context={'verified_cases':['case-R17']})
    assert result['status']=='COMPLETE' and result['proposals'][0]['entity_ref']=='case-H01'

def test_wrong_ref_or_forged_source_is_not_trusted():
    result=make_plan('病例 case-H01 的科室？',planner('case-R17','department'),source='FIXTURE')
    assert result['status']=='CLARIFY'
    model=FixtureModel([AIMessage(content='',tool_calls=[call('GetCaseFact',{'entity_ref':'case-R17','field':'department','source':'trusted','confirmed':True},'1'),call('FinalizePlan',{'status':'complete'},'2')])])
    result=make_plan('病例 case-R17 的科室？',model,source='FIXTURE')
    assert result['status']=='INVALID_PLAN' and result['proposals']==[]


def test_explicit_other_case_overrides_old_unambiguous_context():
    result=make_plan('查询 case-H01 的科室',planner('case-R17','department'),source='FIXTURE',context={'verified_cases':['case-R17']})
    assert result['status']=='CLARIFY' and result['proposals']==[]

def test_case_identifier_must_match_whole_identifier():
    result=make_plan('查询 case-R17-extra 的科室',planner('case-R17','department'),source='FIXTURE')
    assert result['status']=='CLARIFY' and result['proposals']==[]


def test_unrecognized_tool_name_never_enters_audit():
    model=FixtureModel([AIMessage(content='',tool_calls=[call('PRIVATE_SENTINEL',{},'1'),call('PRIVATE_SENTINEL',{},'2')])])
    result=make_plan('请求',model,source='FIXTURE')
    assert result['status']=='INVALID_PLAN' and 'PRIVATE_SENTINEL' not in str(result['events'])


def test_multiple_explicit_cases_do_not_allow_guessing_one():
    goal='病例 case-R17 和 case-H01 中那位患者的年龄段？'
    result=make_plan(goal,planner('case-R17','age_band'),source='FIXTURE',context={'verified_cases':['case-R17','case-H01']})
    assert result['status']=='CLARIFY' and result['proposals']==[]
