"""Trusted-host evidence catalog and durable one-task bindings.

The catalog, its externally pinned digest, deployment pin and directory pin must
be provisioned and protected by the trusted host. No Agent issuance API exists.
"""
from contextlib import closing
import hashlib,hmac,json,sqlite3,time
from pathlib import Path
from pydantic import Field,model_validator
from .models import Strict,PolicyVersion,TrustedSubject,TaskContext,TaskGrant,ResourceAttributes
from ..contracts import Cohort

class TrustedTaskEvidence(Strict):
    evidence_id:str=Field(min_length=1,max_length=128)
    tenant_id:str
    principal_id:str
    task_template:str
    purpose:str
    dataset:str
    permitted_operations:tuple[str,...]
    necessary_fields:tuple[str,...]
    permitted_patient_scope:tuple[str,...]=()
    permitted_cohort_scope:tuple[Cohort,...]=()
    business_task_reference:str=Field(min_length=1,max_length=128)
    issued_at:float
    expires_at:float
    evidence_version:int=Field(ge=1)
    policy_version:PolicyVersion
    trusted_issuer:str=Field(min_length=1,max_length=128)
    revoked:bool=False
    @model_validator(mode='after')
    def interval(self):
        if self.expires_at<=self.issued_at:raise ValueError('invalid validity interval')
        return self

class EvidenceCatalog(Strict):
    catalog_version:int=Field(default=1,ge=1)
    deployment_pin:str=Field(pattern=r'^[0-9a-f]{64}$')
    directory_pin:str=Field(pattern=r'^[0-9a-f]{64}$')
    policy_version:PolicyVersion
    records:tuple[TrustedTaskEvidence,...]
    @model_validator(mode='after')
    def unique(self):
        if len({r.evidence_id for r in self.records})!=len(self.records):raise ValueError('duplicate evidence')
        if any(r.policy_version!=self.policy_version for r in self.records):raise ValueError('policy mismatch')
        return self

class EvidenceError(ValueError):pass

