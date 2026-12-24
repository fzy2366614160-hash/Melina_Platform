"""Shared baseline ratchet for check_ui_law / check_arch_law."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
BASELINE_PATH = REPO_ROOT / "docs" / "remediation" / "guards" / "baseline.json"

Violation = Tuple[str, int, str]  # rule_id, line_no, message


def normalize_path(path: Path | str) -> str:
    p = Path(path).resolve()
    try:
        rel = p.relative_to(REPO_ROOT)
    except ValueError:
        rel = p
    return rel.as_posix()


def load_baseline() -> dict:
    if not BASELINE_PATH.is_file():
        return {"version": 1, "updated": "", "ui": {}, "arch": {}}
    with BASELINE_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def save_baseline(data: dict) -> None:
    data["updated"] = date.today().isoformat()
    BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with BASELINE_PATH.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def counts_from_violations(violations: Iterable[Violation]) -> Dict[str, int]:
    out: Dict[str, int] = defaultdict(int)
    for rule_id, _, _ in violations:
        out[rule_id] += 1
    return dict(out)


def format_violation(rule_id: str, path: str, line_no: int, message: str) -> str:
    return f"{rule_id} {path}:{line_no} {message}"


def compare_baseline(
    category: str,
    file_counts: Dict[str, Dict[str, int]],
    *,
    update_baseline: bool,
) -> Tuple[List[str], bool]:
    """Return (report_lines, failed)."""
    baseline = load_baseline()
    bucket: Dict[str, Dict[str, int]] = dict(baseline.get(category) or {})
    lines: List[str] = []
    failed = False

    if update_baseline:
        bucket.update(file_counts)
        baseline[category] = bucket
        save_baseline(baseline)
        return lines, False

    for path, counts in sorted(file_counts.items()):
        if not counts:
            continue
        prev = bucket.get(path) or {}
        for rule_id, count in sorted(counts.items()):
            allowed = int(prev.get(rule_id, 0))
            if count > allowed:
                failed = True
                lines.append(
                    f"{category}:{path} {rule_id} count {count} > baseline {allowed} (+{count - allowed})"
                )
        # New file with violations and no baseline row at all
        if path not in bucket and sum(counts.values()) > 0:
            failed = True
            lines.append(
                f"{category}:{path} new file with {sum(counts.values())} violation(s); "
                "run --update-baseline after intentional bulk fix"
            )

    return lines, failed


def default_scan_roots() -> List[Path]:
    return [REPO_ROOT / "local" / "frontend" / "app"]
