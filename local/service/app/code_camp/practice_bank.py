"""算法与场景题库。

语言训练仍在 workspace 的 L0/L1/L2。这里只读写真题库目录：
普通算法是一条，其余编号文件夹是场景分支。
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_IMPL = "# ==== 待实现（只改这里的函数体，别动下面的自测） ===="
_TEST = "# ==== 自测（由训练营管理者生成，可随意修改） ===="
_GRADES = ("简单", "中等", "困难")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# 更具体的考点放前面，避免「数组、二分」被收成数组。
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


def algorithm_category(topic: str) -> str:
    text = str(topic or "")
    for name, keys in _CATEGORY_RULES:
        if any(key in text for key in keys):
            return name
    return "其他"


def default_bank_root() -> Path:
    env = os.environ.get("CODE_CAMP_BANK_ROOT", "").strip()
    if env:
        return Path(env)
    return Path(r"E:\Python\pythonProjectAI\Practice\leetcode")


class PracticeBank:
    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = Path(root) if root is not None else default_bank_root()

    def list_modules(self) -> Dict[str, Any]:
        data = self._load_index()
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
        return {
            "root": str(self.root),
            "modules": modules,
            "today": self._today_plan(),
        }

    def list_problems(self, module: str) -> List[Dict[str, Any]]:
        name = str(module or "").strip()
        if not name:
            raise ValueError("要指定模块")
        data = self._load_index()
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

    def read_problem(self, rel: str, *, include_analysis: bool = False) -> Dict[str, Any]:
        path = self._resolve_py(rel)
        text = path.read_text(encoding="utf-8")
        statement, analysis = _split_docstring(_module_doc(text))
        _head, student, tail = _split_regions(text)
        meta = self._index_meta(path)
        out = {
            "path": _rel(self.root, path),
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
        if include_analysis:
            out["analysis"] = analysis
        return out

    def save_code(self, rel: str, code: str) -> Dict[str, Any]:
        path = self._resolve_py(rel)
        text = path.read_text(encoding="utf-8")
        head, _student, tail = _split_regions(text)
        if not tail:
            raise ValueError("这道题没有可写的函数区，没有改文件")
        body = str(code or "").strip("\n") + "\n\n"
        path.write_text(head + body + tail, encoding="utf-8")
        return {"path": _rel(self.root, path), "saved": True}

    def grade(self, rel: str) -> Dict[str, Any]:
        path = self._resolve_py(rel)
        if path.stat().st_size > 1_000_000:
            raise ValueError("题目文件过大，没有运行")
        try:
            proc = subprocess.run(
                [sys.executable, str(path)],
                cwd=str(self.root),
                capture_output=True,
                text=True,
                timeout=20,
                encoding="utf-8",
                errors="replace",
            )
        except subprocess.TimeoutExpired:
            return {"path": _rel(self.root, path), "ok": False, "output": "自测超时（20 秒）", "passed": 0, "total": 0}
        output = ((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")).strip()
        passed, total = _parse_score(output)
        rel = _rel(self.root, path)
        ok = proc.returncode == 0 and total > 0 and passed == total
        status = "passed" if ok else "submitted"
        self.mark_status(rel, status)
        return {
            "path": rel,
            "ok": ok,
            "passed": passed,
            "total": total,
            "output": output[-8000:],
            "status": status,
        }

    def mark_status(self, rel: str, status: str) -> None:
        path = self._resolve_py(rel)
        posix = _rel(self.root, path)
        keys = {posix, posix.replace("/", "\\")}
        data = self._load_index()
        for item in data.get("items") or []:
            stored = str(item.get("path") or "") if isinstance(item, dict) else ""
            if stored in keys or stored.replace("\\", "/") == posix:
                item["status"] = status
                self._write_index(data)
                return

    def case_count(self, rel: str) -> int:
        return _count_cases(self._resolve_py(rel).read_text(encoding="utf-8"))

    def existing_case_text(self, rel: str) -> str:
        text = self._resolve_py(rel).read_text(encoding="utf-8")
        lines = [line.strip() for line in text.splitlines() if line.strip().startswith("_chk(")]
        if lines:
            return "\n".join(lines[:20])
        match = re.search(r"cases = \[[\s\S]*?\n    \]", text)
        return match.group(0)[:2000] if match else ""

    def append_cases(self, rel: str, cases: List[Dict[str, Any]]) -> int:
        path = self._resolve_py(rel)
        text = path.read_text(encoding="utf-8")
        room = 10 - _count_cases(text)
        if room <= 0:
            return 0
        clean: List[Dict[str, Any]] = []
        for case in cases or []:
            if len(clean) >= room or not isinstance(case, dict):
                continue
            args = case.get("args")
            if not isinstance(args, list) or "want" not in case:
                continue
            try:
                _assert_literal(args)
                _assert_literal(case.get("want"))
            except ValueError:
                continue
            clean.append({"args": args, "want": case.get("want")})
        if not clean:
            return 0
        updated = _insert_cases(text, clean)
        if updated == text:
            raise ValueError("认不出用例的写法，没有追加")
        path.write_text(updated, encoding="utf-8")
        return len(clean)

    def mark_submitted(self, rel: str) -> None:
        self.mark_status(rel, "submitted")

    def add_problem(self, module: str, raw: Dict[str, Any]) -> Dict[str, Any]:
        """在已有算法模块或场景里追加一道带自测的题。"""
        folder_name = str(module or "").strip().replace("\\", "/").strip("/")
        if not folder_name or "/" in folder_name or folder_name.startswith("."):
            raise ValueError("要指定当前模块")
        folder = self.root / folder_name
        if not folder.is_dir():
            raise ValueError("当前模块不存在，没有加题")
        number = 1
        for path in folder.glob("*.py"):
            matched = re.match(r"^(\d+)_", path.name)
            if matched:
                number = max(number, int(matched.group(1)) + 1)
        row = _normalize_problem(raw if isinstance(raw, dict) else {}, number)
        filename = f"{row['no']}_{row['grade']}_{row['title']}.py"
        target = folder / filename
        if target.exists():
            raise ValueError(f"题目文件已存在：{filename}")
        target.write_text(_render_problem(row), encoding="utf-8")
        rel = f"{folder_name}/{filename}"
        self._append_index(
            [
                {
                    "module": folder_name,
                    "no": row["no"],
                    "file": filename,
                    "path": rel.replace("/", "\\"),
                    "title": row["title"],
                    "grade": row["grade"],
                    "topic": row["topic"],
                    "kind": "code",
                    "required_fn": row["fn_name"],
                    "written": [],
                    "stub_funcs": [row["fn_name"]],
                    "status": "todo",
                    "has_test": True,
                }
            ]
        )
        return {
            "ok": True,
            "module": folder_name,
            "path": rel,
            "title": row["title"],
            "no": row["no"],
            "grade": row["grade"],
        }

    def create_scenario(
        self,
        *,
        title: str,
        overview: str = "",
        problems: Optional[List[Dict[str, Any]]] = None,
        plan: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        name = _clean_title(title)
        if not name:
            raise ValueError("场景名称不能为空")
        items = [x for x in (problems or []) if isinstance(x, dict)]
        if not 2 <= len(items) <= 8:
            raise ValueError("一个新场景要有 2 到 8 道题，从简单排到中等")
        rows = [_normalize_problem(raw, i) for i, raw in enumerate(items, start=1)]
        filenames = [f"{row['no']}_{row['grade']}_{row['title']}.py" for row in rows]
        if len(filenames) != len(set(filenames)):
            raise ValueError("题目标题重复，没有创建文件夹")
        self._ensure_root()
        if self._find_module(name):
            raise ValueError(f"已经有场景「{name}」，没有覆盖原文件")
        number = self._next_number()
        folder_name = f"{number:02d}_{name}"
        folder = self.root / folder_name
        folder.mkdir(parents=False)
        written: List[Dict[str, Any]] = []
        index_rows: List[Dict[str, Any]] = []
        for row, filename in zip(rows, filenames):
            rel = f"{folder_name}/{filename}"
            target = folder / filename
            if target.exists():
                raise ValueError(f"题目文件已存在：{filename}")
            target.write_text(_render_problem(row), encoding="utf-8")
            written.append({"no": row["no"], "title": row["title"], "path": rel, "grade": row["grade"]})
            index_rows.append(
                {
                    "module": folder_name,
                    "no": row["no"],
                    "file": filename,
                    "path": rel.replace("/", "\\"),
                    "title": row["title"],
                    "grade": row["grade"],
                    "topic": row["topic"],
                    "kind": "code",
                    "required_fn": row["fn_name"],
                    "written": [],
                    "stub_funcs": [row["fn_name"]],
                    "status": "todo",
                    "has_test": True,
                }
            )
        schedule = _normalize_plan(plan, written)
        guide = _render_guide(folder_name, name, overview, written)
        plan_text = _render_plan(name, overview, schedule, written)
        (folder / "_模块导读.md").write_text(guide, encoding="utf-8")
        (folder / "_学习计划.md").write_text(plan_text, encoding="utf-8")
        self._append_index(index_rows)
        return {
            "ok": True,
            "module": folder_name,
            "title": name,
            "guide": f"{folder_name}/_模块导读.md",
            "plan": f"{folder_name}/_学习计划.md",
            "problems": written,
        }

    def practice_context(self, rel: str, code: str, cursor: Optional[Dict[str, Any]] = None) -> str:
        problem = self.read_problem(rel, include_analysis=False)
        student = str(code or "").strip() or str(problem.get("code") or "")
        cur = cursor if isinstance(cursor, dict) else {}
        parts = [
            f"【场景/算法】{problem.get('module')}",
            f"【题目】{problem.get('title')}（{problem.get('grade')}，{problem.get('topic')}）",
            f"【题面】\n{problem.get('statement') or '（无题面）'}",
            f"【学生代码】\n{student or '（还没写）'}",
        ]
        if cur:
            parts.append(
                "【光标】\n"
                f"上一小段：\n{cur.get('before') or '（在开头）'}\n"
                f"当前行：{cur.get('line') or '（空）'}\n"
                f"列：{cur.get('column') if cur.get('column') is not None else ''}"
            )
        return "\n\n".join(parts)[:8000]

    def _ensure_root(self) -> None:
        if not self.root.is_dir():
            raise ValueError(f"题库目录不存在：{self.root}")

    def _load_index(self) -> Dict[str, Any]:
        self._ensure_root()
        path = self.root / "_题库索引.json"
        if not path.is_file():
            return {"root": str(self.root), "counts": {}, "items": []}
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("题库索引不是对象")
        if not isinstance(data.get("items"), list):
            data["items"] = []
        return data

    def _append_index(self, rows: List[Dict[str, Any]]) -> None:
        data = self._load_index()
        items = data.get("items")
        if not isinstance(items, list):
            items = []
            data["items"] = items
        items.extend(rows)
        self._write_index(data)

    def _write_index(self, data: Dict[str, Any]) -> None:
        items = data.get("items") if isinstance(data.get("items"), list) else []
        code = [x for x in items if isinstance(x, dict) and x.get("kind") == "code"]
        counts = data.get("counts") if isinstance(data.get("counts"), dict) else {}
        counts["code"] = len(code)
        counts["code_todo"] = sum(1 for x in code if str(x.get("status") or "") not in ("done", "submitted"))
        counts["code_done"] = sum(1 for x in code if str(x.get("status") or "") in ("done", "submitted"))
        counts["doc"] = sum(1 for x in items if isinstance(x, dict) and x.get("kind") == "doc")
        data["counts"] = counts
        data["root"] = str(self.root).replace("\\", "/")
        (self.root / "_题库索引.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )

    def _index_meta(self, path: Path) -> Dict[str, Any]:
        rel_key = _rel(self.root, path).replace("/", "\\")
        try:
            data = self._load_index()
        except ValueError:
            return {}
        for item in data.get("items") or []:
            if isinstance(item, dict) and str(item.get("path") or "") == rel_key:
                return item
        return {}

    def _find_module(self, title: str) -> str:
        if not self.root.is_dir():
            return ""
        for folder in self.root.iterdir():
            if folder.is_dir() and folder.name.endswith("_" + title):
                return folder.name
        return ""

    def _next_number(self) -> int:
        best = 0
        for folder in self.root.iterdir():
            m = re.match(r"^(\d+)_", folder.name) if folder.is_dir() else None
            if m:
                best = max(best, int(m.group(1)))
        return best + 1

    def _resolve_py(self, rel: str) -> Path:
        raw = str(rel or "").strip().replace("\\", "/")
        if not raw or raw.startswith("/") or ":" in raw or raw.startswith("."):
            raise ValueError("题目路径无效")
        path = (self.root / raw).resolve()
        root = self.root.resolve()
        if path != root and root not in path.parents:
            raise ValueError("题目路径越出题库")
        if path.suffix.lower() != ".py" or not path.is_file():
            raise ValueError("题目文件不存在")
        return path

    def pick_daily(
        self,
        algorithm: int,
        scenario: int,
        exclude: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """从未完成的题里，按日期错开抽出算法题和场景题。"""
        if not self.root.is_dir():
            raise ValueError(f"题库目录不存在：{self.root}")
        skipped = {str(p).replace("\\", "/") for p in (exclude or [])}
        data = self._load_index()
        groups: Dict[str, List[Dict[str, Any]]] = {"algorithm": [], "scenario": []}
        for item in data.get("items") or []:
            if not isinstance(item, dict) or str(item.get("kind") or "") != "code":
                continue
            if str(item.get("status") or "") == "done":
                continue
            path = str(item.get("path") or "").replace("\\", "/")
            if not path or path in skipped:
                continue
            module = str(item.get("module") or "")
            pillar = "algorithm" if module.startswith("00_") else "scenario"
            groups[pillar].append(
                {
                    "path": path,
                    "title": str(item.get("title") or path),
                    "module": module,
                    "no": str(item.get("no") or ""),
                    "grade": str(item.get("grade") or ""),
                    "topic": str(item.get("topic") or ""),
                }
            )
        return {
            "algorithm": _take_rotated(groups["algorithm"], int(algorithm)),
            "scenario": _take_rotated(groups["scenario"], int(scenario)),
        }

    def _today_plan(self) -> Dict[str, str]:
        return _latest_plan(self.root / "_每日计划")


def _latest_plan(folder: Path) -> Dict[str, str]:
    """今日计划。目录里有几万个日期文件，不能逐个 stat。"""
    today = date.today().isoformat()
    path = folder / f"{today}.md"
    if not path.is_file() and folder.is_dir():
        latest = ""
        try:
            with os.scandir(folder) as it:
                for entry in it:
                    name = entry.name
                    if len(name) == 13 and name.endswith(".md") and name > latest:
                        latest = name
        except OSError:
            latest = ""
        if latest:
            path = folder / latest
    if not path.is_file():
        return {"date": today, "excerpt": ""}
    text = path.read_text(encoding="utf-8", errors="replace")
    return {"date": path.stem, "excerpt": text[:1500]}


def _take_rotated(rows: List[Dict[str, Any]], count: int) -> List[Dict[str, Any]]:
    if count <= 0 or not rows:
        return []
    ordered = sorted(rows, key=lambda row: (str(row.get("module") or ""), str(row.get("no") or "")))
    start = date.today().toordinal() % len(ordered)
    rotated = ordered[start:] + ordered[:start]
    return rotated[:count]


def _module_title(module: str) -> str:
    m = re.match(r"^\d+_(.+)$", module)
    return m.group(1) if m else module


def _rel(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def _clean_title(title: str) -> str:
    text = re.sub(r'[\\/:*?"<>|\r\n\t]+', "", str(title or "")).strip()
    text = re.sub(r"\s+", "", text)
    return text[:24]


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


def _count_cases(text: str) -> int:
    checks = re.findall(r"(?m)^[ \t]*_chk\(", text)
    if checks:
        return len(checks)
    match = re.search(r"cases = \[([\s\S]*?)\n    \]", text)
    if not match:
        return 0
    return len(re.findall(r"(?m)^        \(", match.group(1)))


def _insert_cases(text: str, cases: List[Dict[str, Any]]) -> str:
    matches = list(re.finditer(r"(?m)^[ \t]*_chk\(.*\)[ \t]*$", text))
    if matches:
        indent = re.match(r"[ \t]*", matches[-1].group(0)).group(0)
        lines = [
            f"{indent}_chk(f, {repr(tuple(case['args']))}, [{repr(case['want'])}])"
            for case in cases
        ]
        at = matches[-1].end()
        return text[:at] + "\n" + "\n".join(lines) + text[at:]
    match = re.search(r"cases = \[[\s\S]*?\n    \]", text)
    if not match:
        return text
    close = text.rfind("\n    ]", match.start(), match.end())
    extra = ",\n" + ",\n".join(
        f"        ({repr(list(case['args']))}, {repr(case['want'])})" for case in cases
    )
    return text[:close] + extra + text[close:]


def _parse_score(output: str) -> Tuple[int, int]:
    match = re.search(r"(\d+)\s*/\s*(\d+)\s*通过", output or "")
    if not match:
        return 0, 0
    return int(match.group(1)), int(match.group(2))


def _normalize_problem(raw: Dict[str, Any], index: int) -> Dict[str, Any]:
    title = _clean_title(str(raw.get("title") or ""))
    grade = str(raw.get("grade") or "").strip()
    fn_name = str(raw.get("fn_name") or "").strip()
    statement = str(raw.get("statement") or "").strip()
    params = raw.get("params")
    cases = raw.get("cases")
    if not title:
        raise ValueError(f"第 {index} 题缺少标题")
    if grade not in _GRADES:
        raise ValueError(f"第 {index} 题难度要写简单、中等或困难")
    if not _IDENT.match(fn_name) or fn_name in _KEYWORDS:
        raise ValueError(f"第 {index} 题的函数名不合法")
    if not isinstance(params, list) or not params or not all(_IDENT.match(str(x)) for x in params):
        raise ValueError(f"第 {index} 题要给出参数名列表")
    if len(statement) < 20:
        raise ValueError(f"第 {index} 题题面太短")
    if not isinstance(cases, list) or len(cases) < 2:
        raise ValueError(f"第 {index} 题至少要有 2 个自测用例")
    clean_cases: List[Dict[str, Any]] = []
    for case in cases[:10]:
        if not isinstance(case, dict) or not isinstance(case.get("args"), list):
            raise ValueError(f"第 {index} 题的用例 args 必须是按参数顺序的数组")
        if "want" not in case:
            raise ValueError(f"第 {index} 题的用例缺少 want")
        if len(case["args"]) != len(params):
            raise ValueError(f"第 {index} 题的用例参数个数和函数不一致")
        _assert_literal(case["args"])
        _assert_literal(case["want"])
        clean_cases.append({"args": case["args"], "want": case["want"]})
    return {
        "no": f"{index:02d}",
        "title": title,
        "grade": grade,
        "topic": str(raw.get("topic") or "").strip() or "场景练习",
        "fn_name": fn_name,
        "params": [str(x) for x in params],
        "statement": statement[:4000],
        "cases": clean_cases,
    }


_KEYWORDS = set(__import__("keyword").kwlist)


def _assert_literal(value: Any) -> None:
    try:
        ast.literal_eval(repr(value))
    except (ValueError, SyntaxError) as e:
        raise ValueError("用例里有不能写成 Python 字面量的值") from e


def _render_problem(row: Dict[str, Any]) -> str:
    params = ", ".join(row["params"])
    body = (
        f"【题号】{row['no']}\n"
        f"【题型】场景题\n"
        f"【题目】{row['title']}\n"
        f"【难度】{row['grade']}\n"
        f"【考点】{row['topic']}\n"
        f"【建议语言】Python\n\n"
        f"{row['statement']}\n\n"
        f"实现要求\n请实现 {row['fn_name']}({params})。\n"
        "只写这个函数，不要改下面的自测。\n"
    ).replace('"""', "'''")
    cases = ",\n".join(f"        ({repr(c['args'])}, {repr(c['want'])})" for c in row["cases"])
    return (
        f'"""\n{body}"""\n\n'
        f"{_IMPL}\n"
        f"def {row['fn_name']}({params}):\n"
        f"    pass\n\n"
        f"{_TEST}\n"
        f"import os\nimport sys\n\n"
        f"def _run():\n"
        f"    f = {row['fn_name']}\n"
        f"    cases = [\n{cases}\n    ]\n"
        f"    ok = 0\n"
        f"    name = os.path.basename(__file__)\n"
        f"    for args, want in cases:\n"
        f"        try:\n"
        f"            got = f(*args)\n"
        f"        except Exception as e:\n"
        f"            print('  [ERROR]', args, type(e).__name__, e)\n"
        f"            continue\n"
        f"        if got == want:\n"
        f"            ok += 1\n"
        f"        else:\n"
        f"            print('  [FAIL]', name)\n"
        f"            print('    用例:', args)\n"
        f"            print('    期望:', want)\n"
        f"            print('    实际:', got)\n"
        f"    total = len(cases)\n"
        f"    mark = '  ✓' if ok == total else '  ✗'\n"
        f"    print(f'{{name}}: {{ok}}/{{total}} 通过{{mark}}')\n"
        f"    sys.exit(0 if ok == total else 1)\n\n"
        f"if __name__ == '__main__':\n"
        f"    _run()\n"
    )


