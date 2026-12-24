"""静态检查：english_learning 内 FONT_* / label_css 必须已从 typography 导入。"""

from __future__ import annotations

import ast
import re
from pathlib import Path

TYPO_NAMES = frozenset(
    {"FONT_XS", "FONT_BODY", "FONT_EMPH", "FONT_H3", "FONT_H2", "FONT_PAGE", "label_css"}
)
ROOT = Path(__file__).resolve().parents[2] / "app" / "apps" / "english_learning"


def _missing_typography_imports(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "app.common.typography":
            for alias in node.names:
                imported.add(alias.name)
    used = set(re.findall(r"\b(FONT_[A-Z0-9_]+|label_css)\b", text))
    return sorted(t for t in used if t in TYPO_NAMES and t not in imported)


def test_english_learning_typography_imports_complete():
    missing_by_file: dict[str, list[str]] = {}
    for path in ROOT.rglob("*.py"):
        missing = _missing_typography_imports(path)
        if missing:
            missing_by_file[str(path.relative_to(ROOT.parent.parent))] = missing
    assert not missing_by_file, f"Missing typography imports: {missing_by_file}"
