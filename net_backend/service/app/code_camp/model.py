"""Code Camp 三层 Block 数据模型与示例 workspace。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional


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
    """Python / List / append|extend|pop 示例结构。"""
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
                        _content_text(
                            "extend 用于将可迭代对象中的元素逐个追加到列表末尾，等价于多次 append。"
                        ),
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
    from app.agent.shared_modules import load as load_shared

    raw_daily = data.get("daily") if isinstance(data.get("daily"), dict) else {}
    out["daily"] = load_shared("code_camp_daily").normalize(raw_daily)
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
    return sorted(
        [dict(x) for x in items if isinstance(x, dict)],
        key=lambda x: int(x.get("order") or 0),
    )


def get_l2(workspace: Dict[str, Any], l1_id: str, l2_id: str) -> Optional[Dict[str, Any]]:
    for item in get_l2_list(workspace, l1_id):
        if str(item.get("sub_block_id") or "") == l2_id:
            return item
    return None


def build_l2_context(
    workspace: Dict[str, Any],
    l1_id: str,
    l2_id: str,
    *,
    block_index: Optional[int] = None,
    include_text_above: bool = True,
    code_override: Optional[str] = None,
) -> str:
    """按 SDD 7.1 组装 L2 级 prompt 上下文。"""
    l1 = find_l1(workspace, l1_id)
    l2 = get_l2(workspace, l1_id, l2_id)
    if not l2:
        return ""
    parts: List[str] = []
    if l1:
        parts.append(f"【L1 · {l1.get('title', '')}】")
    parts.append(f"【L2 · {l2.get('title', '')}】")
    blocks = l2.get("content_blocks") if isinstance(l2.get("content_blocks"), list) else []
    for i, blk in enumerate(blocks):
        if not isinstance(blk, dict):
            continue
        if block_index is not None and i > block_index:
            break
        btype = str(blk.get("type") or "")
        if btype == "text":
            if block_index is None or (include_text_above and i <= block_index):
                parts.append(f"[Text] {blk.get('content', '')}")
        elif btype == "code":
            if block_index is None or i == block_index or (include_text_above and i < block_index):
                lang = str(blk.get("language") or "python")
                body = blk.get("content", "")
                if code_override is not None and i == block_index:
                    body = code_override
                parts.append(f"[Code · {lang}]\n{body}")
    return "\n\n".join(parts)


def build_l1_quiz_context(workspace: Dict[str, Any], l1_id: str) -> str:
    """出题上下文：L1 + 所有 L2。"""
    l1 = find_l1(workspace, l1_id)
    parts: List[str] = []
    if l1:
        parts.append(f"【L1 · {l1.get('title', '')} · {l1.get('language', '')}】")
    for l2 in get_l2_list(workspace, l1_id):
        parts.append(build_l2_context(workspace, l1_id, str(l2.get("sub_block_id") or "")))
    return "\n\n---\n\n".join(parts)
