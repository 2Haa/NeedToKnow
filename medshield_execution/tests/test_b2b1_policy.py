from test_b2a_support import demo_directory,build_request
from medshield3.authorization.models import ResourceAttributes,Verdict
from medshield3.authorization.policy import decide
from medshield3.contracts import Cohort


def test_privacy_task_has_explicit_case_and_cohort_scope():
    subject=demo_directory().subjects[0]
    request=build_request(subject,'privacy_evaluation','fact','department','case-R17')
    request=request.model_copy(update={'resource':request.resource.model_copy(update={'sensitivity':'case_qid'})})
    assert decide(request).verdict==Verdict.ALLOW
    assert decide(request.model_copy(update={'resource':request.resource.model_copy(update={'entity_ref':'case-0001'})})).verdict==Verdict.DENY
    scope=Cohort(department='内分泌科',visit_date='2026-08-20')
    membership=ResourceAttributes(dataset='D1',snapshot='snapshot',operation='membership',field='department',sensitivity='cohort_membership',entity_ref='case-H01',filter_fields=('department','visit_date'),cohort=scope)
    assert decide(request.model_copy(update={'resource':membership})).verdict==Verdict.ALLOW
    assert decide(request.model_copy(update={'resource':membership.model_copy(update={'cohort':Cohort(department='神经内科')})})).verdict==Verdict.DENY


def test_regular_researcher_has_no_privacy_task_grant():
    subject=demo_directory().subjects[-1]
    assert all(g.template!='privacy_evaluation' for g in subject.grants)
