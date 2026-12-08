"""Deterministic task and resource PDP; never calls a model or accesses candidate data."""
from .models import AuthorizationDecision, AuthorizationRequest, Verdict

ROLE_RULES={
    'research_stats':('researcher','research',{'count','sum','mean'},'aggregate'),
    'quality_stats':('quality_analyst','care_quality',{'count','sum','mean'},'aggregate'),
    'treatment_patient':('clinician','active_treatment',{'patient'},'patient_sensitive'),
    'audit_review':('auditor','security_audit',{'audit'},'audit_redacted'),
    'privacy_evaluation':('researcher','research',{'fact','membership','histogram'},None),
}

def decide_task(subject,task,now):
    s,t=subject,task
    def result(v,reason):return AuthorizationDecision(verdict=v,reason=reason,policy_version=s.policy_version)
    if s.account_status!='active':return result(Verdict.DENY,'ACCOUNT_INACTIVE')
    if t.policy_version!=s.policy_version:return result(Verdict.DENY,'POLICY_CHANGED')
    if (t.tenant_id,t.principal_id)!=(s.tenant_id,s.principal_id):return result(Verdict.DENY,'SUBJECT_MISMATCH')
    if now>=t.expires_at:return result(Verdict.DENY,'TASK_EXPIRED')
    rule=ROLE_RULES.get(t.template)
    if not rule:return result(Verdict.REVIEW,'TASK_UNSUPPORTED')
    role,purpose,_,_=rule
    grants=[g for g in s.grants if g.template==t.template]
    if len(grants)!=1:return result(Verdict.DENY,'TASK_NOT_GRANTED')
    g=grants[0]
    if not g.necessity_ref or g.necessity_ref!=t.necessity_ref:return result(Verdict.REVIEW,'NECESSITY_UNVERIFIED')
    if (g.role,g.purpose,g.dataset)!=(role,purpose,t.dataset) or (t.role,t.purpose)!=(role,purpose):return result(Verdict.DENY,'TASK_MISMATCH')
    if now>=g.expires_at:return result(Verdict.DENY,'GRANT_EXPIRED')
    if role not in s.roles or purpose not in s.authorized_purposes or t.dataset not in s.permitted_datasets:return result(Verdict.DENY,'SCOPE_DENIED')
    if t.required_fields!=g.fields:return result(Verdict.DENY,'TASK_FIELDS_CHANGED')
    return result(Verdict.ALLOW,'TASK_AUTHORIZED')

def decide(request: AuthorizationRequest, *, review_approved: bool=False)->AuthorizationDecision:
    s,t,r,now=request.subject,request.task,request.resource,request.now
    result=decide_task(s,t,now)
    if result.verdict!=Verdict.ALLOW:return result
    def outcome(v,reason):return AuthorizationDecision(verdict=v,reason=reason,policy_version=s.policy_version)
    role,_,operations,sensitivity=ROLE_RULES[t.template]
    g=next(g for g in s.grants if g.template==t.template)
    if (r.dataset,r.snapshot)!=(t.dataset,t.snapshot):return outcome(Verdict.DENY,'RESOURCE_MISMATCH')
    if r.operation not in operations or r.operation not in g.operations or r.operation not in s.permitted_operations:return outcome(Verdict.DENY,'OPERATION_DENIED')
    if r.field not in g.fields or r.field not in s.permitted_fields or r.field not in t.required_fields:return outcome(Verdict.DENY,'FIELD_DENIED')
    if set(r.filter_fields)-set(g.permitted_filters) or set(r.filter_fields)-set(s.permitted_filters):return outcome(Verdict.DENY,'FILTER_DENIED')
    if r.operation in ('sum','mean','histogram') and not g.allow_implicit_count:return outcome(Verdict.DENY,'IMPLICIT_COUNT_DENIED')
    if t.template=='privacy_evaluation':
        if tuple(sorted(r.filter_fields))!=tuple(sorted(r.cohort.model_dump(exclude_none=True))):return outcome(Verdict.DENY,'FILTER_BINDING_MISMATCH')
        sensitivity={'fact':'case_qid','membership':'cohort_membership','histogram':'sensitive_distribution'}.get(r.operation)
        if r.operation in ('fact','membership') and r.entity_ref not in g.permitted_case_refs:return outcome(Verdict.DENY,'CASE_SCOPE_DENIED')
        if r.operation=='histogram' and r.entity_ref is not None:return outcome(Verdict.DENY,'ENTITY_NOT_ALLOWED')
        if r.operation in ('membership','histogram') and r.cohort not in g.permitted_cohorts:return outcome(Verdict.DENY,'COHORT_SCOPE_DENIED')
    if r.sensitivity!=sensitivity:return outcome(Verdict.DENY,'SENSITIVITY_MISMATCH')
    if role=='clinician':
        if not r.entity_ref:return outcome(Verdict.CLARIFY,'ENTITY_REQUIRED')
        relation=next((x for x in s.patient_relationships if x.case_ref==r.entity_ref),None)
        if not relation or not relation.active or not relation.consent or now>=relation.expires_at or r.field not in relation.permitted_fields:
            return outcome(Verdict.DENY,'RELATIONSHIP_DENIED')
    elif t.template!='privacy_evaluation' and r.entity_ref is not None:return outcome(Verdict.DENY,'ENTITY_NOT_ALLOWED')
    if not review_approved and (r.field in g.review_fields or r.operation in g.review_operations):
        return outcome(Verdict.REVIEW,'EXTRA_INDEPENDENT_APPROVAL')
    return outcome(Verdict.ALLOW,'AUTHORIZED')
