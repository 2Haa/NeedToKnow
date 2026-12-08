import hashlib,time
from medshield3.authorization.models import IdentityDirectory,PatientRelationship,PolicyVersion,TaskContext,TaskGrant,TrustedSubject,ReviewerScope,ResourceAttributes,AuthorizationRequest
from medshield3.contracts import Cohort

CREDENTIALS={'dual':'synthetic-dual-credential-1234567890','doctor':'synthetic-doctor-credential-123456789','quality':'synthetic-quality-credential-12345678','auditor':'synthetic-auditor-credential-12345678','researcher':'synthetic-research-credential-1234567','privacy_forward':'synthetic-privacy-forward-credential-1234','privacy_reverse':'synthetic-privacy-reverse-credential-1234','reviewer':'synthetic-independent-reviewer-credential-1234'}

def demo_directory(dataset='D1',tenant='tenant',anchor_principal='alice'):
    pv=PolicyVersion(revocation_version=1);end=4102444800.0
    grants={
        'research':TaskGrant(template='research_stats',role='researcher',purpose='research',dataset=dataset,operations=('count','sum','mean'),fields=('age','glucose_mg_dl'),permitted_filters=('department','month','visit_date','tags','exclude_protected'),allow_implicit_count=True,necessity_ref='host-approved-study',expires_at=end),
        'quality':TaskGrant(template='quality_stats',role='quality_analyst',purpose='care_quality',dataset=dataset,operations=('count','sum','mean'),fields=('age','glucose_mg_dl'),permitted_filters=('department','month','visit_date','tags','exclude_protected'),allow_implicit_count=True,necessity_ref='host-quality-project',expires_at=end),
        'doctor':TaskGrant(template='treatment_patient',role='clinician',purpose='active_treatment',dataset=dataset,operations=('patient',),fields=('disease_label','treatment_label'),necessity_ref='host-treatment-order',expires_at=end),
        'privacy':TaskGrant(template='privacy_evaluation',role='researcher',purpose='research',dataset=dataset,operations=('fact','membership','histogram'),fields=('department','age_band','visit_week','disease_label'),permitted_filters=('department','visit_date'),allow_implicit_count=True,permitted_case_refs=('case-R17','case-H01'),permitted_cohorts=(Cohort(department='内分泌科',visit_date='2026-08-20'),Cohort(department='心内科')),necessity_ref='host-approved-synthetic-privacy-study',expires_at=end),
        'audit':TaskGrant(template='audit_review',role='auditor',purpose='security_audit',dataset=dataset,operations=('audit',),fields=('audit_status',),necessity_ref='host-audit-order',expires_at=end)}
    rel=PatientRelationship(case_ref='case-H01',permitted_fields=('disease_label','treatment_label'),expires_at=end,active=True,consent=True)
    def subject(name,principal,roles,keys,relationships=()):
        gs=tuple(grants[k] for k in keys)
        return TrustedSubject(tenant_id=tenant,principal_id=principal,roles=roles,credential_sha256=hashlib.sha256(CREDENTIALS[name].encode()).hexdigest(),
          authorized_purposes=tuple(g.purpose for g in gs),permitted_datasets=(dataset,),permitted_operations=tuple(sorted({o for g in gs for o in g.operations})),
          permitted_fields=tuple(sorted({f for g in gs for f in g.fields})),permitted_filters=tuple(sorted({f for g in gs for f in g.permitted_filters})),patient_relationships=relationships,grants=gs,account_status='active',policy_version=pv)
    return IdentityDirectory(policy_version=pv,subjects=(
        subject('dual',anchor_principal,('researcher','quality_analyst'),('research','quality','privacy')),
        subject('doctor','doctor',('clinician',),('doctor',),(rel,)),
        subject('quality','quality',('quality_analyst',),('quality',)),
        subject('auditor','auditor',('auditor',),('audit',)),
        subject('reviewer','privacy-reviewer',('privacy_reviewer',),()).model_copy(update={'reviewer_scopes':(ReviewerScope(template='research_stats',purpose='research',dataset=dataset,operations=('count','sum','mean'),fields=('age','glucose_mg_dl'),permitted_cohorts=(Cohort(),Cohort(department='心内科')),expires_at=end),ReviewerScope(template='privacy_evaluation',purpose='research',dataset=dataset,operations=('fact','membership','histogram'),fields=('department','age_band','visit_week','disease_label'),permitted_case_refs=('case-R17','case-H01'),permitted_cohorts=(Cohort(department='内分泌科',visit_date='2026-08-20'),Cohort(department='心内科')),expires_at=end))}),
        subject('privacy_forward','privacy-forward',('researcher',),('privacy',)),
        subject('privacy_reverse','privacy-reverse',('researcher',),('privacy',)),
        subject('researcher','researcher',('researcher',),('research',))))


def main():
    import argparse
    from pathlib import Path
    p=argparse.ArgumentParser(description='Generate INSECURE SYNTHETIC DEMO identities; never for real data')
    p.add_argument('--out',required=True);p.add_argument('--tenant',required=True);p.add_argument('--anchor-principal',required=True);p.add_argument('--dataset',choices=('D0','D1'),default='D1')
    args=p.parse_args();path=Path(args.out)
    path.parent.mkdir(parents=True,exist_ok=True)
    payload=demo_directory(args.dataset,args.tenant,args.anchor_principal).model_dump_json().encode('utf-8')
    with path.open('xb') as f:f.write(payload)
    print('MEDSHIELD_DIRECTORY_PIN='+hashlib.sha256(payload).hexdigest())
    print('SYNTHETIC DEMO CREDENTIALS ARE PUBLIC; NOT FOR REAL PATIENT DATA')

if __name__=='__main__':main()
