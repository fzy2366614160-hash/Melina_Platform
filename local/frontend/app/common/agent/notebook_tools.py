"""记录本 Agent 工具：文稿读写 + 文件夹级工作区操控。"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from app.apps.notebook import model as nbm
from app.common.agent.notebook_tool_prompt import (
    SCHEMA_CONTENT,
    SCHEMA_NODE_ID,
    SCHEMA_PARENT_ID,
    SCHEMA_TITLE_DOC,
    SCHEMA_TITLE_FOLDER,
)


def apply_notebook_action_to_roots(roots: List[Dict[str, Any]], action: Dict[str, Any]) -> bool:
    """将 create/write/rename/delete 结果就地写入 workspace_roots（本地多轮 tool 用）。"""
    if not isinstance(action, dict) or not action.get("ok"):
        return False
    kind = str(action.get("action", "") or "")
    if kind == "create_folder":
        parent_id = str(action.get("parent_id", "") or "")
        folder_id = str(action.get("folder_id", "") or "")
        title = str(action.get("title", "") or "未命名")
        if parent_id and folder_id:
            node = {"id": folder_id, "title": title, "node_type": "folder", "children": []}
            return nbm.insert_folder_under(roots, parent_id, node)
    if kind == "create_document":
        parent_id = str(action.get("parent_id", "") or "")
        file_id = str(action.get("file_id", "") or "")
        title = str(action.get("title", "") or "未命名")
        content = str(action.get("content", "") or "")
        if parent_id and file_id:
            node = {"id": file_id, "title": title, "node_type": "file", "content": content, "children": []}
            return nbm.insert_file_under_folder(roots, parent_id, node)
    if kind == "write_document":
        node_id = str(action.get("node_id", "") or "")
        content = str(action.get("content", "") or "")
        node = nbm.find_node(roots, node_id)
        if node is not None and str(node.get("node_type", "")) == "file":
            node["content"] = content
            return True
    if kind == "rename_node":
        node_id = str(action.get("node_id", "") or "")
        title = str(action.get("title", "") or "")
        node = nbm.find_node(roots, node_id)
        if node is not None:
            node["title"] = title
            return True
    if kind == "delete_node":
        node_id = str(action.get("node_id", "") or "")
        return nbm.delete_from(roots, node_id)
    return False


def mcp_notebook_tool_definitions() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "mcp_notebook_list",
                "description": "列出当前作用域文件夹下的目录结构（含子文件夹与文档摘要）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "folder_id": {
                            "type": "string",
                            "description": "目标文件夹 id，默认当前作用域文件夹",
                        },
                        "max_depth": {"type": "integer", "default": 3},
                    },
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_notebook_create_folder",
                "description": "在作用域内新建子文件夹。必填参数名为 title（不要用 name）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string", "description": SCHEMA_TITLE_FOLDER},
                        "parent_id": {
                            "type": "string",
                            "description": SCHEMA_PARENT_ID,
                        },
                    },
                    "required": ["title"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_notebook_create_document",
                "description": "在作用域内新建文档并写入初始正文。批量建库时连续调用，每次 title+content。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string", "description": SCHEMA_TITLE_DOC},
                        "content": {"type": "string", "description": SCHEMA_CONTENT},
                        "parent_id": {
                            "type": "string",
                            "description": SCHEMA_PARENT_ID,
                        },
                    },
                    "required": ["title", "content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_notebook_read",
                "description": "读取文档正文。未传 node_id 时读当前打开的文稿；传 node_id 可读作用域内任意文档。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "node_id": {"type": "string", "description": "文档节点 id（nbf_*）"},
                        "mode": {"type": "string", "enum": ["plain", "html"], "default": "plain"},
                    },
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_notebook_write_document",
                "description": "写入/覆盖作用域内已有文档正文（用于批量建库或改稿；新建文档请优先 create_document）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "node_id": {"type": "string"},
                        "content": {"type": "string"},
                        "mode": {
                            "type": "string",
                            "enum": ["replace", "append"],
                            "default": "replace",
                        },
                    },
                    "required": ["node_id", "content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_notebook_rename_node",
                "description": "重命名作用域内的文件夹或文档。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "node_id": {"type": "string"},
                        "title": {"type": "string"},
                    },
                    "required": ["node_id", "title"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_notebook_delete_node",
                "description": "删除作用域内的文件夹或文档（须 confirm=true）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "node_id": {"type": "string"},
                        "confirm": {"type": "boolean", "default": False},
                    },
                    "required": ["node_id", "confirm"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_notebook_propose_edit",
                "description": "提议修改当前打开的文稿（生成 diff 预览，用户 Accept 后才写入编辑器）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "chat_key": {"type": "string"},
                        "summary": {"type": "string"},
                        "replacements": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "old_text": {"type": "string"},
                                    "new_text": {"type": "string"},
                                },
                                "required": ["old_text", "new_text"],
                            },
                        },
                    },
                    "required": ["summary", "replacements"],
                },
            },
        },
    ]


def _arg_title(arguments: Dict[str, Any]) -> str:
    return str(arguments.get("title") or arguments.get("name") or "").strip()


def _ctx_roots(ctx: Dict[str, Any]) -> List[Dict[str, Any]]:
    roots = ctx.get("workspace_roots")
    if isinstance(roots, list):
        return roots
    return []


def _scope_folder_id(ctx: Dict[str, Any]) -> str:
    return str(ctx.get("scope_folder_id", "") or "").strip()


def _in_scope(ctx: Dict[str, Any], node_id: str) -> bool:
    scope = _scope_folder_id(ctx)
    roots = _ctx_roots(ctx)
    if not scope or not node_id:
        return False
    return nbm.is_descendant_or_self(roots, node_id, scope)


def _resolve_parent_id(ctx: Dict[str, Any], parent_id: str) -> Tuple[Optional[str], Optional[str]]:
    scope = _scope_folder_id(ctx)
    pid = str(parent_id or scope or "").strip()
    if not pid:
        return None, "scope folder missing"
    roots = _ctx_roots(ctx)
    if not _in_scope(ctx, pid):
        return None, f"parent_id out of scope: {pid}"
    parent = nbm.find_node(roots, pid)
    if not parent:
        return None, f"parent not found: {pid}"
    if str(parent.get("node_type", "")) not in ("folder", "root"):
        return None, "parent must be a folder"
    return pid, None


def _read_node_content(ctx: Dict[str, Any], node_id: str, mode: str) -> Optional[str]:
    roots = _ctx_roots(ctx)
    node = nbm.find_node(roots, node_id)
    if not node or str(node.get("node_type", "")) != "file":
        return None
    raw = str(node.get("content", "") or "")
    if mode == "html":
        return raw
    return nbm.plain_from_storage_content(raw)


def execute_mcp_notebook_tool(
    name: str,
    arguments: Dict[str, Any],
    document_context: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    ctx = dict(document_context or {})
    scope = _scope_folder_id(ctx)
    roots = _ctx_roots(ctx)

    if name == "mcp_notebook_list":
        folder_id = str(arguments.get("folder_id") or scope or "").strip()
        if not folder_id:
            return json.dumps({"ok": False, "error": "no scope folder"}, ensure_ascii=False)
        if not _in_scope(ctx, folder_id):
            return json.dumps({"ok": False, "error": f"folder out of scope: {folder_id}"}, ensure_ascii=False)
        folder = nbm.find_node(roots, folder_id)
        if not folder:
            return json.dumps({"ok": False, "error": "folder not found"}, ensure_ascii=False)
        max_depth = max(1, min(6, int(arguments.get("max_depth", 3) or 3)))
        tree = nbm.summarize_tree(folder, max_depth=max_depth)
        path = " / ".join(nbm.node_path_titles(roots, folder_id))
        return json.dumps(
            {
                "ok": True,
                "folder_id": folder_id,
                "path": path,
                "tree": tree,
            },
            ensure_ascii=False,
        )

    if name == "mcp_notebook_create_folder":
        title = _arg_title(arguments)
        if not title:
            return json.dumps({"ok": False, "error": "title required"}, ensure_ascii=False)
        parent_id, err = _resolve_parent_id(ctx, str(arguments.get("parent_id", "") or ""))
        if err:
            return json.dumps({"ok": False, "error": err}, ensure_ascii=False)
        folder_id = nbm.new_folder_id()
        return json.dumps(
            {
                "ok": True,
                "action": "create_folder",
                "folder_id": folder_id,
                "parent_id": parent_id,
                "title": title[:80],
            },
            ensure_ascii=False,
        )

    if name == "mcp_notebook_create_document":
        title = _arg_title(arguments)
        if not title:
            return json.dumps({"ok": False, "error": "title required"}, ensure_ascii=False)
        parent_id, err = _resolve_parent_id(ctx, str(arguments.get("parent_id", "") or ""))
        if err:
            return json.dumps({"ok": False, "error": err}, ensure_ascii=False)
        content = str(arguments.get("content", "") or "")
        file_id = nbm.new_file_id()
        html = nbm.plain_to_storage_html(content) if content else ""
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
            if not _in_scope(ctx, node_id):
                return json.dumps({"ok": False, "error": f"node out of scope: {node_id}"}, ensure_ascii=False)
            node = nbm.find_node(roots, node_id)
            if not node or str(node.get("node_type", "")) != "file":
                return json.dumps({"ok": False, "error": "document not found"}, ensure_ascii=False)
            content = _read_node_content(ctx, node_id, mode) or ""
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
            return json.dumps({"ok": False, "error": "no document open; pass node_id or open a document"}, ensure_ascii=False)
        content = str(ctx.get("html" if mode == "html" else "plain_text", "") or "")
        return json.dumps(
            {
                "ok": True,
                "chat_key": chat_key,
                "title": str(ctx.get("title", "") or ""),
                "mode": mode,
                "content": content,
            },
            ensure_ascii=False,
        )

    if name == "mcp_notebook_write_document":
        node_id = str(arguments.get("node_id", "") or "").strip()
        content = str(arguments.get("content", "") or "")
        write_mode = str(arguments.get("mode", "replace") or "replace").strip().lower()
        if not node_id:
            return json.dumps({"ok": False, "error": "node_id required"}, ensure_ascii=False)
        if not _in_scope(ctx, node_id):
            return json.dumps({"ok": False, "error": f"node out of scope: {node_id}"}, ensure_ascii=False)
        node = nbm.find_node(roots, node_id)
        if not node or str(node.get("node_type", "")) != "file":
            return json.dumps({"ok": False, "error": "document not found"}, ensure_ascii=False)
        if write_mode == "append":
            old_plain = nbm.plain_from_storage_content(str(node.get("content", "") or ""))
            content = old_plain + ("\n" if old_plain and content else "") + content
        html = nbm.plain_to_storage_html(content)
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
        if node_id in nbm.PROTECTED_NODE_IDS:
            return json.dumps({"ok": False, "error": "cannot rename protected root folder"}, ensure_ascii=False)
        if not _in_scope(ctx, node_id):
            return json.dumps({"ok": False, "error": f"node out of scope: {node_id}"}, ensure_ascii=False)
        node = nbm.find_node(roots, node_id)
        if not node:
            return json.dumps({"ok": False, "error": "node not found"}, ensure_ascii=False)
        return json.dumps(
            {"ok": True, "action": "rename_node", "node_id": node_id, "title": title[:80]},
            ensure_ascii=False,
        )

    if name == "mcp_notebook_delete_node":
        node_id = str(arguments.get("node_id", "") or "").strip()
        confirm = bool(arguments.get("confirm"))
        if not confirm:
            return json.dumps({"ok": False, "error": "confirm=true required"}, ensure_ascii=False)
        if not node_id:
            return json.dumps({"ok": False, "error": "node_id required"}, ensure_ascii=False)
        if node_id in nbm.PROTECTED_NODE_IDS:
            return json.dumps({"ok": False, "error": "cannot delete protected root folder"}, ensure_ascii=False)
        if not _in_scope(ctx, node_id):
            return json.dumps({"ok": False, "error": f"node out of scope: {node_id}"}, ensure_ascii=False)
        if scope == node_id:
            return json.dumps({"ok": False, "error": "cannot delete current scope folder"}, ensure_ascii=False)
        node = nbm.find_node(roots, node_id)
        if not node:
            return json.dumps({"ok": False, "error": "node not found"}, ensure_ascii=False)
        return json.dumps({"ok": True, "action": "delete_node", "node_id": node_id}, ensure_ascii=False)

    if name == "mcp_notebook_propose_edit":
        ctx_key = str(ctx.get("chat_key", "") or "")
        chat_key = str(arguments.get("chat_key", "") or ctx_key).strip()
        if not chat_key:
            return json.dumps(
                {"ok": False, "error": "no document open; use create_document or write_document for new content"},
                ensure_ascii=False,
            )
        if ctx_key and chat_key != ctx_key:
            return json.dumps({"ok": False, "error": f"chat_key mismatch: {chat_key}"}, ensure_ascii=False)
        summary = str(arguments.get("summary", "") or "").strip()
        if not summary:
            return json.dumps({"ok": False, "error": "summary required"}, ensure_ascii=False)
        raw = arguments.get("replacements")
        if not isinstance(raw, list) or not raw:
            return json.dumps({"ok": False, "error": "replacements required"}, ensure_ascii=False)
        plain = str(ctx.get("plain_text", "") or "")
        validated: List[Dict[str, str]] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            old_text = str(item.get("old_text", "") or "")
            new_text = str(item.get("new_text", "") or "")
            if not old_text:
                continue
            if old_text not in plain:
                preview = old_text[:60] + ("…" if len(old_text) > 60 else "")
                return json.dumps(
                    {"ok": False, "error": f"old_text not found in document: {preview}"},
                    ensure_ascii=False,
                )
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
    return None


def parse_notebook_action_from_tool_result(name: str, result: str) -> Optional[Dict[str, Any]]:
    if not name.startswith("mcp_notebook"):
        return None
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
    if action in (
        "create_folder",
        "create_document",
        "write_document",
        "rename_node",
        "delete_node",
    ):
        return dict(payload)
    return None


# 向后兼容
parse_document_action_from_tool_result = parse_notebook_action_from_tool_result
