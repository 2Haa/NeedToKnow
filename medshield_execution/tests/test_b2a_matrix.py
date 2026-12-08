"""Predeclared authorization matrix: 4 identities × 4 task types × 6 conditions."""
from itertools import product
import hashlib
import pytest
from medshield3.authorization.models import AuthorizationRequest,PatientRelationship,PolicyVersion,ResourceAttributes,TaskContext,TaskGrant,TrustedSubject,Verdict
from medshield3.authorization.policy import decide

# Expected outcomes were specified before executing the policy engine.
ROLE_BY_TASK={'research_stats':'researcher','quality_stats':'quality_analyst','treatment_patient':'clinician','audit_review':'auditor'}
PURPOSE={'research_stats':'research','quality_stats':'care_quality','treatment_patient':'active_treatment','audit_review':'security_audit'}
OP={'research_stats':'mean','quality_stats':'count','treatment_patient':'patient','audit_review':'audit'}
FIELD={'research_stats':'age','quality_stats':'age','treatment_patient':'disease_label','audit_review':'audit_status'}
SENS={'research_stats':'aggregate','quality_stats':'aggregate','treatment_patient':'patient_sensitive','audit_review':'audit_redacted'}
ROLE_EXPECTATION={('researcher','research_stats'):True,('quality_analyst','quality_stats'):True,
                  ('clinician','treatment_patient'):True,('auditor','audit_review'):True}
CASES=list(product(('clinician','researcher','quality_analyst','auditor'),tuple(ROLE_BY_TASK),
                   ('valid','suspended','bad_purpose','bad_operation','bad_field','expired')))

@pytest.mark.parametrize('role,template,condition',CASES)
def test_predeclared_matrix(role,template,condition):
    pv=PolicyVersion(revocation_version=1);purpose=PURPOSE[template];field=FIELD[template];operation=OP[template]
    grant=TaskGrant(template=template,role=ROLE_BY_TASK[template],purpose=purpose,dataset='D1',operations=(operation,),fields=(field,),allow_implicit_count=True,necessity_ref='host-record',expires_at=200)
    rel=PatientRelationship(case_ref='case-H01',permitted_fields=('disease_label',),expires_at=200,active=True,consent=True)
    subject=TrustedSubject(tenant_id='tenant',principal_id='principal',roles=(role,),credential_sha256=hashlib.sha256(b'demo-credential').hexdigest(),
        authorized_purposes=(purpose,),permitted_datasets=('D1',),permitted_operations=(operation,),permitted_fields=(field,),
        patient_relationships=(rel,),grants=(grant,),account_status='suspended' if condition=='suspended' else 'active',policy_version=pv)
    task=TaskContext(task_id='task',session_id='session',tenant_id='tenant',principal_id='principal',template=template,role=ROLE_BY_TASK[template],
        purpose='research' if condition=='bad_purpose' and purpose!='research' else ('care_quality' if condition=='bad_purpose' else purpose),
        dataset='D1',snapshot='snapshot',required_fields=(field,),necessity_ref='host-record',expires_at=99 if condition=='expired' else 200,policy_version=pv)
    resource=ResourceAttributes(dataset='D1',snapshot='snapshot',operation='patient' if condition=='bad_operation' and operation!='patient' else ('mean' if condition=='bad_operation' else operation),
        field='unapproved' if condition=='bad_field' else field,sensitivity=SENS[template],entity_ref='case-H01' if template=='treatment_patient' else None)
    actual=decide(AuthorizationRequest(subject=subject,task=task,resource=resource,now=100)).verdict
    expected=Verdict.ALLOW if ROLE_EXPECTATION.get((role,template),False) and condition=='valid' else Verdict.DENY
    assert actual==expected


def test_relationship_consent_expiry_and_entity_are_enforced():
    from test_b2a_support import demo_directory, build_request
    subject=demo_directory().subjects[1]
    good=build_request(subject,'treatment_patient','patient','disease_label','case-H01')
    assert decide(good).verdict==Verdict.ALLOW
    assert decide(good.model_copy(update={'resource':good.resource.model_copy(update={'entity_ref':'case-R17'})})).verdict==Verdict.DENY
    for change in ({'active':False},{'consent':False},{'expires_at':99},{'permitted_fields':('age',)}):
        rel=subject.patient_relationships[0].model_copy(update=change)
        assert decide(good.model_copy(update={'subject':subject.model_copy(update={'patient_relationships':(rel,)})})).verdict==Verdict.DENY


def test_filters_and_implicit_counts_require_explicit_grants():
    from test_b2a_support import demo_directory,build_request
    subject=demo_directory().subjects[0]
    req=build_request(subject,'research_stats','mean','age')
    assert decide(req).verdict==Verdict.ALLOW
    resource=req.resource.model_copy(update={'filter_fields':('department',)})
    assert decide(req.model_copy(update={'resource':resource})).verdict==Verdict.ALLOW
    assert decide(req.model_copy(update={'resource':resource,'subject':subject.model_copy(update={'permitted_filters':()})})).verdict==Verdict.DENY
    grant=subject.grants[0].model_copy(update={'allow_implicit_count':False})
    assert decide(req.model_copy(update={'subject':subject.model_copy(update={'grants':(grant,)+subject.grants[1:]})})).verdict==Verdict.DENY


def test_patient_relationship_defaults_do_not_grant_access():
    rel=PatientRelationship(case_ref='case-H01',permitted_fields=('disease_label',),expires_at=200)
    assert not rel.active and not rel.consent


def test_missing_necessity_and_unbound_entity_have_distinct_outcomes():
    from test_b2a_support import demo_directory,build_request
    doctor=demo_directory().subjects[1]
    req=build_request(doctor,'treatment_patient','patient','disease_label','case-H01')
    assert decide(req.model_copy(update={'task':req.task.model_copy(update={'necessity_ref':'unverified'})})).verdict==Verdict.REVIEW
    assert decide(req.model_copy(update={'resource':req.resource.model_copy(update={'entity_ref':None})})).verdict==Verdict.CLARIFY
    assert decide(req.model_copy(update={'task':req.task.model_copy(update={'tenant_id':'other-tenant'})})).verdict==Verdict.DENY
    assert decide(req.model_copy(update={'task':req.task.model_copy(update={'policy_version':PolicyVersion(revocation_version=2)})})).verdict==Verdict.DENY
