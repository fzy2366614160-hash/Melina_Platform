"""Information acquisition contract types (desktop)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


FeedKind = Literal["rss", "atom", "search_domain", "scrape_site", "dict"]


@dataclass
class FeedSourceSpec:
    id: str
    name: str
    url: str
    kind: FeedKind = "rss"
    category: str = "global_news"
    enabled: bool = True
    fetch_interval_minutes: int = 30
    language: str = "en"
    type: str = "news"
    bias: str = "neutral"

    def to_subscription_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "url": self.url,
            "category": self.category,
            "enabled": self.enabled,
            "fetch_interval_minutes": max(5, int(self.fetch_interval_minutes or 30)),
            "type": self.type,
            "bias": self.bias,
            "kind": self.kind,
            "language": self.language,
        }


@dataclass
class AcquiredItem:
    id: str
    title: str
    url: str
    body_text: str
    body_markdown: str = ""
    summary: str = ""
    published_at: str = ""
    source_name: str = ""
    source_kind: str = ""
    image_url: str = ""
    language: str = "en"
    tags: list[str] = field(default_factory=list)
    extras: dict = field(default_factory=dict)


@dataclass
class FetchResult:
    source: FeedSourceSpec
    items: list[AcquiredItem]
    error: str = ""
    fetched_at: str = ""
    diagnostics: dict = field(default_factory=dict)
