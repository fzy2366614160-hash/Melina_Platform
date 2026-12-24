"""RSS 数据源配置：只读取 backend/data/news/subscriptions.json。"""

from __future__ import annotations

import json
import os
from typing import Dict, List


def _subscriptions_path() -> str:
    env = str(os.getenv("LLM_BACKEND_DATA_DIR", "") or "").strip()
    if env:
        root = env
    else:
        from app.data_layout import default_data_root

        root = default_data_root()
    return os.path.join(root, "news", "subscriptions.json")


def _builtin_rss_sources() -> Dict[str, List[Dict[str, str]]]:
    include_unstable = str(os.getenv("OBS_INCLUDE_UNSTABLE", "0") or "0").strip().lower() in ("1", "true", "yes", "on")
    return {
        "global_news": [
            {"name": "BBC World", "url": "https://feeds.bbci.co.uk/news/world/rss.xml", "type": "news", "bias": "uk"},
            {"name": "The Guardian", "url": "https://www.theguardian.com/world/rss", "type": "news", "bias": "left"},
            {"name": "Al Jazeera", "url": "https://www.aljazeera.com/xml/rss/all.xml", "type": "news", "bias": "middle_east"},
        ]
        + (
            [
                {"name": "Reuters", "url": "https://feeds.reuters.com/reuters/topNews", "type": "news", "bias": "neutral"},
                {"name": "AP News", "url": "https://apnews.com/rss.xml", "type": "news", "bias": "neutral"},
                {"name": "CNN", "url": "http://rss.cnn.com/rss/edition.rss", "type": "news", "bias": "us_left"},
                {"name": "Fox News", "url": "http://feeds.foxnews.com/foxnews/latest", "type": "news", "bias": "us_right"},
            ]
            if include_unstable
            else []
        ),
        "china_sources": [
            {"name": "财新", "url": "https://www.caixin.com/rss/", "type": "finance_cn", "bias": "cn_market"},
            {"name": "36kr", "url": "https://36kr.com/feed", "type": "tech_cn", "bias": "cn_tech"},
            {"name": "IT之家", "url": "https://www.ithome.com/rss/", "type": "tech_cn", "bias": "cn_tech"},
            {"name": "少数派", "url": "https://sspai.com/feed", "type": "tech_cn", "bias": "cn_tech"},
        ],
        "official_sources": [
            {"name": "UK Gov", "url": "https://www.gov.uk/government/announcements.atom", "type": "gov_uk", "bias": "official"},
            {"name": "EU News", "url": "https://ec.europa.eu/commission/presscorner/api/rss", "type": "gov_eu", "bias": "official"},
            {"name": "US State Dept", "url": "https://www.state.gov/rss-feed/", "type": "gov_us", "bias": "official"},
        ],
        "tech_sources": [
            {"name": "TechCrunch", "url": "https://techcrunch.com/feed/", "type": "tech", "bias": "tech_media"},
            {"name": "Wired", "url": "https://www.wired.com/feed/rss", "type": "tech", "bias": "tech_media"},
            {"name": "Hacker News", "url": "https://hnrss.org/frontpage", "type": "community", "bias": "community"},
        ],
    }


def _lens_mod():
    from app.agent.shared_modules import load

    return load("observatory_lens")


def _active_lens_id() -> str:
    try:
        mod = _lens_mod()
        path = os.path.join(os.path.dirname(_subscriptions_path()), "lenses.json")
        return str(mod.active_lens(mod.load_lenses(path)).get("id") or "world-news")
    except Exception:
        return "world-news"


def _feed_from_subscription(s: Dict[str, str], lens_mod) -> Dict[str, str]:
    stamped = lens_mod.stamp_subscription(s)
    return {
        "id": str(s.get("id", "") or ""),
        "name": str(s.get("name", "") or "未命名"),
        "url": str(s.get("url", "") or "").strip(),
        "type": str(s.get("type", "news") or "news"),
        "bias": str(s.get("bias", "neutral") or "neutral"),
        "kind": str(s.get("kind", "rss") or "rss"),
        "source_kind": _source_kind_of(s),
        "fetch_interval_minutes": str(max(5, int(s.get("fetch_interval_minutes") or 30))),
        "lens_id": str(stamped.get("lens_id") or "world-news"),
        "layer_id": str(stamped.get("layer_id") or "community"),
        "admit": str(stamped.get("admit") or "all"),
    }


