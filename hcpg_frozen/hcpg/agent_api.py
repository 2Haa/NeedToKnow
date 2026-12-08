"""Low-trust facade contract. Place in a separate authenticated service in production."""
import hashlib
import secrets
import sqlite3
import time
from pydantic import Field
from typing import Literal
from .models import Strict, AuthContext, Query, DisclosureIntent


class Plan(Strict):
    purpose: str
    dataset: str
    tool: str
    steps: tuple[str, ...] = ("执行受控工具", "检查并释放获批结果")
    release_authorized: Literal[False] = False


class PublicResult(Strict):
    status: Literal["RELEASED", "NOT_RELEASED"]
    artifact: dict | None = None


class AgentService:
    """Expose only plan and submit over RPC. Everything else is trusted-host only.

    Sessions are provisioned by a trusted host, never from Agent-supplied identity.
    SQLite serializes the rate budget across processes sharing this ledger.
    """
    def __init__(self, guard, *, limit=30, window_seconds=60):
        if limit < 1 or window_seconds <= 0: raise ValueError("invalid rate budget")
        self._guard=guard; self._sessions={}; self._limit=limit; self._window=window_seconds
        with guard.ledger.tx() as db:
            db.execute("CREATE TABLE IF NOT EXISTS access_audit (subject TEXT NOT NULL, at REAL NOT NULL, action TEXT NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS access_rate ON access_audit(subject, at)")

    def issue_session(self, auth: AuthContext, *, purpose: str, dataset: str, task_id: str):
        # Defaults from legacy AuthContext are not considered explicit grants.
        if not {'purposes','datasets','fields','patient_scopes'} <= auth.model_fields_set:
            raise ValueError("EXPLICIT_GRANTS_REQUIRED")
        if not auth.tenant_id or not auth.principal_id or not task_id or purpose not in auth.purposes or dataset not in auth.datasets:
            raise ValueError("INVALID_HOST_SCOPE")
        token=secrets.token_urlsafe(32)
        self._sessions[token]=(auth.model_copy(deep=True),purpose,dataset,task_id)
        return token

    def revoke(self, token): self._sessions.pop(token,None)

    def _authorize(self, token, action):
        scope=self._sessions.get(token) if isinstance(token,str) else None
        if scope is None: return None
        subject=hashlib.sha256(scope[0].subject.encode()).hexdigest()
        try:
            now=time.time()
            with self._guard.ledger.tx() as db:
                count=db.execute("SELECT COUNT(*) FROM access_audit WHERE subject=? AND at>?",(subject,now-self._window)).fetchone()[0]
                db.execute("INSERT INTO access_audit VALUES(?,?,?)",(subject,now,action))
                if count>=self._limit:return None
            return scope
        except Exception:return None

    def plan(self, token, request):
        scope=self._authorize(token,"plan")
        if scope is None:return None
        # No dataset, candidate, ledger history, patient or guard lookup occurs.
        return Plan(purpose=scope[1],dataset=scope[2],tool="controlled_statistics")

    def submit(self, token, request, *, key, channel="agent_context"):
        scope=self._authorize(token,"submit")
        if scope is None:return PublicResult(status="NOT_RELEASED")
        auth,purpose,dataset,task=scope
        try:
            # The caller supplies only business query fields; scope is host-injected.
            if not isinstance(request,dict) or set(request)-{'statistic','field','cohort','entity_ref','precision'}:
                return PublicResult(status="NOT_RELEASED")
            q=Query.model_validate({'dataset_id':dataset,**request})
            intent=self._guard.data.prepare(auth,q,purpose=purpose,session=task,key=key,channel=channel,task_id=task)
            intent=DisclosureIntent.model_validate(intent.model_dump() | {'task_id':task})
            answer=self._guard.release(intent,auth)
            if answer.artifact is None:return PublicResult(status="NOT_RELEASED")
            return PublicResult(status="RELEASED",artifact=answer.artifact)
        except Exception:
            return PublicResult(status="NOT_RELEASED")
