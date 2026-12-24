#!/usr/bin/env python3
"""Architecture law checker — see docs/remediation/guards/GUARD-SPEC.md."""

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

HOST_EXCLUDE = {
    "local/frontend/app/common/backend_http_base.py",
    "local/frontend/app/main.py",
    "local/frontend/app/common/web_search/search_service.py",
    "local/backend.py",
    "net_backend/run.py",
    "net_backend/ws_tunnel_agent.py",
    "melina/settings.py",
}

APPS_EXCLUDE_SUFFIX = (
    "/api_client.py",
    "/workers.py",
)

APPS_EXCLUDE_DIRS = (
    "local/frontend/app/apps/global_observatory/",
)


class ArchVisitor(ast.NodeVisitor):
    def __init__(self, rel: str) -> None:
        self.rel = rel
        self.violations: List[Violation] = []
        self.imports_requests = False
        self.imports_urllib = False

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name == "requests":
                self.imports_requests = True
                self.violations.append(
                    Violation("AR-H01", self.rel, node.lineno, "import requests")
                )
            if alias.name.startswith("urllib"):
                self.imports_urllib = True
                self.violations.append(
                    Violation("AR-H02", self.rel, node.lineno, f"import {alias.name}")
                )
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        mod = node.module or ""
        if mod == "requests" or mod.startswith("requests."):
            self.violations.append(
                Violation("AR-H01", self.rel, node.lineno, f"from {mod} import ...")
            )
        if mod == "urllib.request" or mod.startswith("urllib"):
            self.violations.append(
                Violation("AR-H02", self.rel, node.lineno, f"from {mod} import ...")
            )
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        for base in node.bases:
            base_name = ""
            if isinstance(base, ast.Name):
                base_name = base.id
            elif isinstance(base, ast.Attribute):
                base_name = base.attr
            if base_name == "QThread":
                if self.rel.endswith("_window.py") or self.rel.endswith("_panel.py"):
                    self.violations.append(
                        Violation(
                            "AR-H04",
                            self.rel,
                            node.lineno,
                            f"class {node.name}(QThread) in window/panel file",
                        )
                    )
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        if node.name in ("now_iso", "_now_iso"):
            if not self.rel.startswith("local/frontend/app/common/"):
                self.violations.append(
                    Violation(
                        "AR-H05",
                        self.rel,
                        node.lineno,
                        f"duplicate {node.name} outside app/common",
                    )
                )
        self.generic_visit(node)


RE_HOST = re.compile(r"https?://(?:127\.0\.0\.1|localhost)(?::|\b)", re.IGNORECASE)


def should_scan_apps_file(rel: str) -> bool:
    if not rel.startswith("local/frontend/app/apps/"):
        return False
    for d in APPS_EXCLUDE_DIRS:
        if rel.startswith(d.rstrip("/")):
            return False
    if rel.endswith(APPS_EXCLUDE_SUFFIX):
        return False
    return True


def scan_file(path: Path) -> List[Violation]:
    rel = normalize_rel(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    violations: List[Violation] = []

    if should_scan_apps_file(rel):
        try:
            tree = ast.parse(text)
            visitor = ArchVisitor(rel)
            visitor.visit(tree)
            violations.extend(visitor.violations)
        except SyntaxError:
            pass

    if rel not in HOST_EXCLUDE:
        for i, line in enumerate(text.splitlines(), start=1):
            if RE_HOST.search(line):
                violations.append(
                    Violation("AR-H03", rel, i, "hardcoded localhost/127.0.0.1 URL")
                )

    return violations


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check PySide architecture law.")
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
        baseline["arch"] = counts
        save_baseline(baseline)
        print(
            f"Updated arch baseline: {sum(sum(r.values()) for r in counts.values())} "
            f"violations in {len(counts)} files"
        )
        return 0

    scanned = {normalize_rel(f) for f in files} if args.changed_only else None
    regressions, increased = compare_to_baseline(
        "arch", counts, baseline, changed_only=args.changed_only, scanned_paths=scanned
    )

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
