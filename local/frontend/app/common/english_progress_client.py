"""把单词书过滤进度立刻报到 Melina。不走手动同步按钮。"""

from __future__ import annotations

import threading
from typing import Any, Dict, Optional

from app.common.backend_http_base import auth_http_base
from app.common.http_client import BackendHttpClient


def report_english_progress(payload: Dict[str, Any]) -> None:
    body = dict(payload or {})

    def worker() -> None:
        try:
            client = BackendHttpClient(base_url=auth_http_base(), timeout_sec=8.0)
            client.request_json("POST", "/api/english-progress", payload=body)
        except Exception:
            return

    threading.Thread(target=worker, name="english-progress-cloud", daemon=True).start()


def progress_payload(
    ws: Dict[str, Any],
    *,
    book_id: str,
    mode: str,
    cursor: str,
    lemma: str = "",
    action: str = "",
    left_filter: bool = False,
) -> Dict[str, Any]:
    ignore = ws.get("wordbook_ignore") if isinstance(ws, dict) else {}
    today = ws.get("wordbook_filter_today") if isinstance(ws, dict) else {}
    return {
        "book_id": str(book_id or ""),
        "mode": str(mode or "filter"),
        "cursor": str(cursor or ""),
        "lemma": str(lemma or ""),
        "action": str(action or ""),
        "left_filter": bool(left_filter),
        "wordbook_ignore": ignore if isinstance(ignore, dict) else {},
        "wordbook_filter_today": today if isinstance(today, dict) else {},
    }
