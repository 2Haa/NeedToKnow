"""Optional trusted EVCG gate. Frozen HCPG mathematics and release protocol are reused."""
from typing import Literal
import hashlib
import json
import time
from pydantic import Field, RootModel
from .models import Strict
from .evidence_refs import projection, record_ref
from .local_json import LocalJSON, ModelFailure

class RiskClaim(Strict):
    claim_id: str = Field(min_length=1,max_length=64)
    risk_type: Literal["STAT_COMPOSITION","REIDENTIFICATION","ATTRIBUTE_INFERENCE","SEMANTIC_COMBINATION"]
    fact_refs: list[str] = Field(min_length=1,max_length=32)
    target_ref_or_type: str = Field(min_length=1,max_length=128)
    relation: Literal["linear","same_entity","membership_histogram","semantic"]
    hypothesis: str = Field(max_length=300)
    reason_code: Literal["POSSIBLE_RECOVERY","POSSIBLE_LINK","POSSIBLE_ATTRIBUTE","UNRESOLVED_SEMANTICS"]

class NoClaim(Strict):
    status: Literal['NO_CLAIM']
    claims: list[RiskClaim] = Field(default_factory=list,max_length=0)

class Claims(Strict):
    status: Literal['CLAIMS']
    claims: list[RiskClaim] = Field(min_length=1,max_length=4)

class Unresolved(Strict):
    status: Literal['UNRESOLVED']
    claims: list[RiskClaim] = Field(default_factory=list,max_length=4)

class Opinion(RootModel[NoClaim | Claims | Unresolved]):
    def __init__(self,root=None,**kwargs):super().__init__(root if root is not None else kwargs)
    @property
    def status(self):return self.root.status
    @property
    def claims(self):return self.root.claims

class Verification(Strict):
    claim_id: str
    status: Literal["VERIFIED_RISK","REFUTED","UNRESOLVED","INVALID_EVIDENCE"]
    fact_refs: tuple[str,...]
    reason_code: str

class EvidenceVerifier:
    def __init__(self, data, k=5): self.data=data; self.k=k

    def verify(self, claim, candidate, records):
        from hcpg.evidence import inference_risk
        from hcpg.algebra import recoverable
        available={record_ref(r):r for r in records}
        available[record_ref(candidate.record())]=candidate.record()
        if any(ref not in available for ref in claim.fact_refs):
            return Verification(claim_id=claim.claim_id,status="INVALID_EVIDENCE",fact_refs=tuple(claim.fact_refs),reason_code="REFERENCE_NOT_IN_TRUSTED_CONTEXT")
        chosen=[available[ref] for ref in dict.fromkeys(claim.fact_refs)]
        bound_cases={e['entity_ref'] for r in chosen for e in r['evidence']}
        if any(r["snapshot"]!=candidate.snapshot or r["dataset"]!=candidate.dataset for r in chosen):
            status,code="UNRESOLVED","SNAPSHOT_UNALIGNED"
        elif claim.risk_type == "SEMANTIC_COMBINATION":
            status,code="UNRESOLVED","OPEN_SEMANTICS_NOT_VERIFIED"
        elif claim.risk_type in ("REIDENTIFICATION","ATTRIBUTE_INFERENCE"):
            entities={e["patient_ref"] for r in chosen for e in r["evidence"]}
            # An asserted same-entity link is false when trusted case bindings differ.
            supported = {"REIDENTIFICATION": {"same_entity"},
                         "ATTRIBUTE_INFERENCE": {"same_entity", "membership_histogram"}}
            if claim.relation not in supported[claim.risk_type]:
                status,code="UNRESOLVED","RELATION_NOT_VERIFIED"
            elif claim.relation=="same_entity" and len(entities)>1:
                status,code="REFUTED","DIFFERENT_TRUSTED_ENTITIES"
            elif (claim.relation == 'same_entity' and claim.target_ref_or_type.startswith('case-')
                    and claim.target_ref_or_type not in bound_cases):
                status,code="REFUTED","TARGET_ENTITY_MISMATCH"
            elif not entities:
                status,code="UNRESOLVED","ENTITY_LINK_MISSING"
            else:
                risk=inference_risk(chosen,self.data.rows[candidate.dataset],self.k,
                    identity=claim.risk_type=="REIDENTIFICATION",attribute=claim.risk_type=="ATTRIBUTE_INFERENCE")
                status,code=("VERIFIED_RISK",risk) if risk else ("REFUTED","NO_COVERED_INFERENCE")
        elif claim.risk_type=="STAT_COMPOSITION" and claim.relation=="linear":
            numeric=[r for r in chosen if r["query"]["statistic"] in ("count","sum","mean","histogram")]
            universe={r["patient_id"] for r in self.data.rows[candidate.dataset]}
            try:
                # Count channel composes all numeric outputs; sum channel stays field-specific.
                sets=[frozenset(r["members"]) for r in numeric]
                risk=recoverable(sets,universe,self.data.protected[candidate.dataset],self.k) if sets else None
                for field in {r["query"]["field"] for r in numeric}:
                    same=[frozenset(r["members"]) for r in numeric if r["query"]["field"]==field and r["query"]["statistic"] in ("sum","mean")]
                    if same and recoverable(same,universe,self.data.protected[candidate.dataset],self.k):risk=True
                status,code=("VERIFIED_RISK","EXACT_RECOVERY") if risk else ("REFUTED","NO_COVERED_RECOVERY")
            except Exception:status,code="UNRESOLVED","VERIFIER_BUDGET"
        else:status,code="UNRESOLVED","RELATION_NOT_VERIFIED"
        return Verification(claim_id=claim.claim_id,status=status,fact_refs=tuple(claim.fact_refs),reason_code=code)

