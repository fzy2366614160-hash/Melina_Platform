"""新闻助手可调用的观察库写入与订阅开关。不抓取正文，也不接受无来源条目。"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from typing import Any, Dict, List, Tuple
from urllib.parse import urlparse

from app.observatory import clustering, governance
from app.observatory.sources import _subscriptions_path

SOURCE_KINDS = ("news", "wechat", "github", "review", "practice")
FEED_ONLY_KINDS = ("wechat", "github")
_LOGIN_MARKERS = (
    "/login",
    "/signin",
    "/sign-in",
    "/sign_in",
    "login.weixin",
    "passport.weixin",
    "github.com/login",
    "github.com/session",
)


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def normalize_source_kind(raw: Any, fallback: str = "news") -> str:
    kind = str(raw or "").strip().lower()
    if kind in SOURCE_KINDS:
        return kind
    return fallback if fallback in SOURCE_KINDS else "news"


def subscription_source_kind(sub: Dict[str, Any]) -> str:
    explicit = str((sub or {}).get("source_kind") or "").strip().lower()
    if explicit in SOURCE_KINDS:
        return explicit
    kind = str((sub or {}).get("kind") or "").strip().lower()
    if kind in SOURCE_KINDS and kind != "news":
        return kind
    typed = str((sub or {}).get("type") or "").strip().lower()
    if typed in SOURCE_KINDS and typed != "news":
        return typed
    return "news"


def is_login_url(url: str) -> bool:
    text = str(url or "").strip().casefold()
    return any(marker in text for marker in _LOGIN_MARKERS)


def is_http_url(url: str) -> bool:
    parsed = urlparse(str(url or "").strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def is_public_feed_url(url: str) -> bool:
    if not is_http_url(url) or is_login_url(url):
        return False
    blob = str(url or "").strip().casefold()
    return any(token in blob for token in ("rss", "atom", "/feed", ".xml"))


def validate_report(payload: Dict[str, Any]) -> Tuple[Dict[str, str], str]:
    data = payload if isinstance(payload, dict) else {}
    title = str(data.get("title") or "").strip()
    url = str(data.get("url") or "").strip()
    source = str(data.get("source") or data.get("source_name") or "").strip()
    summary = str(data.get("summary") or "").strip()
    if not title:
        return {}, "缺少标题"
    if not source:
        return {}, "缺少来源名称"
    if not summary:
        return {}, "缺少摘要"
    if not url:
        return {}, "缺少来源链接"
    if not is_http_url(url):
        return {}, "来源链接必须是 http 或 https"
    if is_login_url(url):
        return {}, "不接受登录页链接"
    kind = normalize_source_kind(data.get("source_kind") or data.get("kind"))
    return {
        "title": title[:300],
        "url": url[:1000],
        "source": source[:120],
        "summary": summary[:2000],
        "source_kind": kind,
    }, ""


def _read_subscriptions() -> Dict[str, Any]:
    path = _subscriptions_path()
    if not os.path.isfile(path):
        return {"version": 1, "subscriptions": []}
    with open(path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    if not isinstance(raw, dict):
        return {"version": 1, "subscriptions": []}
    subs = raw.get("subscriptions")
    if not isinstance(subs, list):
        raw["subscriptions"] = []
    return raw


def _write_subscriptions(data: Dict[str, Any]) -> None:
    path = _subscriptions_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)


def list_subscriptions() -> Dict[str, Any]:
    raw = _read_subscriptions()
    rows: List[Dict[str, Any]] = []
    for sub in raw.get("subscriptions") or []:
        if not isinstance(sub, dict):
            continue
        row = dict(sub)
        row["source_kind"] = subscription_source_kind(sub)
        rows.append(row)
    return {"version": int(raw.get("version") or 1), "subscriptions": rows}


def set_subscription_enabled(sub_id: str, enabled: bool) -> Dict[str, Any]:
    target = str(sub_id or "").strip()
    if not target:
        raise ValueError("缺少订阅 id")
    raw = _read_subscriptions()
    found = None
    for sub in raw.get("subscriptions") or []:
        if isinstance(sub, dict) and str(sub.get("id") or "") == target:
            sub["enabled"] = bool(enabled)
            sub["source_kind"] = subscription_source_kind(sub)
            found = sub
            break
    if found is None:
        raise KeyError(target)
    _write_subscriptions(raw)
    return dict(found)


def _item_urls(item: Dict[str, Any]) -> set:
    urls = set()
    article = clustering.normalize_event_url(str(item.get("article_url") or ""))
    if article:
        urls.add(article)
    for claim in item.get("source_claims") or []:
        if isinstance(claim, dict):
            claim_url = clustering.normalize_event_url(str(claim.get("url") or ""))
            if claim_url:
                urls.add(claim_url)
    return urls


def add_sourced_report(repo, payload: Dict[str, Any]) -> Dict[str, Any]:
    report, error = validate_report(payload)
    if error:
        raise ValueError(error)
    db = repo.load()
    if not isinstance(db, dict):
        db = {"version": 1, "roots": [], "items": []}
    items = db.get("items")
    if not isinstance(items, list):
        items = []
        db["items"] = items

    incoming = {
        "title": report["title"],
        "content": report["summary"],
        "summary": report["summary"],
        "url": report["url"],
        "source": report["source"],
        "source_kind": report["source_kind"],
    }
    incoming_url = clustering.normalize_event_url(report["url"])
    for old in items:
        if not isinstance(old, dict):
            continue
        if incoming_url and incoming_url in _item_urls(old):
            return {"accepted": False, "reason": "该来源链接已在观察库中", "item": old}

    target = None
    for old in items:
        if not isinstance(old, dict):
            continue
        probe = {
            "title": str(old.get("title") or ""),
            "content": str(old.get("summary") or ""),
            "url": str(old.get("article_url") or ""),
            "source_kind": str(old.get("source_kind") or "news"),
            "published_at": str(old.get("published_at") or ""),
        }
        if clustering.same_event(incoming, probe):
            target = old
            break

    if target is not None:
        claims = target.get("source_claims") if isinstance(target.get("source_claims"), list) else []
        claims.append(
            {
                "source": report["source"],
                "url": report["url"],
                "title": report["title"],
                "claim": report["summary"][:180],
            }
        )
        target["source_claims"] = claims
        labels = governance.merged_source_labels([c for c in claims if isinstance(c, dict)])
        target["merged_sources"] = labels
        target["source_count"] = max(1, len(labels))
        target["source"] = " / ".join(labels[:6])
        governance.ensure_item_fields(target)
        repo.save(db)
        return {"accepted": True, "merged": True, "item": target}

    now = _now_iso()
    item = {
        "id": "news_" + uuid.uuid4().hex[:16],
        "title": report["title"],
        "source": report["source"],
        "time_display": "刚刚",
        "published_at": now,
        "tags": [],
        "summary": report["summary"],
        "score": 3.0,
        "image": "",
        "category_id": "global",
        "favorite": False,
        "ai_summary": {"headline": report["summary"][:80], "body": report["summary"]},
        "key_points": [f"来源：{report['source']}", f"类型：{report['source_kind']}"],
        "impact": [],
        "article_url": report["url"],
        "related_ids": [],
        "source_type": report["source_kind"],
        "source_kind": report["source_kind"],
        "keywords": [],
        "source_claims": [
            {
                "source": report["source"],
                "url": report["url"],
                "title": report["title"],
                "claim": report["summary"][:180],
            }
        ],
        "source_count": 1,
        "level": "normal",
        "level_manual": False,
        "lens_id": "world-news",
        "layer_id": "community",
        "category_locked": False,
    }
    governance.ensure_item_fields(item)
    items.insert(0, item)
    db["items"] = items
    repo.save(db)
    return {"accepted": True, "merged": False, "item": item}
