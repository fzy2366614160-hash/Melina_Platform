"""工具风险分级与删除保护。后端 ChatRuntime 与桌面本地 Agent 共用。"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional

RISK_READ = "read"
RISK_WRITE = "write"
RISK_DELETE = "delete"

_READ_HINTS = ("_get", "_list", "_query", "_read", "_search")
_DELETE_HINTS = ("_delete", "_remove", "_purge")
_WRITE_HINTS = ("_ingest", "_create", "_add", "_update", "_set", "_save", "_write", "_log_", "_complete")
# 用户本轮原话里必须出现删除意图，模型自己填 confirm=true 不算数。
_USER_DELETE_RE = re.compile(r"删|移除|清掉|去掉|不要了|delete|remove", re.IGNORECASE)


def risk_of(name: str, declared: Optional[str] = None) -> str:
    d = str(declared or "").strip().lower()
    if d in (RISK_READ, RISK_WRITE, RISK_DELETE):
        return d
    n = str(name or "").lower()
    if any(h in n for h in _DELETE_HINTS):
        return RISK_DELETE
    if any(h in n for h in _WRITE_HINTS):
        return RISK_WRITE
    if any(h in n for h in _READ_HINTS) or n in ("get_time_info", "load_skill"):
        return RISK_READ
    return RISK_WRITE


def guard(
    name: str,
    arguments: Dict[str, Any],
    user_message: str,
    declared: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """返回拒绝说明；放行时返回 None。"""
    if risk_of(name, declared) != RISK_DELETE:
        return None
    args = arguments if isinstance(arguments, dict) else {}
    if not _USER_DELETE_RE.search(str(user_message or "")):
        return {
            "ok": False,
            "blocked": "delete_not_requested",
            "error": "用户这一轮没有要求删除。不要删除；如确有必要，先说明要删的对象并请用户明确同意。",
        }
    if args.get("confirm") is not True:
        return {
            "ok": False,
            "blocked": "confirm_required",
            "error": "删除需要 confirm=true。先向用户复述将删除的对象，确认无误后再带 confirm=true 调用。",
        }
    return None
