"""网页 Agent FastAPI 路由。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException

from app.web_agent.schemas import (
    AssistantCreatePayload,
    AssistantUpdatePayload,
    ChatPayload,
    ConversationCreatePayload,
    SessionStartPayload,
)
from app.web_agent.service import WebAgentService
from app.web_agent.web_agent import WebAgent

_service = WebAgentService()
router = APIRouter(prefix="/api/web-agent", tags=["web-agent"])


@router.get("/assistants")
def list_assistants() -> Dict[str, Any]:
    return {"assistants": _service.list_assistants()}


@router.post("/assistants")
def create_assistant(body: AssistantCreatePayload) -> Dict[str, Any]:
    try:
        item = _service.create_assistant(body.name, body.url)
        return {"assistant": item}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.put("/assistants/{assistant_id}")
def update_assistant(assistant_id: str, body: AssistantUpdatePayload) -> Dict[str, Any]:
    try:
        item = _service.update_assistant(assistant_id, name=body.name, url=body.url)
        return {"assistant": item}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.delete("/assistants/{assistant_id}")
def delete_assistant(assistant_id: str) -> Dict[str, Any]:
    try:
        _service.delete_assistant(assistant_id)
        return {"ok": True}
    except ValueError as e:
        status = 400 if "内置" in str(e) else 404
        raise HTTPException(status_code=status, detail=str(e)) from e


@router.post("/assistants/{assistant_id}/session/start")
def start_session(
    assistant_id: str,
    body: Optional[SessionStartPayload] = None,
) -> Dict[str, Any]:
    try:
        payload = body or SessionStartPayload()
        return _service.start_session(assistant_id, show_browser=payload.show_browser)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/assistants/{assistant_id}/session/status")
def session_status(assistant_id: str) -> Dict[str, Any]:
    try:
        return _service.session_status(assistant_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/assistants/{assistant_id}/session/stop")
def stop_session(assistant_id: str) -> Dict[str, Any]:
    return _service.stop_session(assistant_id)


@router.get("/assistants/{assistant_id}/conversations")
def list_conversations(assistant_id: str) -> Dict[str, Any]:
    try:
        return {"conversations": _service.list_conversations(assistant_id)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/assistants/{assistant_id}/conversations/{conv_id}")
def get_conversation(assistant_id: str, conv_id: str) -> Dict[str, Any]:
    try:
        return _service.get_conversation(assistant_id, conv_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/assistants/{assistant_id}/conversations")
def create_conversation(assistant_id: str, body: ConversationCreatePayload) -> Dict[str, Any]:
    return _service.create_conversation(assistant_id, body.title)


@router.post("/assistants/{assistant_id}/conversations/{conv_id}/activate")
def activate_conversation(assistant_id: str, conv_id: str) -> Dict[str, Any]:
    try:
        return _service.switch_conversation(assistant_id, conv_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/assistants/{assistant_id}/chat")
def chat(assistant_id: str, body: ChatPayload) -> Dict[str, Any]:
    agent = WebAgent.from_assistant(_service.get_assistant(assistant_id) or {}, service=_service)
    if not agent.assistant_id:
        raise HTTPException(status_code=404, detail="助手不存在")
    result = agent.chat(body.message, conversation_id=body.conversation_id)
    if not result.ok:
        raise HTTPException(status_code=500, detail=result.error or "发送失败")
    return {
        "content": result.content,
        "html": result.html,
        "conversation_id": result.conversation_id,
        "phase": result.phase,
        "meta": result.meta,
    }
