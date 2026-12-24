"""英语助手写完联系组后，把组表收进当前打开的那份 workspace。"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

_storage = None
_live: Optional[Dict[str, Any]] = None


def bind(storage, workspace: Optional[Dict[str, Any]]) -> None:
    global _storage, _live
    _storage = storage
    _live = workspace if isinstance(workspace, dict) else None


def live() -> Optional[Dict[str, Any]]:
    return _live if isinstance(_live, dict) else None


def apply_live(name: str, arguments: Dict[str, Any]) -> str:
    from app.common.shared_modules import load as load_shared

    ws = live()
    if not isinstance(ws, dict):
        return json.dumps({"ok": False, "changed": False, "error": "英语数据还没装载"}, ensure_ascii=False)
    result = load_shared("word_links").apply_tool(ws, name, arguments)
    if isinstance(result, dict) and result.get("changed") and _storage is not None:
        saver = getattr(_storage, "save_english_learning_workspace", None)
        if callable(saver):
            saver(ws)
    return json.dumps(result, ensure_ascii=False)


def pull_into_live() -> None:
    """后端刚写过组表时，只把这两张表收回内存，不盖掉正在写的作文。"""
    storage = _storage
    ws = live()
    if storage is None or not isinstance(ws, dict):
        return
    remote = None
    client = getattr(storage, "_english_learning_backend", None)
    if client is not None and callable(getattr(client, "is_enabled", None)) and client.is_enabled():
        loader = getattr(client, "load_data", None)
        if callable(loader):
            remote = loader("/api/english-learning-workspace")
    if not isinstance(remote, dict):
        reader = getattr(storage, "_read_json", None)
        path = getattr(storage, "english_learning_workspace_path", "")
        if callable(reader) and path:
            remote = reader(path, None)
    if not isinstance(remote, dict):
        return
    from app.common.shared_modules import load as load_shared

    changed = load_shared("word_links").merge_link_state(ws, remote)
    if changed:
        saver = getattr(storage, "save_english_learning_workspace", None)
        if callable(saver):
            saver(ws)
