"""Feed registry — canonical store: backend/data/news/subscriptions.json."""

from __future__ import annotations

import json
import os
import uuid
from typing import Any

from app.common.acquisition.contracts import FeedSourceSpec, FetchResult
from app.common.acquisition.defaults import ENGLISH_LEARNING_SOURCES, workspace_category_for
from app.common.acquisition.mappers import (
    rss_entry_to_acquired,
    spec_to_workspace_source,
    subscription_to_spec,
    workspace_source_to_spec,
)
from app.common.data_paths import app_data_path, resolve_data_directory


def subscriptions_file_path() -> str:
    return app_data_path(resolve_data_directory(), "news", "subscriptions.json")


def _load_raw(path: str) -> dict[str, Any]:
    if not os.path.isfile(path):
        return {"version": 1, "subscriptions": []}
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {"version": 1, "subscriptions": []}
    if not isinstance(raw, dict):
        return {"version": 1, "subscriptions": []}
    subs = raw.get("subscriptions")
    if not isinstance(subs, list):
        raw["subscriptions"] = []
    return raw


def _save_raw(path: str, data: dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    subs = data.get("subscriptions")
    if not isinstance(subs, list):
        subs = []
    payload = {
        "version": 1,
        "subscriptions": [subscription_to_spec(x).to_subscription_dict() for x in subs if isinstance(x, dict)],
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


class FeedRegistry:
    def __init__(self, path: str | None = None) -> None:
        self.path = path or subscriptions_file_path()

    def load(self) -> dict[str, Any]:
        return _load_raw(self.path)

    def list_all(self) -> list[FeedSourceSpec]:
        raw = self.load()
        subs = raw.get("subscriptions") or []
        return [subscription_to_spec(x) for x in subs if isinstance(x, dict)]

    def list_enabled(
        self,
        *,
        kind: str | None = None,
        category: str | None = None,
    ) -> list[FeedSourceSpec]:
        out: list[FeedSourceSpec] = []
        for spec in self.list_all():
            if not spec.enabled or not spec.url:
                continue
            if kind and spec.kind != kind:
                continue
            if category and spec.category != category:
                continue
            out.append(spec)
        return out

    def save(self, sources: list[FeedSourceSpec]) -> None:
        _save_raw(self.path, {"version": 1, "subscriptions": [s.to_subscription_dict() for s in sources]})

    def merge_sources(self, sources: list[FeedSourceSpec]) -> list[FeedSourceSpec]:
        """Merge by URL; incoming specs win on name/category/enabled."""
        by_url: dict[str, FeedSourceSpec] = {s.url: s for s in self.list_all() if s.url}
        for spec in sources:
            if not spec.url:
                continue
            prev = by_url.get(spec.url)
            if prev:
                spec.id = prev.id or spec.id
            by_url[spec.url] = spec
        merged = list(by_url.values())
        self.save(merged)
        return merged

    def ensure_english_learning_sources(self) -> list[FeedSourceSpec]:
        """Seed english_learning category if missing (does not remove observatory feeds)."""
        return self.merge_sources(list(ENGLISH_LEARNING_SOURCES))

    def migrate_workspace_news_sources(self, news_sources: list[dict]) -> list[dict]:
        """One-time: merge workspace reading.news_sources into registry; return workspace view."""
        by_url = {
            str(x.get("url", "") or "").strip(): x
            for x in news_sources
            if isinstance(x, dict) and str(x.get("url", "") or "").strip()
        }
        specs = [workspace_source_to_spec(x) for x in news_sources if isinstance(x, dict) and x.get("url")]
        self.merge_sources(specs)
        self.ensure_english_learning_sources()
        enabled = self.list_enabled(category="english_learning")
        if not enabled:
            enabled = list(ENGLISH_LEARNING_SOURCES)
        out: list[dict] = []
        for spec in enabled:
            ws = spec_to_workspace_source(spec)
            prev = by_url.get(spec.url)
            if prev and str(prev.get("category") or "").strip():
                ws["category"] = str(prev.get("category"))
            else:
                ws["category"] = workspace_category_for(spec)
            out.append(ws)
        return out

    def test_source(self, url: str, *, timeout_sec: float = 8.0) -> FetchResult:
        """Parse RSS/Atom at URL (not just HTTP 200). Uses backend when available."""
        from app.common.acquisition.rss_client import RssAcquisitionClient

        spec = FeedSourceSpec(
            id=str(uuid.uuid4()),
            name="test",
            url=url.strip(),
            category="test",
        )
        client = RssAcquisitionClient(timeout=timeout_sec)
        results = client.refresh_sources([spec], max_items_per_source=3)
        if results:
            return results[0]
        return FetchResult(source=spec, items=[], error="无法连接后端或解析失败")
