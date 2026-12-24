"""Desktop client for backend RSS acquisition API."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, List, Optional

import httpx

from app.common.acquisition.contracts import FeedSourceSpec, FetchResult
from app.common.acquisition.mappers import acquired_dict_to_item, subscription_to_spec
from app.common.backend_http_base import backend_http_base


@dataclass
class FetchOutcome:
    """Compatible with reading_engine FeedResult (items + error)."""

    items: list
    error: str = ""


class RssAcquisitionClient:
    def __init__(self, base_url: str = "", timeout: float = 20.0) -> None:
        self.base_url = (base_url or backend_http_base()).rstrip("/")
        self.timeout = float(timeout)

    def refresh_sources(
        self,
        sources: List[FeedSourceSpec],
        *,
        max_items_per_source: int = 12,
        category: str | None = None,
        timeout_sec: float | None = None,
    ) -> List[FetchResult]:
        if not sources and not category:
            return []
        payload: dict[str, Any] = {"max_items_per_source": max_items_per_source}
        if timeout_sec is not None:
            payload["timeout_sec"] = timeout_sec
        if sources:
            payload["sources"] = [
                {
                    "id": s.id,
                    "name": s.name,
                    "url": s.url,
                    "kind": s.kind,
                    "category": s.category,
                    "language": s.language,
                }
                for s in sources
            ]
        if category:
            payload["category"] = category
        try:
            resp = httpx.post(
                f"{self.base_url}/api/acquisition/rss/refresh",
                json=payload,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            body = resp.json()
        except Exception as exc:  # noqa: BLE001
            return [
                FetchResult(
                    source=s,
                    items=[],
                    error=str(exc),
                    fetched_at=datetime.now().isoformat(timespec="seconds"),
                    diagnostics={"transport_error": True},
                )
                for s in sources
            ]
        if not body.get("ok"):
            err = str(body.get("error") or "后端返回失败")
            return [
                FetchResult(
                    source=s,
                    items=[],
                    error=err,
                    fetched_at=datetime.now().isoformat(timespec="seconds"),
                )
                for s in sources
            ]
        out: List[FetchResult] = []
        for block in body.get("results") or []:
            if not isinstance(block, dict):
                continue
            src_raw = block.get("source") or {}
            spec = subscription_to_spec(src_raw) if isinstance(src_raw, dict) else sources[0]
            items = [
                acquired_dict_to_item(x)
                for x in (block.get("items") or [])
                if isinstance(x, dict)
            ]
            out.append(
                FetchResult(
                    source=spec,
                    items=items,
                    error=str(block.get("error") or ""),
                    fetched_at=str(block.get("fetched_at") or ""),
                    diagnostics=dict(block.get("diagnostics") or {}),
                )
            )
        return out

    def refresh_one(
        self,
        source: FeedSourceSpec,
        *,
        max_items: int = 12,
    ) -> FetchOutcome:
        from app.common.acquisition.mappers import acquired_to_news_item

        results = self.refresh_sources([source], max_items_per_source=max_items)
        if not results:
            return FetchOutcome(items=[], error="无响应")
        fr = results[0]
        if fr.error and not fr.items:
            return FetchOutcome(items=[], error=fr.error)
        items = [acquired_to_news_item(x) for x in fr.items]
        return FetchOutcome(items=items, error=fr.error)
