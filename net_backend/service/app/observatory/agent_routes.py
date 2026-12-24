"""新闻助手使用的观察库接口。"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.observatory import agent_api, summary

router = APIRouter(prefix="/api/global-observatory", tags=["observatory-agent"])

_repo = None


class ReportPayload(BaseModel):
    title: str = ""
    url: str = ""
    source: str = ""
    source_name: str = ""
    summary: str = ""
    source_kind: str = "news"
    kind: str = ""


class EnabledPayload(BaseModel):
    enabled: bool = Field(...)


def bind_repo(repo) -> None:
    global _repo
    _repo = repo


def _require_repo():
    if _repo is None:
        raise HTTPException(status_code=503, detail="观察库未就绪")
    return _repo


@router.get("/summary")
def observatory_recent_summary() -> Dict[str, Any]:
    return summary.build_recent_summary()


@router.get("/subscriptions")
def list_observatory_subscriptions() -> Dict[str, Any]:
    return agent_api.list_subscriptions()


@router.post("/subscriptions/{sub_id}/enable")
def enable_observatory_subscription(sub_id: str) -> Dict[str, Any]:
    try:
        return agent_api.set_subscription_enabled(sub_id, True)
    except KeyError:
        raise HTTPException(status_code=404, detail="订阅不存在")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/subscriptions/{sub_id}/disable")
def disable_observatory_subscription(sub_id: str) -> Dict[str, Any]:
    try:
        return agent_api.set_subscription_enabled(sub_id, False)
    except KeyError:
        raise HTTPException(status_code=404, detail="订阅不存在")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/reports")
def add_observatory_report(payload: ReportPayload) -> Dict[str, Any]:
    try:
        result = agent_api.add_sourced_report(_require_repo(), payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not result.get("accepted"):
        raise HTTPException(status_code=409, detail=str(result.get("reason") or "未写入"))
    return result
