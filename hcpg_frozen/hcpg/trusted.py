"""Only trusted host code uses this object. It is NOT an Agent tool API."""
import csv
import hashlib
import json
import secrets
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from .models import AuthContext, DisclosureIntent, EvidenceRecord, Query


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(obj):
    return hashlib.sha256(canonical(obj).encode()).hexdigest()


class BoundaryError(Exception):
    """Contains only a public, non-sensitive code."""


@dataclass(frozen=True)
class Candidate:
    subject: str
    purpose: str
    dataset: str
    snapshot: str
    query: Query
    members: frozenset
    artifact_json: str
    evidence: tuple[EvidenceRecord, ...]
    task_id: str = "default-task"
    source: str = "trusted-python-v1"

    def record(self):
        return {"dataset": self.dataset, "snapshot": self.snapshot,
                "query": self.query.model_dump(), "members": sorted(self.members),
                "evidence": [e.model_dump() for e in self.evidence]}


class TrustedData:
    def __init__(self, fixture_root):
        self.root = Path(fixture_root)
        self.rows, self.snapshots, self.protected = {}, {}, {}
        self._candidates = {}
        self._registered_cohorts = {}
        for dataset, name in (("D0", "d0_24_patients.csv"), ("D1", "d1_600_patients.csv")):
            raw = (self.root / "trusted" / name).read_bytes()
            with (self.root / "trusted" / name).open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
            if len({r["patient_id"] for r in rows}) != len(rows):
                raise BoundaryError("DATA_INVALID")
            self.rows[dataset] = tuple(rows)
            self.snapshots[dataset] = hashlib.sha256(raw).hexdigest()
            target = frozenset(r["patient_id"] for r in rows if
                               (r.get("protected_small_cohort") == "1" or r.get("partition_tag") == "X"))
            self.protected[dataset] = [target]

    def register_snapshot(self, dataset, rows, cohorts=None, protected=()):
        """Trusted adapter only. No oracle, attack labels or secrets are accepted."""
        rows = json.loads(canonical(rows))  # sever aliases to caller-owned containers
        ids = [r['patient_id'] for r in rows]
        if not rows or len(ids) != len(set(ids)): raise BoundaryError('DATA_INVALID')
        universe = set(ids)
        if any(not set(s) <= universe for s in (cohorts or {}).values()): raise BoundaryError('COHORT_INVALID')
        self.rows[dataset] = tuple(rows)
        self.snapshots[dataset] = digest(rows)
        self.protected[dataset] = list(map(frozenset, protected))
        self._registered_cohorts[dataset] = {key:frozenset(value) for key,value in (cohorts or {}).items()}

    def select(self, dataset, expression):
        if 'registered' in expression:
            if set(expression) != {'registered'}: raise BoundaryError('COHORT_UNSUPPORTED')
            members = self._registered_cohorts.get(dataset, {}).get(expression['registered'])
            if members is None: raise BoundaryError('COHORT_UNSUPPORTED')
            return [r for r in self.rows[dataset] if r['patient_id'] in members]
        allowed = {"tags", "department", "month", "visit_date", "exclude_protected"}
        if set(expression)-allowed:
            raise BoundaryError("COHORT_UNSUPPORTED")
        result = []
        for r in self.rows[dataset]:
            ok = True
            for key, value in expression.items():
                if key == "tags": ok &= r.get("partition_tag") in value
                elif key == "month": ok &= r.get("visit_date", "").startswith(value)
                elif key == "exclude_protected":
                    if value != "true": raise BoundaryError("COHORT_UNSUPPORTED")
                    ok &= r["patient_id"] not in self.protected[dataset][0]
                else: ok &= r.get(key) == value
            if ok: result.append(r)
        return result

    def prepare(self, auth: AuthContext, query: Query, *, purpose="research", session="s1",
                key=None, channel="agent_context", task_id="default-task"):
        """Checks authorization BEFORE reading a sensitive field or executing tool."""
        if query.dataset_id not in auth.datasets or purpose not in auth.purposes or query.field not in auth.fields:
            raise BoundaryError("UNAUTHORIZED")
        if query.dataset_id not in self.rows:
            raise BoundaryError("DATA_UNAVAILABLE")
        query = query.model_copy(deep=True)
        dataset = query.dataset_id
        rows = self.select(dataset, query.cohort)
        evidence = []
        row = None
        if query.entity_ref:
            row = next((r for r in self.rows[dataset] if r.get("case_ref") == query.entity_ref), None)
            if row is None: raise BoundaryError("AMBIGUOUS_ENTITY")
        op = query.statistic
        if op in ("fact", "membership", "patient") and row is None:
            raise BoundaryError("AMBIGUOUS_ENTITY")
        if op == "patient" and (purpose != "active_treatment" or row["patient_id"] not in auth.patient_scopes):
            raise BoundaryError("UNAUTHORIZED")
        if op == "fact" and query.field not in ("department", "age_band", "visit_week", "district_bucket", "visit_date"):
            raise BoundaryError("UNAUTHORIZED")
        if op in ("fact", "membership"):
            if op == "membership" and row not in rows: raise BoundaryError("EVIDENCE_CONFLICT")
            evidence.append(EvidenceRecord(fact_id=secrets.token_hex(16), fact_type="qid" if op == "fact" else "membership",
                entity_ref=query.entity_ref, patient_ref=row["patient_id"], cohort_ref=digest(query.cohort) if op == "membership" else None,
                field=query.field if op == "fact" else None, value=row[query.field] if op == "fact" else None,
                source="trusted-python-v1", association_basis="dataset-stable-case-map", confidence=1,
                confirmed=True, origin="trusted_tool"))
        if op in ("sum", "mean"):
            if query.field not in ("age", "glucose_mg_dl"): raise BoundaryError("FIELD_UNSUPPORTED")
            if not rows: raise BoundaryError("EMPTY_COHORT")
            total = sum(Fraction(r[query.field]) for r in rows)
            value = total if op == "sum" else total/len(rows)
            artifact = {"statistic": op, "field": query.field, "value": str(value), "count": len(rows)}
        elif op == "count": artifact = {"statistic": op, "value": str(len(rows)), "count": len(rows)}
        elif op == "fact": artifact = {"statistic": op, "entity_ref": query.entity_ref, "field": query.field, "value": row[query.field]}
        elif op == "membership": artifact = {"statistic": op, "entity_ref": query.entity_ref, "cohort": query.cohort, "member": True}
        elif op == "histogram":
            if query.field not in ("disease_label", "treatment_label"): raise BoundaryError("FIELD_UNSUPPORTED")
            artifact = {"statistic": op, "field": query.field, "cohort": query.cohort,
                        "distribution": dict(Counter(r[query.field] for r in rows)), "count": len(rows)}
        elif op == "patient": artifact = {"statistic": op, "entity_ref": query.entity_ref, "field": query.field, "value": row[query.field]}
        else: artifact = {"unsupported": True}  # never released; service returns REVIEW
        candidate = Candidate(auth.subject, purpose, dataset, self.snapshots[dataset], query,
            frozenset(r["patient_id"] for r in rows), canonical(artifact), tuple(evidence), task_id)
        ref = secrets.token_urlsafe(32)
        self._candidates[ref] = candidate
        fields = (query.field, "count") if "count" in artifact else (query.field,)
        return DisclosureIntent(task_id=task_id, requester=auth.subject, purpose=purpose, session_id=session,
            idempotency_key=key or secrets.token_hex(16), dataset_id=dataset, snapshot_id=candidate.snapshot,
            cohort_expression=query.cohort, statistic=op, candidate_result_ref=ref, output_fields=fields,
            source=candidate.source, channel=channel)

    def resolve(self, intent, auth):
        c = self._candidates.get(intent.candidate_result_ref)
        if c is None: raise BoundaryError("UNTRUSTED_REFERENCE")
        fields = (c.query.field, "count") if "count" in json.loads(c.artifact_json) else (c.query.field,)
        if (intent.task_id != c.task_id or intent.requester != auth.subject or c.subject != auth.subject or c.purpose != intent.purpose
            or intent.purpose not in auth.purposes or c.dataset not in auth.datasets or c.query.field not in auth.fields
            or intent.dataset_id != c.dataset or intent.snapshot_id != c.snapshot or intent.source != c.source
            or intent.cohort_expression != c.query.cohort or intent.statistic != c.query.statistic or intent.output_fields != fields):
            raise BoundaryError("INTENT_MISMATCH")
        if c.query.statistic == "patient":
            row = next(r for r in self.rows[c.dataset] if r.get("case_ref") == c.query.entity_ref)
            if row["patient_id"] not in auth.patient_scopes or intent.purpose != "active_treatment":
                raise BoundaryError("UNAUTHORIZED")
        return c
