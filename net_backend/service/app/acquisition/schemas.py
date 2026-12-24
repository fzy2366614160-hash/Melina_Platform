"""Pydantic schemas for acquisition API."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class SourcePayload(BaseModel):
    id: str = ""
    name: str = "未命名"
    url: str
    kind: str = "rss"
    category: str = "global_news"
    enabled: bool = True
    fetch_interval_minutes: int = 30
    language: str = "en"
    type: str = "news"
    bias: str = "neutral"


class RssRefreshRequest(BaseModel):
    sources: Optional[List[SourcePayload]] = None
    category: Optional[str] = None
    max_items_per_source: int = Field(default=12, ge=1, le=50)
    timeout_sec: float = Field(default=8.0, ge=2.0, le=30.0)


class RssRefreshResponse(BaseModel):
    ok: bool = True
    results: List[Dict[str, Any]] = Field(default_factory=list)
    error: str = ""
