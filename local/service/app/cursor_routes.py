"""手机和网页助手通过这些接口跟 Cursor 说话。密钥留在后端。"""

from __future__ import annotations

import json
from typing import Any, Dict, Iterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.cursor_cloud import (
    CursorCloudError,
    _redact,
    cancel_agent_run,
    cancel_run,
    connection_status,
    get_agent,
    get_project,
    iter_agent_stream,
    list_agent_messages,
    list_agents,
    list_project_conversations,
    list_projects,
    public_status,
    read_run,
    send_message,
    send_to_agent,
    save_local_api_key,
    send_to_project,
)

router = APIRouter(prefix="/api/cursor", tags=["cursor"])


class CursorMessage(BaseModel):
    text: str = Field(..., min_length=1)
    steer: bool = False


class CursorKeyPayload(BaseModel):
    api_key: str = Field(..., min_length=1)


class ButlerPayload(BaseModel):
    text: str = Field(..., min_length=1)
    run_plan: bool = False


def _raise(exc: CursorCloudError) -> None:
    raise HTTPException(status_code=exc.status, detail=exc.message) from exc


@router.get("/status")
def cursor_status() -> Dict[str, Any]:
    return public_status()


@router.get("/connection")
def cursor_connection() -> Dict[str, Any]:
    return connection_status()


@router.post("/config")
def cursor_save_config(body: CursorKeyPayload) -> Dict[str, Any]:
    try:
        return save_local_api_key(body.api_key)
    except CursorCloudError as exc:
        _raise(exc)
        raise


@router.post("/butler")
def cursor_butler(body: ButlerPayload) -> Dict[str, Any]:
    from app.mobile_butler import butler_intent

    try:
        projects = list_projects().get("items") or []
    except CursorCloudError as exc:
        _raise(exc)
        raise
    intent = butler_intent(body.text, projects if isinstance(projects, list) else [])
    project = intent.get("project") if isinstance(intent.get("project"), dict) else None
    plan = str(intent.get("plan") or "").strip()
    out: Dict[str, Any] = {
        "matched": bool(project),
        "project": project,
        "plan": plan,
        "sent": False,
    }
    if not project:
        out["detail"] = "没有对上已有项目。请说出项目名称。"
        return out
    if not body.run_plan:
        out["detail"] = "已对上项目「" + str(project.get("name") or "") + "」。"
        return out
    if not plan:
        out["detail"] = "已对上项目，但没有听清要执行的计划。"
        return out
    try:
        sent = send_to_project(str(project.get("id") or ""), "请执行这个计划：" + plan)
    except CursorCloudError as exc:
        _raise(exc)
        raise
    out["sent"] = True
    out["run"] = sent
    out["detail"] = "已让项目「" + str(project.get("name") or "") + "」执行计划。"
    return out


@router.get("/projects")
def cursor_projects() -> Dict[str, Any]:
    try:
        return list_projects()
    except CursorCloudError as exc:
        _raise(exc)
        raise


@router.get("/projects/{project_id}")
def cursor_project(project_id: str) -> Dict[str, Any]:
    try:
        return get_project(project_id)
    except CursorCloudError as exc:
        _raise(exc)
        raise


@router.get("/projects/{project_id}/conversations")
def cursor_project_conversations(project_id: str) -> Dict[str, Any]:
    try:
        return list_project_conversations(project_id)
    except CursorCloudError as exc:
        _raise(exc)
        raise


@router.post("/projects/{project_id}/messages")
def cursor_project_message(project_id: str, body: CursorMessage) -> Dict[str, Any]:
    try:
        return send_to_project(project_id, body.text, steer=body.steer)
    except CursorCloudError as exc:
        _raise(exc)
        raise


@router.get("/agents")
def cursor_agents() -> Dict[str, Any]:
    try:
        return list_agents()
    except CursorCloudError as exc:
        _raise(exc)
        raise


@router.get("/agents/{agent_id}")
def cursor_agent(agent_id: str) -> Dict[str, Any]:
    try:
        return get_agent(agent_id)
    except CursorCloudError as exc:
        _raise(exc)
        raise


@router.get("/agents/{agent_id}/messages")
def cursor_agent_messages(agent_id: str) -> Dict[str, Any]:
    try:
        return list_agent_messages(agent_id)
    except CursorCloudError as exc:
        _raise(exc)
        raise


@router.post("/agents/{agent_id}/messages")
def cursor_agent_message(agent_id: str, body: CursorMessage) -> Dict[str, Any]:
    try:
        return send_to_agent(agent_id, body.text, steer=body.steer)
    except CursorCloudError as exc:
        _raise(exc)
        raise


@router.post("/agents/{agent_id}/runs/{run_id}/cancel")
def cursor_agent_cancel(agent_id: str, run_id: str) -> Dict[str, Any]:
    try:
        return cancel_agent_run(agent_id, run_id)
    except CursorCloudError as exc:
        _raise(exc)
        raise


@router.get("/agents/{agent_id}/stream")
def cursor_agent_stream(agent_id: str) -> StreamingResponse:
    def generate() -> Iterator[str]:
        try:
            for event, payload, event_id in iter_agent_stream(agent_id):
                if event_id:
                    yield "id: " + event_id + "\n"
                yield "event: " + event + "\n"
                text = _redact(json.dumps(payload, ensure_ascii=False))
                yield "data: " + text + "\n\n"
        except CursorCloudError as exc:
            yield "event: error\n"
            yield "data: " + json.dumps({"message": exc.message}, ensure_ascii=False) + "\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")


@router.post("/messages")
def cursor_message(body: CursorMessage) -> Dict[str, Any]:
    try:
        return send_message(body.text, steer=body.steer)
    except CursorCloudError as exc:
        _raise(exc)
        raise


@router.get("/runs/{run_id}")
def cursor_run(run_id: str) -> Dict[str, Any]:
    try:
        return read_run(run_id)
    except CursorCloudError as exc:
        _raise(exc)
        raise


@router.post("/runs/{run_id}/cancel")
def cursor_cancel(run_id: str) -> Dict[str, Any]:
    try:
        return cancel_run(run_id)
    except CursorCloudError as exc:
        _raise(exc)
        raise