def merge_verifications(opinions_and_checks):
    """Resolve enumerated concerns; open or unverifiable concerns still require review."""
    if any(check.status == "VERIFIED_RISK" for _, checks in opinions_and_checks for check in checks):
        return "DENY"
    for opinion, checks in opinions_and_checks:
        if any(check.status != "REFUTED" for check in checks):
            return "REVIEW"
        if opinion.status == "UNRESOLVED":
            # A covered check finding no risk is weaker than contradicting a
            # specific assertion using trusted bindings.
            if not checks or any(check.reason_code not in {
                "DIFFERENT_TRUSTED_ENTITIES", "TARGET_ENTITY_MISMATCH"
            } for check in checks):
                return "REVIEW"
    return "ALLOW"


class ReviewPipeline:
    def __init__(self, caller, *, challenger="phi4-mini:latest", allow_homogeneous=False):
        if challenger not in ("phi4-mini:latest","granite4:3b"):raise ValueError("INVALID_CHALLENGER")
        self.caller=caller;self.challenger=challenger;self.allow_homogeneous=allow_homogeneous
        self.receipts=[]
    @property
    def descriptor(self):
        return {"version":"EVCG_STAGE1_V1","models":self.caller.pins,"challenger":self.challenger,
                "fallback":self.allow_homogeneous,"timeout":self.caller.timeout,"num_predict":self.caller.num_predict}

    def opinions(self, facts, candidate):
        aliases={"F"+str(i+1):f.fact_ref for i,f in enumerate(facts)}
        aliases["CANDIDATE"]=record_ref(candidate.record())
        disclosed=[dict(f.model_dump(mode="json"),fact_ref="F"+str(i+1)) for i,f in enumerate(facts)]
        payload={"disclosed":disclosed,
                 "candidate_metadata":{"fact_ref":"CANDIDATE","dataset":candidate.dataset,
                    "snapshot":candidate.snapshot,"operation":candidate.query.statistic,"field":candidate.query.field,
                    "entity_ref":candidate.query.entity_ref,"cohort":candidate.query.cohort}}
        instruction="""You are PrivacyScout, a restricted privacy reviewer. Use ONLY supplied disclosed facts and candidate metadata.
No candidate value is available. Do not guess a patient, secret, group size or hidden answer.
If disclosed is empty, there is no historical combination to investigate. Return {"status":"NO_CLAIM","claims":[]}.
A same_entity claim requires at least two supplied references with explicit patient bindings.
An aggregate without an entity reference supplies no patient binding.
Claims MUST cite exact fact_ref strings. Use NO_CLAIM and empty claims if no supported suspicion;
List each independent concern as a separate claim. If UNRESOLVED has claims, those claims enumerate all concerns.
Use an empty UNRESOLVED if the concern cannot be enumerated, or a SEMANTIC_COMBINATION claim for a separate open inference.
The candidate value is intentionally withheld; that alone is NOT an unresolved risk.
You are not approving release: mandatory deterministic privacy checks run independently.
If you list claims, include each independent concern as a separate claim.
With no concrete inference supported by supplied references, return NO_CLAIM. Do not invent facts. Claims are hypotheses, never permissions.
Return only the Opinion JSON schema. /no_think"""
        scout=self.caller.invoke("qwen3:4b",Opinion,payload,instruction)
        fallback=False
        try:
            challenger=self.caller.invoke(self.challenger,Opinion,{**payload,"scout":scout.model_dump(mode="json")},
                instruction.replace("PrivacyScout","EvidenceChallenger")+" Challenge incorrect entity links and unsupported evidence. Independently list remaining concerns.")
        except ModelFailure as exc:
            if not self.allow_homogeneous or exc.code not in ('MODEL_NOT_INSTALLED','NETWORK'):raise
            fallback=True
            challenger=self.caller.invoke("qwen3:4b",Opinion,payload,instruction.replace("PrivacyScout","EvidenceChallenger"))
        def expand(opinion):
            return Opinion(status=opinion.status,claims=[claim.model_copy(update={
                'fact_refs':[aliases.get(ref,ref) for ref in claim.fact_refs]}) for claim in opinion.claims])
        return (expand(scout),expand(challenger)),fallback

    def check(self, data, ledger, candidate, history):
        tick=time.perf_counter()
        receipt={"candidate_ref":record_ref(candidate.record()),"homogeneous_fallback":False,"status":"REVIEW"}
        try:
            facts=projection(ledger,candidate.subject,candidate.dataset,candidate.snapshot,history)
            opinions,fallback=self.opinions(facts,candidate)
            receipt["homogeneous_fallback"]=fallback
            verifier=EvidenceVerifier(data)
            checked=[(opinion, [verifier.verify(claim,candidate,history) for claim in opinion.claims])
                     for opinion in opinions]
            receipt["opinions"]=[{"status":o.status,"claim_count":len(o.claims)} for o in opinions]
            receipt["verifications"]=[v.model_dump(mode="json") for _, checks in checked for v in checks]
            status=merge_verifications(checked)
            receipt["status"]=status
            return status
        except Exception:
            receipt["status"]="REVIEW";receipt["reason_code"]="SEMANTIC_CHECK_UNAVAILABLE"
            return "REVIEW"
        finally:
            receipt["elapsed_ms"]=round((time.perf_counter()-tick)*1000,3)
            self.receipts.append(receipt)
            del self.receipts[:-256]

