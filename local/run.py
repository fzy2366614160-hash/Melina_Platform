"""local 应用入口：同时启动本地后端和桌面前端。

用法（在仓库根目录）：
  python local/run.py

前端先向 Melina 确认账号，确认后直连本机后端。本地后端不挂隧道。
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _listening(port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.3)
    try:
        return sock.connect_ex(("127.0.0.1", port)) == 0
    except OSError:
        return False
    finally:
        sock.close()


def _pick_port() -> int:
    preferred = int(os.getenv("LLM_BACKEND_PORT", "8765") or "8765")
    for port in (preferred, 8767, 8768, 8769, 8770):
        if not _listening(port):
            return port
    raise SystemExit("本地后端找不到空闲端口")


def _wait_health(port: int, proc: subprocess.Popen, timeout: float = 40.0) -> None:
    deadline = time.monotonic() + timeout
    url = f"http://127.0.0.1:{port}/health"
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise SystemExit(f"本地后端退出了，代码 {proc.returncode}")
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.2)
    raise SystemExit("本地后端没有在限定时间内就绪")


def main() -> None:
    port = _pick_port()
    env = os.environ.copy()
    env["LLM_BACKEND_HOST"] = "127.0.0.1"
    env["LLM_BACKEND_PORT"] = str(port)
    env["LLM_BACKEND_URL"] = f"http://127.0.0.1:{port}"
    env["MELINA_RUNTIME"] = "local"
    env["MELINA_BACKEND_ROLE"] = "local"
    env.pop("TUNNEL_PROXY_WS_URL", None)
    env.pop("TUNNEL_AGENT_TOKEN", None)
    python = sys.executable
    backend = subprocess.Popen(
        [python, os.path.join(_ROOT, "local", "backend.py")],
        cwd=_ROOT,
        env=env,
    )
    try:
        _wait_health(port, backend)
        print(f"[local] 后端就绪 http://127.0.0.1:{port}", flush=True)
        front_env = env.copy()
        front_env["MELINA_LOGIN"] = "1"
        desktop = subprocess.Popen(
            [python, os.path.join(_ROOT, "local", "desktop.py")],
            cwd=_ROOT,
            env=front_env,
        )
        code = desktop.wait()
    finally:
        if backend.poll() is None:
            backend.terminate()
            try:
                backend.wait(timeout=5)
            except subprocess.TimeoutExpired:
                backend.kill()
    raise SystemExit(code)


if __name__ == "__main__":
    main()