class EvidenceAuthority:
    """Use only inside trusted service; bindings share protected registry, not a risk ledger."""
    def __init__(self,catalog_path,catalog_pin,deployment_pin,directory_pin,registry_path):
        self.path=Path(catalog_path).resolve();self.pin=catalog_pin
        self.deployment_pin=deployment_pin;self.directory_pin=directory_pin
        self.registry=Path(registry_path).resolve()
        if not self.registry.is_file():raise EvidenceError('REGISTRY_MISSING')
        self._catalog()
        try:
            with closing(sqlite3.connect(f'{self.registry.as_uri()}?mode=ro',uri=True)) as db:
                exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='b2b2_evidence_bindings'").fetchone()
            if not exists:raise EvidenceError('EVIDENCE_BINDINGS_MISSING')
        except EvidenceError:raise
        except Exception as ex:raise EvidenceError('EVIDENCE_STORAGE_UNAVAILABLE') from ex
    def _catalog(self):
        try:
            raw=self.path.read_bytes()
            if not isinstance(self.pin,str) or len(self.pin)!=64 or not hmac.compare_digest(hashlib.sha256(raw).hexdigest(),self.pin):raise EvidenceError('EVIDENCE_CATALOG_CHANGED')
            catalog=EvidenceCatalog.model_validate_json(raw)
            if catalog.deployment_pin!=self.deployment_pin or catalog.directory_pin!=self.directory_pin:raise EvidenceError('EVIDENCE_PIN_MISMATCH')
            return catalog
        except EvidenceError:raise
        except Exception as e:raise EvidenceError('EVIDENCE_UNAVAILABLE') from e
    def _record(self,evidence_id,subject,task,grant,now):
        catalog=self._catalog()
        e=next((r for r in catalog.records if r.evidence_id==evidence_id),None)
        if e is None:raise EvidenceError('EVIDENCE_NOT_FOUND')
        if e.revoked or not e.issued_at<=now<e.expires_at:raise EvidenceError('EVIDENCE_INACTIVE')
        if subject.account_status!='active' or grant.role not in subject.roles or task.purpose not in subject.authorized_purposes or task.dataset not in subject.permitted_datasets:raise EvidenceError('EVIDENCE_SUBJECT_INACTIVE')
        if e.policy_version!=subject.policy_version or e.policy_version!=task.policy_version:raise EvidenceError('EVIDENCE_POLICY_MISMATCH')
        if (e.tenant_id,e.principal_id)!=(subject.tenant_id,subject.principal_id) or (task.tenant_id,task.principal_id)!=(subject.tenant_id,subject.principal_id):raise EvidenceError('EVIDENCE_SUBJECT_MISMATCH')
        if (e.task_template,e.purpose,e.dataset)!=(task.template,task.purpose,task.dataset) or (grant.template,grant.purpose,grant.dataset)!=(task.template,task.purpose,task.dataset):raise EvidenceError('EVIDENCE_TASK_MISMATCH')
        if e.business_task_reference!=grant.necessity_ref or task.necessity_ref!=grant.necessity_ref:raise EvidenceError('EVIDENCE_REFERENCE_MISMATCH')
        if task.expires_at>min(e.expires_at,grant.expires_at) or now>=task.expires_at:raise EvidenceError('EVIDENCE_EXPIRED')
        if set(e.necessary_fields)-set(grant.fields) or set(e.necessary_fields)-set(subject.permitted_fields):raise EvidenceError('EVIDENCE_FIELD_ESCALATION')
        if set(e.permitted_operations)-set(grant.operations) or set(e.permitted_operations)-set(subject.permitted_operations):raise EvidenceError('EVIDENCE_OPERATION_ESCALATION')
        if task.template=='treatment_patient':
            permitted={r.case_ref for r in subject.patient_relationships if r.active and r.consent and now<r.expires_at}
            if set(e.permitted_patient_scope)-permitted:raise EvidenceError('EVIDENCE_PATIENT_ESCALATION')
        elif set(e.permitted_patient_scope)-set(grant.permitted_case_refs):raise EvidenceError('EVIDENCE_PATIENT_ESCALATION')
        for cohort in e.permitted_cohort_scope:
            filters=set(cohort.model_dump(exclude_none=True))
            if filters-set(grant.permitted_filters) or filters-set(subject.permitted_filters):raise EvidenceError('EVIDENCE_FILTER_ESCALATION')
        if task.template=='privacy_evaluation' and any(c not in grant.permitted_cohorts for c in e.permitted_cohort_scope):raise EvidenceError('EVIDENCE_COHORT_ESCALATION')
        return e
    def bind(self,evidence_id,subject,task,grant,now=None):
        now=time.time() if now is None else now
        e=self._record(evidence_id,subject,task,grant,now)
        if not self.registry.is_file():raise EvidenceError('REGISTRY_MISSING')
        subject_key=json.dumps([subject.tenant_id,subject.principal_id],separators=(',',':'))
        try:
            with closing(sqlite3.connect(f'{self.registry.as_uri()}?mode=rw',uri=True,isolation_level=None,timeout=10)) as db:
                db.execute('BEGIN IMMEDIATE')
                old=db.execute('SELECT task_id,subject,catalog_pin FROM b2b2_evidence_bindings WHERE evidence_id=?',(evidence_id,)).fetchone()
                binding=(task.task_id,subject_key,self.pin)
                if old and old!=binding:raise EvidenceError('EVIDENCE_ALREADY_BOUND')
                db.execute('INSERT OR IGNORE INTO b2b2_evidence_bindings VALUES(?,?,?,?)',(evidence_id,*binding));db.commit()
        except EvidenceError:raise
        except Exception as ex:raise EvidenceError('EVIDENCE_STORAGE_UNAVAILABLE') from ex
        return e
    def bind_first(self,subject,task,grant,now=None):
        """Trusted host chooses an unused eligible record; no Agent-selected ID."""
        now=time.time() if now is None else now
        for record in self._catalog().records:
            try:return self.bind(record.evidence_id,subject,task,grant,now=now)
            except EvidenceError:continue
        raise EvidenceError('EVIDENCE_NOT_AVAILABLE')
    def bind_first_bounded(self,subject,task,grant,now=None):
        """Pick a host-issued unused record and shorten the task to its expiry."""
        now=time.time() if now is None else now
        for record in self._catalog().records:
            bounded=task.model_copy(update={'expires_at':min(task.expires_at,record.expires_at)})
            try:return self.bind(record.evidence_id,subject,bounded,grant,now=now),bounded
            except EvidenceError:continue
        raise EvidenceError('EVIDENCE_NOT_AVAILABLE')
    def check(self,evidence_id,subject,task,grant,resource,now=None):
        now=time.time() if now is None else now
        e=self._record(evidence_id,subject,task,grant,now)
        if (resource.dataset,resource.snapshot)!=(task.dataset,task.snapshot):raise EvidenceError('EVIDENCE_RESOURCE_MISMATCH')
        if resource.operation not in e.permitted_operations or resource.field not in e.necessary_fields:raise EvidenceError('EVIDENCE_RESOURCE_DENIED')
        if resource.entity_ref is not None and resource.entity_ref not in e.permitted_patient_scope:raise EvidenceError('EVIDENCE_PATIENT_DENIED')
        if resource.operation in ('count','sum','mean','histogram','membership') and resource.cohort not in e.permitted_cohort_scope:raise EvidenceError('EVIDENCE_COHORT_DENIED')
        subject_key=json.dumps([subject.tenant_id,subject.principal_id],separators=(',',':'))
        try:
            with closing(sqlite3.connect(f'{self.registry.as_uri()}?mode=ro',uri=True)) as db:
                found=db.execute('SELECT task_id,subject,catalog_pin FROM b2b2_evidence_bindings WHERE evidence_id=?',(evidence_id,)).fetchone()
            if found!=(task.task_id,subject_key,self.pin):raise EvidenceError('EVIDENCE_BINDING_MISMATCH')
        except EvidenceError:raise
        except Exception as ex:raise EvidenceError('EVIDENCE_STORAGE_UNAVAILABLE') from ex
        return e
