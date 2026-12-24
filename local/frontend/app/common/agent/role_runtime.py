"""角色运行时参数解析（与 backend.app.agent.role_runtime 保持一致）。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional


SCRATCHPAD_KB_ROLE_ID = "sys_notebook_kb_master"
SCRATCHPAD_WENGAO_ROLE_ID = "sys_notebook_master"


def resolve_scratchpad_role(
    system_roles: List[Dict[str, Any]],
    document_context: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """记录本分区角色：知识库 → 知识库总管，文稿/备忘录 → 文章总管。"""
    ctx = document_context if isinstance(document_context, dict) else {}
    partition = str(ctx.get("notebook_partition") or "").strip()
    rid = SCRATCHPAD_KB_ROLE_ID if partition == "knowledge" else SCRATCHPAD_WENGAO_ROLE_ID
    roles = [r for r in (system_roles or []) if isinstance(r, dict)]
    for r in roles:
        if str(r.get("id", "")) == rid:
            return dict(r)
    for r in roles:
        if str(r.get("app_id", "")) == "scratchpad":
            return dict(r)
    return None


def resolve_role_limits(system_role: Dict[str, Any]) -> Dict[str, int]:
    role = system_role if isinstance(system_role, dict) else {}

    def _int(key: str, default: int) -> int:
        try:
            return int(role.get(key, default) or default)
        except (TypeError, ValueError):
            return default

    output = max(16, min(32000, _int("output_token_limit", 2000)))
    memory = max(0, _int("memory_turns", 10))
    rounds = max(1, min(12, _int("max_tool_rounds", 6)))
    return {
        "output_token_limit": output,
        "memory_turns": memory,
        "max_tool_rounds": rounds,
    }


def resolve_role_skill_ids(system_role: Dict[str, Any], extra: Any = None) -> List[str]:
    role = system_role if isinstance(system_role, dict) else {}
    out: List[str] = []
    for sid in role.get("skill_ids") or []:
        s = str(sid or "").strip()
        if s and s not in out:
            out.append(s)
    if isinstance(extra, (list, tuple, set)):
        for sid in extra:
            s = str(sid or "").strip()
            if s and s not in out:
                out.append(s)
    return out
