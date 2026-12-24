"""Memory 管理骨架（预留 session / episodic / RAG）。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional


class MemoryManager:
    """当前仅实现 session 截断；episodic / RAG 接口预留。"""

    def trim_history(self, history: List[Dict[str, Any]], *, memory_turns: int) -> List[Dict[str, Any]]:
        if memory_turns <= 0:
            return []
        hist = [m for m in history if isinstance(m, dict) and m.get("role") in ("user", "assistant")]
        return hist[-(memory_turns * 2) :]

    def episodic_injection(self, *, app_id: str, role_id: str, user_input: str) -> List[str]:
        """预留：从 episodic store 检索注入 Layer 4。"""
        _ = (app_id, role_id, user_input)
        return []

    def tool_cache_get(self, key: str) -> Optional[str]:
        _ = key
        return None

    def tool_cache_set(self, key: str, value: str) -> None:
        _ = (key, value)
