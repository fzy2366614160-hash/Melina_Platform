"""英语学习数据的空写保护。桌面和后端共用，不依赖 Qt。"""

from __future__ import annotations

from typing import Any


def _text_chars(node: Any) -> int:
    if not isinstance(node, dict):
        return 0
    total = len(str(node.get("body") or "").strip())
    total += len(str(node.get("free_text") or "").strip())
    total += len(str(node.get("essay") or "").strip())
    for block in node.get("blocks") or []:
        total += _text_chars(block)
    for child in node.get("children") or []:
        total += _text_chars(child)
    return total


def weight(data: Any) -> int:
    """粗略衡量这份数据里还有多少用户内容。空壳接近 0。"""
    if not isinstance(data, dict):
        return 0
    score = len(data.get("words") or []) * 10
    score += len(data.get("sentences_v2") or []) * 5
    score += len(data.get("phrases") or []) * 5
    ignored = data.get("wordbook_ignore") or {}
    if isinstance(ignored, dict):
        for value in ignored.values():
            if isinstance(value, (list, dict, set)):
                score += len(value)
    writing = data.get("writing") if isinstance(data.get("writing"), dict) else {}
    chars = _text_chars(writing)
    for col in writing.get("collections") or []:
        chars += _text_chars(col)
    home = writing.get("home")
    if isinstance(home, dict):
        chars += _text_chars(home)
    score += chars // 80
    return score


def would_wipe(current: Any, incoming: Any) -> bool:
    """已有内容不能被一份几乎为空的副本整份盖掉。"""
    kept = weight(current)
    new = weight(incoming)
    return kept >= 40 and new < 40 and new * 5 < kept


def prefer_remote_over_local(local: Any, remote: Any, *, role: str = "", username: str = "") -> bool:
    """非管理员已经从服务器拿到自己的数据时，不用一份别人的本地缓存盖回去。

    本地缓存没有主人，或者主人不是当前登录名，就丢掉。管理员和未登录的本机继续用原来的合并规则。
    """
    if not isinstance(remote, dict) or not isinstance(local, dict):
        return False
    name = str(username or "").strip()
    if str(role or "") == "admin" or not name:
        return False
    owner = str(local.get("owner_id") or "").strip()
    return owner != name
