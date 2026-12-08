"""Generate explicit, one-use SYNTHETIC task evidence; not hospital evidence."""
import hashlib,json,secrets,time
from pathlib import Path
from .directory import PinnedDirectory
from .evidence import EvidenceCatalog,TrustedTaskEvidence
from ..contracts import Cohort


def demo_catalog(directory_path,directory_pin,deployment_pin,output,*,per_grant=12,catalog_version=1):
    if not 1<=per_grant<=200:raise ValueError('INVALID_COUNT')
    directory=PinnedDirectory(directory_path,directory_pin).read();now=time.time();records=[]
    for subject in directory.subjects:
        for grant in subject.grants:
            if grant.template=='audit_review':continue
            if grant.template=='treatment_patient':
                cases=tuple(r.case_ref for r in subject.patient_relationships if r.active and r.consent and r.expires_at>now)
                cohorts=()
            elif grant.template=='privacy_evaluation':cases=grant.permitted_case_refs;cohorts=grant.permitted_cohorts
            else:
                cases=();candidate=(Cohort(),Cohort(department='心内科'),Cohort(department='内分泌科'),Cohort(exclude_protected='true'))
                cohorts=tuple(c for c in candidate if set(c.model_dump(exclude_none=True))<=set(grant.permitted_filters) and set(c.model_dump(exclude_none=True))<=set(subject.permitted_filters))
            for _ in range(per_grant):
                records.append(TrustedTaskEvidence(evidence_id=secrets.token_hex(16),tenant_id=subject.tenant_id,principal_id=subject.principal_id,task_template=grant.template,purpose=grant.purpose,dataset=grant.dataset,permitted_operations=grant.operations,necessary_fields=grant.fields,permitted_patient_scope=cases,permitted_cohort_scope=cohorts,business_task_reference=grant.necessity_ref,issued_at=now-1,expires_at=min(grant.expires_at,now+86400),evidence_version=1,policy_version=directory.policy_version,trusted_issuer='synthetic-host'))
    raw=EvidenceCatalog(catalog_version=catalog_version,deployment_pin=deployment_pin,directory_pin=directory_pin,policy_version=directory.policy_version,records=tuple(records)).model_dump_json().encode('utf-8')
    path=Path(output);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f:f.write(raw)
    return hashlib.sha256(raw).hexdigest()

if __name__=='__main__':
    import argparse,os
    p=argparse.ArgumentParser(description='Create SYNTHETIC one-use evidence; not for real clinical use')
    p.add_argument('--directory',required=True);p.add_argument('--output',required=True);p.add_argument('--per-grant',type=int,default=12);p.add_argument('--catalog-version',type=int,default=1)
    a=p.parse_args();print('MEDSHIELD_EVIDENCE_PIN='+demo_catalog(a.directory,os.environ.get('MEDSHIELD_DIRECTORY_PIN',''),os.environ.get('MEDSHIELD_DEPLOYMENT_PIN',''),a.output,per_grant=a.per_grant,catalog_version=a.catalog_version))
