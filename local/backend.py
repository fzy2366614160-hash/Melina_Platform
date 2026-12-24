"""local 应用的本地后端。只监听本机，不向 Melina 挂载隧道。"""

from __future__ import annotations

import os
import socket
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_SERVICE = os.path.abspath(os.path.join(_HERE, "service"))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
if _SERVICE not in sys.path:
    sys.path.insert(0, _SERVICE)

from local_runtime import apply_local_runtime  # noqa: E402


def _can_bind(host: str, port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def main() -> None:
    apply_local_runtime()
    host = "127.0.0.1"
    port = int(os.getenv("LLM_BACKEND_PORT", "8765"))
    if not _can_bind(host, port):
        print(f"[local] 端口已占用：{host}:{port}")
        raise SystemExit(1)
    print(f"[local] 本地后端 http://{host}:{port}（不挂隧道）", flush=True)
    import uvicorn

    uvicorn.run("app.main:app", host=host, port=port, reload=False, app_dir=_SERVICE)


if __name__ == "__main__":
    main()
