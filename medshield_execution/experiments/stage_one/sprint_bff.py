"""Real HTTP acceptance using the formal supervisor, FastAPI and BFF processes."""
import argparse
import json
import subprocess
import sys

import httpx

from experiments.p0_http import DEFAULT_CORE, read_db
from frontend.config import require_external
from web.launcher import wait_ready


def run(output):
    output = require_external(output)
    output.mkdir(parents=True, exist_ok=False)
    control, deployment = output / "control", output / "deployment"
    base = "http://127.0.0.1:8501"
    with (output / "supervisor.log").open("x", encoding="utf-8") as log:
        proc = subprocess.Popen([sys.executable, "-m", "web.launcher", "run",
            "--control", str(control), "--deployment", str(deployment), "--web-python", sys.executable,
            "--core", str(DEFAULT_CORE), "--prepare", "--no-browser"],
            stdout=log, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    exchanges = []
    try:
        with httpx.Client(base_url=base, trust_env=False, timeout=110, headers={"X-MedShield-UI": "1"}) as client:
            wait_ready(proc, lambda: client.get("/api/health", timeout=1).status_code == 200, "Workspace BFF")
            session = client.get("/api/session").raise_for_status().json()
            headers = {"X-MedShield-CSRF": session["csrf"], "Origin": base}
            assert client.get("/api/status").raise_for_status().json()["trusted"] == "READY"

            def send(path, body):
                reply = client.post(path, json=body, headers=headers)
                exchanges.append({"path": path, "status": reply.status_code, "response": reply.json()})
                (output / "exchanges-private.json").write_text(json.dumps(exchanges, ensure_ascii=False), encoding="utf-8")
                return reply.raise_for_status().json()

            goal = {"goal": "统计全体合成患者人数并给出安全摘要", "synthetic": True,
                    "privacy_required": False, "trusted_statistics": True, "alternatives_allowed": True}
            draft = send("/api/plans", goal)
            assert draft["planning"] == "READY" and draft["coverage"]["executable"]
            path = f"/api/plans/{draft['id']}/confirm"
            answer = send(path, {"confirmed": True})
            assert answer["task"]["status"] == "RELEASED"
            assert answer["report"]["kind"] == "APPROVED_STATISTICS"
            artifact = next(iter(answer["results"].values()))
            assert answer["report"]["facts"][0]["value"] == artifact["value"]
            assert send(path, {"confirmed": True})["results"] == {}
            for n in (598, 599):
                result = send("/api/plans", {**goal, "goal": f"统计600人中的{n}人的人数"})
                assert result["planning"] == "CLARIFY" and not result["steps"]
            bert = send("/api/plans", {**goal, "goal": "在合成数据集 D1 上用 BERT 进行 2PC 隐私推理"})
            assert bert["planning"] == "READY"
            selected = send(f"/api/plans/{bert['id']}/confirm", {"confirmed": True})
            assert selected["task"]["status"] == "ALGORITHM_UNAVAILABLE"
            checks = selected["task"]["steps"][0]["plan"]["route"]["checks"]
            assert {c["algorithm_id"] for c in checks} == {"bumblebee_baseline", "bumblebee_lightweight"}
            assert not selected["results"]
            ledger = deployment / "backend/risk/ledger.sqlite"
            assert read_db(ledger, "SELECT COUNT(*) AS n FROM events")[0]["n"] == 1
            assert read_db(ledger, "SELECT COUNT(*) AS n FROM evcg_release_receipts_v1")[0]["n"] == 1
        result = {"transport": "REAL_OFFICIAL_BFF_HTTP", "report": "VERIFIED_REFERENCES",
                  "repeat": "NO_NEW_DELIVERY", "population": {"598": "CLARIFY", "599": "CLARIFY"},
                  "inference": "ALGORITHM_UNAVAILABLE", "checks": checks, "ledger_events": 1}
        (output / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False))
    finally:
        if proc.poll() is None:
            subprocess.run([sys.executable, "-m", "web.launcher", "stop", "--control", str(control)], check=True)
        assert proc.wait(timeout=45) == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    run(parser.parse_args().output)
