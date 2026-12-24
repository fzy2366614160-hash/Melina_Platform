"""Cursor Cloud Agents 调用。密钥放在本机配置或环境变量，不写进仓库，也不回给手机。"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, Iterator, List, Optional, Tuple
from urllib.parse import urlencode

import httpx

API_BASE = "https://api.cursor.com"
_TIMEOUT = 30.0
_MISSING_KEY = "还没有 Cursor 密钥。在 grok-cursor 页面填写并保存，密钥只存在本机。"


def local_config_path() -> str:
    override = os.getenv("CURSOR_LOCAL_CONFIG", "").strip()
    if override:
        return override
    from app.data_layout import default_data_root

    data_root = os.getenv("LLM_BACKEND_DATA_DIR", "").strip() or default_data_root()
    return os.path.abspath(os.path.join(data_root, "cursor_local.json"))


def read_local_config() -> Dict[str, Any]:
    path = local_config_path()
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _setting(env_name: str, field: str) -> str:
    env = os.getenv(env_name, "").strip()
    if env:
        return env
    return str(read_local_config().get(field) or "").strip()


class CursorCloudError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def api_key() -> str:
    return _setting("CURSOR_API_KEY", "api_key")


def save_local_api_key(key: str) -> Dict[str, Any]:
    key = str(key or "").strip()
    if not key:
        raise CursorCloudError(400, "密钥不能为空")
    path = local_config_path()
    data = read_local_config()
    data["api_key"] = key
    data.setdefault("agent_id", "")
    data.setdefault("project_id", "")
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "api_key": str(data.get("api_key") or ""),
                "agent_id": str(data.get("agent_id") or ""),
                "project_id": str(data.get("project_id") or ""),
            },
            handle,
            ensure_ascii=False,
            indent=2,
        )
        handle.write("\n")
    return connection_status()


def configured_target() -> Dict[str, str]:
    return {
        "agent_id": _setting("CURSOR_AGENT_ID", "agent_id"),
        "project_id": _setting("CURSOR_PROJECT_ID", "project_id"),
    }


def _redact(text: str) -> str:
    key = api_key()
    if key and key in text:
        return text.replace(key, "[已隐藏]")
    return text


def _headers() -> Dict[str, str]:
    key = api_key()
    if not key:
        raise CursorCloudError(503, _MISSING_KEY)
    return {"Authorization": "Bearer " + key, "Content-Type": "application/json"}


def _query(params: Optional[Dict[str, Any]]) -> str:
    if not params:
        return ""
    clean = {key: value for key, value in params.items() if value not in (None, "")}
    return ("?" + urlencode(clean)) if clean else ""


def _items(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    items = payload.get("items")
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def _public_project(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(item.get("id") or ""),
        "name": str(item.get("name") or item.get("id") or "未命名项目"),
        "status": str(item.get("status") or ""),
        "coordinator_agent_id": str(item.get("coordinatorAgentId") or ""),
        "url": str(item.get("url") or ""),
        "updated_at": str(item.get("updatedAt") or ""),
    }


def _public_agent(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(item.get("id") or ""),
        "name": str(item.get("name") or item.get("id") or "未命名"),
        "status": str(item.get("status") or ""),
        "latest_run_id": str(item.get("latestRunId") or ""),
        "url": str(item.get("url") or ""),
        "updated_at": str(item.get("updatedAt") or ""),
        "kind": "agent",
    }


def _public_chat(item: Dict[str, Any]) -> Dict[str, Any]:
    key = str(item.get("conversationKey") or "")
    chat_id = str(item.get("id") or "")
    return {
        "id": chat_id,
        "name": key or chat_id or "对话",
        "status": str(item.get("status") or ""),
        "latest_run_id": "",
        "url": str(item.get("url") or ""),
        "updated_at": str(item.get("updatedAt") or ""),
        "kind": "chat",
        "conversation_key": key,
    }


def request_json(method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    url = API_BASE + path
    try:
        with httpx.Client(timeout=_TIMEOUT) as client:
            response = client.request(method, url, headers=_headers(), json=body)
    except httpx.HTTPError as exc:
        raise CursorCloudError(502, _redact(f"连不上 Cursor：{exc}")) from exc
    payload: Any
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if response.status_code >= 400:
        message = ""
        if isinstance(payload, dict):
            err = payload.get("error")
            if isinstance(err, dict):
                message = str(err.get("message") or err.get("code") or "")
            elif isinstance(err, str):
                message = err
            if not message:
                message = str(payload.get("message") or payload.get("detail") or "")
        if not message:
            message = response.text[:300] or response.reason_phrase
        raise CursorCloudError(response.status_code, _redact(message))
    return payload if isinstance(payload, dict) else {}


def resolve_agent_id() -> str:
    target = configured_target()
    if target["agent_id"]:
        return target["agent_id"]
    project_id = target["project_id"]
    if not project_id:
        raise CursorCloudError(503, "在 local/data/cursor_local.json 里填写 agent_id 或 project_id")
    project = request_json("GET", "/v1/projects/" + project_id)
    agent_id = str(project.get("coordinatorAgentId") or "").strip()
    if not agent_id:
        raise CursorCloudError(502, "这个 Project 没有返回 coordinatorAgentId")
    return agent_id


def public_status() -> Dict[str, Any]:
    target = configured_target()
    out: Dict[str, Any] = {
        "key_configured": bool(api_key()),
        "agent_id": target["agent_id"],
        "project_id": target["project_id"],
        "ready": False,
    }
    if not out["key_configured"] or not (target["agent_id"] or target["project_id"]):
        out["config_path"] = local_config_path()
        out["detail"] = _MISSING_KEY if not out["key_configured"] else "在 local/data/cursor_local.json 里填写 agent_id 或 project_id"
        return out
    try:
        agent_id = resolve_agent_id()
        agent = request_json("GET", "/v1/agents/" + agent_id)
    except CursorCloudError as exc:
        out["detail"] = exc.message
        out["upstream_status"] = exc.status
        return out
    out["ready"] = True
    out["agent_id"] = agent_id
    out["name"] = str(agent.get("name") or "")
    out["status"] = str(agent.get("status") or "")
    out["latest_run_id"] = str(agent.get("latestRunId") or "")
    return out


def connection_status() -> Dict[str, Any]:
    configured = bool(api_key())
    return {
        "key_configured": configured,
        "ready": configured,
        "detail": "" if configured else _MISSING_KEY,
    }


def list_projects(*, limit: int = 50) -> Dict[str, Any]:
    payload = request_json("GET", "/v1/projects" + _query({"limit": limit, "includeArchived": "false"}))
    return {"items": [_public_project(item) for item in _items(payload)]}


def get_project(project_id: str) -> Dict[str, Any]:
    project_id = str(project_id or "").strip()
    if not project_id:
        raise CursorCloudError(400, "缺少 project id")
    return _public_project(request_json("GET", "/v1/projects/" + project_id))


def list_agents(*, limit: int = 50) -> Dict[str, Any]:
    payload = request_json("GET", "/v1/agents" + _query({"limit": limit, "includeArchived": "false"}))
    return {"items": [_public_agent(item) for item in _items(payload)]}


def list_project_conversations(project_id: str, *, limit: int = 50) -> Dict[str, Any]:
    project_id = str(project_id or "").strip()
    if not project_id:
        raise CursorCloudError(400, "缺少 project id")
    agents = [
        _public_agent(item)
        for item in _items(request_json("GET", "/v1/projects/" + project_id + "/agents" + _query({"limit": limit})))
    ]
    return {"items": agents, "note": ""}


def get_agent(agent_id: str) -> Dict[str, Any]:
    agent_id = str(agent_id or "").strip()
    if not agent_id:
        raise CursorCloudError(400, "缺少 agent id")
    agent = _public_agent(request_json("GET", "/v1/agents/" + agent_id))
    run_status = ""
    result = ""
    if agent["latest_run_id"]:
        try:
            run = request_json("GET", "/v1/agents/" + agent_id + "/runs/" + agent["latest_run_id"])
            run_status = str(run.get("status") or "")
            result = str(run.get("result") or "")
        except CursorCloudError:
            run_status = ""
    agent["run_status"] = run_status
    agent["result"] = result
    return agent


def list_agent_messages(agent_id: str, *, limit: int = 8) -> Dict[str, Any]:
    agent_id = str(agent_id or "").strip()
    if not agent_id:
        raise CursorCloudError(400, "缺少 agent id")
    runs = _items(request_json("GET", "/v1/agents/" + agent_id + "/runs" + _query({"limit": limit})))
    messages: List[Dict[str, str]] = []
    for run in reversed(runs):
        run_id = str(run.get("id") or "")
        if not run_id:
            continue
        detail = request_json("GET", "/v1/agents/" + agent_id + "/runs/" + run_id)
        text = str(detail.get("result") or "").strip()
        status = str(detail.get("status") or run.get("status") or "")
        if text:
            messages.append({"role": "assistant", "text": text, "status": status, "run_id": run_id})
        elif status:
            messages.append({"role": "status", "text": status, "status": status, "run_id": run_id})
    return {"agent_id": agent_id, "messages": messages}


def send_to_agent(agent_id: str, text: str, *, steer: bool = False) -> Dict[str, Any]:
    agent_id = str(agent_id or "").strip()
    if not agent_id:
        raise CursorCloudError(400, "缺少 agent id")
    prompt = str(text or "").strip()
    if not prompt:
        raise CursorCloudError(400, "消息不能为空")
    body: Dict[str, Any] = {"prompt": {"text": prompt}}
    if steer:
        body["delivery"] = "steer"
    try:
        payload = request_json("POST", "/v1/agents/" + agent_id + "/runs", body)
    except CursorCloudError as exc:
        if exc.status == 409 and not steer:
            body = {"prompt": {"text": prompt}, "delivery": "steer"}
            payload = request_json("POST", "/v1/agents/" + agent_id + "/runs", body)
        else:
            raise
    run = payload.get("run") if isinstance(payload.get("run"), dict) else {}
    return {
        "agent_id": agent_id,
        "run_id": str(run.get("id") or payload.get("runId") or ""),
        "status": str(run.get("status") or payload.get("delivery") or ""),
        "delivery": str(payload.get("delivery") or ""),
    }


def send_to_project(project_id: str, text: str, *, steer: bool = False) -> Dict[str, Any]:
    project = get_project(project_id)
    agent_id = project.get("coordinator_agent_id") or ""
    if not agent_id:
        raise CursorCloudError(409, "这个项目没有可对话的 coordinator")
    sent = send_to_agent(agent_id, text, steer=steer)
    sent["project_id"] = project.get("id") or project_id
    return sent


def cancel_agent_run(agent_id: str, run_id: str) -> Dict[str, Any]:
    agent_id = str(agent_id or "").strip()
    run_id = str(run_id or "").strip()
    if not agent_id or not run_id:
        raise CursorCloudError(400, "缺少 agent id 或 run id")
    request_json("POST", "/v1/agents/" + agent_id + "/runs/" + run_id + "/cancel", {})
    return {"agent_id": agent_id, "run_id": run_id, "cancelled": True}


def iter_agent_stream(agent_id: str) -> Iterator[Tuple[str, Dict[str, Any], str]]:
    agent_id = str(agent_id or "").strip()
    if not agent_id:
        raise CursorCloudError(400, "缺少 agent id")
    headers = _headers()
    headers["Accept"] = "text/event-stream"
    url = API_BASE + "/v1/agents/" + agent_id + "/stream"
    try:
        with httpx.Client(timeout=None) as client:
            with client.stream("GET", url, headers=headers) as response:
                if response.status_code >= 400:
                    raw = response.read().decode("utf-8", errors="replace")
                    raise CursorCloudError(response.status_code, _redact(raw[:300] or response.reason_phrase))
                event = "message"
                data_lines: List[str] = []
                event_id = ""
                for line in response.iter_lines():
                    if line is None:
                        continue
                    if line == "":
                        if data_lines:
                            raw = "\n".join(data_lines)
                            try:
                                payload = json.loads(raw) if raw else {}
                            except json.JSONDecodeError:
                                payload = {"text": raw}
                            if not isinstance(payload, dict):
                                payload = {"text": str(payload)}
                            yield event, payload, event_id
                        event = "message"
                        data_lines = []
                        event_id = ""
                        continue
                    if line.startswith("event:"):
                        event = line[6:].strip() or "message"
                    elif line.startswith("data:"):
                        data_lines.append(line[5:].lstrip())
                    elif line.startswith("id:"):
                        event_id = line[3:].strip()
    except CursorCloudError:
        raise
    except httpx.HTTPError as exc:
        raise CursorCloudError(502, _redact(f"连不上 Cursor：{exc}")) from exc


def send_message(text: str, *, steer: bool = False) -> Dict[str, Any]:
    prompt = str(text or "").strip()
    if not prompt:
        raise CursorCloudError(400, "消息不能为空")
    agent_id = resolve_agent_id()
    body: Dict[str, Any] = {"prompt": {"text": prompt}}
    if steer:
        body["delivery"] = "steer"
    payload = request_json("POST", "/v1/agents/" + agent_id + "/runs", body)
    run = payload.get("run") if isinstance(payload.get("run"), dict) else {}
    return {
        "agent_id": agent_id,
        "run_id": str(run.get("id") or payload.get("runId") or ""),
        "status": str(run.get("status") or payload.get("delivery") or ""),
        "delivery": str(payload.get("delivery") or ""),
    }


def read_run(run_id: str) -> Dict[str, Any]:
    run_id = str(run_id or "").strip()
    if not run_id:
        raise CursorCloudError(400, "缺少 run id")
    agent_id = resolve_agent_id()
    run = request_json("GET", "/v1/agents/" + agent_id + "/runs/" + run_id)
    return {
        "agent_id": agent_id,
        "run_id": str(run.get("id") or run_id),
        "status": str(run.get("status") or ""),
        "result": str(run.get("result") or ""),
    }


def cancel_run(run_id: str) -> Dict[str, Any]:
    run_id = str(run_id or "").strip()
    if not run_id:
        raise CursorCloudError(400, "缺少 run id")
    agent_id = resolve_agent_id()
    request_json("POST", "/v1/agents/" + agent_id + "/runs/" + run_id + "/cancel", {})
    return {"agent_id": agent_id, "run_id": run_id, "cancelled": True}
