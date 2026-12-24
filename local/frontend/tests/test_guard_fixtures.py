"""Guard 脚本与 fixture 行为测试（CI 用）。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "docs" / "remediation" / "guards" / "fixtures"


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_bad_font_fixture_fails_ui_law():
    path = FIXTURES / "bad_font_literal.py"
    proc = _run([sys.executable, "scripts/check_ui_law.py", str(path)])
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0
    assert "UI-F01" in out or "UI-F06" in out


def test_bad_global_qss_fixture_fails_ui_law():
    path = FIXTURES / "bad_global_qss.py"
    proc = _run([sys.executable, "scripts/check_ui_law.py", str(path)])
    assert proc.returncode != 0
    assert "UI-F04" in proc.stdout + proc.stderr


def test_good_tokens_fixture_passes_ui_law():
    path = FIXTURES / "good_tokens.py"
    proc = _run([sys.executable, "scripts/check_ui_law.py", str(path)])
    assert proc.returncode == 0, proc.stdout + proc.stderr
