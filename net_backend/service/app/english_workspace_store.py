"""英语学习数据按账号分文件。

管理员继续用原来的 english_learning/workspace.json。
其他账号用 accounts/ 下自己的文件，从空数据开始，读不到管理员的题目和作文。
"""

from __future__ import annotations

import hashlib
import os
import re
from typing import Any, Dict, Optional

from app.data_layout import DataLayout
from app.repositories.json_repo import JsonRepository

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


def workspace_filename(owner_id: str) -> str:
    owner = str(owner_id or "").strip() or "owner"
    if owner == "owner":
        return "workspace.json"
    safe = _UNSAFE.sub("_", owner).strip("._")[:40] or "user"
    digest = hashlib.sha256(owner.encode("utf-8")).hexdigest()[:8]
    return os.path.join("accounts", f"{safe}-{digest}.json")


def repo_for(owner_id: str, layout: Optional[DataLayout] = None) -> JsonRepository:
    layout = layout or DataLayout()
    name = workspace_filename(owner_id)
    legacy = None
    if name == "workspace.json":
        legacy = os.path.join(layout.root, "english_learning_workspace.json")
    return JsonRepository(
        layout.path("english_learning", name),
        {"version": 3, "words": []},
        legacy_path=legacy,
    )


def _active_owner_id() -> str:
    from app.agent.shared_modules import load

    return str(load("data_owner").active_owner_id() or "owner")


def _owner_writing_ids(data: Dict[str, Any]) -> set:
    found = set()

    def walk(node: Any) -> None:
        if not isinstance(node, dict):
            return
        ident = str(node.get("id") or "").strip()
        if ident:
            found.add(ident)
        for key in ("children", "blocks", "collections"):
            for child in node.get(key) or []:
                walk(child)

    writing = data.get("writing") if isinstance(data.get("writing"), dict) else {}
    walk(writing)
    walk(writing.get("home"))
    return found


def _strip_copied_writing(
    data: Dict[str, Any],
    foreign_ids: set,
    owner_writing: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """删掉从管理员那份数据整棵拷来的题目和作文。账号自己新建的节点 id 不在里面，会留下。"""
    if not isinstance(data, dict):
        return data
    writing = data.get("writing")
    if not isinstance(writing, dict):
        return data
    owner_writing = owner_writing if isinstance(owner_writing, dict) else {}
    kept = []
    changed = False
    for node in writing.get("collections") or []:
        if not isinstance(node, dict):
            continue
        if str(node.get("id") or "") in foreign_ids:
            changed = True
            continue
        children = []
        for child in node.get("children") or []:
            if isinstance(child, dict) and str(child.get("id") or "") in foreign_ids:
                changed = True
                continue
            children.append(child)
        if children != list(node.get("children") or []):
            node = dict(node)
            node["children"] = children
        kept.append(node)
    if kept != list(writing.get("collections") or []):
        changed = True
    home = writing.get("home") if isinstance(writing.get("home"), dict) else None
    owner_home = owner_writing.get("home") if isinstance(owner_writing.get("home"), dict) else {}
    next_home = home
    if isinstance(home, dict):
        block_ids = {
            str(block.get("id") or "")
            for block in (home.get("blocks") or [])
            if isinstance(block, dict)
        }
        same_text = str(home.get("free_text") or "").strip() and str(home.get("free_text") or "") == str(owner_home.get("free_text") or "")
        if str(home.get("id") or "") in foreign_ids or block_ids & foreign_ids or same_text:
            next_home = {"title": "写作", "free_title": "", "free_text": "", "blocks": []}
            changed = True
    if not changed:
        return data
    writing = dict(writing)
    writing["collections"] = kept
    if next_home is not None:
        writing["home"] = next_home
    data = dict(data)
    data["writing"] = writing
    return data


def _without_owner_writing(owner_id: str, data: Dict[str, Any], layout: Optional[DataLayout]) -> Dict[str, Any]:
    if str(owner_id or "owner") == "owner" or not isinstance(data, dict):
        return data
    try:
        owner = repo_for("owner", layout).load()
    except Exception:
        return data
    owner = owner if isinstance(owner, dict) else {}
    writing = owner.get("writing") if isinstance(owner.get("writing"), dict) else {}
    return _strip_copied_writing(data, _owner_writing_ids(owner), writing)


def load_for(owner_id: str, layout: Optional[DataLayout] = None) -> Dict[str, Any]:
    repo = repo_for(owner_id, layout)
    data = repo.load()
    cleaned = _without_owner_writing(owner_id, data, layout)
    if cleaned != data:
        return save_for(owner_id, cleaned, layout)
    return cleaned


def save_for(owner_id: str, incoming: Dict[str, Any], layout: Optional[DataLayout] = None) -> Dict[str, Any]:
    from app.agent.shared_modules import load

    repo = repo_for(owner_id, layout)
    payload = dict(incoming) if isinstance(incoming, dict) else {}
    payload = _without_owner_writing(owner_id, payload, layout)
    if str(owner_id or "owner") != "owner":
        marked = str(payload.get("owner_id") or "").strip()
        if marked in ("", "owner"):
            payload["owner_id"] = str(owner_id)
    try:
        current = _without_owner_writing(owner_id, repo.load(), layout)
    except Exception:
        current = None
    guard = load("english_workspace")
    if current is not None and guard.would_wipe(current, payload):
        if str(owner_id or "owner") != "owner":
            if str(current.get("owner_id") or "").strip() in ("", "owner"):
                current = dict(current)
                current["owner_id"] = str(owner_id)
            return repo.save(current)
        return current
    return repo.save(payload)


def load_active(layout: Optional[DataLayout] = None) -> Dict[str, Any]:
    return load_for(_active_owner_id(), layout)


def save_active(incoming: Dict[str, Any], layout: Optional[DataLayout] = None) -> Dict[str, Any]:
    return save_for(_active_owner_id(), incoming, layout)
