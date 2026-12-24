"""数字人形象接口：上传视频、查看进度、取预览和口型画面。"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from app.data_layout import DataLayout
from app.digital_human.service import AvatarService

router = APIRouter(prefix="/api/digital-human", tags=["digital-human"])
_service = AvatarService(DataLayout().path("digital_human", "avatars"))


@router.post("/avatars")
async def create_avatar(persona_id: str, request: Request, suffix: str = ".mp4") -> dict:
    blob = await request.body()
    try:
        return _service.start(persona_id, blob, suffix)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/avatars/{persona_id}")
def avatar_status(persona_id: str) -> dict:
    return _service.status(persona_id)


@router.get("/avatars/{persona_id}/preview")
def avatar_preview(persona_id: str) -> FileResponse:
    try:
        return FileResponse(_service.preview_path(persona_id), media_type="image/jpeg")
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/avatars/{persona_id}/speech")
async def avatar_speech(persona_id: str, request: Request) -> dict:
    blob = await request.body()
    try:
        return await asyncio.to_thread(_service.render_speech, persona_id, blob)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/avatars/{persona_id}/speech-frames/{index}")
def speech_frame(persona_id: str, index: int) -> FileResponse:
    try:
        return FileResponse(_service.speech_frame(persona_id, index), media_type="image/jpeg")
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
