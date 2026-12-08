"""Only supported rule: exact calendar date -> that same calendar month.

This function uses request structure alone and cannot access data, outcomes,
ledger or policy secrets. It does not approve, execute or declare safety.
"""
from datetime import date
import hashlib,json,math
from pydantic import TypeAdapter,ValidationError
from ..contracts import Statistic,CohortDistribution,Cohort
from .models import GeneralizationProposal

_ALLOWED=TypeAdapter(Statistic|CohortDistribution)

def digest_request(proposal):
    raw=json.dumps(proposal.model_dump(mode='json'),sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()

def propose(original,*,task_id,tenant_id,principal_id,purpose,dataset,snapshot,expires_at,now):
    """Return one alternative or None; caller must enforce trusted task identity."""
    try:
        p=_ALLOWED.validate_python(original)
        if p.statistic not in ('count','histogram'):return None
        cohort=p.cohort.model_dump(exclude_none=True)
        raw=cohort.get('visit_date')
        if not raw or 'month' in cohort:return None
        day=date.fromisoformat(raw)
        if day.isoformat()!=raw:return None
        if not math.isfinite(now) or not math.isfinite(expires_at) or now>=expires_at:return None
        cohort['month']=day.strftime('%Y-%m');del cohort['visit_date']
        alternative=p.model_copy(update={'cohort':Cohort.model_validate(cohort)})
        return GeneralizationProposal(original_task_id=task_id,original_digest=digest_request(p),original=p,alternative=alternative,
            tenant_id=tenant_id,principal_id=principal_id,purpose=purpose,dataset=dataset,snapshot=snapshot,expires_at=expires_at)
    except (ValueError,TypeError,ValidationError):return None

def validate(candidate,*,now):
    """Rebuild from source fields; rejects modified or fabricated alternatives."""
    try:
        c=GeneralizationProposal.model_validate(candidate if isinstance(candidate,dict) else candidate.model_dump(mode='json'))
        expected=propose(c.original,task_id=c.original_task_id,tenant_id=c.tenant_id,principal_id=c.principal_id,
                         purpose=c.purpose,dataset=c.dataset,snapshot=c.snapshot,expires_at=c.expires_at,now=now)
        return expected is not None and c==expected
    except (ValueError,TypeError,ValidationError):return False
