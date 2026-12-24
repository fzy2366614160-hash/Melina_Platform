"""net_backend 应用入口。云端后端，只有它向 Melina 挂载隧道。

默认只监听本机 8766。不要把这个端口映射到公网。
用户还没买服务器时，这个进程可以先不常驻，但可以单独启动：

  python net_backend/run.py

隧道依赖环境变量（未设置则只起 API，并打印提示）：
  TUNNEL_PROXY_WS_URL
  TUNNEL_AGENT_TOKEN
"""

from __future__ import annotations

import asyncio
import os
import sys
import threading

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_HERE = os.path.dirname(os.path.abspath(__file__))
_SERVICE = os.path.join(_HERE, "service")
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
if _SERVICE not in sys.path:
    sys.path.insert(0, _SERVICE)


def _start_tunnel(*, host: str, port: int) -> None:
    url = os.getenv("TUNNEL_PROXY_WS_URL", "").strip()
    token = os.getenv("TUNNEL_AGENT_TOKEN", "").strip()
    if not url or not token:
        print("[net_backend] 未设置隧道地址或口令，跳过挂载；仅本机 API 可用。")
        return
    os.environ.setdefault("LOCAL_BACKEND_URL", f"http://{host}:{port}")

    def _run() -> None:
        try:
            from ws_tunnel_agent import agent_loop

            asyncio.run(agent_loop())
        except Exception as exc:
            print(f"[net_backend] 隧道线程退出：{exc!r}")

    threading.Thread(target=_run, name="ws-tunnel-agent", daemon=True).start()
    print(f"[net_backend] 已向 Melina 挂载隧道，转发 http://{host}:{port}")

    def _pull_mailbox() -> None:
        import time
        from sync_pull import pull_pending_once

        while True:
            pull_pending_once()
            time.sleep(60)

    threading.Thread(target=_pull_mailbox, name="sync-mailbox-pull", daemon=True).start()


def main() -> None:
    os.environ["MELINA_BACKEND_ROLE"] = "cloud"
    os.environ.pop("MELINA_RUNTIME", None)
    os.environ.pop("LLM_DISABLE_TUNNEL", None)
    data_dir = os.getenv("LLM_BACKEND_DATA_DIR", "").strip() or os.path.join(_ROOT, "net_backend", "data")
    os.makedirs(data_dir, exist_ok=True)
    os.environ["LLM_BACKEND_DATA_DIR"] = data_dir
    host = os.getenv("MELINA_CLOUD_HOST", "127.0.0.1")
    port = int(os.getenv("MELINA_CLOUD_PORT", "8766"))
    if host not in ("127.0.0.1", "localhost", "::1") and os.getenv("MELINA_CLOUD_ALLOW_PUBLIC", "") != "1":
        raise SystemExit("云端后端默认只监听本机。不要把这个端口暴露到公网。")
    _start_tunnel(host=host, port=port)
    print(f"[net_backend] 云端后端 http://{host}:{port}")
    print(f"[net_backend] 云端数据目录 {data_dir}")
    import uvicorn

    uvicorn.run("app.main:app", host=host, port=port, reload=False, app_dir=_SERVICE)


if __name__ == "__main__":
    main()
