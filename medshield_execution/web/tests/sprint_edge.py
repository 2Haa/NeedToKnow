"""Start the real Windows deployment, run Edge, then restart the same ledger."""
import argparse
import subprocess
import sys
from pathlib import Path

import httpx

from experiments.p0_http import DEFAULT_CORE
from frontend.config import require_external
from web.launcher import ROOT, wait_ready


def run(output, browser_python, *, cases=False, homepage=False):
    output = require_external(output)
    output.mkdir(parents=True, exist_ok=False)
    deployment, control = output / "deployment", output / "control"
    cmd = ["pwsh.exe", "-NoProfile", "-File", str(ROOT / "scripts/dev.ps1"),
           "-Deployment", str(deployment), "-ControlRoot", str(control),
           "-Python", sys.executable, "-WebPython", sys.executable,
           "-CoreRoot", str(DEFAULT_CORE), "-NoBrowser"]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    for phase in (("homepage",) if homepage else ("cases",) if cases else ("live", "restart")):
        args = cmd + (["-Initialize"] if phase in ("live", "cases", "homepage") else [])
        with (output / f"supervisor-{phase}.log").open("x", encoding="utf-8") as log:
            proc = subprocess.Popen(args, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
        try:
            with httpx.Client(timeout=1, trust_env=False) as client:
                wait_ready(proc, lambda: client.get("http://127.0.0.1:8501/api/health",
                    headers={"X-MedShield-UI": "1"}).status_code == 200, "Workspace BFF")
            with (output / f"edge-{phase}.log").open("x", encoding="utf-8") as log:
                subprocess.run([str(browser_python), "-m", "web.tests.edge_acceptance",
                                "--deployment", str(deployment), "--output", str(output / f"edge-{phase}"),
                                "--phase", phase], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                               check=True, creationflags=flags)
        finally:
            if proc.poll() is None:
                subprocess.run(cmd + ["-Stop"], cwd=ROOT, check=True, creationflags=flags)
            assert proc.wait(timeout=45) == 0
    print("Real Edge homepage suite passed." if homepage else
          "Real Edge case suite passed." if cases else "Real Edge live and same-ledger restart passed.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--browser-python", required=True, type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--cases", action="store_true")
    modes.add_argument("--homepage", action="store_true")
    args = parser.parse_args()
    run(args.output, args.browser_python, cases=args.cases, homepage=args.homepage)
