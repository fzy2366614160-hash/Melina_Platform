"""记录本工作区树：共享常量与查找/插入，供记事本界面与草稿纸「另存为文稿」复用。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

NB_WENGao = "nb_wengao"
NB_KNOWLEDGE = "nb_knowledge"
NB_ROOT_MEMO = "nb_root_memo"
NB_ENGLISH = "nb_english"
NB_ENGLISH_WORDS = "nb_english_words"
NB_ENGLISH_PHRASES = "nb_english_phrases"
NB_ENGLISH_NOTES = "nb_english_notes"
PROTECTED_NODE_IDS = frozenset({
    NB_WENGao,
    NB_KNOWLEDGE,
    NB_ROOT_MEMO,
    NB_ENGLISH,
    NB_ENGLISH_WORDS,
    NB_ENGLISH_PHRASES,
    NB_ENGLISH_NOTES,
})


def _english_root() -> Dict[str, Any]:
    return {
        "id": NB_ENGLISH,
        "title": "英语文档",
        "node_type": "folder",
        "children": [
            {"id": NB_ENGLISH_WORDS, "title": "单词卡", "node_type": "folder", "children": []},
            {"id": NB_ENGLISH_PHRASES, "title": "短语卡", "node_type": "folder", "children": []},
            {"id": NB_ENGLISH_NOTES, "title": "知识区", "node_type": "folder", "children": []},
        ],
    }


def default_notebook_roots() -> List[Dict[str, Any]]:
    return [
        {"id": NB_WENGao, "title": "文稿", "node_type": "folder", "children": []},
        {"id": NB_KNOWLEDGE, "title": "知识库", "node_type": "folder", "children": []},
        {"id": NB_ROOT_MEMO, "title": "备忘录", "node_type": "folder", "children": []},
        _english_root(),
    ]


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


def parent_list(roots: List[Dict[str, Any]], node_id: str) -> Optional[List[Dict[str, Any]]]:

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

    return walk(roots)


def delete_from(roots: List[Dict[str, Any]], node_id: str) -> bool:
    pl = parent_list(roots, node_id)
    if pl is None:
        return False
    for i, n in enumerate(pl):
        if str(n.get("id", "")) == node_id:
            pl.pop(i)
            return True
    return False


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


def parent_id_of(roots: List[Dict[str, Any]], node_id: str) -> Optional[str]:
    for top in roots:
        tid = str(top.get("id", ""))
        if tid == node_id:
            return None
        got = walk_parent_of(top.get("children") or [], tid, node_id)
        if got is not None:
            return got
    return None


def is_under_wengao(roots: List[Dict[str, Any]], node_id: str) -> bool:
    cur: Optional[str] = node_id
    for _ in range(128):
        if cur == NB_WENGao:
            return True
        if cur is None:
            return False
        cur = parent_id_of(roots, cur)
    return False


def is_under_knowledge(roots: List[Dict[str, Any]], node_id: str) -> bool:
    cur: Optional[str] = node_id
    for _ in range(128):
        if cur == NB_KNOWLEDGE:
            return True
        if cur is None:
            return False
        cur = parent_id_of(roots, cur)
    return False


def is_under_memo(roots: List[Dict[str, Any]], node_id: str) -> bool:
    cur: Optional[str] = node_id
    for _ in range(128):
        if cur == NB_ROOT_MEMO:
            return True
        if cur is None:
            return False
        cur = parent_id_of(roots, cur)
    return False


def is_under_english(roots: List[Dict[str, Any]], node_id: str) -> bool:
    cur: Optional[str] = node_id
    for _ in range(128):
        if cur == NB_ENGLISH:
            return True
        if cur is None:
            return False
        cur = parent_id_of(roots, cur)
    return False


def insert_file_under_target(roots: List[Dict[str, Any]], target_id: str, file_node: Dict[str, Any]) -> bool:
    """选中文件夹则插入其 children；选中文件则插入为该文件父节点的 children（同级）。"""
    target = find_node(roots, target_id)
    if not target:
        return False
    nt = str(target.get("node_type", ""))
    if nt == "file":
        pid = parent_id_of(roots, target_id)
        if pid is None:
            return False
        parent = find_node(roots, pid)
        if not parent:
            return False
        ch = parent.setdefault("children", [])
        if not isinstance(ch, list):
            parent["children"] = []
            ch = parent["children"]
        ch.append(file_node)
        return True
    if nt in ("folder", "root"):
        ch = target.setdefault("children", [])
        if not isinstance(ch, list):
            target["children"] = []
            ch = target["children"]
        ch.append(file_node)
        return True
    return False


def migrate_workspace_flatten(ws: Dict[str, Any]) -> bool:
    """旧版「文档」根下挂「文稿」→ 扁平为「文稿」「备忘录」两个顶级节点。有变更返回 True。"""
    roots = ws.get("roots")
    if not isinstance(roots, list):
        return False
    if not any(isinstance(r, dict) and r.get("id") == "nb_root_doc" for r in roots):
        return False
    doc_root = next((r for r in roots if isinstance(r, dict) and r.get("id") == "nb_root_doc"), None)
    if not doc_root:
        return False
    inner = doc_root.get("children") or []
    wengao = next((c for c in inner if isinstance(c, dict) and c.get("id") == NB_WENGao), None)
    if wengao is None:
        wengao = {"id": NB_WENGao, "title": "文稿", "node_type": "folder", "children": []}
    memo = next((r for r in roots if isinstance(r, dict) and r.get("id") == NB_ROOT_MEMO), None)
    if memo is None:
        memo = {"id": NB_ROOT_MEMO, "title": "备忘录", "node_type": "folder", "children": []}
    kb = next((r for r in roots if isinstance(r, dict) and r.get("id") == NB_KNOWLEDGE), None)
    if kb is None:
        kb = {"id": NB_KNOWLEDGE, "title": "知识库", "node_type": "folder", "children": []}
    ws["roots"] = [wengao, kb, memo]
    return True


def _sort_nodes_by_title(nodes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(
        [n for n in nodes if isinstance(n, dict)],
        key=lambda x: str(x.get("title", "")).strip().lower(),
    )


def _convert_knowledge_node(kn: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    t = str(kn.get("type") or kn.get("node_type") or "")
    if t == "card":
        return {
            "id": str(kn.get("id", "")),
            "title": str(kn.get("title", "未命名")),
            "node_type": "file",
            "content": str(kn.get("content", "") or ""),
            "children": [],
        }
    if t in ("node", "folder", "root"):
        kids: List[Dict[str, Any]] = []
        for c in kn.get("children") or []:
            if isinstance(c, dict):
                conv = _convert_knowledge_node(c)
                if conv:
                    kids.append(conv)
        return {
            "id": str(kn.get("id", "")),
            "title": str(kn.get("title", "未命名")),
            "node_type": "folder",
            "children": _sort_nodes_by_title(kids),
        }
    return None


def ensure_knowledge_root(ws: Dict[str, Any]) -> bool:
    """确保存在「知识库」顶层节点（文稿与备忘录之间）。返回是否有结构变更。"""
    roots = ws.get("roots")
    if not isinstance(roots, list):
        ws["roots"] = default_notebook_roots()
        return True
    wengao = next((r for r in roots if isinstance(r, dict) and r.get("id") == NB_WENGao), None)
    memo = next((r for r in roots if isinstance(r, dict) and r.get("id") == NB_ROOT_MEMO), None)
    kb = next((r for r in roots if isinstance(r, dict) and r.get("id") == NB_KNOWLEDGE), None)
    if wengao is None:
        wengao = {"id": NB_WENGao, "title": "文稿", "node_type": "folder", "children": []}
    if kb is None:
        kb = {"id": NB_KNOWLEDGE, "title": "知识库", "node_type": "folder", "children": []}
    if memo is None:
        memo = {"id": NB_ROOT_MEMO, "title": "备忘录", "node_type": "folder", "children": []}
    english = next((r for r in roots if isinstance(r, dict) and r.get("id") == NB_ENGLISH), None)
    if english is None:
        english = _english_root()
    changed_children = _ensure_english_folders(english)
    ordered = [wengao, kb, memo, english]
    extras = [r for r in roots if isinstance(r, dict) and r.get("id") not in PROTECTED_NODE_IDS]
    if roots != ordered + extras or changed_children:
        ws["roots"] = ordered + extras
        return True
    return False


def _ensure_english_folders(english: Dict[str, Any]) -> bool:
    children = english.setdefault("children", [])
    if not isinstance(children, list):
        english["children"] = []
        children = english["children"]
    have = {str(c.get("id")) for c in children if isinstance(c, dict)}
    changed = False
    for spec in _english_root()["children"]:
        if spec["id"] not in have:
            children.append(
                {"id": spec["id"], "title": spec["title"], "node_type": "folder", "children": []}
            )
            changed = True
    return changed


def migrate_knowledge_tree_into_workspace(ws: Dict[str, Any], knowledge_roots: List[Dict[str, Any]]) -> bool:
    """首次将独立知识库树导入「知识库」节点下（仅当该节点尚无子项）。"""
    if ws.get("knowledge_imported"):
        return False
    ensure_knowledge_root(ws)
    kb = find_node(ws.get("roots") or [], NB_KNOWLEDGE)
    if not kb:
        return False
    ch = kb.get("children")
    if isinstance(ch, list) and ch:
        ws["knowledge_imported"] = True
        return False
    imported: List[Dict[str, Any]] = []
    for r in knowledge_roots or []:
        if isinstance(r, dict):
            conv = _convert_knowledge_node(r)
            if conv:
                imported.append(conv)
    if not imported:
        ws["knowledge_imported"] = True
        return False
    kb["children"] = _sort_nodes_by_title(imported)
    ws["knowledge_imported"] = True
    return True


def sort_tree_children(node: Dict[str, Any]) -> None:
    """就地按标题字母序排列子节点（递归）。"""
    ch = node.get("children")
    if not isinstance(ch, list):
        return
    sorted_ch = _sort_nodes_by_title(ch)
    for n in sorted_ch:
        sort_tree_children(n)
    node["children"] = sorted_ch


def new_file_id() -> str:
    return f"nbf_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"


def new_folder_id() -> str:
    return f"nbd_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"


def insert_folder_under(roots: List[Dict[str, Any]], parent_id: str, folder_node: Dict[str, Any]) -> bool:
    """在文件夹节点下新增子文件夹（父节点必须是 folder/root）。"""
    parent = find_node(roots, parent_id)
    if not parent:
        return False
    if str(parent.get("node_type", "")) not in ("folder", "root"):
        return False
    ch = parent.setdefault("children", [])
    if not isinstance(ch, list):
        parent["children"] = []
        ch = parent["children"]
    ch.append(folder_node)
    sort_tree_children(parent)
    return True


def is_descendant_or_self(roots: List[Dict[str, Any]], node_id: str, ancestor_id: str) -> bool:
    if not node_id or not ancestor_id:
        return False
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


def is_scope_folder(roots: List[Dict[str, Any]], folder_id: str) -> bool:
    node = find_node(roots, folder_id)
    if not node:
        return False
    return str(node.get("node_type", "")) in ("folder", "root")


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


def summarize_tree(node: Dict[str, Any], *, max_depth: int = 3, depth: int = 0) -> List[Dict[str, Any]]:
    """递归摘要子树，供 Agent 了解文件夹结构。"""
    out: List[Dict[str, Any]] = []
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
        for ch in _sort_nodes_by_title([c for c in children if isinstance(c, dict)]):
            kids.extend(summarize_tree(ch, max_depth=max_depth, depth=depth + 1))
        entry["children"] = kids
    elif children:
        entry["child_count"] = len(children)
    out.append(entry)
    return out


def plain_from_storage_content(content: str) -> str:
    from app.common.markdown_html import storage_html_to_plain

    return storage_html_to_plain(content)


def plain_to_storage_html(text: str) -> str:
    from app.common.markdown_html import markdown_to_storage_html

    return markdown_to_storage_html(text)


def insert_file_under_folder(roots: List[Dict[str, Any]], parent_id: str, file_node: Dict[str, Any]) -> bool:
    parent = find_node(roots, parent_id)
    if not parent:
        return False
    if str(parent.get("node_type", "")) not in ("folder", "root"):
        return False
    ch = parent.setdefault("children", [])
    if not isinstance(ch, list):
        parent["children"] = []
        ch = parent["children"]
    ch.append(file_node)
    sort_tree_children(parent)
    return True
