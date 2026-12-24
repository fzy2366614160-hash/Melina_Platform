"""Information acquisition contract types (backend mirror)."""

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

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "url": self.url,
            "body_text": self.body_text,
            "body_markdown": self.body_markdown,
            "summary": self.summary,
            "published_at": self.published_at,
            "source_name": self.source_name,
            "source_kind": self.source_kind,
            "image_url": self.image_url,
            "language": self.language,
            "tags": self.tags,
            "extras": self.extras,
        }


@dataclass
class FetchResult:
    source: FeedSourceSpec
    items: list[AcquiredItem]
    error: str = ""
    fetched_at: str = ""
    diagnostics: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "source": {
                "id": self.source.id,
                "name": self.source.name,
                "url": self.source.url,
                "kind": self.source.kind,
                "category": self.source.category,
                "language": self.source.language,
            },
            "items": [x.to_dict() for x in self.items],
            "error": self.error,
            "fetched_at": self.fetched_at,
            "diagnostics": self.diagnostics,
        }