def _source_kind_of(sub: Dict[str, str]) -> str:
    from app.observatory.agent_api import subscription_source_kind

    return subscription_source_kind(sub)


def _rss_sources_from_subscriptions_file(path: str, *, active_lens_id: str) -> Dict[str, List[Dict[str, str]]]:
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    if not isinstance(raw, dict):
        return {}
    subs = raw.get("subscriptions")
    if not isinstance(subs, list) or not subs:
        return {}
    try:
        lens_mod = _lens_mod()
    except Exception:
        lens_mod = None
    grouped: Dict[str, List[Dict[str, str]]] = {}
    for s in subs:
        if not isinstance(s, dict) or not bool(s.get("enabled", True)):
            continue
        url = str(s.get("url", "") or "").strip()
        if not url:
            continue
        if lens_mod is not None:
            if lens_mod.subscription_lens_id(s) != active_lens_id:
                continue
            if lens_mod.circuit_open(s):
                continue
            feed = _feed_from_subscription(s, lens_mod)
        else:
            feed = {
                "id": str(s.get("id", "") or ""),
                "name": str(s.get("name", "") or "未命名"),
                "url": url,
                "type": str(s.get("type", "news") or "news"),
                "bias": str(s.get("bias", "neutral") or "neutral"),
                "kind": str(s.get("kind", "rss") or "rss"),
                "source_kind": _source_kind_of(s),
                "fetch_interval_minutes": str(max(5, int(s.get("fetch_interval_minutes") or 30))),
                "lens_id": "world-news",
                "layer_id": "community",
                "admit": "all",
            }
        cat = str(s.get("category", "global_news") or "global_news").strip() or "global_news"
        grouped.setdefault(cat, []).append(feed)
    return grouped


def recommended_refresh_interval_sec() -> int:
    """取启用订阅的最小间隔（秒），供定时 Scene 与默认 env 对齐。"""
    path = _subscriptions_path()
    default_sec = 1800
    if not os.path.isfile(path):
        return default_sec
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        subs = raw.get("subscriptions") if isinstance(raw, dict) else None
        if not isinstance(subs, list):
            return default_sec
        active_id = _active_lens_id()
        try:
            lens_mod = _lens_mod()
        except Exception:
            lens_mod = None
        mins = []
        for s in subs:
            if not isinstance(s, dict) or not bool(s.get("enabled", True)):
                continue
            if not str(s.get("url", "") or "").strip():
                continue
            if lens_mod is not None and lens_mod.subscription_lens_id(s) != active_id:
                continue
            mins.append(max(5, int(s.get("fetch_interval_minutes") or 30)))
        if not mins:
            return default_sec
        return max(300, min(mins) * 60)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return default_sec


def _stamp_builtin(grouped: Dict[str, List[Dict[str, str]]]) -> Dict[str, List[Dict[str, str]]]:
    out: Dict[str, List[Dict[str, str]]] = {}
    for cat, feeds in grouped.items():
        stamped: List[Dict[str, str]] = []
        for fd in feeds:
            if not isinstance(fd, dict):
                continue
            row = dict(fd)
            row.setdefault("id", "")
            row.setdefault("lens_id", "world-news")
            row.setdefault("layer_id", "community")
            row.setdefault("admit", "all")
            stamped.append(row)
        if stamped:
            out[cat] = stamped
    return out


def rss_sources() -> Dict[str, List[Dict[str, str]]]:
    path = _subscriptions_path()
    active_id = _active_lens_id()
    if not os.path.isfile(path):
        return {}
    try:
        return _rss_sources_from_subscriptions_file(path, active_lens_id=active_id)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}
