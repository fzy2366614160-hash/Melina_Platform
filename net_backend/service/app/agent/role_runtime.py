"""角色运行时参数解析：唯一数据源为 system_roles 记录本身。"""

from __future__ import annotations

from typing import Any, Dict


def resolve_role_limits(system_role: Dict[str, Any]) -> Dict[str, int]:
    """从角色记录读取 token/记忆/工具轮次，禁止从 app_layers 覆盖。"""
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


def resolve_role_skill_ids(system_role: Dict[str, Any], extra: Any = None) -> list[str]:
    role = system_role if isinstance(system_role, dict) else {}
    out: list[str] = []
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
