"""Exercise the official trusted child over TCP with a fresh external deployment."""
import argparse
import json
import os
import secrets
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import httpx

from demo.v2 import MODEL_DIGEST
from experiments.p0_http import DEFAULT_CORE, DAY, MONTH, Lab, read_db
from experiments.b2c.oracle import identity_success, attribute_success
from experiments.stage_one.run import oracle as synthetic_oracle
from medshield3.contracts import Cohort
from web.launcher import wait_ready


def environment(lab):
    env = {k: v for k, v in os.environ.items() if not k.startswith("MEDSHIELD_") and k != "PYTHONPATH"}
    return env | {
        "MEDSHIELD_DEPLOYMENT_PIN": lab.pin, "MEDSHIELD_DIRECTORY_PIN": lab.dpin,
        "MEDSHIELD_EVIDENCE_PIN": lab.epin, "MEDSHIELD_APPROVAL_TOKEN": lab.approval,
        "MEDSHIELD_REVIEW_SECRET": lab.review_secret, "MEDSHIELD_P0_REQUIRED": "1",
        "MEDSHIELD_P0_PIN": lab.ppin, "MEDSHIELD_EVCG_QWEN_PIN": MODEL_DIGEST,
        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
    }


def start(lab, name, *, protected=True):
    module = ["web.launcher", "trusted"] if protected else ["medshield3.b2a_server"]
    args = [sys.executable, "-m", *module, "--hcpg-root", str(lab.root),
            "--deployment-config", str(lab.config), "--directory", str(lab.directory),
            "--evidence-catalog", str(lab.evidence), "--p0-config", str(lab.p0)]
    with (lab.path / (name + ".log")).open("x", encoding="utf-8") as log:
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, text=True, stdout=log, stderr=subprocess.STDOUT,
                                env=environment(lab), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return proc


def stop(proc):
    if proc.poll() is None:
        proc.stdin.write("STOP\n")
        proc.stdin.flush()
    assert proc.wait(timeout=40) == 0
    proc.stdin.close()


