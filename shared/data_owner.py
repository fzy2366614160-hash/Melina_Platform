"""业务数据属于谁。

现有这份数据的主人固定是 owner（管理员）。
以后别人登录后新写下的文档用他们的用户名，不会改掉已经标过的文件。
"""

from __future__ import annotations

import contextvars
from typing import Any, Optional

FIELD = "owner_id"
LEGACY_OWNER_ID = "owner"
LEGACY_OWNER_LABEL = "管理员"

_current = contextvars.ContextVar("melina_data_owner", default="")


def set_current(owner_id: str):
    return _current.set(str(owner_id or "").strip())


def reset_current(token) -> None:
    _current.reset(token)


def active_owner_id() -> str:
    found = str(_current.get() or "").strip()
    return found or LEGACY_OWNER_ID


def owner_for_account(role: Optional[str], username: Optional[str]) -> str:
    """管理员延续 owner 这份数据。其他账号用自己的用户名。"""
    if str(role or "") == "admin":
        return LEGACY_OWNER_ID
    name = str(username or "").strip()
    if not name:
        return LEGACY_OWNER_ID
    return name


def ensure_owner(data: Any, owner_id: Optional[str] = None) -> Any:
    """只补空白。已经有主人的文档保持原样。"""
    if not isinstance(data, dict):
        return data
    if str(data.get(FIELD) or "").strip():
        return data
    data[FIELD] = str(owner_id or active_owner_id() or LEGACY_OWNER_ID)
    return data
