"""云端新闻快照。只给同步用，不把 8765 暴露出去。"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from app.observatory.news_sync import build_snapshot
from app.observatory.role import backend_role, cloud_news_token

router = APIRouter(prefix="/api/cloud-news", tags=["cloud-news"])
_repo = None


def bind_repo(repo) -> None:
    global _repo
    _repo = repo


def _allow(request: Request) -> None:
    token = cloud_news_token()
    given = str(request.headers.get("x-melina-news-token") or "")
    host = str(request.client.host if request.client else "")
    if token:
        if given != token:
            raise HTTPException(status_code=401, detail="新闻同步口令不对")
        return
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(status_code=403, detail="未设置同步口令时，只接受本机同步")


@router.get("/snapshot")
def cloud_news_snapshot(request: Request) -> Dict[str, Any]:
    if backend_role() != "cloud":
        raise HTTPException(status_code=404, detail="这台后端不负责抓取新闻")
    _allow(request)
    if _repo is None:
        raise HTTPException(status_code=503, detail="观察库未就绪")
    return build_snapshot(_repo)
