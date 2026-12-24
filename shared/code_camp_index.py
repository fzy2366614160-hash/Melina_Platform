"""题库目录的本地读取。

索引和题目文件就在本机。桌面端用这里列模块、列题目、打开题面，
不必再绕公网隧道打到后端。批改和教练仍走后端。
"""

from __future__ import annotations

import json
import os
import re
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_IMPL = "# ==== 待实现（只改这里的函数体，别动下面的自测） ===="
_CATEGORY_RULES = (
    ("二分", ("二分",)),
    ("回溯", ("回溯",)),
    ("贪心", ("贪心",)),
    ("动态规划", ("动态规划", "背包")),
    ("图", ("图", "网格", "并查集", "广度优先", "深度优先")),
    ("树", ("树", "二叉树")),
    ("链表", ("链表",)),
    ("栈与队列", ("栈", "队列")),
    ("滑动窗口", ("滑动窗口", "单调")),
    ("哈希", ("哈希",)),
    ("字符串", ("字符串",)),
    ("双指针", ("双指针", "快慢指针")),
    ("位运算", ("位运算",)),
    ("排序", ("排序", "归并", "快速选择")),
    ("数组", ("数组",)),
    ("数学", ("数学",)),
)

_cache_key: Tuple[str, int, int] = ("", 0, 0)
_cache_data: Dict[str, Any] = {}


def bank_root() -> Path:
    env = os.environ.get("CODE_CAMP_BANK_ROOT", "").strip()
    if env:
        return Path(env)
    return Path(r"E:\Python\pythonProjectAI\Practice\leetcode")


def algorithm_category(topic: str) -> str:
    text = str(topic or "")
    for name, keys in _CATEGORY_RULES:
        if any(key in text for key in keys):
            return name
    return "其他"


