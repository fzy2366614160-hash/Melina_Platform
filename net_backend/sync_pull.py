"""家里的后端上线后，把 Melina 中转柜里还没接走的数据包领回来，再通知对方删除文件。"""

from __future__ import annotations

import os
import tempfile
from typing import Any, Dict
from urllib.parse import urlsplit

import httpx


def _melina_base() -> str:
    raw = os.getenv("TUNNEL_PROXY_WS_URL", "").strip()
    if raw.startswith("wss://"):
        http = "https://" + raw[len("wss://"):]
    elif raw.startswith("ws://"):
        http = "http://" + raw[len("ws://"):]
    else:
        return ""
    parts = urlsplit(http)
    if not parts.netloc:
        return ""
    return f"{parts.scheme}://{parts.netloc}"


def pull_pending_once() -> None:
    if os.getenv("MELINA_RUNTIME", "").strip().lower() == "local":
        return
    base = _melina_base()
    token = os.getenv("TUNNEL_AGENT_TOKEN", "").strip()
    if not base or not token:
        return
    headers = {"X-Melina-Tunnel-Token": token}
    try:
        listed = httpx.get(base + "/api/sync/mailbox/pending", headers=headers, timeout=20.0)
        listed.raise_for_status()
        users = listed.json().get("users") or []
    except Exception as exc:
        print(f"[backend] 查看数据中转失败：{exc}")
        return
    from app.sync_archive import apply_package

    for username in users:
        name = str(username or "").strip()
        if not name:
            continue
        try:
            manifest = httpx.get(
                base + "/api/sync/mailbox/archive/" + name,
                headers=headers,
                timeout=20.0,
            )
            manifest.raise_for_status()
            payload: Dict[str, Any] = manifest.json()
            if not payload.get("stored"):
                continue

            temps: list = []

            def _blob(sha: str, user: str = name) -> str:
                response = httpx.get(
                    base + f"/api/sync/mailbox/archive/{user}/blob/{sha}",
                    headers=headers,
                    timeout=120.0,
                )
                response.raise_for_status()
                handle = tempfile.NamedTemporaryFile(delete=False)
                handle.write(response.content)
                handle.close()
                temps.append(handle.name)
                return handle.name

            try:
                apply_package(name, payload, _blob)
            finally:
                for path in temps:
                    try:
                        os.remove(path)
                    except OSError:
                        pass
            httpx.post(
                base + "/api/sync/mailbox/ack",
                headers=headers,
                json={"user": name},
                timeout=20.0,
            ).raise_for_status()
            print(f"[backend] 已从 Melina 接走 {name} 的数据包")
        except Exception as exc:
            print(f"[backend] 接走 {name} 的数据包失败：{exc}")
