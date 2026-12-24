"""记录本工作区操作（后端 Agent 工具共用）。"""

from __future__ import annotations

import json
import uuid
from copy import deepcopy
from datetime import datetime
from html import escape
from typing import Any, Dict, List, Optional, Tuple

PROTECTED_NODE_IDS = frozenset({
    "nb_wengao",
    "nb_knowledge",
    "nb_root_memo",
    "nb_english",
    "nb_english_words",
    "nb_english_phrases",
    "nb_english_notes",
})


def _new_file_id() -> str:
    return f"nbf_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"


def _new_folder_id() -> str:
    return f"nbd_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"


def _arg_title(arguments: Dict[str, Any]) -> str:
    """模型偶发传 name 而非 title，做兼容。"""
    return str(arguments.get("title") or arguments.get("name") or "").strip()


def find_node(roots: List[Dict[str, Any]], node_id: str) -> Optional[Dict[str, Any]]:
    for r in roots:
        if str(r.get("id", "")) == node_id:
            return r
        ch = r.get("children")
        if isinstance(ch, list):
            found = find_node(ch, node_id)
            if found:
                return found
    return None


def parent_id_of(roots: List[Dict[str, Any]], node_id: str) -> Optional[str]:
    def walk_parent_of(children: List[Dict[str, Any]], parent_id: str, target_id: str) -> Optional[str]:
        for n in children:
            nid = str(n.get("id", ""))
            if nid == target_id:
                return parent_id
            ch = n.get("children")
            if isinstance(ch, list):
                got = walk_parent_of(ch, nid, target_id)
                if got is not None:
                    return got
        return None

    for top in roots:
        tid = str(top.get("id", ""))
        if tid == node_id:
            return None
        got = walk_parent_of(top.get("children") or [], tid, node_id)
        if got is not None:
            return got
    return None


def is_descendant_or_self(roots: List[Dict[str, Any]], node_id: str, ancestor_id: str) -> bool:
    if node_id == ancestor_id:
        return True
    cur: Optional[str] = node_id
    for _ in range(256):
        pid = parent_id_of(roots, cur)
        if pid is None:
            return False
        if pid == ancestor_id:
            return True
        cur = pid
    return False


def plain_from_storage_content(content: str) -> str:
    from app.common.markdown_html import storage_html_to_plain

    return storage_html_to_plain(content)


def plain_to_storage_html(text: str) -> str:
    from app.common.markdown_html import markdown_to_storage_html

    return markdown_to_storage_html(text)


def summarize_tree(node: Dict[str, Any], *, max_depth: int = 3, depth: int = 0) -> List[Dict[str, Any]]:
    nt = str(node.get("node_type", "") or "")
    entry: Dict[str, Any] = {
        "id": str(node.get("id", "") or ""),
        "title": str(node.get("title", "") or "未命名"),
        "node_type": nt,
    }
    if nt == "file":
        plain = plain_from_storage_content(str(node.get("content", "") or ""))
        entry["chars"] = len(plain)
        entry["preview"] = plain[:120] + ("…" if len(plain) > 120 else "")
        return [entry]
    children = node.get("children") if isinstance(node.get("children"), list) else []
    if depth < max_depth and children:
        kids: List[Dict[str, Any]] = []
        for ch in sorted([c for c in children if isinstance(c, dict)], key=lambda x: str(x.get("title", "")).lower()):
            kids.extend(summarize_tree(ch, max_depth=max_depth, depth=depth + 1))
        entry["children"] = kids
    elif children:
        entry["child_count"] = len(children)
    return [entry]


def node_path_titles(roots: List[Dict[str, Any]], node_id: str) -> List[str]:
    titles: List[str] = []
    cur: Optional[str] = node_id
    for _ in range(256):
        if not cur:
            break
        node = find_node(roots, cur)
        if not node:
            break
        titles.append(str(node.get("title", "") or "未命名"))
        cur = parent_id_of(roots, cur)
    return list(reversed(titles))


