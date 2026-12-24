"""Shared helpers for check_ui_law / check_arch_law."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
BASELINE_PATH = REPO_ROOT / "docs" / "remediation" / "guards" / "baseline.json"


@dataclass
class Violation:
    rule: str
    path: str
    line: int
    message: str

    def format_line(self) -> str:
        rel = self.path
        try:
            rel = str(Path(self.path).relative_to(REPO_ROOT)).replace("\\", "/")
        except ValueError:
            rel = self.path.replace("\\", "/")
        return f"{self.rule} {rel}:{self.line} {self.message}"


def load_baseline() -> dict:
    if not BASELINE_PATH.is_file():
        return {"version": 1, "updated": "", "ui": {}, "arch": {}}
    with BASELINE_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def save_baseline(data: dict) -> None:
    data["version"] = 1
    data["updated"] = date.today().isoformat()
    BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with BASELINE_PATH.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def normalize_rel(path: Path) -> str:
    try:
        return str(path.relative_to(REPO_ROOT)).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def aggregate(violations: Iterable[Violation]) -> Dict[str, Dict[str, int]]:
    counts: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for v in violations:
        counts[v.path][v.rule] += 1
    return {p: dict(rules) for p, rules in counts.items()}


def compare_to_baseline(
    bucket: str,
    current: Dict[str, Dict[str, int]],
    baseline: dict,
    *,
    changed_only: bool,
    scanned_paths: Optional[set] = None,
) -> Tuple[List[str], bool]:
    """Return (regression messages, increased)."""
    base_bucket = baseline.get(bucket) or {}
    regressions: List[str] = []
    increased = False

    for path, rules in current.items():
        if scanned_paths is not None and path not in scanned_paths:
            continue
        base_rules = base_bucket.get(path) or {}
        if not base_rules and rules and not baseline.get("updated"):
            # Empty baseline placeholder — skip ratchet until first snapshot.
            continue
        for rule, count in rules.items():
            base_count = int(base_rules.get(rule, 0))
            if count > base_count:
                increased = True
                regressions.append(
                    f"{rule} {path}: {count} violations (baseline {base_count}, +{count - base_count})"
                )
        if not base_rules and rules and baseline.get("updated"):
            increased = True
            total = sum(rules.values())
            regressions.append(f"NEW {path}: {total} violations (not in baseline)")

    return regressions, increased


def iter_py_files(paths: Optional[List[Path]], default_root: Path) -> List[Path]:
    if paths:
        out: List[Path] = []
        for p in paths:
            p = Path(p).resolve()
            if p.is_dir():
                out.extend(sorted(p.rglob("*.py")))
            elif p.suffix == ".py" and p.is_file():
                out.append(p)
        return out
    return sorted(default_root.rglob("*.py"))
