"""角色与模型的统一解析与绑定。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.common.storage import JsonStorage


def find_model_by_id(models: List[Dict[str, Any]], model_id: str) -> Optional[Dict[str, Any]]:
    mid = str(model_id or "").strip()
    if not mid:
        return None
    for m in models:
        if isinstance(m, dict) and str(m.get("id", "")) == mid:
            return dict(m)
    return None


def first_usable_model(models: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    for m in models:
        if isinstance(m, dict) and str(m.get("api_key", "") or "").strip():
            return dict(m)
    if models and isinstance(models[0], dict):
        return dict(models[0])
    return None


def resolve_model_for_role(
    role: Dict[str, Any],
    models: List[Dict[str, Any]],
    config: Optional[Dict[str, Any]] = None,
    *,
    require_api_key: bool = False,
) -> Optional[Dict[str, Any]]:
    """解析角色应使用的模型：role.model_id → config.current_model_id → 首个可用模型。"""
    cfg = dict(config or {})
    rid = str(role.get("model_id", "") or "").strip()
    if rid:
        found = find_model_by_id(models, rid)
        if found and (not require_api_key or str(found.get("api_key", "") or "").strip()):
            return found

    default_id = str(cfg.get("current_model_id", "") or "").strip()
    if default_id:
        found = find_model_by_id(models, default_id)
        if found and (not require_api_key or str(found.get("api_key", "") or "").strip()):
            return found

    found = first_usable_model(models)
    if found and require_api_key and not str(found.get("api_key", "") or "").strip():
        return None
    return found


def resolve_model_id_for_role(
    role: Dict[str, Any],
    models: List[Dict[str, Any]],
    config: Optional[Dict[str, Any]] = None,
) -> str:
    resolved = resolve_model_for_role(role, models, config, require_api_key=False)
    return str(resolved.get("id", "") if resolved else "")


def bind_model_after_save(
    storage: JsonStorage,
    model_id: str,
    *,
    bind_empty_roles: bool = True,
) -> Dict[str, Any]:
    """保存模型后：更新默认模型，并为未绑定 model_id 的角色写入绑定。"""
    mid = str(model_id or "").strip()
    if not mid:
        return {"bound_roles": [], "default_model_id": ""}

    config = storage.load_config()
    if not str(config.get("current_model_id", "") or "").strip():
        config["current_model_id"] = mid
        storage.save_config(config)

    bound: List[str] = []
    if bind_empty_roles:
        roles = storage.load_system_roles()
        changed = False
        for role in roles:
            if not isinstance(role, dict):
                continue
            if str(role.get("model_id", "") or "").strip():
                continue
            role["model_id"] = mid
            bound.append(str(role.get("name", role.get("id", ""))))
            changed = True
        if changed:
            storage.save_system_roles(roles)

    return {"bound_roles": bound, "default_model_id": str(config.get("current_model_id", "") or mid)}
