"""前后端本地包启动器。先拉起不连 Melina 的后端，再打开窗口。"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request


def _exe_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _listening(port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.3)
    try:
        return sock.connect_ex(("127.0.0.1", port)) == 0
    except OSError:
        return False
    finally:
        sock.close()


def _find(name: str, candidates: list[str]) -> str:
    for path in candidates:
        if os.path.isfile(path):
            return path
    raise SystemExit(f"找不到{name}：\n" + "\n".join(candidates))


def _wait_health(port: int, proc: subprocess.Popen, timeout: float = 40.0) -> None:
    deadline = time.monotonic() + timeout
    url = f"http://127.0.0.1:{port}/health"
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise SystemExit(f"后端退出了，代码 {proc.returncode}")
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.3)
    raise SystemExit("后端没有在限定时间内就绪")


def main() -> None:
    here = _exe_dir()
    root = os.path.abspath(os.path.join(here, "..", ".."))
    port = 8765
    backend = _find(
        "本地后端",
        [
            os.path.join(here, "backend", "MelinaBackend.exe"),
            os.path.join(root, "dist", "MelinaLocal", "backend", "MelinaBackend.exe"),
        ],
    )
    frontend = _find(
        "前端",
        [
            os.path.join(here, "frontend", "Melina.exe"),
            os.path.join(here, "..", "Melina", "Melina.exe"),
            os.path.join(root, "dist", "Melina", "Melina.exe"),
        ],
    )
    started = None
    if _listening(port):
        print(f"[MelinaLocal] 127.0.0.1:{port} 已有后端，这次不另起，也不关闭它。")
    else:
        env = os.environ.copy()
        env["MELINA_RUNTIME"] = "local"
        env["LLM_DISABLE_TUNNEL"] = "1"
        env["LLM_BACKEND_HOST"] = "127.0.0.1"
        env.pop("TUNNEL_PROXY_WS_URL", None)
        env.pop("TUNNEL_AGENT_TOKEN", None)
        print("[MelinaLocal] 启动本地后端（不连接 Melina）")
        started = subprocess.Popen([backend], cwd=os.path.dirname(backend), env=env)
        _wait_health(port, started)
        print(f"[MelinaLocal] 后端就绪 http://127.0.0.1:{port}")
    print("[MelinaLocal] 打开窗口")
    front_env = os.environ.copy()
    front_env["MELINA_LOGIN"] = "1"
    front_env["MELINA_PACKAGE"] = "local"
    front = subprocess.Popen([frontend], cwd=os.path.dirname(frontend), env=front_env)
    code = front.wait()
    if started is not None and started.poll() is None:
        started.terminate()
        try:
            started.wait(timeout=5)
        except subprocess.TimeoutExpired:
            started.kill()
    raise SystemExit(code)


if __name__ == "__main__":
    main()
