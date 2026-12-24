"""角色与模型的统一解析（与桌面 app.common.model_resolve 对齐）。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional


def find_model_by_id(models: List[Dict[str, Any]], model_id: str) -> Optional[Dict[str, Any]]:
    mid = str(model_id or "").strip()
    if not mid:
        return None
    for m in models:
        if isinstance(m, dict) and str(m.get("id", "")) == mid:
            return dict(m)
    return None


def first_usable_model(models: List[Dict[str, Any]], *, require_api_key: bool = True) -> Optional[Dict[str, Any]]:
    for m in models:
        if not isinstance(m, dict):
            continue
        if require_api_key and not str(m.get("api_key", "") or "").strip():
            continue
        return dict(m)
    if models and isinstance(models[0], dict):
        return dict(models[0])
    return None


def resolve_model_for_role(
    role: Dict[str, Any],
    models: List[Dict[str, Any]],
    config: Optional[Dict[str, Any]] = None,
    *,
    require_api_key: bool = True,
) -> Optional[Dict[str, Any]]:
    """role.model_id → config.current_model_id → 首个可用模型。"""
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

    found = first_usable_model(models, require_api_key=require_api_key)
    if found and require_api_key and not str(found.get("api_key", "") or "").strip():
        return None
    return found
