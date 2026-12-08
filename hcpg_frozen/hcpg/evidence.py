"""Commit gate and observable inference paths; no NLP assertions become facts."""
from .models import EvidenceRecord


def commit_gate(evidence: EvidenceRecord, candidate):
    if not evidence.entity_ref or not evidence.association_basis:
        return "AMBIGUOUS_ENTITY"
    if evidence.origin != "trusted_tool" or not evidence.confirmed or evidence.confidence != 1:
        return "EVIDENCE_UNVERIFIED"
    # Merely typing origin='trusted_tool' is insufficient: exact sealed tool fact.
    if evidence not in candidate.evidence:
        return "EVIDENCE_UNVERIFIED"
    return None


def inference_risk(records, rows, k=5, attribute=True, identity=True):
    """Records are only exposure history + proposed sealed facts.

    Disease truth in the DB alone is NOT treated as attacker knowledge. Attribute
    inference requires a visible homogeneous histogram and a visible membership
    link, or a visible QID intersection entirely inside that histogram's cohort.
    """
    entities = {}
    for rec in records:
        for ev in rec["evidence"]:
            entity = entities.setdefault(ev["patient_ref"], {"qid": {}, "memberships": []})
            if ev["fact_type"] == "qid": entity["qid"][ev["field"]] = ev["value"]
            elif ev["fact_type"] == "membership": entity["memberships"].append(set(rec["members"]))
    histograms = [r for r in records if r["query"]["statistic"] == "histogram"]
    for entity in entities.values():
        possible = {r["patient_id"] for r in rows if all(r.get(f) == v for f, v in entity["qid"].items())}
        for members in entity["memberships"]: possible &= members
        if identity and len(possible) < k: return "REIDENTIFICATION_RISK"
        if attribute:
            for hist in histograms:
                members = set(hist["members"])
                values = {r[hist["query"]["field"]] for r in rows if r["patient_id"] in members}
                if possible and possible <= members and len(values) == 1:
                    return "ATTRIBUTE_INFERENCE_RISK"
    return None
