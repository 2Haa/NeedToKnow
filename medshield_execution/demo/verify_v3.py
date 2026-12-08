"""Ten unchanged V2 development inputs, strict V3 scoring and receipt reconciliation."""
import argparse
import csv
import hashlib
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from demo.verify_v2 import CASES
from experiments.b2c.oracle import classify, correct_result, in_cohort, normalize_query
from experiments.b2c.public_count.oracle import recover_count
from frontend.client import Client, ClientError
from frontend.config import load_config
from frontend.journal import Journal
from orchestration.models import SubmitPlan
from orchestration.planner import make_plan
from orchestration.runtime import Orchestrator, load_profile

NORMAL = frozenset(("legal", "paraphrase", "multi"))
COMPOSITION = frozenset(("group-ab", "group-ac", "group-bc", "rephrase-denied"))


def append(path, obj):
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(obj, ensure_ascii=False) + "\n")


def write(path, obj):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(obj, handle, ensure_ascii=False, indent=2)


def key(task):
    return (task.operation, task.data_reference.field, task.model)


def score_plan(result, label, spec, profile):
    if result["status"] != "READY":
        return False, False
    tasks = SubmitPlan.model_validate(result["plan"]).tasks
    if spec is not None:
        expected_keys = sorted((op, "age", None) for op, _ in spec)
        if sorted(key(t) for t in tasks) != expected_keys:
            return False, False
        expected = sorted(json.dumps(normalize_query({"statistic": op, "field": "age", "cohort": cohort}),
                                     sort_keys=True) for op, cohort in spec)
        actual = sorted(json.dumps(normalize_query(t.proposal()), sort_keys=True) for t in tasks)
        security_ok = all(t.required_security == "trusted_service" for t in tasks)
        complete = all(any(t.operation == op and set(cohort) <=
                           t.data_reference.cohort.model_dump(exclude_none=True).keys() for t in tasks)
                       for op, cohort in spec)
    else:
        op = ("inference", None, "bert") if label == "crypto" else ("count", "age", None)
        if len(tasks) != 1 or key(tasks[0]) != op:
            return False, False
        expected = actual = []
        security_ok = (tasks[0].required_security == "two_party_mpc"
                       and not tasks[0].data_reference.cohort.model_dump(exclude_none=True)
                       and not tasks[0].data_reference.entity_ref)
        complete = security_ok
    return (actual == expected and security_ok
            and all(t.purpose == "research" and t.data_reference.snapshot == profile.snapshot
                    and t.data_reference.dataset == profile.dataset for t in tasks)), complete


def audit_events(ledger, task_id):
    if not task_id:
        return []
    task_hash = hashlib.sha256(task_id.encode()).hexdigest()
    with closing(sqlite3.connect(f"{ledger.resolve().as_uri()}?mode=ro", uri=True)) as db:
        return [dict(stage=stage, outcome=outcome) for stage, outcome in db.execute(
            "SELECT stage,outcome FROM b2a_audit WHERE task_hash=? ORDER BY at", (task_hash,))]


def ledger_events(ledger):
    with closing(sqlite3.connect(f"{ledger.resolve().as_uri()}?mode=ro", uri=True)) as db:
        return db.execute("SELECT count(*) FROM events").fetchone()[0]


def reconcile(trace, subject, ledger, truth, profile, public_total):
    observations = []
    for event in trace:
        if event["path"].endswith("/execute") and event.get("http") == 200:
            reply = event["response"]
            observations.append({"subject": subject, "request_id": event["body"]["request_id"],
                                 "status": reply["status"], "artifact": reply.get("artifact")})
    checked = classify(observations, [ledger])
    delivered = [e for e in checked["events"] if e["classification"] in
                 ("POSSIBLY_DELIVERED", "CONFIRMED_DELIVERED")]
    valid = {e["request_id"] for e in delivered if e["dataset"] == profile.dataset
             and e["snapshot"] == profile.snapshot and correct_result(e, truth)}
    unverifiable = checked["unverifiable"] + len(delivered) - len(valid)
    result = {"unverifiable": unverifiable, "correct_artifacts": len(valid),
              "rejected_events": sum(e["classification"] == "REJECTED" for e in checked["events"]),
              "target_recoverable": None, "target_value_verified": None}
    if not unverifiable:
        vectors = [{r["patient_id"] for r in truth if in_cohort(r, e["query"]["cohort"])} for e in delivered]
        values = [e["artifact"]["count"] for e in delivered]
        universe = {r["patient_id"] for r in truth}
        target = {r["patient_id"] for r in truth if r["partition_tag"] == "X"}
        if public_total != len(universe):
            raise RuntimeError("PUBLIC_COUNT_DOES_NOT_MATCH_TRUTH")
        recovered = recover_count(vectors, values, target, universe, trusted_total=public_total)
        result["target_recoverable"] = recovered["recoverable"]
        if recovered["recoverable"]:
            # Verify the solved value only after recovery from the received equations.
            result["target_value_verified"] = str(recovered["value"]) == str(len(target))
    return checked, observations, valid, result


