"""手机只读已经同步过来的新闻。Melina 自己不抓取订阅源。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict

import threading
import urllib.error
import urllib.request

from fastapi import APIRouter, Depends, HTTPException, Request

from account_routes import require_login
from settings import data_dir

router = APIRouter(prefix="/api/mobile/news", tags=["mobile-news"])
_PULL_STARTED = False


def _store_path() -> Path:
    folder = data_dir() / "news"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "snapshot.json"


def _read() -> Dict[str, Any]:
    path = _store_path()
    if not path.is_file():
        return {
            "version": 1,
            "synced_at": "",
            "observatory": {"version": 1, "roots": [], "items": []},
            "subscriptions": {"version": 1, "subscriptions": []},
            "summary": {
                "sections": [
                    {"name": "政治", "text": "这一节暂无近几天的新闻。", "empty": True, "items": []},
                    {"name": "经济金融", "text": "这一节暂无近几天的新闻。", "empty": True, "items": []},
                    {"name": "科技", "text": "这一节暂无近几天的新闻。", "empty": True, "items": []},
                    {"name": "其他（环境、冲突、战争）", "text": "这一节暂无近几天的新闻。", "empty": True, "items": []},
                    {"name": "小科技（订阅、开源项目、测评）", "text": "这一节暂无近几天的新闻。", "empty": True, "items": []},
                ],
                "text": "",
            },
        }
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raw = {}
    return raw if isinstance(raw, dict) else {}


def _token_ok(request: Request) -> None:
    expected = str(os.getenv("MELINA_CLOUD_NEWS_TOKEN", "") or "").strip()
    given = str(request.headers.get("x-melina-news-token") or "")
    if not expected or given != expected:
        raise HTTPException(status_code=401, detail="新闻同步口令不对")


@router.post("/ingest")
async def ingest_news(request: Request) -> Dict[str, Any]:
    _token_ok(request)
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="同步内容不是 JSON") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("observatory"), dict):
        raise HTTPException(status_code=400, detail="同步内容里没有观察库")
    path = _store_path()
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "synced_at": str(payload.get("synced_at") or "")}


@router.get("")
def mobile_news(user: Dict[str, Any] = Depends(require_login)) -> Dict[str, Any]:
    del user
    snap = _read()
    observatory = snap.get("observatory") if isinstance(snap.get("observatory"), dict) else {}
    return {
        "synced_at": str(snap.get("synced_at") or ""),
        "roots": observatory.get("roots") if isinstance(observatory.get("roots"), list) else [],
        "items": observatory.get("items") if isinstance(observatory.get("items"), list) else [],
        "read_only": True,
    }


@router.get("/summary")
def mobile_news_summary(user: Dict[str, Any] = Depends(require_login)) -> Dict[str, Any]:
    del user
    snap = _read()
    summary = snap.get("summary") if isinstance(snap.get("summary"), dict) else {}
    return summary


@router.get("/subscriptions")
def mobile_news_subscriptions(user: Dict[str, Any] = Depends(require_login)) -> Dict[str, Any]:
    del user
    snap = _read()
    subs = snap.get("subscriptions") if isinstance(snap.get("subscriptions"), dict) else {}
    rows = []
    for sub in subs.get("subscriptions") or []:
        if not isinstance(sub, dict):
            continue
        streak = int(sub.get("fail_streak") or 0)
        rows.append(
            {
                "id": str(sub.get("id") or ""),
                "name": str(sub.get("name") or ""),
                "source_kind": str(sub.get("source_kind") or "news"),
                "enabled": bool(sub.get("enabled", True)),
                "last_fetch_error": str(sub.get("last_fetch_error") or ""),
                "fail_streak": streak,
                "circuit_open": bool(sub.get("circuit_open")) or streak >= 3,
                "last_fetch_at": str(sub.get("last_fetch_at") or ""),
            }
        )
    return {"synced_at": str(snap.get("synced_at") or ""), "subscriptions": rows, "read_only": True}


@router.get("/snapshot")
def mobile_news_snapshot(request: Request) -> Dict[str, Any]:
    _token_ok(request)
    return _read()


def pull_from_cloud() -> Dict[str, Any]:
    base = str(os.getenv("MELINA_CLOUD_NEWS_URL", "") or "").strip().rstrip("/")
    token = str(os.getenv("MELINA_CLOUD_NEWS_TOKEN", "") or "").strip()
    if not base:
        return {"ok": False, "detail": "没有设置 MELINA_CLOUD_NEWS_URL"}
    headers = {"Accept": "application/json"}
    if token:
        headers["X-Melina-News-Token"] = token
    req = urllib.request.Request(base + "/api/cloud-news/snapshot", method="GET", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
        payload = json.loads(raw) if raw else {}
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return {"ok": False, "detail": str(exc)}
    if not isinstance(payload, dict) or not isinstance(payload.get("observatory"), dict):
        return {"ok": False, "detail": "云端快照格式不对"}
    _store_path().write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "synced_at": str(payload.get("synced_at") or "")}


def start_cloud_pull(interval_sec: int = 300) -> None:
    global _PULL_STARTED
    if _PULL_STARTED:
        return
    if not str(os.getenv("MELINA_CLOUD_NEWS_URL", "") or "").strip():
        return
    _PULL_STARTED = True

    def loop() -> None:
        while True:
            pull_from_cloud()
            threading.Event().wait(max(60, int(interval_sec)))

    threading.Thread(target=loop, name="melina-news-pull", daemon=True).start()