def load_index(root: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """读索引。文件不在时返回 None，调用方再走 HTTP。"""
    global _cache_key, _cache_data
    folder = Path(root) if root is not None else bank_root()
    path = folder / "_题库索引.json"
    if not path.is_file():
        return None
    stat = path.stat()
    key = (str(path), int(stat.st_mtime_ns), int(stat.st_size))
    if key == _cache_key and _cache_data:
        return _cache_data
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return None
    if not isinstance(data.get("items"), list):
        data["items"] = []
    _cache_key = key
    _cache_data = data
    return data


def modules_payload(root: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    folder = Path(root) if root is not None else bank_root()
    data = load_index(folder)
    if data is None:
        return None
    buckets: Dict[str, Dict[str, Any]] = {}
    for item in data.get("items") or []:
        if not isinstance(item, dict) or str(item.get("kind") or "") != "code":
            continue
        module = str(item.get("module") or "").strip()
        if not module:
            continue
        row = buckets.setdefault(
            module,
            {
                "id": module,
                "title": _module_title(module),
                "kind": "algorithm" if module.startswith("00_") else "scenario",
                "total": 0,
                "todo": 0,
                "done": 0,
            },
        )
        row["total"] += 1
        done = str(item.get("status") or "") == "done"
        if done:
            row["done"] += 1
        else:
            row["todo"] += 1
        if row["kind"] == "algorithm":
            cats = row.setdefault("_categories", {})
            name = algorithm_category(str(item.get("topic") or ""))
            slot = cats.setdefault(name, {"id": name, "title": name, "total": 0, "todo": 0, "done": 0})
            slot["total"] += 1
            if done:
                slot["done"] += 1
            else:
                slot["todo"] += 1
    order = [name for name, _keys in _CATEGORY_RULES] + ["其他"]
    modules = sorted(buckets.values(), key=lambda x: str(x["id"]))
    for row in modules:
        raw = row.pop("_categories", None)
        if isinstance(raw, dict):
            row["categories"] = [raw[name] for name in order if name in raw]
    return {"root": str(folder), "modules": modules, "today": _today_plan(folder)}


def list_problems(module: str, root: Optional[Path] = None) -> Optional[List[Dict[str, Any]]]:
    name = str(module or "").strip()
    if not name:
        raise ValueError("要指定模块")
    folder = Path(root) if root is not None else bank_root()
    data = load_index(folder)
    if data is None:
        return None
    rows: List[Dict[str, Any]] = []
    for item in data.get("items") or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("module") or "") != name or str(item.get("kind") or "") != "code":
            continue
        rows.append(
            {
                "path": str(item.get("path") or ""),
                "no": str(item.get("no") or ""),
                "title": str(item.get("title") or ""),
                "grade": str(item.get("grade") or ""),
                "topic": str(item.get("topic") or ""),
                "status": str(item.get("status") or "todo"),
                "required_fn": str(item.get("required_fn") or ""),
                "category": algorithm_category(str(item.get("topic") or "")) if name.startswith("00_") else "",
            }
        )
    rows.sort(key=lambda x: str(x["no"]))
    return rows


def read_problem(rel: str, root: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    folder = Path(root) if root is not None else bank_root()
    if load_index(folder) is None:
        return None
    path = _resolve_py(folder, rel)
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    statement, _analysis = _split_docstring(_module_doc(text))
    _head, student, tail = _split_regions(text)
    meta = _index_meta(folder, path)
    return {
        "path": path.resolve().relative_to(folder.resolve()).as_posix(),
        "module": meta.get("module") or path.parent.name,
        "title": meta.get("title") or path.stem,
        "grade": meta.get("grade") or "",
        "topic": meta.get("topic") or "",
        "required_fn": meta.get("required_fn") or "",
        "status": meta.get("status") or "",
        "statement": statement,
        "code": student.strip("\n") + ("\n" if student.strip() else ""),
        "editable": bool(tail),
    }


def _module_title(module: str) -> str:
    match = re.match(r"^\d+_(.+)$", module)
    return match.group(1) if match else module


def _today_plan(folder: Path) -> Dict[str, str]:
    plan_dir = folder / "_每日计划"
    today = date.today().isoformat()
    path = plan_dir / f"{today}.md"
    if not path.is_file() and plan_dir.is_dir():
        latest = ""
        try:
            with os.scandir(plan_dir) as it:
                for entry in it:
                    name = entry.name
                    if len(name) == 13 and name.endswith(".md") and name > latest:
                        latest = name
        except OSError:
            latest = ""
        if latest:
            path = plan_dir / latest
    if not path.is_file():
        return {"date": today, "excerpt": ""}
    text = path.read_text(encoding="utf-8", errors="replace")
    return {"date": path.stem, "excerpt": text[:1500]}


def _index_meta(folder: Path, path: Path) -> Dict[str, Any]:
    data = load_index(folder) or {}
    rel_key = path.resolve().relative_to(folder.resolve()).as_posix().replace("/", "\\")
    for item in data.get("items") or []:
        if isinstance(item, dict) and str(item.get("path") or "") == rel_key:
            return item
    return {}


def _resolve_py(folder: Path, rel: str) -> Path:
    raw = str(rel or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or ":" in raw or raw.startswith(".") or ".." in raw.split("/"):
        raise ValueError("题目路径无效")
    path = (folder / raw).resolve()
    root = folder.resolve()
    if path != root and root not in path.parents:
        raise ValueError("题目路径越出题库")
    if path.suffix.lower() != ".py":
        raise ValueError("题目路径无效")
    return path


def _module_doc(text: str) -> str:
    stripped = text.lstrip()
    if not stripped.startswith(('"""', "'''")):
        return ""
    quote = stripped[:3]
    end = stripped.find(quote, 3)
    if end < 0:
        return ""
    return stripped[3:end]


def _split_docstring(doc: str) -> Tuple[str, str]:
    for marker in ("── 解析", "<!-- ANALYSIS:BEGIN -->"):
        at = doc.find(marker)
        if at >= 0:
            return doc[:at].strip(), doc[at:].strip()
    return doc.strip(), ""


def _split_regions(text: str) -> Tuple[str, str, str]:
    impl = text.find(_IMPL)
    test = text.find("# ==== 自测")
    if impl >= 0 and test > impl:
        line_end = text.find("\n", impl)
        start = line_end + 1 if line_end >= 0 else test
        return text[:start], text[start:test], text[test:]
    if test > 0:
        match = re.match(r'\s*(?:"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\')\s*', text)
        if match and match.end() <= test:
            return text[: match.end()], text[match.end() : test], text[test:]
    return text, "", ""