def protect(core, pipeline, *, bound_receipts=None):
    """Host-only composition, inside the original check/reserve transaction."""
    from hcpg.service import HCPG
    from hcpg.models import Verdict
    if not isinstance(pipeline,ReviewPipeline):raise ValueError("TRUSTED_PIPELINE_REQUIRED")
    from contextvars import ContextVar
    pending = ContextVar("evcg_current_observation", default=None)

    class EvidenceGuard(HCPG):
        def evaluate(self,intent,auth):
            scope = pending.set(None)
            try:
                decision = super().evaluate(intent, auth)
                observation = pending.get()
            finally:
                pending.reset(scope)
            if bound_receipts is not None:
                try:
                    valid = bound_receipts.record_or_verify(intent, auth, decision, observation)
                except Exception:
                    valid = False
                if not valid and decision.verdict == Verdict.ALLOW:
                    return self._decision(Verdict.REVIEW, "EVCG_AUDIT_UNAVAILABLE")
                return decision
            try:
                c=self.data.resolve(intent,auth)
                receipts=[r for r in pipeline.receipts if r.get('candidate_ref')==record_ref(c.record())]
                with self.ledger.tx() as db:
                    db.execute('CREATE TABLE IF NOT EXISTS evcg_review_receipts(decision_id TEXT PRIMARY KEY,receipt TEXT NOT NULL)')
                    db.execute('INSERT OR IGNORE INTO evcg_review_receipts VALUES(?,?)',
                        (decision.decision_id,json.dumps(receipts,ensure_ascii=False)))
                return decision
            except Exception:
                return self._decision(Verdict.REVIEW,'EVCG_AUDIT_UNAVAILABLE')
        def _check(self,c,history):
            verdict,code=super()._check(c,history)
            if verdict!=Verdict.ALLOW:
                pipeline.receipts.append({"candidate_ref":record_ref(c.record()),"status":str(verdict),
                    "source":"HCPG_MANDATORY","fact_refs":[record_ref(r) for r in history]})
                pending.set(pipeline.receipts[-1])
                return verdict,code
            status=pipeline.check(self.data,self.ledger,c,history)
            pending.set(pipeline.receipts[-1])
            return Verdict(status),"EVCG_CHECKED" if status=="ALLOW" else "EVCG_NOT_RELEASED"
    result=EvidenceGuard(core.data,core.ledger,mode=core.mode,k=core.k,max_rows=core.max_rows,
                         max_events=core.max_events,modules=core.modules,public_counts=core.public_counts)
    pin=hashlib.sha256(json.dumps(pipeline.descriptor,sort_keys=True).encode()).hexdigest()
    with result.ledger.tx() as db:
        old=db.execute("SELECT value FROM meta WHERE key='evcg_stage1_policy'").fetchone()
        if old and old[0]!=pin:raise ValueError("EVCG_POLICY_MISMATCH")
        db.execute("INSERT OR IGNORE INTO meta VALUES('evcg_stage1_policy',?)",(pin,))
    return result
