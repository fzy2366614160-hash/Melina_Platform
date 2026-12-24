"""新闻快照：云端导出，本地和 Melina 只接收已抓好的结果。"""

from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any, Dict, Optional
from urllib.parse import urlsplit

from app.observatory.agent_api import list_subscriptions
from app.observatory.role import cloud_news_token, cloud_news_url
from app.observatory.summary import build_recent_summary

_SYNC_LOCK = threading.Lock()
_LAST_SYNC: Dict[str, Any] = {"ok": False, "at": "", "detail": "还没有同步"}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def last_sync_status() -> Dict[str, Any]:
    return dict(_LAST_SYNC)


def build_snapshot(observatory_repo) -> Dict[str, Any]:
    data = observatory_repo.load()
    if not isinstance(data, dict):
        data = {"version": 1, "roots": [], "items": []}
    items = data.get("items") if isinstance(data.get("items"), list) else []
    return {
        "version": 1,
        "synced_at": _now(),
        "observatory": data,
        "subscriptions": list_subscriptions(),
        "summary": build_recent_summary([item for item in items if isinstance(item, dict)]),
    }


def apply_snapshot(observatory_repo, snapshot: Dict[str, Any]) -> Dict[str, Any]:
    payload = snapshot.get("observatory") if isinstance(snapshot, dict) else None
    if not isinstance(payload, dict):
        raise ValueError("同步内容里没有观察库")
    saved = observatory_repo.save(payload)
    subs = snapshot.get("subscriptions")
    if isinstance(subs, dict) and isinstance(subs.get("subscriptions"), list):
        from app.observatory.sources import _subscriptions_path

        path = _subscriptions_path()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(
                {"version": int(subs.get("version") or 1), "subscriptions": subs.get("subscriptions")},
                handle,
                ensure_ascii=False,
                indent=2,
            )
    _LAST_SYNC.update({"ok": True, "at": _now(), "detail": "已从云端同步新闻"})
    return saved


def _snapshot_targets(url: str) -> list:
    base = url.rstrip("/")
    if base.endswith("/snapshot"):
        return [base]
    return [
        base + "/api/mobile/news/snapshot",
        base + "/api/cloud-news/snapshot",
    ]


def fetch_snapshot(url: str, token: str = "") -> Dict[str, Any]:
    headers = {"Accept": "application/json"}
    if token:
        headers["X-Melina-News-Token"] = token
    last_error: Optional[Exception] = None
    for target in _snapshot_targets(url):
        req = urllib.request.Request(target, method="GET", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
            data = json.loads(raw) if raw else {}
            if isinstance(data, dict) and isinstance(data.get("observatory"), dict):
                return data
            last_error = ValueError("云端新闻快照格式不对")
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, ValueError) as exc:
            last_error = exc
    if last_error is not None:
        raise last_error
    raise ValueError("没有可用的新闻快照地址")


def sync_once(observatory_repo) -> Dict[str, Any]:
    url = cloud_news_url()
    if not url:
        _LAST_SYNC.update({"ok": False, "at": _now(), "detail": "没有设置 MELINA_CLOUD_NEWS_URL，本地后端不同步新闻"})
        return last_sync_status()
    with _SYNC_LOCK:
        try:
            snapshot = fetch_snapshot(url, cloud_news_token())
            apply_snapshot(observatory_repo, snapshot)
        except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError, OSError) as exc:
            _LAST_SYNC.update({"ok": False, "at": _now(), "detail": str(exc)})
    return last_sync_status()


def start_local_sync(observatory_repo, interval_sec: int = 300) -> None:
    def loop() -> None:
        while True:
            sync_once(observatory_repo)
            threading.Event().wait(max(60, int(interval_sec)))

    threading.Thread(target=loop, name="news-sync", daemon=True).start()


def _ingest_base() -> str:
    base = str(os.getenv("MELINA_NEWS_INGEST_URL", "") or "").strip().rstrip("/")
    if base:
        return base
    raw = str(os.getenv("TUNNEL_PROXY_WS_URL", "") or "").strip()
    if raw.startswith("wss://"):
        http = "https://" + raw[len("wss://") :]
    elif raw.startswith("ws://"):
        http = "http://" + raw[len("ws://") :]
    else:
        return ""
    parts = urlsplit(http)
    if not parts.netloc:
        return ""
    return f"{parts.scheme}://{parts.netloc}"


def publish_snapshot(observatory_repo) -> None:
    """云端抓好或启动时，把当前观察库做成快照推到 Melina。"""
    try:
        push_snapshot_to_melina(build_snapshot(observatory_repo))
    except Exception:
        return


def push_snapshot_to_melina(snapshot: Dict[str, Any]) -> None:
    base = _ingest_base()
    token = cloud_news_token()
    if not base or not token:
        return
    body = json.dumps(snapshot, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        base + "/api/mobile/news/ingest",
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "X-Melina-News-Token": token},
    )
    try:
        urllib.request.urlopen(req, timeout=20).read()
    except (urllib.error.URLError, TimeoutError, OSError):
        return
