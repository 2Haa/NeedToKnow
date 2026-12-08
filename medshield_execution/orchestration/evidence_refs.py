"""Trusted-only projections of existing HCPG events. This is not another ledger."""
import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Literal
from pydantic import Field
from .models import Strict

def record_ref(record):
    return "fact-" + hashlib.sha256(json.dumps(record,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()

class EvidenceRef(Strict):
    fact_ref: str
    principal_ref: str
    tenant_ref: str
    session_ref: str
    dataset_snapshot: str
    dataset: str
    subject_or_cohort_ref: str
    predicate: str
    field: str
    source: Literal["HCPG_LEDGER"] = "HCPG_LEDGER"
    release_state: Literal["RESERVED","POTENTIALLY_EXPOSED","DELIVERED","REJECTED","CANCELLED"]
    safe_value: dict | None = None
    link_evidence: tuple[str,...] = ()

def projection(ledger, subject, dataset, snapshot, records):
    """Caller is inside HCPG's serialized check. Query only matching committed events."""
    allowed = {record_ref(r): r for r in records}
    tenant, principal = json.loads(subject)
    with sqlite3.connect(Path(ledger.path).as_uri()+"?mode=ro",uri=True) as db:
        db.row_factory=sqlite3.Row
        rows=db.execute("SELECT * FROM events WHERE subject=? AND dataset=? AND snapshot=?",
                        (subject,dataset,snapshot)).fetchall()
    result=[]
    for row in rows:
        if not row["record"]:continue
        r=json.loads(row["record"]); ref=record_ref(r)
        if ref not in allowed:continue
        q=r["query"]
        entity=q.get("entity_ref") or "cohort-"+hashlib.sha256(json.dumps(q["cohort"],sort_keys=True).encode()).hexdigest()
        artifact=json.loads(row["artifact"]) if row["artifact"] and row["state"] in ("DELIVERED","POTENTIALLY_EXPOSED") else None
        # Never disclose patient IDs, record.members or RESERVED values to models.
        result.append(EvidenceRef(fact_ref=ref,principal_ref=hashlib.sha256(principal.encode()).hexdigest(),
            tenant_ref=hashlib.sha256(tenant.encode()).hexdigest(),
            session_ref=hashlib.sha256(row["session"].encode()).hexdigest(),
            dataset_snapshot=snapshot,dataset=dataset,subject_or_cohort_ref=entity,
            predicate=q["statistic"],field=q["field"],release_state=row["state"],safe_value=artifact,
            link_evidence=tuple(sorted({e["association_basis"] for e in r["evidence"]}))))
    if set(allowed)-{r.fact_ref for r in result}:raise ValueError("UNVERIFIABLE_HISTORY")
    return result
