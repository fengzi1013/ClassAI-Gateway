"""Foreground launcher helper for ClassAI-Gateway (called by start.bat).

- Starts the FastAPI app with uvicorn inside THIS console window, so closing
  the START.BAT window or pressing Ctrl+C stops the service. No stop.bat is
  needed because the service never detaches from the window.
- If an older ClassAI-Gateway instance still occupies the port (for example
  one left by an older background launch), it is stopped first so that
  double-clicking start.bat always serves the latest code from this window.
- One-time environment setup (venv / pip / .env / DB migration) stays in
  first_start.bat; this helper intentionally does none of that so startup
  is fast.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PID_FILE = BASE / "data" / "server.pid"


def _load_env() -> dict:
    path = BASE / ".env"
    if not path.is_file():
        return {}
    try:
        from dotenv import dotenv_values
        return dict(dotenv_values(path))
    except Exception:
        values = {}
        try:
            for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
        except Exception:
            pass
        return values


def _target():
    env_file = _load_env()
    host = str(os.environ.get("LISTEN_HOST") or env_file.get("LISTEN_HOST") or "0.0.0.0").strip()
    try:
        port = int(str(os.environ.get("LISTEN_PORT") or env_file.get("LISTEN_PORT") or "8000").strip())
    except ValueError:
        port = 8000
    probe_host = "127.0.0.1" if host in ("0.0.0.0", "::", "", "*") else host
    health_url = f"http://{probe_host}:{port}/health"
    return host, port, probe_host, health_url


def _probe(health_url: str):
    """Return health JSON only when this port really is a ClassAI-Gateway service."""
    try:
        with urllib.request.urlopen(health_url, timeout=0.8) as resp:
            if resp.status != 200:
                return None
            data = json.loads(resp.read().decode("utf-8", "replace"))
            if isinstance(data, dict) and "ClassAI" in str(data.get("service", "")):
                return data
    except Exception:
        pass
    return None


def _port_in_use(probe_host: str, port: int) -> bool:
    import socket
    target = "127.0.0.1" if probe_host in ("::", "") else probe_host
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.4)
    try:
        return sock.connect_ex((target, port)) == 0
    except Exception:
        return False
    finally:
        try:
            sock.close()
        except Exception:
            pass


def _kill_tree(pid: int) -> None:
    if pid <= 0 or pid == os.getpid():
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        else:
            os.kill(pid, 15)
    except Exception:
        pass


def _listening_pids(port: int) -> set:
    pids = set()
    try:
        if os.name == "nt":
            out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True,
                                 text=True, encoding="utf-8", errors="replace", timeout=10).stdout
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 5 and parts[0].upper() == "TCP" and parts[3].upper() == "LISTENING":
                    local, pid = parts[1], parts[4]
                    if local.rsplit(":", 1)[-1] == str(port) and pid.isdigit() and int(pid) > 0:
                        pids.add(int(pid))
    except Exception:
        pass
    return pids


def _stop_existing(port: int, health_url: str) -> None:
    try:
        if PID_FILE.exists():
            old_pid = int(PID_FILE.read_text(encoding="utf-8").strip())
            if old_pid > 0:
                _kill_tree(old_pid)
    except Exception:
        pass
    for pid in _listening_pids(port):
        _kill_tree(pid)
    deadline = time.time() + 6
    while time.time() < deadline and _probe(health_url):
        time.sleep(0.25)
    if _probe(health_url):
        for pid in _listening_pids(port):
            _kill_tree(pid)
        time.sleep(0.4)
    try:
        PID_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def main() -> int:
    host, port, probe_host, health_url = _target()
    if _probe(health_url):
        print(f"检测到本服务已有旧实例在端口 {port} 运行，正在关闭后启动当前最新版本...", flush=True)
        _stop_existing(port, health_url)
    elif _port_in_use(probe_host, port):
        print(f"ERROR: 端口 {port} 已被其他程序占用，请关闭该程序或修改 .env 中的 LISTEN_PORT。", file=sys.stderr)
        return 1
    if _probe(health_url):
        print(f"ERROR: 端口 {port} 上的旧服务未能停止，请关闭旧的启动窗口后重试。", file=sys.stderr)
        return 1

    os.chdir(BASE)
    if str(BASE) not in sys.path:
        sys.path.insert(0, str(BASE))
    import uvicorn
    import main as app_main

    print("=" * 60)
    print("ClassAI-Gateway 3.2 is RUNNING in this window")
    print(f"Student page: http://127.0.0.1:{port}/")
    print(f"Admin page:   http://127.0.0.1:{port}/admin")
    print("Keep this window open. Closing this window or pressing Ctrl+C stops the service.")
    print("=" * 60, flush=True)
    uvicorn.run(app_main.app, host=app_main.HOST, port=app_main.PORT, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
