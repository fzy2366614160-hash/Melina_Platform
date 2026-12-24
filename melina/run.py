"""melina 应用入口。隧道、服务器前端、总控和权限从这里启动。

移动端不在这里。请用 python app/run.py。
"""

from __future__ import annotations

import uvicorn

from settings import LISTEN_HOST, LISTEN_PORT, data_dir


def main() -> None:
    print(f"[melina] 监听 http://{LISTEN_HOST}:{LISTEN_PORT}", flush=True)
    print(f"[melina] 账号和安装包在 {data_dir()}", flush=True)
    print("[melina] 远程后端需要环境变量 TUNNEL_AGENT_TOKEN", flush=True)
    from app import app as melina_app

    uvicorn.run(
        melina_app,
        host=LISTEN_HOST,
        port=LISTEN_PORT,
        reload=False,
        ws_max_size=80 * 1024 * 1024,
    )


if __name__ == "__main__":
    main()
