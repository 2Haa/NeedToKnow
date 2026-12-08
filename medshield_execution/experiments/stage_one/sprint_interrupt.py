"""Exercise an interrupted release with an owned process and a disposable ledger."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import httpx

from experiments.p0_http import DEFAULT_CORE, Lab, read_db
from experiments.stage_one.sprint_http import environment, stop
from web.launcher import wait_ready


CHILD = """
import os
import sys
from orchestration.local_json import LocalJSON
from orchestration.release_receipts import BoundReceipts
from web.launcher import trusted_child

def opinion(self, model, schema, payload, instruction):
    cases = [row for row in payload['disclosed'] if row['subject_or_cohort_ref'].startswith('case-')]
    target = payload['candidate_metadata']['entity_ref']
    if cases and target and cases[0]['subject_or_cohort_ref'] != target:
        return schema(status='UNRESOLVED', claims=[{
            'claim_id': 'fixture-mixed-history', 'risk_type': 'REIDENTIFICATION',
            'fact_refs': [cases[0]['fact_ref'], 'CANDIDATE'], 'target_ref_or_type': target,
            'relation': 'same_entity', 'hypothesis': 'TEST_ONLY association',
            'reason_code': 'POSSIBLE_LINK'}])
    return schema(status='NO_CLAIM')

LocalJSON.invoke = opinion
if sys.argv.pop(1) == 'interrupt':
    record = BoundReceipts.record_or_verify
    def interrupt(self, *args):
        if record(self, *args):
            os._exit(79)
        return False
    BoundReceipts.record_or_verify = interrupt
trusted_child(sys.argv[1:])
"""


def start(lab, mode):
    args = ["--hcpg-root", str(lab.root), "--deployment-config", str(lab.config),
            "--directory", str(lab.directory), "--evidence-catalog", str(lab.evidence), "--p0-config", str(lab.p0)]
    with (lab.path / f"{mode}.log").open("x", encoding="utf-8") as log:
        return subprocess.Popen([sys.executable, "-c", CHILD, mode, *args],
                                stdin=subprocess.PIPE, text=True, stdout=log, stderr=subprocess.STDOUT,
                                env=environment(lab), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def run(output):
    lab = Lab(Path(output), DEFAULT_CORE)
    credential = {"X-Demo-Credential": lab.credentials["alice"]}
    proposal = {"statistic": "count", "field": "age", "cohort": {}}
    request = {"index": 0, "proposal": proposal, "request_id": "controlled-child-interruption"}
    with httpx.Client(base_url="http://127.0.0.1:8765", timeout=35, trust_env=False) as lab.client:
        def ready(proc):
            wait_ready(proc, lambda: lab.client.get("/v2/catalog", headers=credential).status_code == 200,
                       "Isolated interrupted release")

        proc = start(lab, "interrupt")
        try:
            ready(proc)
            code, task = lab.request("POST", "/v2/tasks", body={"session_id": "interrupted", "template": "research_stats"})
            assert code == 200
            code, approval = lab.request("POST", f"/v2/tasks/{task['task_id']}/approve",
                                         body={"proposals": [proposal]}, approval=True)
            assert code == 200 and approval["status"] == "APPROVED"
            path = f"/v2/tasks/{task['task_id']}/execute"
            try:
                response = lab.client.post(path, headers=credential, json=request)
            except (httpx.RemoteProtocolError, httpx.ReadError):
                pass
            else:
                raise AssertionError(f"Expected a disconnected response, received HTTP {response.status_code}")
            assert proc.wait(timeout=20) == 79
        finally:
            if proc.poll() is None:
                stop(proc)
            else:
                proc.stdin.close()

        sql = "SELECT id, state FROM events WHERE idem=?"
        before = read_db(lab.ledger, sql, (request["request_id"],))
        assert len(before) == 1 and before[0]["state"] == "RESERVED"
        assert len(read_db(lab.ledger, "SELECT event_id FROM evcg_release_receipts_v1")) == 1
        proc = start(lab, "restart")
        try:
            assert proc.wait(timeout=20) != 0
            assert "LEDGER_CHECKPOINT_MISMATCH" in (lab.path / "restart.log").read_text(encoding="utf-8")
            assert read_db(lab.ledger, sql, (request["request_id"],)) == before
        finally:
            if proc.poll() is None:
                stop(proc)
            else:
                proc.stdin.close()

        fixture = Lab(lab.path / "mixed-fixture", DEFAULT_CORE)
        fixture.client = lab.client
        credential = {"X-Demo-Credential": fixture.credentials["alice"]}
        proc = start(fixture, "mixed")
        try:
            ready(proc)
            for case, field in (("case-R17", "department"), ("case-H01", "age_band")):
                result, _, _, key = fixture.submit({"statistic": "fact", "entity_ref": case,
                    "field": field, "cohort": {}}, template="privacy_evaluation")
                assert result["status"] == "RELEASED"
            event = read_db(fixture.ledger, sql, (key,))[0]
            receipt = read_db(fixture.ledger, "SELECT document FROM evcg_release_receipts_v1 WHERE event_id=?",
                              (event["id"],))[0]
            observation = json.loads(receipt["document"])["observation"]
            assert [(v["status"], v["reason_code"]) for v in observation["verifications"]] == [
                ("REFUTED", "DIFFERENT_TRUSTED_ENTITIES")] * 2
            assert fixture.audit()["unverifiable"] == 0
        finally:
            stop(proc)
    summary = {"transport": "REAL_LOCAL_HTTP", "model": "TEST_ONLY_OPINIONS", "mixed_history": "BOTH_REFUTED_ARTIFACTS_VERIFIED",
               "interruption": "OWNED_CHILD_EXIT_AFTER_RECEIPT_BEFORE_EXPOSURE",
               "restart": "LEDGER_CHECKPOINT_MISMATCH_RESERVATION_PRESERVED",
               "delivery": "UNCONFIRMED_CLIENT_DISCONNECT"}
    (lab.path / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    run(parser.parse_args().output)
