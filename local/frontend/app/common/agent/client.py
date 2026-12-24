"""薄 Agent 客户端：chat / scene 两种形态，请求后端 Agent API。"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.common.auth_session import authorization_headers
from app.common.backend_http_base import backend_http_base


@dataclass
class AgentChatResult:
    content: str
    stats: Dict[str, Any] = field(default_factory=dict)
    meta: Dict[str, Any] = field(default_factory=dict)
    refresh_apps: List[str] = field(default_factory=list)


@dataclass
class AgentSceneResult:
    ok: bool
    scene_id: str
    content: str = ""
    error: str = ""
    refresh_apps: List[str] = field(default_factory=list)
    extra: Dict[str, Any] = field(default_factory=dict)


class AgentClient:
    """统一调用 ``POST /api/agent/chat`` 与 ``POST /api/agent/scene/{id}``。"""

    def __init__(self, base_url: Optional[str] = None, timeout_sec: float = 120.0) -> None:
        self.base_url = (base_url or backend_http_base()).rstrip("/")
        self.timeout_sec = max(1.0, float(timeout_sec))

    def is_enabled(self) -> bool:
        return bool(self.base_url)

    def _post(self, path: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not self.is_enabled():
            raise RuntimeError("后端 Agent API 未配置（LLM_BACKEND_BASE_URL）")
        url = f"{self.base_url}{path}"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url=url,
            data=data,
            method="POST",
            headers={"Content-Type": "application/json; charset=utf-8", **authorization_headers()},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                raw = resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            detail = self._read_http_error_detail(e)
            raise RuntimeError(f"HTTP Error {e.code}: {detail}") from e
        obj = json.loads(raw) if raw else {}
        if not isinstance(obj, dict):
            raise RuntimeError("Agent API 响应必须是 JSON 对象")
        return obj

    @staticmethod
    def _read_http_error_detail(err: urllib.error.HTTPError) -> str:
        try:
            body = err.read().decode("utf-8", errors="replace")
        except Exception:
            return str(err.reason or err)
        if not body:
            return str(err.reason or err)
        try:
            payload = json.loads(body)
            if isinstance(payload, dict) and payload.get("detail"):
                return str(payload["detail"])
        except Exception:
            pass
        compact = " ".join(body.split())
        if "奇安信" in compact or "入网检查" in compact:
            return "网络准入/代理拦截了 API 请求（奇安信入网页），请检查 ws_tunnel_agent 或改用本机直连"
        if len(compact) > 240:
            return compact[:240] + "…"
        return compact or str(err.reason or err)

    def chat(
        self,
        *,
        app_id: str,
        role_id: str = "",
        message: str,
        history: Optional[List[Dict[str, Any]]] = None,
        triggers: Optional[List[str]] = None,
        skill_ids: Optional[List[str]] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> AgentChatResult:
        body = {
            "app_id": app_id,
            "role_id": role_id,
            "message": message,
            "history": [{"role": m["role"], "content": m["content"]} for m in (history or []) if isinstance(m, dict)],
            "triggers": list(triggers or []),
            "skill_ids": list(skill_ids or []),
            "config": dict(config or {}),
        }
        data = self._post("/api/agent/chat", body)
        return self._result_from_payload(data)

    def iter_chat(
        self,
        *,
        app_id: str,
        role_id: str = "",
        message: str,
        history: Optional[List[Dict[str, Any]]] = None,
        triggers: Optional[List[str]] = None,
        skill_ids: Optional[List[str]] = None,
        config: Optional[Dict[str, Any]] = None,
    ):
        body = {
            "app_id": app_id,
            "role_id": role_id,
            "message": message,
            "history": [{"role": m["role"], "content": m["content"]} for m in (history or []) if isinstance(m, dict)],
            "triggers": list(triggers or []),
            "skill_ids": list(skill_ids or []),
            "config": dict(config or {}),
        }
        url = f"{self.base_url}/api/agent/chat/stream"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url=url,
            data=data,
            method="POST",
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "Accept": "text/event-stream",
                **authorization_headers(),
            },
        )
        timeout = max(self.timeout_sec, 300.0)
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            detail = self._read_http_error_detail(e)
            raise RuntimeError(f"HTTP Error {e.code}: {detail}") from e
        with resp:
            for raw in resp:
                line = raw.decode("utf-8", errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                payload = json.loads(line[5:].strip() or "{}")
                if isinstance(payload, dict):
                    yield payload

    @staticmethod
    def _result_from_payload(data: Dict[str, Any]) -> AgentChatResult:
        meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
        refresh = meta.get("refresh_apps") if isinstance(meta.get("refresh_apps"), list) else []
        return AgentChatResult(
            content=str(data.get("content", "") or ""),
            stats=data.get("stats") if isinstance(data.get("stats"), dict) else {},
            meta=meta,
            refresh_apps=[str(x) for x in refresh if str(x).strip()],
        )

    def run_scene(self, scene_id: str, params: Optional[Dict[str, Any]] = None, *, app_id: str = "") -> AgentSceneResult:
        body = {"params": dict(params or {}), "app_id": app_id}
        data = self._post(f"/api/agent/scene/{scene_id}", body)
        return AgentSceneResult(
            ok=bool(data.get("ok")),
            scene_id=str(data.get("scene_id", scene_id)),
            content=str(data.get("content", "") or ""),
            error=str(data.get("error", "") or ""),
            refresh_apps=[str(x) for x in (data.get("refresh_apps") or []) if str(x).strip()],
            extra=data.get("extra") if isinstance(data.get("extra"), dict) else {},
        )

    def list_scenes(self) -> List[Dict[str, Any]]:
        if not self.is_enabled():
            return []
        url = f"{self.base_url}/api/agent/scenes"
        req = urllib.request.Request(url=url, method="GET", headers=authorization_headers())
        with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
            raw = resp.read().decode("utf-8")
            obj = json.loads(raw) if raw else {}
        scenes = obj.get("scenes") if isinstance(obj, dict) else []
        return scenes if isinstance(scenes, list) else []