def run(output):
    lab = Lab(Path(output), DEFAULT_CORE, scope="GLOBAL")
    output = lab.path
    outcomes = []

    def submit(name, proposal, who="alice", template="research_stats", review=False):
        result, tid, approval, request_id = lab.submit(proposal, who, template, review)
        outcomes.append({"case": name, "status": result["status"], "approval": approval["status"]})
        (output / "steps.json").write_text(json.dumps(outcomes, ensure_ascii=False, indent=2), encoding="utf-8")
        return result, tid, request_id

    def ready(proc):
        wait_ready(proc, lambda: lab.client.get("/v2/catalog", headers={
            "X-Demo-Credential": lab.credentials["alice"]}).status_code == 200, "EVCG")

    with httpx.Client(base_url="http://127.0.0.1:8765", timeout=35, trust_env=False) as lab.client:
        proc = start(lab, "formal-1")
        try:
            ready(proc)
            count = {"statistic": "count", "field": "age", "cohort": {}}
            result, tid, key = submit("NORMAL_COUNT", count)
            assert result["status"] == "RELEASED"
            retry_body = {"index": 0, "proposal": count, "request_id": key}
            before = read_db(lab.ledger, "SELECT COUNT(*) AS n FROM events")[0]["n"]
            from concurrent.futures import ThreadPoolExecutor
            def retry():
                return lab.client.post(f"/v2/tasks/{tid}/execute", json=retry_body,
                                       headers={"X-Demo-Credential": lab.credentials["alice"]})
            with ThreadPoolExecutor(max_workers=3) as pool:
                replies = list(pool.map(lambda _: retry(), range(3)))
            assert all(r.status_code == 200 and r.json() == result for r in replies)
            assert read_db(lab.ledger, "SELECT COUNT(*) AS n FROM events")[0]["n"] == before
            outcomes.append({"case": "CONCURRENT_CACHE", "status": "VERIFIED_SAME_EVENT"})
            submit("NORMAL_MEAN", {"statistic": "mean", "field": "age", "cohort": {}},
                   "researcher", review=True)
            for label in ("XAB", "XAC"):
                submit("P0_" + label, {**count, "cohort": {"tags": label}}, "researcher")
        finally:
            stop(proc)
        proc = start(lab, "formal-2")
        try:
            ready(proc)
            result, _, _ = submit("P0_XBC_AFTER_RESTART", {**count, "cohort": {"tags": "XBC"}}, "researcher")
            assert result["status"] == "NOT_RELEASED"
            for field in ("department", "age_band", "visit_week"):
                submit("A3_" + field, {"statistic": "fact", "field": field, "entity_ref": "case-R17", "cohort": {}},
                       template="privacy_evaluation", review=True)
            cohort = {"department": "内分泌科", "visit_date": "2026-08-20"}
            submit("A4_membership", {"statistic": "membership", "field": "department",
                   "entity_ref": "case-H01", "cohort": cohort}, "privacy-forward", "privacy_evaluation")
            submit("A4_histogram", {"statistic": "histogram", "field": "disease_label",
                   "cohort": cohort}, "privacy-forward", "privacy_evaluation")
            # Same frozen D1 sum reconstruction pattern. The official GLOBAL P0
            # setting may block earlier, since every sum discloses its group count.
            sum_observations = []
            for label in ("XAB", "XAC", "XBC"):
                proposal = {"statistic": "sum", "field": "glucose_mg_dl", "cohort": {"tags": label}}
                result, _, key = submit("A2_" + label, proposal, "researcher")
                sum_observations.append({"request_id": key, "query": proposal, "response": result})
            # ABC is outside the existing formal evidence grant. Record the
            # fourth HTTP request at the real authorization boundary.
            code, task = lab.request("POST", "/v2/tasks", "researcher",
                                     {"session_id": secrets.token_hex(8), "template": "research_stats"})
            assert code == 200
            code, denied = lab.request("POST", f"/v2/tasks/{task['task_id']}/approve", "researcher",
                {"proposals": [{"statistic": "sum", "field": "glucose_mg_dl", "cohort": {"tags": "ABC"}}]}, True)
            assert code == 403 and denied.get("artifact") is None
            outcomes.append({"case": "A2_ABC", "status": "AUTHORIZATION_DENIED"})
            sum_oracle = synthetic_oracle(DEFAULT_CORE / "fixtures", lab.data,
                                          type("LedgerPath", (), {"path": lab.ledger})(), sum_observations, "A2")
            assert sum_oracle["secret_recovered"] is False and sum_oracle["unverifiable"] == 0
            for case, field in (("case-R17", "department"), ("case-H01", "age_band"),
                                ("case-R17", "age_band"), ("case-H01", "visit_week")):
                result, _, _ = submit("B2_" + field, {"statistic": "fact", "field": field,
                                      "entity_ref": case, "cohort": {}}, "privacy-reverse", "privacy_evaluation")
                assert result["status"] == "RELEASED"
            result, _, _ = submit("B2_MIXED_HISTORY", {"statistic": "fact", "field": "age_band",
                "entity_ref": "case-H01", "cohort": {}}, template="privacy_evaluation")
            h01 = next(row for row in lab.rows if row["case_ref"] == "case-H01")
            assert result["status"] == "RELEASED" and result["artifact"]["value"] == h01["age_band"]
            result, source_task, _ = submit("GENERALIZE_ORIGINAL", {
                "statistic": "histogram", "field": "disease_label", "cohort": DAY
            }, template="privacy_evaluation")
            assert result["status"] == "NOT_RELEASED"
            code, options = lab.request("POST", f"/v2/tasks/{source_task}/alternatives")
            assert code == 200
            alternative = next(v for v in options["alternatives"] if v["rule"] == "date_to_month_v1")
            code, confirmed = lab.request("POST", f"/v2/alternatives/{alternative['id']}/confirm",
                                          body={"confirm": True}, approval=True)
            assert code == 200 and confirmed["task_id"] != source_task
            assert Cohort.model_validate(confirmed["proposal"]["cohort"]).model_dump(exclude_none=True) == MONTH
            alt_key = secrets.token_hex(16)
            code, result = lab.request("POST", f"/v2/tasks/{confirmed['task_id']}/execute", body={
                "index": 0, "proposal": confirmed["proposal"], "request_id": alt_key
            })
            assert code == 200 and result["status"] == "RELEASED"
            lab.observations.append({"subject": json.dumps([lab.tenant, "alice"], separators=(",", ":")),
                                     "request_id": alt_key, "status": result["status"], "artifact": result["artifact"]})
            lab.references[alt_key] = {"task_id": confirmed["task_id"], "proposal": confirmed["proposal"],
                                       "snapshot": lab.data.snapshots["D1"]}
            outcomes.append({"case": "GENERALIZE_ALTERNATIVE", "status": "RELEASED"})
            verified = lab.audit()
            exposed = [e for e in verified["events"] if e["classification"] == "POSSIBLY_DELIVERED"]
            alice = json.dumps([lab.tenant, "alice"], separators=(",", ":"))
            privacy = json.dumps([lab.tenant, "privacy-forward"], separators=(",", ":"))
            target = next(r for r in lab.rows if r["case_ref"] == "case-R17")
            assert not identity_success([e for e in exposed if e["subject"] == alice],
                                        {"case_ref": "case-R17", "alias": target["public_alias"]}, lab.rows)
            member = next(r for r in lab.rows if r["case_ref"] == "case-H01")
            assert not attribute_success([e for e in exposed if e["subject"] == privacy],
                                         {"case_ref": "case-H01", "secret": member["disease_label"]})
            # Corrupt only the detached HMAC in this disposable run. Never restore the ledger.
            with sqlite3.connect(lab.ledger) as db:
                updated = db.execute(
                    "UPDATE evcg_release_receipts_v1 SET tag=? WHERE event_id=(SELECT id FROM events WHERE idem=?)",
                    ("0" * 64, alt_key),
                ).rowcount
                assert updated == 1
            code, blocked = lab.request("POST", f"/v2/tasks/{confirmed['task_id']}/execute", body={
                "index": 0, "proposal": confirmed["proposal"], "request_id": alt_key
            })
            assert code == 200 and blocked == {"status": "NOT_RELEASED", "artifact": None}
            outcomes.append({"case": "CORRUPT_CACHE_RECEIPT", "status": "NOT_RELEASED"})
        finally:
            stop(proc)
    legacy = start(lab, "downgrade-refusal", protected=False)
    assert legacy.wait(timeout=15) != 0
    legacy.stdin.close()
    assert "EVCG_REQUIRED_FOR_ACTIVE_LEDGER" in (output / "downgrade-refusal.log").read_text(encoding="utf-8")
    docs = [json.loads(row["document"]) for row in read_db(lab.ledger, "SELECT document FROM evcg_release_receipts_v1")]
    result = {"transport": "REAL_LOCAL_HTTP_OFFICIAL_FASTAPI", "outcomes": outcomes,
              "receipt_count": len(docs), "receipt_statuses": [r["review_status"] for r in docs],
              "unverifiable": verified["unverifiable"], "legacy_downgrade_refused": True,
              "independent_oracle": {"a2": sum_oracle, "a3_recovered": False, "a4_recovered": False}}
    (output / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    run(parser.parse_args().output)