def insert_folder_under(roots: List[Dict[str, Any]], parent_id: str, folder_node: Dict[str, Any]) -> bool:
    parent = find_node(roots, parent_id)
    if not parent or str(parent.get("node_type", "")) not in ("folder", "root"):
        return False
    ch = parent.setdefault("children", [])
    if not isinstance(ch, list):
        parent["children"] = []
        ch = parent["children"]
    ch.append(folder_node)
    return True


def insert_file_under_folder(roots: List[Dict[str, Any]], parent_id: str, file_node: Dict[str, Any]) -> bool:
    parent = find_node(roots, parent_id)
    if not parent or str(parent.get("node_type", "")) not in ("folder", "root"):
        return False
    ch = parent.setdefault("children", [])
    if not isinstance(ch, list):
        parent["children"] = []
        ch = parent["children"]
    ch.append(file_node)
    return True


def delete_from(roots: List[Dict[str, Any]], node_id: str) -> bool:
    def walk(nodes: List[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
        for n in nodes:
            if str(n.get("id", "")) == node_id:
                return nodes
            ch = n.get("children")
            if isinstance(ch, list):
                got = walk(ch)
                if got is not None:
                    return got
        return None

    pl = walk(roots)
    if pl is None:
        return False
    for i, n in enumerate(pl):
        if str(n.get("id", "")) == node_id:
            pl.pop(i)
            return True
    return False


def execute_notebook_tool(name: str, arguments: Dict[str, Any], ctx: Dict[str, Any], roots: List[Dict[str, Any]]) -> str:
    scope = str(ctx.get("scope_folder_id", "") or "").strip()

    def in_scope(node_id: str) -> bool:
        return bool(scope and node_id and is_descendant_or_self(roots, node_id, scope))

    def resolve_parent(parent_id: str) -> Tuple[Optional[str], Optional[str]]:
        pid = str(parent_id or scope or "").strip()
        if not pid:
            return None, "scope folder missing"
        if not in_scope(pid):
            return None, f"parent_id out of scope: {pid}"
        parent = find_node(roots, pid)
        if not parent:
            return None, f"parent not found: {pid}"
        if str(parent.get("node_type", "")) not in ("folder", "root"):
            return None, "parent must be a folder"
        return pid, None

    if name == "mcp_notebook_list":
        folder_id = str(arguments.get("folder_id") or scope or "").strip()
        if not folder_id:
            return json.dumps({"ok": False, "error": "no scope folder"}, ensure_ascii=False)
        if not in_scope(folder_id):
            return json.dumps({"ok": False, "error": f"folder out of scope: {folder_id}"}, ensure_ascii=False)
        folder = find_node(roots, folder_id)
        if not folder:
            return json.dumps({"ok": False, "error": "folder not found"}, ensure_ascii=False)
        max_depth = max(1, min(6, int(arguments.get("max_depth", 3) or 3)))
        return json.dumps(
            {
                "ok": True,
                "folder_id": folder_id,
                "path": " / ".join(node_path_titles(roots, folder_id)),
                "tree": summarize_tree(folder, max_depth=max_depth),
            },
            ensure_ascii=False,
        )

    if name == "mcp_notebook_create_folder":
        title = _arg_title(arguments)
        if not title:
            return json.dumps({"ok": False, "error": "title required"}, ensure_ascii=False)
        parent_id, err = resolve_parent(str(arguments.get("parent_id", "") or ""))
        if err:
            return json.dumps({"ok": False, "error": err}, ensure_ascii=False)
        folder_id = _new_folder_id()
        node = {"id": folder_id, "title": title[:80], "node_type": "folder", "children": []}
        if not insert_folder_under(roots, str(parent_id), node):
            return json.dumps({"ok": False, "error": "insert folder failed"}, ensure_ascii=False)
        return json.dumps(
            {"ok": True, "action": "create_folder", "folder_id": folder_id, "parent_id": parent_id, "title": title[:80]},
            ensure_ascii=False,
        )

    if name == "mcp_notebook_create_document":
        title = _arg_title(arguments)
        if not title:
            return json.dumps({"ok": False, "error": "title required"}, ensure_ascii=False)
        parent_id, err = resolve_parent(str(arguments.get("parent_id", "") or ""))
        if err:
            return json.dumps({"ok": False, "error": err}, ensure_ascii=False)
        content = str(arguments.get("content", "") or "")
        file_id = _new_file_id()
        html = plain_to_storage_html(content) if content else ""
        node = {"id": file_id, "title": title[:80], "node_type": "file", "content": html, "children": []}
        if not insert_file_under_folder(roots, str(parent_id), node):
            return json.dumps({"ok": False, "error": "insert document failed"}, ensure_ascii=False)
        return json.dumps(
            {
                "ok": True,
                "action": "create_document",
                "file_id": file_id,
                "parent_id": parent_id,
                "title": title[:80],
                "content": html,
            },
            ensure_ascii=False,
        )

    if name == "mcp_notebook_read":
        mode = str(arguments.get("mode", "plain") or "plain").strip().lower()
        node_id = str(arguments.get("node_id", "") or "").strip()
        chat_key = str(ctx.get("chat_key", "") or "")
        if node_id:
            if not in_scope(node_id):
                return json.dumps({"ok": False, "error": f"node out of scope: {node_id}"}, ensure_ascii=False)
            node = find_node(roots, node_id)
            if not node or str(node.get("node_type", "")) != "file":
                return json.dumps({"ok": False, "error": "document not found"}, ensure_ascii=False)
            raw = str(node.get("content", "") or "")
            content = raw if mode == "html" else plain_from_storage_content(raw)
            return json.dumps(
                {
                    "ok": True,
                    "node_id": node_id,
                    "chat_key": f"nb:{node_id}",
                    "title": str(node.get("title", "") or ""),
                    "mode": mode,
                    "content": content,
                },
                ensure_ascii=False,
            )
        if not chat_key:
            return json.dumps({"ok": False, "error": "no document open; pass node_id"}, ensure_ascii=False)
        if mode == "html":
            content = str(ctx.get("html", "") or "")
        else:
            content = str(ctx.get("plain_text", "") or "")
        return json.dumps(
            {"ok": True, "chat_key": chat_key, "title": str(ctx.get("title", "") or ""), "mode": mode, "content": content},
            ensure_ascii=False,
        )

    if name == "mcp_notebook_write_document":
        node_id = str(arguments.get("node_id", "") or "").strip()
        content = str(arguments.get("content", "") or "")
        write_mode = str(arguments.get("mode", "replace") or "replace").strip().lower()
        if not node_id:
            return json.dumps({"ok": False, "error": "node_id required"}, ensure_ascii=False)
        if not in_scope(node_id):
            return json.dumps({"ok": False, "error": f"node out of scope: {node_id}"}, ensure_ascii=False)
        node = find_node(roots, node_id)
        if not node or str(node.get("node_type", "")) != "file":
            return json.dumps({"ok": False, "error": "document not found"}, ensure_ascii=False)
        if write_mode == "append":
            old_plain = plain_from_storage_content(str(node.get("content", "") or ""))
            content = old_plain + ("\n" if old_plain and content else "") + content
        html = plain_to_storage_html(content)
        node["content"] = html
        return json.dumps(
            {
                "ok": True,
                "action": "write_document",
                "node_id": node_id,
                "content": html,
                "title": str(node.get("title", "") or ""),
            },
            ensure_ascii=False,
        )

    if name == "mcp_notebook_rename_node":
        node_id = str(arguments.get("node_id", "") or "").strip()
        title = str(arguments.get("title", "") or "").strip()
        if not node_id or not title:
            return json.dumps({"ok": False, "error": "node_id and title required"}, ensure_ascii=False)
        if node_id in PROTECTED_NODE_IDS:
            return json.dumps({"ok": False, "error": "cannot rename protected root folder"}, ensure_ascii=False)
        if not in_scope(node_id):
            return json.dumps({"ok": False, "error": f"node out of scope: {node_id}"}, ensure_ascii=False)
        node = find_node(roots, node_id)
        if not node:
            return json.dumps({"ok": False, "error": "node not found"}, ensure_ascii=False)
        node["title"] = title[:80]
        return json.dumps({"ok": True, "action": "rename_node", "node_id": node_id, "title": title[:80]}, ensure_ascii=False)

    if name == "mcp_notebook_delete_node":
        node_id = str(arguments.get("node_id", "") or "").strip()
        if not bool(arguments.get("confirm")):
            return json.dumps({"ok": False, "error": "confirm=true required"}, ensure_ascii=False)
        if node_id in PROTECTED_NODE_IDS or node_id == scope:
            return json.dumps({"ok": False, "error": "cannot delete this node"}, ensure_ascii=False)
        if not in_scope(node_id):
            return json.dumps({"ok": False, "error": f"node out of scope: {node_id}"}, ensure_ascii=False)
        if not delete_from(roots, node_id):
            return json.dumps({"ok": False, "error": "node not found"}, ensure_ascii=False)
        return json.dumps({"ok": True, "action": "delete_node", "node_id": node_id}, ensure_ascii=False)

    if name == "mcp_notebook_propose_edit":
        ctx_key = str(ctx.get("chat_key", "") or "")
        chat_key = str(arguments.get("chat_key", "") or ctx_key).strip()
        if not chat_key:
            return json.dumps(
                {"ok": False, "error": "no document open; use create_document or write_document"},
                ensure_ascii=False,
            )
        if ctx_key and chat_key != ctx_key:
            return json.dumps({"ok": False, "error": f"chat_key mismatch: {chat_key}"}, ensure_ascii=False)
        summary = str(arguments.get("summary", "") or "").strip()
        raw = arguments.get("replacements")
        if not summary or not isinstance(raw, list) or not raw:
            return json.dumps({"ok": False, "error": "summary and replacements required"}, ensure_ascii=False)
        plain = str(ctx.get("plain_text", "") or "")
        validated: List[Dict[str, str]] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            old_text = str(item.get("old_text", "") or "")
            new_text = str(item.get("new_text", "") or "")
            if old_text and old_text in plain:
                validated.append({"old_text": old_text, "new_text": new_text})
        if not validated:
            return json.dumps({"ok": False, "error": "no valid replacements"}, ensure_ascii=False)
        return json.dumps(
            {
                "ok": True,
                "action": "propose_edit",
                "chat_key": chat_key,
                "summary": summary,
                "replacements": validated,
            },
            ensure_ascii=False,
        )

    return json.dumps({"ok": False, "error": f"unknown notebook tool: {name}"}, ensure_ascii=False)


def parse_notebook_action(result: str) -> Optional[Dict[str, Any]]:
    try:
        payload = json.loads(result)
    except Exception:
        return None
    if not isinstance(payload, dict) or not payload.get("ok"):
        return None
    action = str(payload.get("action", "") or "").strip()
    if action == "propose_edit":
        return {
            "action": "propose_edit",
            "chat_key": str(payload.get("chat_key", "") or ""),
            "summary": str(payload.get("summary", "") or ""),
            "replacements": payload.get("replacements") or [],
        }
    if action in ("create_folder", "create_document", "write_document", "rename_node", "delete_node"):
        return dict(payload)
    return None


def roots_from_context(ctx: Dict[str, Any], fallback_roots: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    wr = ctx.get("workspace_roots")
    if isinstance(wr, list) and wr:
        return deepcopy(wr)
    return deepcopy(fallback_roots)
