#!/usr/bin/env python3
"""UI law checker — see docs/remediation/guards/GUARD-SPEC.md."""

from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path
from typing import List, Set

from guard_utils import (
    Violation,
    aggregate,
    compare_to_baseline,
    iter_py_files,
    load_baseline,
    normalize_rel,
    save_baseline,
)

ALLOWED_FONT_PX = {16, 18, 20, 22, 24, 26, 28, 32, 36}
LEGACY_FONT_PX = {12, 13, 14, 15, 17, 19, 23, 30, 40, 42}

THEME_ALLOWLIST = {
    "local/frontend/app/apps/budget/theme.py",
    "local/frontend/app/apps/english_learning/theme.py",
    "local/frontend/app/apps/code_camp/theme.py",
    "local/frontend/app/apps/web_agent/theme.py",
    "local/frontend/app/apps/global_observatory/theme.py",
    "local/frontend/app/apps/llm/studio/theme.py",
    "local/frontend/app/apps/ppt_studio/ppt_studio_theme.py",
    "local/frontend/app/apps/tasks/work_system_theme.py",
    "local/frontend/app/apps/tasks/theme.py",
}

RE_FONT_PX = re.compile(r"font-size\s*:\s*(\d+)\s*px", re.IGNORECASE)
RE_FONT_PT = re.compile(r"font-size\s*:\s*\d+\s*pt", re.IGNORECASE)
RE_GLOBAL_QSS = re.compile(
    r"(?:^|[\s{])(?:QWidget|QLabel|\*)\s*\{", re.MULTILINE
)
RE_FIXED_HEIGHT = re.compile(r"setFixedHeight\s*\(\s*(\d+)")


class PointSizeVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.hits: List[int] = []

    def visit_Call(self, node: ast.Call) -> None:
        name = ""
        if isinstance(node.func, ast.Attribute):
            name = node.func.attr
        elif isinstance(node.func, ast.Name):
            name = node.func.id
        if name in ("setPointSize", "setFontPointSize"):
            self.hits.append(node.lineno)
        self.generic_visit(node)


def scan_file(path: Path) -> List[Violation]:
    rel = normalize_rel(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    violations: List[Violation] = []

    for i, line in enumerate(lines, start=1):
        m = RE_FONT_PX.search(line)
        if m:
            size = int(m.group(1))
            if size not in ALLOWED_FONT_PX:
                rule = "UI-F06" if size in LEGACY_FONT_PX else "UI-F01"
                violations.append(
                    Violation(rule, rel, i, f"font-size:{size}px")
                )
        if RE_FONT_PT.search(line):
            violations.append(Violation("UI-F02", rel, i, "font-size with pt unit"))

    # Global QSS in setStyleSheet strings (heuristic: multiline strings)
    for match in re.finditer(r'setStyleSheet\s*\(\s*(["\']{3}.*?["\']{3}|["\'].*?["\'])', text, re.DOTALL):
        chunk = match.group(1).strip('"\'')
        if RE_GLOBAL_QSS.search(chunk):
            line_no = text[: match.start()].count("\n") + 1
            violations.append(
                Violation("UI-F04", rel, line_no, "unscoped QWidget/QLabel/* QSS")
            )

    try:
        tree = ast.parse(text)
    except SyntaxError:
        tree = None
    if tree is not None:
        visitor = PointSizeVisitor()
        visitor.visit(tree)
        for ln in visitor.hits:
            violations.append(Violation("UI-F03", rel, ln, "setPointSize/setFontPointSize"))

    # UI-F05: fixed height <= 32 while file has large font QSS
    has_large_font = any(
        int(m.group(1)) >= 16 for m in RE_FONT_PX.finditer(text)
    )
    if has_large_font:
        for i, line in enumerate(lines, start=1):
            m = RE_FIXED_HEIGHT.search(line)
            if m and int(m.group(1)) <= 32:
                violations.append(
                    Violation(
                        "UI-F05",
                        rel,
                        i,
                        f"setFixedHeight({m.group(1)}) with font-size>=16px in file",
                    )
                )

    # UI-F07: new theme.py outside allowlist
    if rel.endswith("theme.py") or rel.endswith("ppt_studio_theme.py"):
        if rel not in THEME_ALLOWLIST:
            violations.append(
                Violation("UI-F07", rel, 1, "theme module outside allowlist")
            )

    return violations


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check PySide UI law violations.")
    parser.add_argument("paths", nargs="*", help="Files or dirs (default: local/frontend/app)")
    parser.add_argument("--changed-only", action="store_true")
    parser.add_argument("--update-baseline", action="store_true")
    args = parser.parse_args(argv)

    root = Path(__file__).resolve().parents[1] / "local" / "frontend" / "app"
    input_paths = [Path(p) for p in args.paths] if args.paths else None
    files = iter_py_files(input_paths, root)

    all_v: List[Violation] = []
    for fp in files:
        all_v.extend(scan_file(fp))

    for v in sorted(all_v, key=lambda x: (x.path, x.line, x.rule)):
        print(v.format_line())

    counts = aggregate(all_v)
    baseline = load_baseline()

    if args.update_baseline:
        baseline["ui"] = counts
        save_baseline(baseline)
        print(f"Updated UI baseline: {sum(sum(r.values()) for r in counts.values())} violations in {len(counts)} files")
        return 0

    scanned = {normalize_rel(f) for f in files} if args.changed_only else None
    regressions, increased = compare_to_baseline("ui", counts, baseline, changed_only=args.changed_only, scanned_paths=scanned)

    if regressions:
        print("\nBaseline regressions:")
        for r in regressions:
            print(r)
        return 1

    if increased:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
