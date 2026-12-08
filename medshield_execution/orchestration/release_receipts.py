"""Private receipt integrity for the official EVCG release path."""
import hashlib
import hmac
import json
from contextvars import ContextVar

MARKER = "evcg_formal_policy_v1"
TABLE = "evcg_release_receipts_v1"
POLICY = "EVCG_FORMAL_v1"
task_evidence = ContextVar("evcg_task_evidence", default=None)


def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _digest(value):
    return hashlib.sha256(_canonical(value)).hexdigest()


def activated(ledger):
    with ledger.tx() as db:
        return bool(db.execute("SELECT 1 FROM meta WHERE key=?", (MARKER,)).fetchone() or
                    db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone())


class BoundReceipts:
    def __init__(self, ledger, approval_secret, descriptor):
        self.ledger = ledger
        self.key = hmac.digest(approval_secret.encode("utf-8"), b"medshield:evcg:receipt:v1", "sha256")
        self.pin = _digest({"policy": POLICY, "pipeline": descriptor, "key_id": hashlib.sha256(self.key).hexdigest()})
        with ledger.tx() as db:
            marker = db.execute("SELECT value FROM meta WHERE key=?", (MARKER,)).fetchone()
            table = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone()
            if (marker is None) != (table is None) or (marker and marker[0] != self.pin):
                raise ValueError("EVCG_POLICY_CONTINUITY_FAILED")
            db.execute(f"CREATE TABLE IF NOT EXISTS {TABLE}(event_id TEXT PRIMARY KEY, document TEXT NOT NULL, tag TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO meta VALUES(?,?)", (MARKER, self.pin))

    def _policy(self, db):
        marker = db.execute("SELECT value FROM meta WHERE key=?", (MARKER,)).fetchone()
        if marker is None or marker[0] != self.pin:
            raise ValueError("EVCG_POLICY_CONTINUITY_FAILED")

    def _tag(self, document):
        return hmac.digest(self.key, _canonical(document), "sha256").hex()

    def _read(self, db, event_id):
        row = db.execute(f"SELECT document,tag FROM {TABLE} WHERE event_id=?", (event_id,)).fetchone()
        if row is None:
            return None
        document = json.loads(row[0])
        if not hmac.compare_digest(self._tag(document), row[1]):
            raise ValueError("EVCG_RECEIPT_CORRUPT")
        return document

    def _event(self, db, subject, request_id):
        return db.execute(
            "SELECT id, snapshot, fingerprint, decision, state, artifact FROM events WHERE subject=? AND idem=?",
            (subject, request_id),
        ).fetchone()

    def _binding(self, subject, task_id, request_id, evidence_digest, event):
        tenant, principal = json.loads(subject)
        return {
            "decision_id": json.loads(event[3])["decision_id"],
            "event_id": event[0],
            "tenant_id": tenant,
            "principal_id": principal,
            "task_id": task_id,
            "request_id": request_id,
            "dataset_snapshot": event[1],
            "candidate_digest": event[2],
            "artifact_digest": _digest(json.loads(event[5])) if event[5] else None,
            "policy_version": self.pin,
            "evidence_digest": evidence_digest,
        }

    def record_or_verify(self, intent, auth, decision, observation):
        """Called after durable reservation and before HCPG can expose any bytes."""
        evidence = task_evidence.get()
        if not evidence or not isinstance(evidence, str):
            return False
        with self.ledger.tx() as db:
            self._policy(db)
            event = self._event(db, auth.subject, intent.idempotency_key)
            if event is None:
                return False
            binding = self._binding(auth.subject, intent.task_id, intent.idempotency_key, evidence, event)
            if binding["decision_id"] != decision.decision_id or binding["dataset_snapshot"] != intent.snapshot_id:
                return False
            doc = self._read(db, event[0])
            if doc is None and observation is not None:
                doc = {**binding, "review_status": decision.verdict.value, "observation": observation}
                db.execute(f"INSERT INTO {TABLE} VALUES(?,?,?)",
                           (event[0], _canonical(doc).decode("utf-8"), self._tag(doc)))
            return (doc is not None and all(doc.get(k) == v for k, v in binding.items())
                    and doc.get("review_status") == decision.verdict.value
                    and (decision.verdict.value != "ALLOW" or doc["observation"]["status"] == "ALLOW"))

    def check_delivery(self, subject, task_id, request_id, evidence_digest, artifact):
        """Verify the original signed decision on first delivery and cache retries."""
        with self.ledger.tx() as db:
            self._policy(db)
            event = self._event(db, subject, request_id)
            if event is None or event[4] not in ("POTENTIALLY_EXPOSED", "DELIVERED"):
                return False
            binding = self._binding(subject, task_id, request_id, evidence_digest, event)
            doc = self._read(db, event[0])
            return bool(doc and all(doc.get(k) == v for k, v in binding.items())
                        and doc.get("review_status") == "ALLOW"
                        and doc["observation"]["status"] == "ALLOW"
                        and _digest(artifact) == _digest(json.loads(event[5])))

    def public_status(self, subject, task_id, request_id, evidence_digest, delivered):
        from .public_receipt import PublicPrivacyReceipt

        with self.ledger.tx() as db:
            self._policy(db)
            event = self._event(db, subject, request_id)
            if event is None:
                return None
            binding = self._binding(subject, task_id, request_id, evidence_digest, event)
            doc = self._read(db, event[0])
        if not doc or any(doc.get(key) != value for key, value in binding.items()):
            return None
        decision = doc["review_status"]
        if delivered != (decision == "ALLOW"):
            return None
        observation = doc["observation"]
        mandatory = observation.get("source") == "HCPG_MANDATORY"
        opinions = observation.get("opinions", [])
        fallback = "SKIPPED" if mandatory else "INCOMPLETE"
        scout, challenger = [entry["status"] for entry in opinions] if len(opinions) == 2 else (fallback, fallback)
        verified = {item["status"] for item in observation.get("verifications", [])}
        if "VERIFIED_RISK" in verified:
            verification = "VERIFIED_RISK"
        elif verified & {"UNRESOLVED", "INVALID_EVIDENCE"}:
            verification = "UNRESOLVED"
        elif verified == {"REFUTED"}:
            verification = "REFUTED"
        else:
            verification = "NO_CLAIMS" if len(opinions) == 2 and scout == challenger == "NO_CLAIM" else "NOT_RUN"
        return PublicPrivacyReceipt(decision=decision, deterministic="BLOCKED" if mandatory else "PASSED",
                                    scout=scout, challenger=challenger, verification=verification).model_dump()
