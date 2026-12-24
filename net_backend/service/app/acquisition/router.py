"""Acquisition API routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.acquisition.rss_fetcher import spec_from_dict
from app.acquisition.schemas import RssRefreshRequest, RssRefreshResponse
from app.acquisition.service import RssAcquisitionService

_service = RssAcquisitionService()
router = APIRouter(prefix="/api/acquisition", tags=["acquisition"])


@router.post("/rss/refresh", response_model=RssRefreshResponse)
def rss_refresh(body: RssRefreshRequest) -> RssRefreshResponse:
    """Bulk RSS refresh for English reading or observatory registry sources."""
    try:
        specs = None
        if body.sources:
            specs = [spec_from_dict(s.model_dump()) for s in body.sources if s.url.strip()]
        results = _service.refresh(
            sources=specs,
            category=body.category,
            max_items_per_source=body.max_items_per_source,
            timeout_sec=body.timeout_sec,
        )
        if not results and not specs and not body.category:
            return RssRefreshResponse(ok=False, error="未指定 sources 或 category，且 registry 为空")
        return RssRefreshResponse(ok=True, results=[r.to_dict() for r in results])
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"RSS 刷新失败: {exc}") from exc