def _normalize_plan(plan: Optional[List[Dict[str, Any]]], problems: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not plan:
        return [
            {"day": i, "title": row["title"], "problem_nos": [row["no"]], "note": row["grade"]}
            for i, row in enumerate(problems, start=1)
        ]
    out: List[Dict[str, Any]] = []
    for i, item in enumerate(plan, start=1):
        if not isinstance(item, dict):
            continue
        nos = item.get("problem_nos") if isinstance(item.get("problem_nos"), list) else []
        out.append(
            {
                "day": int(item.get("day") or i),
                "title": str(item.get("title") or f"第 {i} 步"),
                "problem_nos": [str(x) for x in nos],
                "note": str(item.get("note") or ""),
            }
        )
    return out or _normalize_plan(None, problems)


def _render_guide(folder: str, title: str, overview: str, problems: List[Dict[str, Any]]) -> str:
    lines = [
        f"# {folder} {title}",
        "",
        overview.strip() or f"围绕{title}的场景练习。语言里的小方法仍留在语言训练，不写进这里。",
        "",
        "## 题目",
        "",
        "| 题号 | 题目 | 难度 |",
        "| --- | --- | --- |",
    ]
    for row in problems:
        lines.append(f"| {row['no']} | {row['title']} | {row['grade']} |")
    lines.append("")
    return "\n".join(lines)


def _render_plan(title: str, overview: str, schedule: List[Dict[str, Any]], problems: List[Dict[str, Any]]) -> str:
    by_no = {row["no"]: row["title"] for row in problems}
    lines = [
        f"# {title} 学习计划",
        "",
        overview.strip() or "按顺序做。每题只改函数体，保存后运行文件看自测。",
        "",
    ]
    for step in schedule:
        names = "、".join(by_no.get(no, no) for no in step["problem_nos"]) or step["title"]
        lines.append(f"## 第 {step['day']} 步 · {step['title']}")
        lines.append("")
        lines.append(f"- 题目：{names}")
        if step.get("note"):
            lines.append(f"- {step['note']}")
        lines.append("")
    return "\n".join(lines)
