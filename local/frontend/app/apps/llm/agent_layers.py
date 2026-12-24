"""各应用 Agent 六层配置门面（读写 backend/agent_config/app_layers.json）。"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from app.common.data_backend_client import DataBackendClient

LAYER_NAMES = (
    "layer0_platform_policy",
    "layer1_identity",
    "layer2_capability",
    "layer3_session",
    "layer4_episodic",
    "layer5_turn",
)


def _config_path() -> str:
    from app.common.project_paths import repo_root
    return os.path.join(repo_root(), "shared", "service", "agent_config", "app_layers.json")


def load_app_layers_local() -> Dict[str, Any]:
    path = _config_path()
    if not os.path.isfile(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    apps = raw.get("apps") if isinstance(raw, dict) else {}
    return apps if isinstance(apps, dict) else {}


def load_app_layer(app_id: str) -> Dict[str, Any]:
    aid = str(app_id or "").strip()
    client = DataBackendClient()
    if client.is_enabled():
        try:
            from app.common.auth_session import authorization_headers

            url = f"{client.base_url}/api/agent/config/app-layers"
            req = __import__("urllib.request", fromlist=["Request"]).Request(
                url=url, method="GET", headers=authorization_headers(),
            )
            with __import__("urllib.request", fromlist=["urlopen"]).urlopen(req, timeout=client.timeout_sec) as resp:
                raw = resp.read().decode("utf-8")
                data = json.loads(raw) if raw else {}
            apps = data.get("apps") if isinstance(data, dict) else {}
            if isinstance(apps, dict) and aid in apps:
                return dict(apps.get(aid) or {})
        except Exception:
            pass
    return dict(load_app_layers_local().get(aid) or {})


def merge_role_with_layers(system_role: Dict[str, Any], app_id: str) -> Dict[str, Any]:
    """将 system_role 与 app_layers 合并为 role_info.description（供旧 UI 展示）。"""
    layer = load_app_layer(app_id)
    parts: List[str] = []
    pt = str(system_role.get("prompt_template", "") or "").strip()
    if pt:
        parts.append(pt)
    tp = str(system_role.get("tool_prompt", "") or "").strip()
    if tp:
        parts.append(tp)
    md = str(system_role.get("mcp_doc", "") or "").strip()
    if md:
        parts.append(f"MCP：{md}")
    if layer.get("tool_groups"):
        parts.append(f"工具组：{', '.join(layer['tool_groups'])}")
    out = dict(system_role)
    out["description"] = "\n\n".join(parts)
    out["app_layer"] = layer
    return out


def chat_request_context(
    *,
    app_id: str,
    role_id: str,
    triggers: Optional[List[str]] = None,
    skill_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """构造 AgentClient.chat 的推荐参数。"""
    layer = load_app_layer(app_id)
    rid = str(role_id or layer.get("system_role_id") or "").strip()
    sk = list(skill_ids or [])
    return {
        "app_id": app_id,
        "role_id": rid,
        "triggers": list(triggers or []),
        "skill_ids": sk,
    }
