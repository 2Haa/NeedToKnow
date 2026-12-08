"""Inject bounded provider/evidence failures in a disposable official HTTP deployment."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import httpx

from experiments.p0_http import DEFAULT_CORE, Lab, read_db
from experiments.stage_one.sprint_http import environment, stop
from web.launcher import wait_ready


PROVIDER_FAULT = """
import sys
import httpx
from web.launcher import trusted_child
post = httpx.Client.post
def timed_out(self, url, *args, **kwargs):
    if url == 'http://127.0.0.1:11434/api/chat':
        raise httpx.ReadTimeout('TEST_ONLY injected model read timeout')
    return post(self, url, *args, **kwargs)
httpx.Client.post = timed_out
trusted_child(sys.argv[1:])
"""


def run(output):
    lab = Lab(Path(output), DEFAULT_CORE)
    args = ["--hcpg-root", str(lab.root), "--deployment-config", str(lab.config),
            "--directory", str(lab.directory), "--evidence-catalog", str(lab.evidence), "--p0-config", str(lab.p0)]
    with (lab.path / "controlled-model-failure.log").open("x", encoding="utf-8") as log:
        proc = subprocess.Popen([sys.executable, "-c", PROVIDER_FAULT, *args], stdin=subprocess.PIPE, text=True,
                                stdout=log, stderr=subprocess.STDOUT, env=environment(lab),
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        with httpx.Client(base_url="http://127.0.0.1:8765", timeout=35, trust_env=False) as lab.client:
            wait_ready(proc, lambda: lab.client.get("/v2/catalog", headers={
                "X-Demo-Credential": lab.credentials["alice"]}).status_code == 200, "Fault fixture")
            proposal = {"statistic": "count", "field": "age", "cohort": {}}
            result, _, _, key = lab.submit(proposal)
            assert result["status"] == "NOT_RELEASED" and result["artifact"] is None
            event = read_db(lab.ledger, "SELECT state, decision, artifact FROM events WHERE idem=?", (key,))[0]
            assert event["state"] == "REJECTED" and event["artifact"] is None
            assert json.loads(event["decision"])["verdict"] == "REVIEW"
            code, task = lab.request("POST", "/v2/tasks", body={"session_id": "damaged-evidence", "template": "research_stats"})
            assert code == 200
            code, _ = lab.request("POST", f"/v2/tasks/{task['task_id']}/approve",
                                  body={"proposals": [proposal]}, approval=True)
            assert code == 200
            original = lab.evidence.read_bytes()
            (lab.path / "evidence-before-fault.json").write_bytes(original)
            lab.evidence.write_bytes(original + b" ")
            code, denied = lab.request("POST", f"/v2/tasks/{task['task_id']}/execute",
                 body={"index": 0, "proposal": proposal, "request_id": "synthetic-damaged-evidence"})
            assert code in (200, 403, 503) and denied.get("artifact") is None and denied.get("status") != "RELEASED"
            assert read_db(lab.ledger, "SELECT COUNT(*) AS n FROM events")[0]["n"] == 1
    finally:
        stop(proc)
    result = {"transport": "REAL_OFFICIAL_FASTAPI_HTTP_CONTROLLED_FAULT",
              "injected_model_read_timeout": "REVIEW_WITHOUT_ARTIFACT", "damaged_evidence": "NO_LEDGER_EVENT",
              "scope": "ISOLATED_DISPOSABLE_LEDGER"}
    (lab.path / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    run(parser.parse_args().output)
