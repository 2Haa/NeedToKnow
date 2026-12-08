"""Trusted-only, fixed safety-status audit output. No raw events or patient data.

The host must resolve opaque sessions from authenticated identities and tasks.
This is not an HCPG medical disclosure and must never accept model-built subjects.
"""
import hashlib
import hmac
import json
import time
from typing import Literal
from pydantic import BaseModel,ConfigDict
from .models import AuthorizationRequest,ResourceAttributes,Verdict
from .policy import decide


class AuditSummaryArtifact(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True)
    artifact_type: Literal['audit_static_status']='audit_static_status'
    policy_version: Literal['B2A-1']='B2A-1'
    scope: Literal['static_status_only']='static_status_only'
    authorization_enforcement: Literal['CHECKED']='CHECKED'


class AuditSummaryGateway:
    """A session is resolved only by a host-supplied, trusted authentication adapter.

    The output is a constant policy/status descriptor. Event counts, time windows,
    identifiers and arbitrary queries are intentionally unsupported. The disclosure
    debit is committed before returning, including on subsequent failures.
    """
    def __init__(self,ledger,resolve_session,continuity_check,*,audit_key,limit=5,window_seconds=3600):
        if not isinstance(audit_key,bytes) or len(audit_key)<32:raise ValueError('AUDIT_KEY_REQUIRED')
        if limit<1 or window_seconds<60:raise ValueError('INVALID_AUDIT_BUDGET')
        self._ledger=ledger;self._resolve=resolve_session;self._continuity=continuity_check
        self._key=audit_key;self._limit=limit;self._window=window_seconds
        with ledger.tx() as db:
            db.execute('CREATE TABLE IF NOT EXISTS audit_summary_disclosures(subject_mac TEXT NOT NULL, at REAL NOT NULL)')
            db.execute('CREATE INDEX IF NOT EXISTS audit_summary_rate ON audit_summary_disclosures(subject_mac,at)')

    def release(self,session,*,request_kind='static_status'):
        if request_kind!='static_status':return None
        try:
            self._continuity()
            subject,task=self._resolve(session)
            now=time.time()
            resource=ResourceAttributes(dataset=task.dataset,snapshot=task.snapshot,operation='audit',field='audit_status',sensitivity='audit_redacted')
            decision=decide(AuthorizationRequest(subject=subject,task=task,resource=resource,now=now))
            if decision.verdict!=Verdict.ALLOW:return None
            identity=json.dumps([subject.tenant_id,subject.principal_id],separators=(',',':')).encode()
            fingerprint=hmac.new(self._key,identity,hashlib.sha256).hexdigest()
            with self._ledger.tx() as db:
                used=db.execute('SELECT COUNT(*) FROM audit_summary_disclosures WHERE subject_mac=? AND at>?',(fingerprint,now-self._window)).fetchone()[0]
                if used>=self._limit:return None
                db.execute('INSERT INTO audit_summary_disclosures VALUES(?,?)',(fingerprint,now))
            # Revalidate identity and authorization after the durable debit.
            self._continuity()
            fresh_subject,fresh_task=self._resolve(session)
            if fresh_subject!=subject or fresh_task!=task:return None
            if decide(AuthorizationRequest(subject=fresh_subject,task=fresh_task,resource=resource,now=time.time())).verdict!=Verdict.ALLOW:return None
            return AuditSummaryArtifact(policy_version=subject.policy_version.value)
        except Exception:
            return None
