"""Code Camp 本地 workspace 读写（API 不可用时回退 backend/data/code_camp/workspace.json）。"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"


def default_languages() -> List[Dict[str, Any]]:
    return [
        {"id": "python", "title": "Python", "order": 0},
        {"id": "javascript", "title": "JavaScript", "order": 1},
        {"id": "cpp", "title": "C++", "order": 2},
        {"id": "java", "title": "Java", "order": 3},
    ]


def _content_text(content: str) -> Dict[str, Any]:
    return {"type": "text", "content": content}


def _content_code(content: str, language: str = "python") -> Dict[str, Any]:
    return {"type": "code", "language": language, "content": content}


def sample_workspace() -> Dict[str, Any]:
    l1_id = "py_list"
    return {
        "version": 1,
        "languages": default_languages(),
        "l1_blocks": {
            "python": [
                {
                    "block_id": l1_id,
                    "title": "List",
                    "language": "python",
                    "order": 0,
                    "collapsed": False,
                }
            ],
            "javascript": [],
            "cpp": [],
            "java": [],
        },
        "l2_blocks": {
            l1_id: [
                {
                    "sub_block_id": "append_basic",
                    "parent_l1": l1_id,
                    "title": "append",
                    "order": 0,
                    "content_blocks": [
                        _content_text(
                            "append 用于在列表末尾追加单个元素。该方法原地修改列表，无返回值（返回 None）。"
                        ),
                        _content_code("my_list = []\nmy_list.append('hello')\nmy_list.append(42)\nprint(my_list)"),
                    ],
                },
                {
                    "sub_block_id": "extend_basic",
                    "parent_l1": l1_id,
                    "title": "extend",
                    "order": 1,
                    "content_blocks": [
                        _content_text("extend 用于将可迭代对象中的元素逐个追加到列表末尾，等价于多次 append。"),
                        _content_code(
                            "my_list = [1, 2]\nmy_list.extend([3, 4])\nprint(my_list)  # [1, 2, 3, 4]"
                        ),
                    ],
                },
                {
                    "sub_block_id": "pop_basic",
                    "parent_l1": l1_id,
                    "title": "pop",
                    "order": 2,
                    "content_blocks": [
                        _content_text("pop 删除并返回指定索引处的元素，默认删除最后一个元素。"),
                        _content_code("my_list = ['a', 'b', 'c']\nlast = my_list.pop()\nprint(last, my_list)"),
                    ],
                },
            ]
        },
        "quiz_bank": [],
    }


def ensure_workspace_shape(data: Dict[str, Any]) -> Dict[str, Any]:
    base = sample_workspace()
    if not isinstance(data, dict):
        return base
    out = dict(base)
    kept = ("version", "languages", "l1_blocks", "l2_blocks", "quiz_bank", "agent_cursor")
    out.update({k: data[k] for k in data if k in kept})
    from app.common import shared_modules

    raw_daily = data.get("daily") if isinstance(data.get("daily"), dict) else {}
    out["daily"] = shared_modules.load("code_camp_daily").normalize(raw_daily)
    if not isinstance(out.get("languages"), list) or not out["languages"]:
        out["languages"] = default_languages()
    if not isinstance(out.get("l1_blocks"), dict):
        out["l1_blocks"] = {}
    if not isinstance(out.get("l2_blocks"), dict):
        out["l2_blocks"] = {}
    if not isinstance(out.get("quiz_bank"), list):
        out["quiz_bank"] = []
    for lang in out["languages"]:
        if not isinstance(lang, dict):
            continue
        lid = str(lang.get("id") or "")
        if lid and lid not in out["l1_blocks"]:
            out["l1_blocks"][lid] = []
    return out


def find_l1(workspace: Dict[str, Any], l1_id: str) -> Optional[Dict[str, Any]]:
    blocks = workspace.get("l1_blocks") if isinstance(workspace.get("l1_blocks"), dict) else {}
    for items in blocks.values():
        if not isinstance(items, list):
            continue
        for b in items:
            if isinstance(b, dict) and str(b.get("block_id") or "") == l1_id:
                return b
    return None


def find_l1_language(workspace: Dict[str, Any], l1_id: str) -> Optional[str]:
    blocks = workspace.get("l1_blocks") if isinstance(workspace.get("l1_blocks"), dict) else {}
    for lang, items in blocks.items():
        if not isinstance(items, list):
            continue
        for b in items:
            if isinstance(b, dict) and str(b.get("block_id") or "") == l1_id:
                return str(lang)
    return None


def get_l2_list(workspace: Dict[str, Any], l1_id: str) -> List[Dict[str, Any]]:
    l2_map = workspace.get("l2_blocks") if isinstance(workspace.get("l2_blocks"), dict) else {}
    items = l2_map.get(l1_id)
    if not isinstance(items, list):
        return []
    return sorted([dict(x) for x in items if isinstance(x, dict)], key=lambda x: int(x.get("order") or 0))


def get_l2(workspace: Dict[str, Any], l1_id: str, l2_id: str) -> Optional[Dict[str, Any]]:
    for item in get_l2_list(workspace, l1_id):
        if str(item.get("sub_block_id") or "") == l2_id:
            return item
    return None


class CodeCampWorkspaceStore:
    def __init__(self, path: str) -> None:
        self._path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)

    def load(self) -> Dict[str, Any]:
        if not os.path.isfile(self._path):
            data = sample_workspace()
            self.save(data)
            return data
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except (OSError, json.JSONDecodeError):
            raw = {}
        shaped = ensure_workspace_shape(raw if isinstance(raw, dict) else {})
        if shaped != raw:
            self.save(shaped)
        return shaped

    def save(self, data: Dict[str, Any]) -> Dict[str, Any]:
        shaped = ensure_workspace_shape(data)
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(shaped, f, ensure_ascii=False, indent=2)
        return shaped

    def list_languages(self) -> List[Dict[str, Any]]:
        ws = self.load()
        langs = ws.get("languages") if isinstance(ws.get("languages"), list) else []
        return sorted([dict(x) for x in langs if isinstance(x, dict)], key=lambda x: int(x.get("order") or 0))

    def create_language(self, lang_id: str, title: str, order: Optional[int] = None) -> Dict[str, Any]:
        ws = self.load()
        langs = list(ws.get("languages") or [])
        if any(isinstance(l, dict) and str(l.get("id") or "") == lang_id for l in langs):
            raise ValueError(f"语言已存在: {lang_id}")
        pos = len(langs) if order is None else max(0, min(order, len(langs)))
        lang = {"id": lang_id, "title": (title.strip() or lang_id), "order": pos}
        langs.insert(pos, lang)
        for i, l in enumerate(langs):
            if isinstance(l, dict):
                l["order"] = i
        ws["languages"] = langs
        l1_blocks = ws.setdefault("l1_blocks", {})
        if not isinstance(l1_blocks, dict):
            l1_blocks = {}
            ws["l1_blocks"] = l1_blocks
        if lang_id not in l1_blocks:
            l1_blocks[lang_id] = []
        return self.save(ws)

    def knowledge_tree(self, language: str) -> List[Dict[str, Any]]:
        ws = self.load()
        blocks = ws.get("l1_blocks") if isinstance(ws.get("l1_blocks"), dict) else {}
        items = blocks.get(language)
        if not isinstance(items, list):
            return []
        return sorted([dict(x) for x in items if isinstance(x, dict)], key=lambda x: int(x.get("order") or 0))

    def get_doc(self, l1_id: str) -> Dict[str, Any]:
        ws = self.load()
        l1 = find_l1(ws, l1_id)
        if not l1:
            raise ValueError(f"未找到 L1 block: {l1_id}")
        lang = find_l1_language(ws, l1_id) or str(l1.get("language") or "")
        quizzes = [
            dict(q)
            for q in (ws.get("quiz_bank") or [])
            if isinstance(q, dict) and str(q.get("l1_id") or "") == l1_id
        ]
        quizzes.sort(key=lambda x: int(x.get("order") or 0))
        return {"l1": l1, "language": lang, "l2_blocks": get_l2_list(ws, l1_id), "quiz_bank": quizzes}

    def move_l1(
        self,
        block_id: str,
        language: str,
        new_order: int,
        target_language: Optional[str] = None,
    ) -> Dict[str, Any]:
        ws = self.load()
        l1_blocks = ws.setdefault("l1_blocks", {})
        src_lang = language
        dst_lang = target_language or language
        src_list = list(l1_blocks.get(src_lang) or [])
        if not isinstance(l1_blocks.get(dst_lang), list):
            l1_blocks[dst_lang] = []
        moving: Optional[Dict[str, Any]] = None
        new_src: List[Dict[str, Any]] = []
        for b in src_list:
            if not isinstance(b, dict):
                continue
            if str(b.get("block_id") or "") == block_id:
                moving = dict(b)
            else:
                new_src.append(b)
        if not moving:
            raise ValueError(f"未找到 L1: {block_id}")
        if dst_lang != src_lang:
            l1_blocks[src_lang] = new_src
            moving["language"] = dst_lang
            dst_list = list(l1_blocks.get(dst_lang) or [])
        else:
            dst_list = new_src
        dst_list = [b for b in dst_list if str(b.get("block_id") or "") != block_id]
        order = max(0, min(new_order, len(dst_list)))
        dst_list.insert(order, moving)
        for i, b in enumerate(dst_list):
            b["order"] = i
        l1_blocks[dst_lang] = dst_list
        return self.save(ws)

    def create_l1(self, language: str, title: str, order: Optional[int] = None) -> Dict[str, Any]:
        ws = self.load()
        l1_blocks = ws.setdefault("l1_blocks", {})
        items = list(l1_blocks.get(language) or [])
        bid = new_id("l1")
        pos = len(items) if order is None else max(0, min(order, len(items)))
        block = {
            "block_id": bid,
            "title": title.strip() or "未命名",
            "language": language,
            "order": pos,
            "collapsed": False,
        }
        items.insert(pos, block)
        for i, b in enumerate(items):
            b["order"] = i
        l1_blocks[language] = items
        ws.setdefault("l2_blocks", {})[bid] = []
        return self.save(ws)

    def create_l2(self, parent_l1: str, title: str, order: Optional[int] = None) -> Dict[str, Any]:
        ws = self.load()
        l1 = find_l1(ws, parent_l1)
        if not l1:
            raise ValueError(f"未找到 L1: {parent_l1}")
        l2_map = ws.setdefault("l2_blocks", {})
        items = list(l2_map.get(parent_l1) or [])
        sid = new_id("l2")
        pos = len(items) if order is None else max(0, min(order, len(items)))
        block = {
            "sub_block_id": sid,
            "parent_l1": parent_l1,
            "title": title.strip() or "未命名",
            "order": pos,
            "content_blocks": [
                {"type": "text", "content": ""},
            ],
        }
        items.insert(pos, block)
        for i, b in enumerate(items):
            b["order"] = i
        l2_map[parent_l1] = items
        return self.save(ws)

    def update_block(self, l1_id: str, l2_id: str, block_index: int, block: Dict[str, Any]) -> Dict[str, Any]:
        ws = self.load()
        l2 = get_l2(ws, l1_id, l2_id)
        if not l2:
            raise ValueError("未找到 L2 block")
        blocks = list(l2.get("content_blocks") or [])
        if block_index < 0 or block_index >= len(blocks):
            raise ValueError("block_index 越界")
        blocks[block_index] = dict(block)
        l2["content_blocks"] = blocks
        self._write_l2(ws, l1_id, l2_id, l2)
        return self.save(ws)

    def append_block(self, l1_id: str, l2_id: str, block: Dict[str, Any], index: Optional[int] = None) -> Dict[str, Any]:
        ws = self.load()
        l2 = get_l2(ws, l1_id, l2_id)
        if not l2:
            raise ValueError("未找到 L2 block")
        blocks = list(l2.get("content_blocks") or [])
        pos = len(blocks) if index is None else max(0, min(index, len(blocks)))
        blocks.insert(pos, dict(block))
        l2["content_blocks"] = blocks
        self._write_l2(ws, l1_id, l2_id, l2)
        return self.save(ws)

    def update_l1(self, block_id: str, title: str) -> Dict[str, Any]:
        ws = self.load()
        l1 = find_l1(ws, block_id)
        if not l1:
            raise ValueError(f"未找到 L1: {block_id}")
        l1["title"] = title.strip() or "未命名"
        return self.save(ws)

    def delete_l1(self, block_id: str, language: Optional[str] = None) -> Dict[str, Any]:
        ws = self.load()
        l1_blocks = ws.setdefault("l1_blocks", {})
        lang = language or find_l1_language(ws, block_id)
        if not lang:
            raise ValueError(f"未找到 L1: {block_id}")
        items = [b for b in (l1_blocks.get(lang) or []) if isinstance(b, dict)]
        new_items = [b for b in items if str(b.get("block_id") or "") != block_id]
        if len(new_items) == len(items):
            raise ValueError(f"未找到 L1: {block_id}")
        for i, b in enumerate(new_items):
            b["order"] = i
        l1_blocks[lang] = new_items
        l2_map = ws.setdefault("l2_blocks", {})
        if isinstance(l2_map, dict):
            l2_map.pop(block_id, None)
        ws["quiz_bank"] = [
            q
            for q in (ws.get("quiz_bank") or [])
            if not (isinstance(q, dict) and str(q.get("l1_id") or "") == block_id)
        ]
        return self.save(ws)

    def update_l2(self, parent_l1: str, sub_block_id: str, title: str) -> Dict[str, Any]:
        ws = self.load()
        l2 = get_l2(ws, parent_l1, sub_block_id)
        if not l2:
            raise ValueError("未找到 L2 block")
        l2["title"] = title.strip() or "未命名"
        self._write_l2(ws, parent_l1, sub_block_id, l2)
        return self.save(ws)

    def move_l2(self, parent_l1: str, sub_block_id: str, new_order: int) -> Dict[str, Any]:
        ws = self.load()
        l2_map = ws.setdefault("l2_blocks", {})
        items = [b for b in (l2_map.get(parent_l1) or []) if isinstance(b, dict)]
        moving: Optional[Dict[str, Any]] = None
        rest: List[Dict[str, Any]] = []
        for b in items:
            if str(b.get("sub_block_id") or "") == sub_block_id:
                moving = dict(b)
            else:
                rest.append(b)
        if not moving:
            raise ValueError("未找到 L2 block")
        order = max(0, min(new_order, len(rest)))
        rest.insert(order, moving)
        for i, b in enumerate(rest):
            b["order"] = i
        l2_map[parent_l1] = rest
        return self.save(ws)

    def delete_l2(self, parent_l1: str, sub_block_id: str) -> Dict[str, Any]:
        ws = self.load()
        l2_map = ws.setdefault("l2_blocks", {})
        items = [b for b in (l2_map.get(parent_l1) or []) if isinstance(b, dict)]
        new_items = [b for b in items if str(b.get("sub_block_id") or "") != sub_block_id]
        if len(new_items) == len(items):
            raise ValueError("未找到 L2 block")
        for i, b in enumerate(new_items):
            b["order"] = i
        l2_map[parent_l1] = new_items
        return self.save(ws)

    def delete_block(self, l1_id: str, l2_id: str, block_index: int) -> Dict[str, Any]:
        ws = self.load()
        l2 = get_l2(ws, l1_id, l2_id)
        if not l2:
            raise ValueError("未找到 L2 block")
        blocks = list(l2.get("content_blocks") or [])
        if block_index < 0 or block_index >= len(blocks):
            raise ValueError("block_index 越界")
        blocks.pop(block_index)
        l2["content_blocks"] = blocks
        self._write_l2(ws, l1_id, l2_id, l2)
        return self.save(ws)

    def append_quizzes(self, l1_id: str, items: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        ws = self.load()
        bank = list(ws.get("quiz_bank") or [])
        existing_for_l1 = [q for q in bank if isinstance(q, dict) and str(q.get("l1_id") or "") == l1_id]
        max_order = max([int(q.get("order") or 0) for q in existing_for_l1], default=0)
        created: List[Dict[str, Any]] = []
        for i, item in enumerate(items):
            q = {
                "quiz_id": new_id("q"),
                "l1_id": l1_id,
                "created_at": item.get("created_at") or int(time.time()),
                "order": max_order + len(items) - i,
                "quiz_type": str(item.get("quiz_type") or "theory"),
                "question": str(item.get("question") or ""),
                "code_snippet": str(item.get("code_snippet") or ""),
                "answer": item.get("answer"),
            }
            created.append(q)
        ws["quiz_bank"] = created + bank
        self.save(ws)
        return ws, created

    def _write_l2(self, ws: Dict[str, Any], l1_id: str, l2_id: str, l2: Dict[str, Any]) -> None:
        l2_map = ws.setdefault("l2_blocks", {})
        items = list(l2_map.get(l1_id) or [])
        for i, b in enumerate(items):
            if str(b.get("sub_block_id") or "") == l2_id:
                items[i] = l2
                break
        l2_map[l1_id] = items
