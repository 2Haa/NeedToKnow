"""Real Edge and official local HTTP with a controlled semantic provider failure."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

import httpx

from demo.v2 import MODEL_DIGEST, prepare_v2
from experiments.p0_http import DEFAULT_CORE
from experiments.stage_one.sprint_faults import PROVIDER_FAULT
from frontend.config import require_external
from web.launcher import ROOT, check_ports, ensure_web_key, wait_ready


def run(output, browser_python):
    output = require_external(output)
    output.mkdir(parents=True, exist_ok=False)
    deployment = output / "deployment"
    check_ports()
    prepare_v2(deployment, core=DEFAULT_CORE)
    ensure_web_key(deployment)
    host = json.loads((deployment / "launch-private.json").read_bytes())
    base = {k: v for k, v in os.environ.items() if not k.startswith("MEDSHIELD_") and k != "PYTHONPATH"}
    base.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    children = []
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    def spawn(label, command, env):
        with (output / f"{label}.log").open("x", encoding="utf-8") as log:
            child = subprocess.Popen([sys.executable, *command], cwd=ROOT, env=env, stdin=subprocess.PIPE,
                                     stdout=log, stderr=subprocess.STDOUT, text=True, creationflags=flags)
        children.append(child)
        return child

    try:
        backend = spawn("trusted", ["-c", PROVIDER_FAULT, *host["args"]],
                        base | host["environment"] | {"MEDSHIELD_EVCG_QWEN_PIN": MODEL_DIGEST})
        cfg = json.loads((deployment / "clients/workspace.json").read_bytes())
        with httpx.Client(trust_env=False, timeout=1) as client:
            wait_ready(backend, lambda: client.get("http://127.0.0.1:8765/v2/catalog", headers={
                "X-Demo-Credential": cfg["credential"]}).json().get("semantic_gate") == "EVCG_FORMAL_v1", "Trusted HTTP")
            bff = spawn("workspace", ["-m", "web.server", "--role", "workspace", "--deployment", str(deployment)], base)
            wait_ready(bff, lambda: client.get("http://127.0.0.1:8501/api/health", headers={
                "X-MedShield-UI": "1"}).status_code == 200, "Workspace BFF")
        with (output / "edge.log").open("x", encoding="utf-8") as log:
            subprocess.run([str(browser_python), "-m", "web.tests.edge_acceptance", "--phase", "fault",
                            "--deployment", str(deployment), "--output", str(output / "edge")],
                           cwd=ROOT, check=True, stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.stdin.write("STOP\n")
                child.stdin.flush()
        for child in reversed(children):
            assert child.wait(timeout=40) == 0
            child.stdin.close()
    print("Real Edge controlled provider failure withheld output.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--browser-python", required=True, type=Path)
    args = parser.parse_args()
    run(args.output, args.browser_python)
