"""Legacy format → AcquiredItem / FeedSourceSpec mappers."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping

from app.common.acquisition.contracts import AcquiredItem, FeedSourceSpec


def stable_item_id(url: str, title: str = "") -> str:
    base = (url or "").strip() or (title or "").strip().lower()
    return "acq_" + hashlib.md5(base.encode("utf-8", errors="ignore")).hexdigest()[:16]


def _strip_html(raw: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", raw or "")
    return " ".join(txt.split())


def _infer_kind(url: str, raw_kind: str = "") -> str:
    k = (raw_kind or "").strip().lower()
    if k in ("rss", "atom", "search_domain", "scrape_site", "dict"):
        return k
    if url.rstrip("/").endswith(".atom") or "atom" in url.lower():
        return "atom"
    return "rss"


def subscription_to_spec(raw: Mapping[str, Any]) -> FeedSourceSpec:
    url = str(raw.get("url", "") or "").strip()
    return FeedSourceSpec(
        id=str(raw.get("id") or stable_item_id(url, str(raw.get("name", "")))),
        name=str(raw.get("name", "") or "未命名").strip() or "未命名",
        url=url,
        kind=_infer_kind(url, str(raw.get("kind", "") or "")),
        category=str(raw.get("category", "global_news") or "global_news").strip() or "global_news",
        enabled=bool(raw.get("enabled", True)),
        fetch_interval_minutes=max(5, int(raw.get("fetch_interval_minutes") or 30)),
        language=str(raw.get("language", "en") or "en"),
        type=str(raw.get("type", "news") or "news"),
        bias=str(raw.get("bias", "neutral") or "neutral"),
    )


def workspace_source_to_spec(raw: Mapping[str, Any]) -> FeedSourceSpec:
    spec = subscription_to_spec(raw)
    if not spec.category or spec.category == "global_news":
        spec.category = "english_learning"
    return spec


def spec_to_workspace_source(spec: FeedSourceSpec) -> dict:
    return {
        "id": spec.id,
        "name": spec.name,
        "url": spec.url,
        "category": spec.category,
        "enabled": spec.enabled,
    }


def rss_entry_to_acquired(
    entry: Mapping[str, Any],
    *,
    source: FeedSourceSpec | None = None,
    source_name: str = "",
    source_kind: str = "rss",
) -> AcquiredItem:
    url = str(entry.get("url") or entry.get("link") or "").strip()
    title = str(entry.get("title") or "").strip()
    summary = str(entry.get("summary") or entry.get("description") or "").strip()
    body = str(entry.get("body_text") or entry.get("content") or summary or "").strip()
    if body and "<" in body:
        body = _strip_html(body)
    if summary and "<" in summary:
        summary = _strip_html(summary)
    image = str(entry.get("image_url") or entry.get("image") or "").strip()
    published = str(
        entry.get("published_at")
        or entry.get("published")
        or entry.get("pubDate")
        or entry.get("time_raw")
        or ""
    ).strip()
    src_name = source_name or (source.name if source else str(entry.get("source") or ""))
    return AcquiredItem(
        id=str(entry.get("id") or stable_item_id(url, title)),
        title=title,
        url=url,
        body_text=body,
        summary=summary,
        published_at=published,
        source_name=src_name,
        source_kind=source_kind or (source.kind if source else "rss"),
        image_url=image,
        language=(source.language if source else str(entry.get("language") or "en")),
        tags=list(entry.get("tags") or []) if isinstance(entry.get("tags"), list) else [],
        extras=dict(entry.get("extras") or {}) if isinstance(entry.get("extras"), dict) else {},
    )


def observatory_item_to_acquired(raw: Mapping[str, Any]) -> AcquiredItem:
    url = str(raw.get("article_url") or raw.get("url") or "").strip()
    title = str(raw.get("title") or "").strip()
    summary = _strip_html(str(raw.get("summary") or raw.get("content") or ""))
    extras: dict = {}
    if raw.get("ai_summary"):
        extras["ai_summary"] = str(raw.get("ai_summary") or "")
    return AcquiredItem(
        id=str(raw.get("id") or stable_item_id(url, title)),
        title=title,
        url=url,
        body_text=summary,
        summary=summary,
        published_at=str(raw.get("published_at") or raw.get("time") or ""),
        source_name=str(raw.get("source") or raw.get("source_name") or ""),
        source_kind=str(raw.get("source_type") or "rss"),
        image_url=str(raw.get("image") or raw.get("image_url") or ""),
        extras=extras,
    )


def search_hit_to_acquired(hit: Mapping[str, Any]) -> AcquiredItem:
    url = str(hit.get("url") or hit.get("link") or "").strip()
    title = str(hit.get("title") or "").strip()
    summary = str(hit.get("content") or hit.get("snippet") or hit.get("summary") or "").strip()
    return AcquiredItem(
        id=stable_item_id(url, title),
        title=title,
        url=url,
        body_text=summary,
        summary=summary,
        source_name=str(hit.get("engine") or hit.get("source") or "search"),
        source_kind="search_domain",
    )


@dataclass
class NewsItemView:
    """Duck-type compatible with reading_engine.rss.models.NewsItem."""

    title: str
    link: str
    published: str = ""
    image_url: str = ""
    author: str = ""
    _body: str = ""

    def display_text(self) -> str:
        return self._body or ""


def _format_published(raw: str) -> str:
    txt = (raw or "").strip()
    if not txt:
        return ""
    for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(txt[:35], fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    return txt[:19]


def acquired_to_news_item(item: AcquiredItem) -> NewsItemView:
    body = item.body_text or item.summary or ""
    return NewsItemView(
        title=item.title,
        link=item.url,
        published=_format_published(item.published_at),
        image_url=item.image_url,
        author=str(item.extras.get("author") or ""),
        _body=body,
    )


def acquired_dict_to_item(raw: Mapping[str, Any]) -> AcquiredItem:
    return AcquiredItem(
        id=str(raw.get("id") or stable_item_id(str(raw.get("url") or ""), str(raw.get("title") or ""))),
        title=str(raw.get("title") or ""),
        url=str(raw.get("url") or ""),
        body_text=str(raw.get("body_text") or ""),
        body_markdown=str(raw.get("body_markdown") or ""),
        summary=str(raw.get("summary") or ""),
        published_at=str(raw.get("published_at") or ""),
        source_name=str(raw.get("source_name") or ""),
        source_kind=str(raw.get("source_kind") or ""),
        image_url=str(raw.get("image_url") or ""),
        language=str(raw.get("language") or "en"),
        tags=list(raw.get("tags") or []) if isinstance(raw.get("tags"), list) else [],
        extras=dict(raw.get("extras") or {}) if isinstance(raw.get("extras"), dict) else {},
    )
