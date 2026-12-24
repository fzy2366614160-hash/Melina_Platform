"""RSS 订阅源：读写 subscriptions.json，供桌面端管理与后端抓取。"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

SOURCE_KIND_OPTIONS = (
    ("news", "新闻"),
    ("wechat", "微信"),
    ("github", "GitHub"),
    ("review", "测评"),
    ("practice", "经验"),
)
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


def _legacy_default_subscriptions() -> List[Dict[str, Any]]:
    """从旧版硬编码源生成初始订阅列表（仅用于首次迁移）。"""
    groups: Dict[str, List[Dict[str, str]]] = {}
    try:
        from backend.app.observatory.sources import _builtin_rss_sources

        groups = _builtin_rss_sources()
    except ImportError:
        try:
            import sys

            root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
            if root not in sys.path:
                sys.path.insert(0, root)
            from backend.app.observatory.sources import _builtin_rss_sources

            groups = _builtin_rss_sources()
        except ImportError:
            return _builtin_default_subscriptions()

    out: List[Dict[str, Any]] = []
    for category, feeds in groups.items():
        if not isinstance(feeds, list):
            continue
        for fd in feeds:
            if not isinstance(fd, dict):
                continue
            url = str(fd.get("url", "") or "").strip()
            if not url:
                continue
            out.append(
                {
                    "id": str(uuid.uuid4()),
                    "name": str(fd.get("name", "") or "未命名"),
                    "url": url,
                    "category": str(category),
                    "enabled": True,
                    "fetch_interval_minutes": 30,
                    "type": str(fd.get("type", "news") or "news"),
                    "bias": str(fd.get("bias", "neutral") or "neutral"),
                }
            )
    return out


def _builtin_default_subscriptions() -> List[Dict[str, Any]]:
    seeds = [
        ("global_news", "BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
        ("global_news", "The Guardian", "https://www.theguardian.com/world/rss"),
        ("china_sources", "财新", "https://www.caixin.com/rss/"),
        ("tech_sources", "Wired", "https://www.wired.com/feed/rss"),
    ]
    return [
        {
            "id": str(uuid.uuid4()),
            "name": name,
            "url": url,
            "category": cat,
            "enabled": True,
            "fetch_interval_minutes": 30,
            "type": "news",
            "bias": "neutral",
        }
        for cat, name, url in seeds
    ]


def _local_name(tag: str) -> str:
    return tag.split("}", 1)[-1].lower() if tag else ""


def parse_feed_item_count(xml_text: str) -> int:
    """返回 RSS/Atom 中带标题的条目数。解析失败返回 0。"""
    try:
        root = ET.fromstring(xml_text or "")
    except ET.ParseError:
        return 0
    count = 0
    for node in root.iter():
        if _local_name(node.tag) not in ("item", "entry"):
            continue
        title = ""
        for child in list(node):
            if _local_name(child.tag) == "title":
                title = (child.text or "").strip()
                break
        if title:
            count += 1
    return count


def source_kind_label(kind: str) -> str:
    key = str(kind or "").strip().lower() or "news"
    for value, label in SOURCE_KIND_OPTIONS:
        if value == key:
            return label
    return "新闻"


def is_login_url(url: str) -> bool:
    text = str(url or "").strip().casefold()
    return any(marker in text for marker in _LOGIN_MARKERS)


def is_public_feed_url(url: str) -> bool:
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc or is_login_url(url):
        return False
    blob = str(url or "").strip().casefold()
    return any(token in blob for token in ("rss", "atom", "/feed", ".xml"))


def validate_subscription_url(url: str, source_kind: str) -> str:
    target = str(url or "").strip()
    if not target:
        return "请填写 URL。"
    parsed = urlparse(target)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return "来源链接必须是 http 或 https。"
    if is_login_url(target):
        return "不接受登录页链接。"
    kind = str(source_kind or "news").strip().lower()
    if kind in ("wechat", "github") and not is_public_feed_url(target):
        return "微信和 GitHub 只接受公开 RSS/Atom 地址。"
    return ""


def test_feed_url(url: str, *, timeout_sec: float = 12.0) -> Tuple[bool, str]:
    """打开订阅地址，并且必须解析出至少一条 RSS/Atom 标题。"""
    target = (url or "").strip()
    if not target:
        return False, "URL 为空"
    try:
        req = urllib.request.Request(
            target,
            method="GET",
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            code = int(getattr(resp, "status", 200) or 200)
            if code >= 400:
                return False, f"HTTP {code}"
            raw = resp.read()
        text = raw.decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return False, f"HTTP {exc.code}: {exc.reason}"
    except Exception as exc:
        return False, str(exc)
    count = parse_feed_item_count(text)
    if count <= 0:
        return False, "已打开，但没有解析出 RSS/Atom 条目"
    return True, f"解析到 {count} 条"


def normalize_subscription(raw: Dict[str, Any]) -> Dict[str, Any]:
    out = {
        "id": str(raw.get("id") or uuid.uuid4()),
        "name": str(raw.get("name", "") or "").strip() or "未命名",
        "url": str(raw.get("url", "") or "").strip(),
        "category": str(raw.get("category", "") or "global_news").strip() or "global_news",
        "enabled": bool(raw.get("enabled", True)),
        "fetch_interval_minutes": max(5, int(raw.get("fetch_interval_minutes") or 30)),
        "type": str(raw.get("type", "news") or "news"),
        "bias": str(raw.get("bias", "neutral") or "neutral"),
        "kind": str(raw.get("kind", "rss") or "rss"),
        "source_kind": str(raw.get("source_kind") or "").strip().lower() or "news",
    }
    if out["source_kind"] not in ("news", "wechat", "github", "review", "practice"):
        out["source_kind"] = "news"
    if out["kind"] in ("wechat", "github", "review", "practice"):
        out["source_kind"] = out["kind"]
        out["kind"] = "atom" if str(out.get("url") or "").rstrip("/").lower().endswith(".atom") else "rss"
    try:
        from app.common.shared_modules import load

        out.update(load("observatory_lens").stamp_subscription(raw))
    except Exception:
        out["lens_id"] = str(raw.get("lens_id") or "world-news").strip() or "world-news"
        out["layer_id"] = str(raw.get("layer_id") or "community").strip() or "community"
        out["admit"] = "keyword" if str(raw.get("admit") or "") == "keyword" else "all"
        try:
            out["fail_streak"] = max(0, int(raw.get("fail_streak") or 0))
        except (TypeError, ValueError):
            out["fail_streak"] = 0
        if raw.get("last_fetch_at"):
            out["last_fetch_at"] = str(raw.get("last_fetch_at") or "")
        if "last_fetch_ok" in raw and raw.get("last_fetch_ok") is not None:
            out["last_fetch_ok"] = bool(raw.get("last_fetch_ok"))
        if raw.get("last_fetch_error"):
            out["last_fetch_error"] = str(raw.get("last_fetch_error") or "")[:200]
    # URL 测通结果（可选持久化，便于管理闭环）
    if raw.get("last_url_test_at"):
        out["last_url_test_at"] = str(raw.get("last_url_test_at") or "")
    if "last_url_test_ok" in raw:
        out["last_url_test_ok"] = bool(raw.get("last_url_test_ok"))
    if raw.get("last_url_test_msg"):
        out["last_url_test_msg"] = str(raw.get("last_url_test_msg") or "")[:200]
    return out


def min_fetch_interval_minutes(
    subscriptions: List[Dict[str, Any]],
    *,
    enabled_only: bool = True,
    lens_id: Optional[str] = None,
) -> int:
    """启用源的最小抓取间隔（分钟），供 UI/后端定时对齐。"""
    vals: List[int] = []
    for s in subscriptions:
        if not isinstance(s, dict):
            continue
        if enabled_only and not bool(s.get("enabled", True)):
            continue
        if not str(s.get("url", "") or "").strip():
            continue
        if lens_id and str(s.get("lens_id") or "world-news") != lens_id:
            continue
        vals.append(max(5, int(s.get("fetch_interval_minutes") or 30)))
    return min(vals) if vals else 30


def load_subscriptions_file(path: str) -> Dict[str, Any]:
    if not os.path.isfile(path):
        items = _legacy_default_subscriptions()
        data = {"version": 1, "subscriptions": items}
        save_subscriptions_file(path, data)
        return data
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    subs = raw.get("subscriptions")
    if not isinstance(subs, list) or not subs:
        items = _legacy_default_subscriptions()
        raw = {"version": 1, "subscriptions": items}
        save_subscriptions_file(path, raw)
        return raw
    norm = [normalize_subscription(x) for x in subs if isinstance(x, dict)]
    return {"version": int(raw.get("version") or 1), "subscriptions": norm}


def save_subscriptions_file(path: str, data: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    subs = data.get("subscriptions")
    if not isinstance(subs, list):
        subs = []
    payload = {
        "version": 1,
        "subscriptions": [normalize_subscription(x) for x in subs if isinstance(x, dict)],
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def subscriptions_to_feed_defs(subscriptions: List[Dict[str, Any]], *, enabled_only: bool = True) -> List[Dict[str, str]]:
    """转为后端 RSS 抓取所需的 feed 定义列表。"""
    out: List[Dict[str, str]] = []
    for s in subscriptions:
        if not isinstance(s, dict):
            continue
        if enabled_only and not bool(s.get("enabled", True)):
            continue
        url = str(s.get("url", "") or "").strip()
        if not url:
            continue
        out.append(
            {
                "name": str(s.get("name", "") or "未命名"),
                "url": url,
                "type": str(s.get("type", "news") or "news"),
                "bias": str(s.get("bias", "neutral") or "neutral"),
                "category": str(s.get("category", "global_news") or "global_news"),
            }
        )
    return out


def subscriptions_grouped(subscriptions: List[Dict[str, Any]], *, enabled_only: bool = True) -> Dict[str, List[Dict[str, str]]]:
    grouped: Dict[str, List[Dict[str, str]]] = {}
    for fd in subscriptions_to_feed_defs(subscriptions, enabled_only=enabled_only):
        cat = str(fd.get("category", "global_news") or "global_news")
        grouped.setdefault(cat, []).append(fd)
    return grouped
