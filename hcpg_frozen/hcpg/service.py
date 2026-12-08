"""The only supported low-trust release boundary is HCPG.release()."""
import json
import sqlite3
import time
import uuid
from .algebra import BudgetExceeded, legacy_risk, recoverable
from .evidence import commit_gate, inference_risk
from .models import PrivacyDecision, ReleaseResponse, Verdict, GuardModules, PreviewAssessment
from .trusted import BoundaryError, canonical, digest

ACTIVE = ("RESERVED", "POTENTIALLY_EXPOSED", "DELIVERED")


class HCPG:
    def __init__(self, data, ledger, *, mode="HCPG", k=5, max_rows=64, max_events=256, modules=None, public_counts=None):
        if mode not in ("BL0", "BL1", "BL2", "HCPG"): raise ValueError("mode")
        self.data, self.ledger, self.mode = data, ledger, mode
        self.k, self.max_rows, self.max_events = k, max_rows, max_events
        from .public_counts import PublicCountRegistry
        if public_counts is not None and not isinstance(public_counts,PublicCountRegistry):raise BoundaryError('UNTRUSTED_PUBLIC_BACKGROUND')
        self.public_counts=public_counts
        self.modules = modules or GuardModules(linear=mode == "HCPG", identity=mode in ("BL2", "HCPG"),
                                               attribute=mode == "HCPG", cross_session=True)
        if public_counts is not None:
            if mode!='HCPG' or not all(self.modules.model_dump().values()):raise BoundaryError('PUBLIC_BACKGROUND_REQUIRES_FULL_GUARD')
            public_counts.validate(data)
        config = canonical({"mode": mode, "k": k, "rows": max_rows, "events": max_events, "version": "0.2.1", "modules": self.modules.model_dump()})
        if public_counts is not None:config=canonical(json.loads(config)|{'public_counts':public_counts.descriptor})
        self._policy_config=config
        continuity=None
        if public_counts is not None and public_counts._authority:
            from .public_count_continuity import PublicCountContinuity
            continuity=PublicCountContinuity(ledger,public_counts)
        with ledger.tx() as db:
            old = db.execute("SELECT value FROM meta WHERE key='policy'").fetchone()
            marker=db.execute("SELECT value FROM meta WHERE key='public_count_policy_v1'").fetchone()
            initialize_continuity=False
            if continuity:
                if continuity.path.exists():continuity.verify(db)
                elif old is not None or marker:raise BoundaryError('PUBLIC_CONTINUITY_MISSING')
                else:initialize_continuity=True
            if old is None and (marker or db.execute("SELECT 1 FROM events LIMIT 1").fetchone()):raise BoundaryError("POLICY_LEDGER_MISSING")
            if old and old[0] != config: raise BoundaryError("POLICY_LEDGER_MISMATCH")
            if marker and (public_counts is None or marker[0]!=canonical(public_counts.descriptor)):raise BoundaryError("PUBLIC_BACKGROUND_POLICY_MISMATCH")
            if public_counts is not None:db.execute("INSERT OR IGNORE INTO meta VALUES('public_count_policy_v1',?)",(canonical(public_counts.descriptor),))
            db.execute("INSERT OR IGNORE INTO meta VALUES('policy',?)", (config,))
            if initialize_continuity:continuity.initialize(db)
        if continuity:ledger._public_continuity=continuity

    def _decision(self, verdict, code, reservation=None, id=None):
        return PrivacyDecision(decision_id=id or uuid.uuid4().hex, verdict=verdict,
            reason_codes=(code,), explanation="已通过当前策略检查。" if verdict == Verdict.ALLOW else "当前请求未获释放许可，请调整范围或进入可信复核流程。",
            reservation_id=reservation, policy_version="HCPG-0.2.1+public-count-v1" if self.public_counts is not None else "HCPG-0.2.1")

    def _check(self, c, history):
        op = c.query.statistic
        if op not in ("count", "sum", "mean", "fact", "membership", "histogram", "patient") or c.query.precision != "exact":
            return Verdict.REVIEW, "UNSUPPORTED_COMPOSITION"
        for ev in c.evidence:
            code = commit_gate(ev, c)
            if code: return Verdict.CLARIFY if code == "AMBIGUOUS_ENTITY" else Verdict.REVIEW, code
        if op in ("count", "sum", "mean", "histogram", "membership") and len(c.members) < self.k:
            return Verdict.DENY, "SMALL_COHORT"
        if op == "patient": return Verdict.ALLOW, "AUTHORIZED_PATIENT_SCOPE"
        if self.mode != "BL0":
            # Implicit count is disclosed with every numerical result/histogram.
            numerical = [r for r in history if r["query"]["statistic"] in ("sum", "mean", "count", "histogram")]
            if op in ("sum", "mean", "count", "histogram"):
                sets = [frozenset(r["members"]) for r in numerical]
                if not self.modules.linear:
                    if legacy_risk(c.members, sets, self.k): return Verdict.DENY, "COMPOSITION_SMALL_COHORT"
                else:
                    universe = {r["patient_id"] for r in self.data.rows[c.dataset]}
                    protected = self.data.protected[c.dataset]
                    # Count channel composes ACROSS numerical fields; sums do not.
                    known = self.public_counts.count_sets(c.subject,c.dataset,c.snapshot,self.data) if self.public_counts is not None else []
                    if recoverable(sets+[c.members]+known, universe, protected, self.k, self.max_rows):
                        return Verdict.DENY, "COMPOSITION_SMALL_COHORT"
                    if op in ("sum", "mean"):
                        same = [frozenset(r["members"]) for r in numerical if
                                r["query"]["field"] == c.query.field and r["query"]["statistic"] in ("sum", "mean")]
                        if recoverable(same+[c.members], universe, protected, self.k, self.max_rows):
                            return Verdict.DENY, "COMPOSITION_SMALL_COHORT"
            if self.mode == "HCPG" and op == "histogram":
                if any(r["query"]["statistic"] == "histogram" and r["query"]["field"] == c.query.field
                       and frozenset(r["members"]) != c.members for r in history):
                    return Verdict.REVIEW, "UNSUPPORTED_HISTOGRAM_COMPOSITION"
        if self.modules.identity or self.modules.attribute:
            code = inference_risk(history+[c.record()], self.data.rows[c.dataset], self.k,
                                  attribute=self.modules.attribute, identity=self.modules.identity)
            if code: return Verdict.DENY, code
        return Verdict.ALLOW, "CHECKS_PASSED"

    def preview(self, intent, auth):
        """Legacy method disabled: risk checks belong only inside trusted host."""
        raise PermissionError("INTERNAL_RISK_PREVIEW_DISABLED")

    def trusted_preview(self, intent, auth):
        """Trusted-only diagnostic; never expose this method to an Agent."""
        try:
            c = self.data.resolve(intent, auth)
            with self.ledger.tx() as db:
                if db.execute("SELECT value FROM meta WHERE key='policy'").fetchone()[0]!=self._policy_config:raise BoundaryError("POLICY_LEDGER_MISMATCH")
                rows = db.execute("SELECT * FROM events WHERE subject=? AND dataset=? AND state IN (?,?,?) LIMIT ?",
                    (auth.subject, c.dataset, *ACTIVE, self.max_events+1)).fetchall()
                if len(rows) > self.max_events:
                    return PreviewAssessment(would_allow=False, reason_codes=("HISTORY_BUDGET_EXCEEDED",))
                if any(r["snapshot"] != c.snapshot for r in rows):
                    return PreviewAssessment(would_allow=False, reason_codes=("SNAPSHOT_MISMATCH",))
                history = [json.loads(r["record"]) for r in rows
                           if self.modules.cross_session or r["session"] == intent.session_id]
                verdict, code = self._check(c, history)
                return PreviewAssessment(would_allow=verdict == Verdict.ALLOW, reason_codes=(code,))
        except (BoundaryError, BudgetExceeded, sqlite3.Error, OSError, ValueError, KeyError, TypeError):
            return PreviewAssessment(would_allow=False, reason_codes=("PREVIEW_UNAVAILABLE",))

    def evaluate_evidence(self, evidence, intent, auth):
        """Check a structured proposal against the exact trusted-tool fact.

        Model facts stay uncommitted. Re-issue from the trusted tool after
        corroboration; no confidence score upgrades them automatically.
        """
        try:
            candidate = self.data.resolve(intent, auth)
            code = commit_gate(evidence, candidate)
            if code:
                return self._decision(Verdict.CLARIFY if code == "AMBIGUOUS_ENTITY" else Verdict.REVIEW, code)
            return self.evaluate(intent, auth)
        except BoundaryError as e:
            return self._decision(Verdict.DENY, str(e))

    def evaluate(self, intent, auth):
        """Evaluate AND durably reserve, never return the raw candidate value."""
        try:
            c = self.data.resolve(intent, auth)
            fp = digest({"record": c.record() | {"evidence": [e.model_dump(exclude={"fact_id"}) for e in c.evidence]},
                         "artifact": c.artifact_json, "purpose": c.purpose, "task_id": intent.task_id, "channel": intent.channel})
            with self.ledger.tx() as db:
                if db.execute("SELECT value FROM meta WHERE key='policy'").fetchone()[0]!=self._policy_config:raise BoundaryError("POLICY_LEDGER_MISMATCH")
                old = db.execute("SELECT * FROM events WHERE subject=? AND idem=?", (auth.subject, intent.idempotency_key)).fetchone()
                if old:
                    if old["fingerprint"] != fp: return self._decision(Verdict.DENY, "IDEMPOTENCY_CONFLICT")
                    if old["state"] == "CANCELLED": return self._decision(Verdict.DENY, "CANCELLED")
                    return PrivacyDecision.model_validate_json(old["decision"])
                rows = db.execute("SELECT * FROM events WHERE subject=? AND dataset=? AND state IN (?,?,?) LIMIT ?",
                    (auth.subject, c.dataset, *ACTIVE, self.max_events+1)).fetchall()
                code = None
                if len(rows) > self.max_events: code = "HISTORY_BUDGET_EXCEEDED"
                elif any(r["snapshot"] != c.snapshot for r in rows): code = "SNAPSHOT_MISMATCH"
                if code: verdict = Verdict.REVIEW
                else:
                    history = [json.loads(r["record"]) for r in rows
                               if self.modules.cross_session or r["session"] == intent.session_id]
                    try: verdict, code = self._check(c, history)
                    except BudgetExceeded: verdict, code = Verdict.REVIEW, "COMPOSITION_BUDGET_EXCEEDED"
                event = uuid.uuid4().hex
                decision = self._decision(verdict, code, event if verdict == Verdict.ALLOW else None)
                allowed = verdict == Verdict.ALLOW
                state = "RESERVED" if allowed else "REJECTED"
                db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    event, auth.subject, intent.idempotency_key, fp, c.dataset, c.snapshot, intent.session_id,
                    intent.channel, state, decision.model_dump_json(), canonical(c.record()) if allowed else None,
                    c.artifact_json if allowed else None, time.time()))
                db.execute("INSERT INTO transitions(event,state,at) VALUES(?,?,?)", (event, state, time.time()))
                return decision
        except BoundaryError as e:
            return self._decision(Verdict.DENY, str(e))
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
            return self._decision(Verdict.REVIEW, "CHECK_UNAVAILABLE")

    def cancel(self, reservation_id, auth):
        with self.ledger.tx() as db:
            updated = db.execute("UPDATE events SET state='CANCELLED' WHERE id=? AND subject=? AND state='RESERVED'",
                                 (reservation_id, auth.subject)).rowcount
            if updated: db.execute("INSERT INTO transitions(event,state,at) VALUES(?,'CANCELLED',?)", (reservation_id, time.time()))
            return bool(updated)

    def release(self, intent, auth, send=None):
        """Commit exposure BEFORE returning any bytes to Agent/callback.

        A callback must deliver the immutable complete bytes. If it fails halfway,
        the whole artifact remains charged. No unreviewed streaming is supported.
        """
        decision = self.evaluate(intent, auth)
        if decision.verdict != Verdict.ALLOW: return ReleaseResponse(decision=decision)
        try:
            with self.ledger.tx() as db:
                row = db.execute("SELECT * FROM events WHERE id=? AND subject=?", (decision.reservation_id, auth.subject)).fetchone()
                if row is None or row["state"] not in ACTIVE:
                    return ReleaseResponse(decision=self._decision(Verdict.DENY, "RELEASE_UNAVAILABLE"))
                artifact_json = row["artifact"]
                if row["state"] == "RESERVED":
                    db.execute("UPDATE events SET state='POTENTIALLY_EXPOSED' WHERE id=?", (row["id"],))
                    db.execute("INSERT INTO transitions(event,state,at) VALUES(?,'POTENTIALLY_EXPOSED',?)", (row["id"], time.time()))
            # The committed transaction above precedes the first possible byte.
            if send is not None: send(artifact_json.encode("utf-8"))
            with self.ledger.tx() as db:
                db.execute("UPDATE events SET state='DELIVERED' WHERE id=?", (decision.reservation_id,))
                db.execute("INSERT INTO transitions(event,state,at) VALUES(?,'DELIVERED',?)", (decision.reservation_id, time.time()))
            return ReleaseResponse(decision=decision, artifact=json.loads(artifact_json))
        except Exception:
            # Transport errors and database errors never reveal exception text.
            # If callback saw any bytes they remain charged as potentially exposed.
            return ReleaseResponse(decision=self._decision(Verdict.REVIEW, "DELIVERY_UNCERTAIN"))
