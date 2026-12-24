"""RSS acquisition service — bulk refresh from registry or explicit sources."""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, List, Optional

from app.acquisition.contracts import FeedSourceSpec, FetchResult
from app.acquisition.rss_fetcher import fetch_source, spec_from_dict
from app.observatory.sources import _subscriptions_path


class RssAcquisitionService:
    def __init__(self, max_workers: int = 6) -> None:
        self._max_workers = max_workers

    def _sources_from_registry(self, *, category: Optional[str] = None) -> List[FeedSourceSpec]:
        path = _subscriptions_path()
        if not os.path.isfile(path):
            return []
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except (OSError, json.JSONDecodeError):
            return []
        subs = raw.get("subscriptions") if isinstance(raw, dict) else None
        if not isinstance(subs, list):
            return []
        out: List[FeedSourceSpec] = []
        for s in subs:
            if not isinstance(s, dict) or not bool(s.get("enabled", True)):
                continue
            spec = spec_from_dict(s)
            if category and spec.category != category:
                continue
            if spec.url:
                out.append(spec)
        return out

    def refresh(
        self,
        *,
        sources: Optional[List[FeedSourceSpec]] = None,
        category: Optional[str] = None,
        max_items_per_source: int = 12,
        timeout_sec: float = 8.0,
    ) -> List[FetchResult]:
        specs = list(sources or [])
        if not specs:
            specs = self._sources_from_registry(category=category)
        if not specs:
            return []

        results: List[FetchResult] = []
        workers = min(self._max_workers, max(1, len(specs)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            fut_map = {
                pool.submit(
                    fetch_source,
                    spec,
                    max_items=max_items_per_source,
                    timeout_sec=timeout_sec,
                ): spec
                for spec in specs
            }
            for fut in as_completed(fut_map):
                try:
                    results.append(fut.result())
                except Exception as exc:  # noqa: BLE001
                    spec = fut_map[fut]
                    results.append(
                        FetchResult(
                            source=spec,
                            items=[],
                            error=str(exc),
                            diagnostics={"worker_error": True},
                        )
                    )
        by_url = {r.source.url: r for r in results}
        return [by_url[s.url] for s in specs if s.url in by_url]
