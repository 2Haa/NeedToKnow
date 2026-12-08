"""Trusted-host fact bridge. Expose only the gateway facade to an Agent process."""
import json
import secrets
from typing import Literal
from pydantic import Field
from .models import Strict, Query, PrivacyDecision, Verdict, DisclosureIntent
from .trusted import BoundaryError, canonical, digest


class ProposedFact(Strict):
    proposal_id: str
    dataset_id: str
    entity_ref: str
    field: str
    proposed_value: str | None = None
    tool_receipt: str | None = None
    claimed_source: str = 'model'


class TrustedFact(Strict):
    fact_id: str
    dataset_id: str
    snapshot_id: str
    entity_ref: str
    entity_binding_ref: str
    field: str
    source: Literal['trusted-python-v1']
    tool_receipt: str
    value_ref: str


class ReleasedArtifact(Strict):
    artifact_id: str
    decision_id: str
    content_sha256: str
    payload: dict


class FactRelease(Strict):
    decision: PrivacyDecision
    artifact: ReleasedArtifact | None = None


class HostAuthority:
    """Issue only after real host authentication; never expose issue() over RPC."""
    def __init__(self): self._sessions = {}; self._tasks = {}

    def issue(self, authenticated_context, *, task_id="default-task"):
        token = secrets.token_urlsafe(32)
        self._sessions[token] = authenticated_context.model_copy(deep=True)
        if not task_id: raise ValueError("task_id required")
        self._tasks[token] = task_id
        return token

    def revoke(self, token):
        self._sessions.pop(token, None)
        self._tasks.pop(token, None)

    def authenticate(self, token):
        if not isinstance(token, str) or token not in self._sessions:
            raise BoundaryError('AUTHENTICATION_REQUIRED')
        return self._sessions[token]


class FactGateway:
    def __init__(self, guard, authority):
        self.guard, self.authority = guard, authority
        self._receipts, self._trusted, self._released = {}, {}, {}
        self._bindings = {}

    def run_fact_tool(self, session, query):
        auth = self.authority.authenticate(session)
        if query.statistic != 'fact': raise BoundaryError('FACT_TOOL_UNSUPPORTED')
        intent = self.guard.data.prepare(auth, query, task_id=self.authority._tasks[session])
        candidate = self.guard.data.resolve(intent, auth)
        ev = candidate.evidence[0]
        receipt = secrets.token_urlsafe(32)
        fact = TrustedFact(fact_id=secrets.token_hex(16), dataset_id=candidate.dataset,
            snapshot_id=candidate.snapshot, entity_ref=ev.entity_ref, entity_binding_ref=self._bindings.setdefault((candidate.snapshot,ev.patient_ref),secrets.token_urlsafe(24)),
            field=ev.field, source=candidate.source, tool_receipt=receipt, value_ref=intent.candidate_result_ref)
        self._receipts[receipt] = (auth.subject, intent, fact, self.authority._tasks[session])
        return receipt  # NO candidate value is returned to a low-trust caller.

    def verify(self, session, proposal: ProposedFact):
        auth = self.authority.authenticate(session)
        stored = self._receipts.get(proposal.tool_receipt)
        if stored is None or stored[0] != auth.subject or stored[3] != self.authority._tasks[session]: raise BoundaryError('EVIDENCE_UNVERIFIED')
        _, intent, fact, task_binding = stored
        if (proposal.dataset_id,proposal.entity_ref,proposal.field) != (fact.dataset_id,fact.entity_ref,fact.field):
            raise BoundaryError('ENTITY_BINDING_MISMATCH')
        candidate = self.guard.data.resolve(intent, auth)
        # An untrusted value-comparison endpoint would leak via match/mismatch.
        # This version accepts field proposals only. Values come from the tool
        # and are observable exclusively through the release gate.
        if proposal.proposed_value is not None:
            raise BoundaryError('UNSUPPORTED_ASSERTED_VALUE')
        self._trusted[fact.fact_id] = (auth.subject, canonical(fact.model_dump()), intent, task_binding)
        return fact

    def intent(self, session, fact, *, key, task_id, purpose='research', session_id='agent', channel='agent_context'):
        auth = self.authority.authenticate(session)
        stored = self._trusted.get(fact.fact_id)
        if not stored or stored[0] != auth.subject or stored[1] != canonical(fact.model_dump()):
            raise BoundaryError('UNTRUSTED_FACT')
        if stored[3] != self.authority._tasks[session] or stored[3] != task_id: raise BoundaryError('TASK_MISMATCH')
        original = stored[2]
        if purpose != original.purpose: raise BoundaryError('PURPOSE_MISMATCH')
        # Re-resolve on release too: scopes may have been revoked by the host.
        self.guard.data.resolve(original,auth)
        return DisclosureIntent.model_validate(original.model_dump() | {'idempotency_key':key,'task_id':task_id,'session_id':session_id,'channel':channel})

    def release(self, session, intent):
        auth = self.authority.authenticate(session)
        if intent.task_id != self.authority._tasks[session]: raise BoundaryError('TASK_MISMATCH')
        reply = self.guard.release(intent,auth)
        if reply.artifact is None: return FactRelease(decision=reply.decision)
        result = ReleasedArtifact(artifact_id=secrets.token_hex(16),decision_id=reply.decision.decision_id,
            content_sha256=digest(reply.artifact),payload=reply.artifact)
        self._released[result.artifact_id] = (auth.subject,self.authority._tasks[session],canonical(result.model_dump()))
        return FactRelease(decision=reply.decision,artifact=result)

    def render_approved(self, session, artifacts, *, extra_text=None):
        auth = self.authority.authenticate(session)
        if extra_text is not None: raise BoundaryError('UNSUPPORTED_SEMANTIC_OUTPUT')
        outputs = []
        for artifact in artifacts:
            stored = self._released.get(artifact.artifact_id)
            if stored != (auth.subject,self.authority._tasks[session],canonical(artifact.model_dump())):
                raise BoundaryError('UNAPPROVED_ARTIFACT')
            outputs.append(canonical(artifact.payload))
        return '\n'.join(outputs)  # fixed template, no new facts or unverified prose
