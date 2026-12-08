"""Windows loopback supervisor for the trusted service and formal web processes."""
import argparse
from contextlib import contextmanager
import csv
import json
import logging
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time
import webbrowser

import httpx

from frontend.client import Client
from frontend.config import load_config, require_external
from orchestration.runtime import load_profile

ROOT = Path(__file__).resolve().parents[1]
PORTS = (8765, 8501, 8502)
WEB_HEADERS = {"X-MedShield-UI": "1"}
TRUSTED_ENV = {
    "MEDSHIELD_DEPLOYMENT_PIN", "MEDSHIELD_DIRECTORY_PIN", "MEDSHIELD_EVIDENCE_PIN",
    "MEDSHIELD_APPROVAL_TOKEN", "MEDSHIELD_REVIEW_SECRET", "MEDSHIELD_P0_PIN", "MEDSHIELD_P0_REQUIRED",
}


def listeners(port):
    """Best effort Windows PID and image name, only after an exclusive bind fails."""
    result = subprocess.run(["netstat.exe", "-ano", "-p", "tcp"], capture_output=True, text=True,
                            errors="replace", timeout=5, check=False)
    found = set()
    for line in result.stdout.splitlines():
        row = line.split()
        if len(row) >= 5 and row[0] == "TCP" and row[1].endswith(f":{port}") and row[2] in ("0.0.0.0:0", "[::]:0"):
            if row[-1].isdecimal():
                found.add(row[-1])
    descriptions = []
    for pid in sorted(found):
        result = subprocess.run(["tasklist.exe", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                                capture_output=True, text=True, errors="replace", timeout=5, check=False)
        names = [row[0] for row in csv.reader(result.stdout.splitlines()) if len(row) >= 2 and row[1] == pid]
        descriptions.append(f"PID {pid} · {names[0] if names else '进程名称不可读'}")
    return "，".join(descriptions) or "系统未返回监听进程"


def check_ports():
    for port in PORTS:
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                try:
                    info = listeners(port)
                except (OSError, subprocess.SubprocessError):
                    info = "进程查询失败"
                raise RuntimeError(f"端口 {port} 已占用（{info}），启动已取消。") from None


@contextmanager
def control_lock(control):
    import msvcrt

    control.mkdir(parents=True, exist_ok=True)
    with (control / "supervisor.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError("已有 MedShield 启动器在运行。") from None
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def request_stop(control):
    active = control / "active.json"
    if not active.is_file():
        print("当前没有受此启动器管理的 MedShield 服务。", flush=True)
        return
    status = json.loads(active.read_bytes())
    nonce = status["instance"]
    if len(nonce) != 32 or any(ch not in "0123456789abcdef" for ch in nonce):
        raise RuntimeError("启动器状态无法验证，请检查启动窗口。")
    (control / ("stop-" + nonce)).touch(exist_ok=True)
    deadline = time.monotonic() + 65
    while active.is_file() and time.monotonic() < deadline:
        try:
            if json.loads(active.read_bytes())["instance"] != nonce:
                break
        except FileNotFoundError:
            break
        time.sleep(0.2)
    else:
        if active.is_file():
            raise RuntimeError("服务仍在收尾，请查看原启动窗口。")
    receipt = control / ("stopped-" + nonce + ".json")
    if not receipt.is_file() or not json.loads(receipt.read_bytes()).get("clean"):
        raise RuntimeError("启动器未确认全部受管进程退出，请查看原启动窗口。")
    print("已完成受管服务的停止流程。", flush=True)


def ensure_web_key(deployment):
    key = deployment / "formal-web.key"
    try:
        with key.open("xb") as stream:
            stream.write(secrets.token_bytes(32))
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        pass
    if len(key.read_bytes()) != 32:
        raise RuntimeError("网页会话密钥格式异常，请由宿主核查原部署。")


PHI4_MINI_PIN = "78fad5d182a7c33065e153a5f8ba210754207ba9d91973f57dffa7f487363753"


def verify_models(qwen_pin):
    expected = {"qwen3:4b": qwen_pin, "phi4-mini:latest": PHI4_MINI_PIN}
    with httpx.Client(trust_env=False, timeout=5) as client:
        response = client.get("http://127.0.0.1:11434/api/tags")
        response.raise_for_status()
        installed = {item["name"]: item["digest"] for item in response.json()["models"]}
    if any(installed.get(name) != pin for name, pin in expected.items()):
        raise ValueError("EVCG_MODEL_PIN_MISMATCH")
    return expected


def load_deployment(deployment):
    if not deployment.is_dir():
        raise RuntimeError("未找到受信部署。首次初始化需要明确确认。")
    data = json.loads((deployment / "launch-private.json").read_bytes())
    if (data["version"] != "COMPETITION_HOST_v1" or data["synthetic_only"] is not True
            or data["environment"]["MEDSHIELD_P0_REQUIRED"] != "1"
            or set(data["environment"]) != TRUSTED_ENV):
        raise RuntimeError("启动配置必须是锁定的 P0 合成部署。")
    profile = load_profile(deployment / "v2-profile.json",
                           (deployment / "v2-profile.sha256").read_text().strip())
    workspace = load_config(deployment / "clients/workspace.json")
    reviewer = load_config(deployment / "clients/reviewer.json")
    if workspace.mode != "workspace" or reviewer.mode != "reviewer" or workspace.credential == reviewer.credential:
        raise RuntimeError("申请者和 Reviewer 必须是不同的受信身份。")
    return data, profile, workspace


def wait_ready(process, check, description):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        if process.poll() is not None:
            break
        try:
            if check():
                return
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(0.15)
    raise RuntimeError(f"{description}未就绪，请检查外部部署的 launch-logs。")


def run(deployment, control, web_python, *, prepare=False, core=None, browser=True):
    if not (ROOT / "web/dist/index.html").is_file():
        raise RuntimeError("缺少正式网页构建，请先运行 scripts/dev.ps1 的构建步骤。")
    if not web_python.is_file():
        raise RuntimeError("未找到包含 LangGraph 的 Python 3.12 环境。")
    with control_lock(control):
        check_ports()
        if prepare:
            from demo.v2 import prepare_v2
            prepare_v2(deployment, core=core)
        data, profile, workspace = load_deployment(deployment)
        base_env = {key: value for key, value in os.environ.items()
                    if not key.startswith("MEDSHIELD_") and key not in ("PYTHONPATH", "HCPG_ROOT")}
        base_env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
        check = subprocess.run([str(web_python), "-m", "web.launcher", "check-model", profile.model_digest],
                               cwd=ROOT, env=base_env, check=False)
        if check.returncode:
            raise RuntimeError("请启动本地 Ollama 并核对 Qwen3:4b 和 Phi-4 Mini 版本后再试。")
        ensure_web_key(deployment)
        nonce = secrets.token_hex(16)
        logs = deployment / "launch-logs"
        logs.mkdir(exist_ok=True)
        active = control / "active.json"
        pending = control / ("active-" + nonce + ".json")
        pending.write_text(json.dumps({"instance": nonce, "pid": os.getpid()}), encoding="utf-8")
        pending.replace(active)
        marker = control / ("stop-" + nonce)
        children = []

        def spawn(name, args, env):
            with (logs / f"web-{nonce}-{name}.log").open("x", encoding="utf-8") as output:
                proc = subprocess.Popen(args, cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=output,
                                        stderr=subprocess.STDOUT, text=True,
                                        creationflags=subprocess.CREATE_NO_WINDOW)
            children.append(proc)
            return proc

        try:
            print("Qwen3:4b 与 Phi-4 Mini 版本已核验，正在启动可信服务。", flush=True)
            backend = spawn("trusted", [sys.executable, "-m", "web.launcher", "trusted", *data["args"]],
                            {**base_env, **data["environment"], "MEDSHIELD_EVCG_QWEN_PIN": profile.model_digest})

            def backend_ready():
                from frontend.client import ClientError
                try:
                    return Client(workspace).catalog()["connected"]
                except ClientError:
                    return False

            wait_ready(backend, backend_ready, "可信 FastAPI")
            with httpx.Client(trust_env=False, timeout=2) as local:
                for role, port in (("workspace", 8501), ("reviewer", 8502)):
                    child = spawn(role, [str(web_python), "-m", "web.server", "--role", role,
                                         "--deployment", str(deployment)], base_env)
                    url = f"http://127.0.0.1:{port}/api/health"
                    wait_ready(child, lambda: local.get(url, headers=WEB_HEADERS).status_code == 200, role)
            print("工作台 http://127.0.0.1:8501    独立复核 http://127.0.0.1:8502", flush=True)
            if browser and not webbrowser.open("http://127.0.0.1:8501/"):
                print("请在浏览器中打开 http://127.0.0.1:8501/。", flush=True)
            while not marker.is_file():
                if any(process.poll() is not None for process in children):
                    raise RuntimeError("受管进程提前退出，请查看 launch-logs。")
                time.sleep(0.2)
        except KeyboardInterrupt:
            print("正在优雅停止受管服务。", flush=True)
        finally:
            # Signal all owned processes, then wait. Do not kill by executable name or recycled PID.
            for process in reversed(children):
                if process.poll() is None:
                    try:
                        process.stdin.write("STOP\n")
                        process.stdin.flush()
                    except (OSError, ValueError):
                        pass
            stalled = []
            deadline = time.monotonic() + 40
            for process in reversed(children):
                try:
                    process.wait(timeout=max(0, deadline - time.monotonic()))
                except subprocess.TimeoutExpired:
                    stalled.append(process.pid)
                finally:
                    process.stdin.close()
            (control / ("stopped-" + nonce + ".json")).write_text(
                json.dumps({"clean": not stalled}), encoding="utf-8")
            marker.unlink(missing_ok=True)
            active.unlink(missing_ok=True)
            if stalled:
                raise RuntimeError(f"受管进程未在时限内退出（PID {stalled}），请查看启动日志。")


def trusted_child(args):
    # Same control convention as the existing trusted demo, without an HTTP stop route.
    import importlib
    import uvicorn
    from medshield3.b2a_server import main as trusted_main

    class ControlledServer(uvicorn.Server):
        def run(self, *positional, **kwargs):
            def stop():
                if sys.stdin.readline().strip() in ("STOP", ""):
                    self.should_exit = True

            threading.Thread(target=stop, daemon=True).start()
            return super().run(*positional, **kwargs)

    uvicorn.Server = ControlledServer
    importlib.import_module("uvicorn.main").Server = ControlledServer
    sys.argv = ["medshield-trusted", *args]
    from orchestration.evcg import ReviewPipeline
    from orchestration.local_json import LocalJSON

    pins = verify_models(os.environ["MEDSHIELD_EVCG_QWEN_PIN"])
    trusted_main(semantic_review=ReviewPipeline(LocalJSON(pins, timeout=8, num_predict=800)))


def main():
    if sys.argv[1:2] == ["trusted"]:
        trusted_child(sys.argv[2:])
        return
    if sys.argv[1:2] == ["check-model"]:
        try:
            verify_models(sys.argv[2])
        except Exception:
            print("无法连接 Ollama 或 Qwen3:4b / Phi-4 Mini 摘要不匹配。", flush=True)
            raise SystemExit(1) from None
        return
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("run", "stop"))
    parser.add_argument("--control", type=Path, required=True)
    parser.add_argument("--deployment", type=Path)
    parser.add_argument("--web-python", type=Path)
    parser.add_argument("--core", type=Path)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    try:
        control = require_external(args.control)
        if args.command == "stop":
            request_stop(control)
        else:
            run(require_external(args.deployment), control, args.web_python.resolve(), prepare=args.prepare,
                core=args.core, browser=not args.no_browser)
    except RuntimeError as error:
        print(str(error), file=sys.stderr, flush=True)
        raise SystemExit(1) from None
    except Exception:
        # The console is kept concise, while a locally protected log preserves diagnostics.
        control = require_external(args.control)
        control.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(filename=control / "supervisor-errors.log", encoding="utf-8")
        logging.exception("Formal web launcher error")
        print("启动或停止失败，请查看本地 supervisor-errors.log。", file=sys.stderr, flush=True)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
