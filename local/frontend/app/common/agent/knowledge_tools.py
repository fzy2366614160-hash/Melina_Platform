"""知识库嵌入式工具：检索与编辑（本机 JsonStorage / 后端同步视配置而定）。"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.apps.notebook.model import plain_from_storage_content, plain_to_storage_html
from app.common.storage import JsonStorage


def _new_kb_id(prefix: str = "know") -> str:
    return f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"


def _walk_nodes(nodes: List[Dict[str, Any]], path_titles: List[str]) -> List[Tuple[List[str], Dict[str, Any]]]:
    out: List[Tuple[List[str], Dict[str, Any]]] = []
    for n in nodes:
        if not isinstance(n, dict):
            continue
        title = str(n.get("title", "") or "")
        here = path_titles + [title]
        out.append((here, n))
        ch = n.get("children")
        if isinstance(ch, list) and ch:
            out.extend(_walk_nodes(ch, here))
    return out


def _find_nodes_by_title_subtree(roots: List[Dict[str, Any]], title_sub: str) -> List[Dict[str, Any]]:
    sub = str(title_sub or "").strip().lower()
    if not sub:
        return []
    hits: List[Dict[str, Any]] = []
    for path, node in _walk_nodes(roots, []):
        if sub in str(node.get("title", "")).lower():
            hits.append({"path_titles": path, "node": node})
    return hits


def _find_by_id(roots: List[Dict[str, Any]], node_id: str) -> Optional[Dict[str, Any]]:
    tid = str(node_id or "").strip()
    if not tid:
        return None
    for _, node in _walk_nodes(roots, []):
        if str(node.get("id", "")) == tid:
            return node
    return None


class KnowledgeMcpRuntime:
    def __init__(self, project_root: str) -> None:
        self._storage = JsonStorage(project_root)

    def _tree(self) -> Dict[str, Any]:
        return dict(self._storage.load_knowledge_tree())

    def _save(self, data: Dict[str, Any]) -> None:
        self._storage.save_knowledge_tree(data)

    def _ensure_single_root(self, data: Dict[str, Any]) -> Dict[str, Any]:
        roots = data.get("roots")
        if not isinstance(roots, list):
            roots = []
            data["roots"] = roots
        kb_root = next(
            (
                n
                for n in roots
                if isinstance(n, dict) and str(n.get("type", "")) == "node" and str(n.get("title", "")) == "知识库"
            ),
            None,
        )
        if not isinstance(kb_root, dict):
            kb_root = {"id": _new_kb_id("root"), "type": "node", "title": "知识库", "children": []}
            roots.insert(0, kb_root)
        extra_roots = [n for n in roots if isinstance(n, dict) and str(n.get("id", "")) != str(kb_root.get("id", ""))]
        if extra_roots:
            ch = kb_root.setdefault("children", [])
            if not isinstance(ch, list):
                kb_root["children"] = []
                ch = kb_root["children"]
            ch.extend(extra_roots)
            data["roots"] = [kb_root]
        return kb_root

    def search(self, args: Dict[str, Any]) -> Dict[str, Any]:
        q = str(args.get("query", "") or "").strip().lower()
        if not q:
            return {"ok": False, "error": "query is required"}
        roots = self._tree().get("roots")
        if not isinstance(roots, list):
            roots = []
        hits: List[Dict[str, Any]] = []
        for path, node in _walk_nodes(roots, []):
            title = str(node.get("title", ""))
            content = str(node.get("content", ""))
            blob = (title + "\n" + content).lower()
            if q not in blob:
                continue
            prev = plain_text_preview(content, 400)
            hits.append(
                {
                    "id": node.get("id", ""),
                    "type": node.get("type", ""),
                    "title": title,
                    "path": " / ".join(path),
                    "content_preview": prev,
                }
            )
        return {"ok": True, "count": len(hits), "items": hits[:40]}

    def update_article(self, args: Dict[str, Any]) -> Dict[str, Any]:
        title_match = str(args.get("title_match", "") or "").strip()
        doc_id = str(args.get("doc_id", "") or "").strip()
        append_md = str(args.get("append_markdown", "") or "")
        use_replace = "replace_content" in args and args.get("replace_content") is not None
        replace_full = str(args.get("replace_content", "") or "") if use_replace else None
        if not title_match and not doc_id:
            return {"ok": False, "error": "title_match or doc_id is required"}
        if not use_replace and not append_md:
            return {"ok": False, "error": "append_markdown or replace_content is required"}
        data = self._tree()
        roots = data.get("roots")
        if not isinstance(roots, list):
            return {"ok": False, "error": "invalid knowledge tree"}
        node: Optional[Dict[str, Any]] = None
        if doc_id:
            node = _find_by_id(roots, doc_id)
        if node is None and title_match:
            cands = _find_nodes_by_title_subtree(roots, title_match)
            cards = [h for h in cands if str(h["node"].get("type")) == "card"]
            if len(cards) != 1:
                return {
                    "ok": False,
                    "error": "ambiguous or missing title_match",
                    "candidates": [str(h["node"].get("title", "")) for h in cards[:15]],
                }
            node = cards[0]["node"]
        if node is None or str(node.get("type")) != "card":
            return {"ok": False, "error": "target article not found or not a card"}
        old = str(node.get("content", "") or "")
        if use_replace:
            new_content = plain_to_storage_html(replace_full) if replace_full else ""
        else:
            old_plain = plain_from_storage_content(old)
            sep = "\n\n---\n\n"
            merged = (old_plain + sep + append_md) if old_plain.strip() else append_md
            new_content = plain_to_storage_html(merged)
        node["content"] = new_content
        self._save(data)
        return {"ok": True, "id": node.get("id", ""), "title": node.get("title", ""), "via": "local"}

    def create_menu_node(self, args: Dict[str, Any]) -> Dict[str, Any]:
        title = str(args.get("title", "") or "").strip()
        if not title:
            return {"ok": False, "error": "title is required"}
        parent_id = str(args.get("parent_id", "") or "").strip()
        data = self._tree()
        roots = data.get("roots")
        if not isinstance(roots, list):
            roots = []
            data["roots"] = roots
        kb_root = self._ensure_single_root(data)
        new_node: Dict[str, Any] = {
            "id": _new_kb_id(),
            "type": "node",
            "title": title,
            "children": [],
        }
        if not parent_id:
            ch = kb_root.setdefault("children", [])
            if not isinstance(ch, list):
                kb_root["children"] = []
                ch = kb_root["children"]
            ch.append(new_node)
        else:
            parent = _find_by_id(roots, parent_id)
            if parent is None:
                return {"ok": False, "error": "parent_id not found"}
            ch = parent.setdefault("children", [])
            if not isinstance(ch, list):
                parent["children"] = []
                ch = parent["children"]
            ch.append(new_node)
        self._save(data)
        return {"ok": True, "node": new_node}

    def create_article(self, args: Dict[str, Any]) -> Dict[str, Any]:
        title = str(args.get("title", "") or "").strip()
        if not title:
            return {"ok": False, "error": "title is required"}
        content = plain_to_storage_html(str(args.get("content", "") or "")) if str(args.get("content", "") or "").strip() else ""
        parent_id = str(args.get("parent_id", "") or "").strip()
        data = self._tree()
        roots = data.get("roots")
        if not isinstance(roots, list):
            return {"ok": False, "error": "invalid knowledge tree"}
        kb_root = self._ensure_single_root(data)
        card: Dict[str, Any] = {
            "id": _new_kb_id(),
            "type": "card",
            "title": title,
            "content": content,
            "children": [],
        }
        if not parent_id:
            ch = kb_root.setdefault("children", [])
            if not isinstance(ch, list):
                kb_root["children"] = []
                ch = kb_root["children"]
            ch.append(card)
        else:
            parent = _find_by_id(roots, parent_id)
            if parent is None:
                return {"ok": False, "error": "parent_id not found"}
            ch = parent.setdefault("children", [])
            if not isinstance(ch, list):
                parent["children"] = []
                ch = parent["children"]
            ch.append(card)
        self._save(data)
        return {"ok": True, "article": card}

    def seed_esp32_tree(self, args: Dict[str, Any]) -> Dict[str, Any]:
        top_title = str(args.get("top_menu_title", "嵌入式") or "嵌入式").strip() or "嵌入式"
        board_title = str(args.get("board_title", "ESP32") or "ESP32").strip() or "ESP32"
        articles = args.get("article_titles")
        if not isinstance(articles, list) or not articles:
            articles = [
                "GPIO",
                "时钟系统",
                "中断",
                "串行通信 UART",
                "I2C",
                "SPI",
                "PWM 与定时器",
                "ADC",
                "低功耗与睡眠",
                "FreeRTOS 要点",
                "Wi-Fi",
                "蓝牙 BLE",
                "OTA 升级",
            ]
        data = self._tree()
        roots = data.get("roots")
        if not isinstance(roots, list):
            roots = []
            data["roots"] = roots
        kb_root = self._ensure_single_root(data)

        def _ensure_child(parent: Dict[str, Any], title: str, as_card: bool) -> Dict[str, Any]:
            ch = parent.setdefault("children", [])
            if not isinstance(ch, list):
                parent["children"] = []
                ch = parent["children"]
            for c in ch:
                if isinstance(c, dict) and str(c.get("title", "")).strip() == title:
                    return c
            new_n: Dict[str, Any] = {
                "id": _new_kb_id(),
                "type": "card" if as_card else "node",
                "title": title,
                "children": [] if not as_card else [],
            }
            if as_card:
                new_n["content"] = f"# {title}\n\n（ESP32 知识笔记骨架，可在此补充要点与示例代码。）\n"
            ch.append(new_n)
            return new_n

        top_children = kb_root.get("children")
        if not isinstance(top_children, list):
            kb_root["children"] = []
            top_children = kb_root["children"]
        hits_top = [
            r
            for r in top_children
            if isinstance(r, dict)
            and r.get("type") == "node"
            and top_title.lower() in str(r.get("title", "")).lower()
        ]
        if hits_top:
            top = hits_top[0]
        else:
            top = {"id": _new_kb_id(), "type": "node", "title": top_title, "children": []}
            top_children.append(top)
        board = None
        ch_top = top.get("children") if isinstance(top.get("children"), list) else []
        for c in ch_top:
            if (
                isinstance(c, dict)
                and c.get("type") == "node"
                and board_title.lower() in str(c.get("title", "")).lower()
            ):
                board = c
                break
        if board is None:
            board = _ensure_child(top, board_title, as_card=False)
        created: List[str] = []
        for t in articles:
            tt = str(t).strip()
            if not tt:
                continue
            _ensure_child(board, tt, as_card=True)
            created.append(tt)
        self._save(data)
        return {"ok": True, "top_id": top.get("id"), "board_id": board.get("id"), "articles": created}


def plain_text_preview(content: str, max_len: int) -> str:
    if not content:
        return ""
    raw = str(content)
    if "<" in raw and ">" in raw:
        raw = re.sub(r"<[^>]+>", " ", raw)
    raw = " ".join(raw.split())
    return raw[:max_len] + ("..." if len(raw) > max_len else "")


def mcp_kb_tool_definitions() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "mcp_kb_search",
                "description": "在知识库全文（标题+正文）中做子串检索，返回路径与摘要。",
                "parameters": {
                    "type": "object",
                    "properties": {"query": {"type": "string", "description": "关键词或短语"}},
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_kb_update_article",
                "description": "按 doc_id 或 title_match（唯一）更新知识卡片：追加 Markdown 或整篇替换正文。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "doc_id": {"type": "string"},
                        "title_match": {"type": "string", "description": "标题包含该子串且唯一匹配时才可更新"},
                        "append_markdown": {"type": "string", "description": "追加到文末"},
                        "replace_content": {
                            "type": "string",
                            "description": "非空则整篇替换为该字符串；与 append 二选一或优先 replace",
                        },
                    },
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_kb_create_menu_node",
                "description": "新建知识库目录节点（type=node）。parent_id 为空则挂到根。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "parent_id": {"type": "string", "description": "父节点 id，可空"},
                    },
                    "required": ["title"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_kb_create_article",
                "description": "在指定父节点下新建知识卡片（文章）；parent_id 可空则挂到知识库第一个根节点下。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "parent_id": {"type": "string"},
                        "content": {"type": "string", "description": "Markdown 或纯文本，可空"},
                    },
                    "required": ["title"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_kb_seed_esp32_tree",
                "description": "确保存在「嵌入式」顶级菜单与「ESP32」子菜单，并在其下创建多篇 ESP32 主题卡片（若已存在同名则跳过）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "top_menu_title": {"type": "string", "default": "嵌入式"},
                        "board_title": {"type": "string", "default": "ESP32"},
                        "article_titles": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "自定义子主题列表；不传则用默认 GPIO/时钟/中断等",
                        },
                    },
                    "required": [],
                },
            },
        },
    ]


def execute_mcp_kb_tool(name: str, arguments: Dict[str, Any], runtime: Optional[KnowledgeMcpRuntime]) -> Optional[str]:
    if runtime is None:
        return None
    args = arguments or {}
    if name == "mcp_kb_search":
        payload = runtime.search(args)
    elif name == "mcp_kb_update_article":
        payload = runtime.update_article(args)
    elif name == "mcp_kb_create_menu_node":
        payload = runtime.create_menu_node(args)
    elif name == "mcp_kb_create_article":
        payload = runtime.create_article(args)
    elif name == "mcp_kb_seed_esp32_tree":
        payload = runtime.seed_esp32_tree(args)
    else:
        return None
    try:
        return json.dumps(payload, ensure_ascii=False)
    except TypeError:
        return json.dumps({"ok": False, "error": "serialization failed"}, ensure_ascii=False)
