"""桌面一次性作业：优先走后端 /api/agent/job，后端没开时退回本地模型调用。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.common.http_client import BackendHttpClient


def run_job_text(
    messages: List[Dict[str, Any]],
    *,
    scene: str,
    role_id: str = "",
    temperature: float = 0.35,
    max_tokens: Optional[int] = None,
    timeout_sec: float = 120.0,
    word_links: bool = False,
) -> str:
    client = BackendHttpClient(timeout_sec=timeout_sec)
    payload: Dict[str, Any] = {
        "messages": [
            {"role": str(m.get("role", "") or ""), "content": str(m.get("content", "") or "")}
            for m in messages
            if isinstance(m, dict)
        ],
        "scene": scene,
        "role_id": str(role_id or ""),
        "temperature": temperature,
    }
    if max_tokens is not None:
        payload["max_tokens"] = int(max_tokens)
    if word_links:
        payload["word_links"] = True
    data = client.request_json_strict("POST", "/api/agent/job", payload, timeout_sec=timeout_sec)
    if not data.get("ok"):
        raise RuntimeError(str(data.get("error") or "作业失败"))
    if word_links and "english_learning" in [str(x) for x in (data.get("refresh_apps") or [])]:
        from app.apps.english_learning.word_link_sync import pull_into_live

        pull_into_live()
    return str(data.get("text") or "")


def backend_unreachable(exc: BaseException) -> bool:
    return "无法连接 backend" in str(exc)
