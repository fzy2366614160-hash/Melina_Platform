"""Agent / LLM 数据：拆分存储，API 层仍暴露聚合 llm bundle。"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from app.data_layout import DataLayout


_DEFAULTS: Dict[str, Any] = {
    "config": {},
    "models": [],
    "system_roles": [],
    "conversations": [],
    "stats": {},
    "logs": [],
    "system_role_chats": {},
    "roles": [],
}

_FILE_MAP = {
    "config": "config.json",
    "models": "models.json",
    "system_roles": "system_roles.json",
    "conversations": "conversations.json",
    "stats": "stats.json",
    "logs": "logs.json",
    "system_role_chats": "system_role_chats.json",
    "roles": "roles.json",
}


class AgentRepository:
    """读写 agent/ 下拆分 JSON；load/save 与旧 llm_data.json 结构兼容。"""

    def __init__(self, layout: Optional[DataLayout] = None) -> None:
        self._layout = layout or DataLayout()

    def _read(self, filename: str, default: Any) -> Any:
        path = self._layout.agent_path(filename)
        if not os.path.isfile(path):
            return default
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default

    def _write(self, filename: str, data: Any) -> None:
        path = self._layout.agent_path(filename)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def add_usage(self, event: Dict[str, Any]) -> Dict[str, Any]:
        """一次模型请求：累加 token、次数和费用，并追加用量日志。"""
        from app.agent.shared_modules import load

        meter = load("llm_meter")
        model = str(event.get("model") or "")
        usage = meter.normalize_usage(event.get("usage"))
        pin, pout = meter.prices_for(self._read("models.json", []), model)
        cost = meter.cost_yuan(usage, pin, pout)
        event["usage"] = usage
        event["cost_yuan"] = cost
        stats = meter.fold(
            self._read("stats.json", {}),
            usage,
            model=model,
            scene=str(event.get("scene") or ""),
            cost=cost,
        )
        self._write("stats.json", stats)
        self.append_log(event)
        return stats

    def append_log(self, event: Dict[str, Any], *, limit: int = 800) -> None:
        logs = self._read("logs.json", [])
        if not isinstance(logs, list):
            logs = []
        logs.append(dict(event))
        self._write("logs.json", logs[-max(1, int(limit)):])

    def load(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"version": 1}
        for key, fname in _FILE_MAP.items():
            out[key] = self._read(fname, _DEFAULTS.get(key))
        return out

    def save(self, data: Dict[str, Any]) -> Dict[str, Any]:
        payload = dict(data or {})
        # system_roles 仅经 save_system_roles_list / PUT /api/agent/system-roles 写入，禁止聚合接口覆盖
        payload.pop("system_roles", None)
        for key in _FILE_MAP:
            if key in payload:
                self._write(_FILE_MAP[key], payload[key])
        return self.load()

    def load_home_chat(self) -> Dict[str, Any]:
        path = self._layout.agent_home_path("chat.json")
        if not os.path.isfile(path):
            return {"messages": [], "last_10_turn_memory": []}
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {"messages": [], "last_10_turn_memory": []}
        except Exception:
            return {"messages": [], "last_10_turn_memory": []}

    def save_home_chat(self, data: Dict[str, Any]) -> Dict[str, Any]:
        path = self._layout.agent_home_path("chat.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        payload = dict(data or {})
        payload.setdefault("messages", [])
        payload.setdefault("last_10_turn_memory", [])
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return payload

    def load_home_chat_config(self) -> Dict[str, Any]:
        path = self._layout.agent_home_path("config.json")
        default = {
            "model_name": "qwen-plus",
            "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "api_key": "",
            "temperature": 0.7,
        }
        if not os.path.isfile(path):
            return dict(default)
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                out = dict(default)
                out.update(data)
                return out
        except Exception:
            pass
        return dict(default)

    def save_home_chat_config(self, data: Dict[str, Any]) -> Dict[str, Any]:
        path = self._layout.agent_home_path("config.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        payload = dict(data or {})
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return payload

    def load_system_role_chats(self) -> Dict[str, Any]:
        raw = self._read("system_role_chats.json", {})
        return raw if isinstance(raw, dict) else {}

    def save_system_role_chats(self, chats: Dict[str, Any]) -> Dict[str, Any]:
        payload = dict(chats or {})
        self._write("system_role_chats.json", payload)
        return payload

    def load_system_roles_list(self) -> List[Dict[str, Any]]:
        raw = self._read("system_roles.json", [])
        if not isinstance(raw, list):
            return []
        return [dict(x) for x in raw if isinstance(x, dict)]

    def save_system_roles_list(self, roles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        payload = [dict(x) for x in (roles or []) if isinstance(x, dict)]
        self._write("system_roles.json", payload)
        return payload
