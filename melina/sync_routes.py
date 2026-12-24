"""账号数据包接口。云端保留最新一份，供同一账号在其他电脑下载。"""

from __future__ import annotations

import io
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from account_routes import require_login
from sync_mailbox import SyncMailbox
from tunnel_hub import agent_token

router = APIRouter(tags=["sync"])
_box: Optional[SyncMailbox] = None


def bind_mailbox(box: SyncMailbox) -> None:
    global _box
    _box = box


def _box_or_503() -> SyncMailbox:
    if _box is None:
        raise HTTPException(status_code=503, detail="数据中转还没准备好")
    return _box


def _tunnel_ok(request: Request) -> None:
    token = agent_token()
    given = request.headers.get("x-melina-tunnel-token", "")
    if not token or given != token:
        raise HTTPException(status_code=401, detail="家里的后端口令不对")


class PushBody(BaseModel):
    files: List[Dict[str, Any]]


class AckBody(BaseModel):
    user: str


@router.get("/api/sync/mailbox/manifest")
def manifest(user: Dict[str, Any] = Depends(require_login)) -> Dict[str, Any]:
    return _box_or_503().manifest(str(user.get("username") or ""))


@router.post("/api/sync/mailbox/begin")
def begin(payload: PushBody, user: Dict[str, Any] = Depends(require_login)) -> Dict[str, Any]:
    try:
        return _box_or_503().begin(str(user.get("username") or ""), payload.files)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/api/sync/mailbox/blob/{sha256}")
async def put_blob(sha256: str, request: Request, user: Dict[str, Any] = Depends(require_login)) -> Dict[str, Any]:
    try:
        payload = await request.body()
        _box_or_503().write_blob(str(user.get("username") or ""), sha256, io.BytesIO(payload))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True}


@router.post("/api/sync/mailbox/commit")
def commit(user: Dict[str, Any] = Depends(require_login)) -> Dict[str, Any]:
    try:
        return _box_or_503().commit(str(user.get("username") or ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/sync/mailbox/blob/{sha256}")
def get_blob(sha256: str, user: Dict[str, Any] = Depends(require_login)):
    try:
        path = _box_or_503().blob_path(str(user.get("username") or ""), sha256)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path)


@router.get("/api/sync/mailbox/pending")
def pending(request: Request) -> Dict[str, Any]:
    _tunnel_ok(request)
    return {"users": _box_or_503().pending_users()}


@router.get("/api/sync/mailbox/archive/{username}")
def archive_manifest(username: str, request: Request) -> Dict[str, Any]:
    _tunnel_ok(request)
    try:
        return _box_or_503().manifest(username)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/sync/mailbox/archive/{username}/blob/{sha256}")
def archive_blob(username: str, sha256: str, request: Request):
    _tunnel_ok(request)
    try:
        path = _box_or_503().blob_path(username, sha256)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path)


@router.post("/api/sync/mailbox/ack")
def acknowledge(payload: AckBody, request: Request) -> Dict[str, Any]:
    _tunnel_ok(request)
    try:
        return _box_or_503().acknowledge(payload.user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