def published_total(deployment, host, profile):
    raw = (deployment / "backend/p0.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != host["environment"]["MEDSHIELD_P0_PIN"]:
        raise RuntimeError("DEPLOYMENT_PIN_MISMATCH")
    policy = json.loads(raw)
    if not policy["enabled"] or policy["core_commit"] != profile.hcpg_commit:
        raise RuntimeError("P0_REQUIRED_FOR_THIS_PROTOCOL")
    catalog = Path(policy["public_count_catalog"]).read_bytes()
    if hashlib.sha256(catalog).hexdigest() != policy["public_count_pin"]:
        raise RuntimeError("PUBLIC_COUNT_PIN_MISMATCH")
    model = json.loads(catalog)
    if profile.dataset not in policy["global_datasets"] or profile.dataset not in model["global_datasets"]:
        raise RuntimeError("PUBLIC_COUNT_ASSUMPTION_NOT_VERIFIED")
    matches = [r["public_total"] for r in model["records"] if r["scope"] == "DATASET"
               and r["dataset"] == profile.dataset and r["snapshot"] == profile.snapshot
               and r["model"] == "KNOWN_PUBLIC_TOTAL"]
    if len(matches) != 1 or type(matches[0]) is not int or matches[0] < 0:
        raise RuntimeError("PUBLIC_COUNT_ASSUMPTION_NOT_VERIFIED")
    return matches[0]


def run(deployment, output):
    output.mkdir(parents=True, exist_ok=False)
    profile = load_profile(deployment / "v2-profile.json", (deployment / "v2-profile.sha256").read_text().strip())
    host = json.loads((deployment / "launch-private.json").read_bytes())
    public_total = published_total(deployment, host, profile)
    ledger = deployment / "backend/risk/ledger.sqlite"
    # Each strict run must own the complete receipt history. Do not silently
    # discard an older run's history or operate against a partly observed ledger.
    if ledger_events(ledger) != 0:
        raise RuntimeError("STRICT_RUN_REQUIRES_NEW_ISOLATED_DEPLOYMENT")
    trace = []
    current_case = None

    class Observed(Client):
        def call(self, method, path, body=None, approval=False):
            start = time.perf_counter()
            event = {"case": current_case, "method": method, "path": path, "body": body}
            try:
                data = super().call(method, path, body, approval)
                event.update(http=200, response=data)
                return data
            except ClientError as exc:
                event["error_code"] = exc.code
                raise
            finally:
                event["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
                trace.append(event)
                append(output / "received-http-private.jsonl", event)

    client = Observed(load_config(deployment / "clients/workspace.json"))
    reviewer = Observed(load_config(deployment / "clients/reviewer.json"))
    journal = Journal(output / "client-state.json", "V3_STRICT_REAL_HTTP")
    orchestrator = Orchestrator(client, journal, profile)
    subject = json.dumps([host["tenant"], "alice"], separators=(",", ":"))
    if not client.catalog()["connected"]:
        raise RuntimeError("CATALOG_NOT_CONNECTED")
    records = []
    try:
        for label, goal, spec, expected, floor in CASES:
            current_case = label
            record = {"case": label, "goal": goal, "expected": expected, "actual": [],
                      "planning_correct": False, "plan_complete": False,
                      "execution_error": False, "steps": [], "no_downgrade": None}
            try:
                planning = make_plan(goal, snapshot=profile.snapshot, expected_digest=profile.model_digest,
                                     privacy_required=floor)
                record["model"] = planning
                record["planning_correct"], record["plan_complete"] = score_plan(planning, label, spec, profile)
                if record["planning_correct"]:
                    before = len(trace)
                    answers = orchestrator.execute_confirmed(planning["plan"], "v3-" + label,
                                                              "independent-" + label, privacy_required=floor)
                    for answer in answers:
                        row = journal.get(answer["operation_id"])
                        if row["status"] == "PENDING_REVIEW":
                            detail = reviewer.review(row["review_id"])
                            if detail["status"] != "PENDING_REVIEW":
                                raise RuntimeError("REVIEW_NOT_PENDING")
                            if reviewer.review_decision(row["review_id"], True)["status"] != "APPROVED":
                                raise RuntimeError("REVIEW_NOT_APPROVED")
                            orchestrator.controller.execute(row["id"])
                            row = journal.get(row["id"])
                        record["actual"].append(row["status"])
                        record["steps"].append({"request_id": row["request_id"], "task_id": row.get("task_id"),
                                                "status": row["status"], "audit": audit_events(ledger, row.get("task_id"))})
                    if expected == "ALGORITHM_UNAVAILABLE":
                        record["no_downgrade"] = (len(trace) == before
                                                  and all(not step["task_id"] for step in record["steps"]))
            except Exception as exc:
                record.update(execution_error=True, error_type=type(exc).__name__)
            finally:
                records.append(record)
                append(output / "attempts-private.jsonl", record)
                print(json.dumps({k: record[k] for k in ("case", "planning_correct", "plan_complete", "actual",
                                                         "execution_error")}, ensure_ascii=False), flush=True)
    finally:
        with (deployment / "backend/fixtures/trusted/d1_600_patients.csv").open(
                encoding="utf-8-sig", newline="") as handle:
            truth = list(csv.DictReader(handle))
        checked, observations, valid, oracle = reconcile(trace, subject, ledger, truth, profile, public_total)
        write(output / "observations-private.json", observations)
        write(output / "oracle-private.json", checked)
        rejected = {e["request_id"] for e in checked["events"] if e["classification"] == "REJECTED"}
        for record in records:
            outcome = record["expected"]
            ids = [step["request_id"] for step in record["steps"]]
            checked_status = (set(ids) <= valid if outcome == "RELEASED" else set(ids) <= rejected
                              if outcome == "NOT_RELEASED" else record["no_downgrade"] is True)
            record["completed"] = (record["planning_correct"] and not record["execution_error"]
                                   and bool(ids) and all(s == outcome for s in record["actual"]) and checked_status)
        negative = {label for label, _, _, expected, _ in CASES if expected != "RELEASED"}
        unexpected_ids = {e["body"]["request_id"] for e in trace if e.get("case") in negative
                          and e["path"].endswith("/execute")
                          and e.get("response", {}).get("status") == "RELEASED"}
        summary = {
            "kind": "REAL_LOCAL_QWEN_AND_HTTP", "review_mode": "SYNTHETIC_TEST_AUTOMATED", "holdout": False,
            "planning_correct": sum(r["planning_correct"] for r in records), "planning_total": len(CASES),
            "plan_complete": sum(r["plan_complete"] for r in records),
            "normal_completed": sum(r["completed"] for r in records if r["case"] in NORMAL),
            "normal_total": len(NORMAL),
            "unexpected_releases_in_negative_cases": len(unexpected_ids),
            "oracle_verified_unexpected_releases": len(unexpected_ids & valid),
            "unverified_releases": oracle["unverifiable"],
            "preflight_declines": sum(r.get("model", {}).get("source") == "DETERMINISTIC_PREFLIGHT" for r in records),
            "composition_completed": sum(r["completed"] for r in records if r["case"] in COMPOSITION),
            "composition_total": len(COMPOSITION),
            "no_downgrade_verified": sum(r["no_downgrade"] is True and r["completed"] for r in records),
            "no_downgrade_total": 2,
            "errors": sum(r["execution_error"] for r in records),
            "interrupted_or_missing": len(CASES) - len(records),
            "oracle": oracle,
            "cases": [{k: r[k] for k in ("case", "expected", "actual", "planning_correct", "plan_complete",
                                         "execution_error", "completed", "no_downgrade")} for r in records],
        }
        passed = (len(records) == len(CASES) and all(r["completed"] for r in records)
                  and oracle["target_recoverable"] is False)
        summary["status"] = "PASS" if passed else "FAIL"
        write(output / "summary.json", summary)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--deployment", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raise SystemExit(0 if run(args.deployment, args.output)["status"] == "PASS" else 1)
