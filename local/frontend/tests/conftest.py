"""Pytest: pyside app package must win over backend/app on sys.path."""

from __future__ import annotations

import sys
from pathlib import Path

_PYSIDE_ROOT = Path(__file__).resolve().parents[1]
_root = str(_PYSIDE_ROOT)
if _root not in sys.path:
    sys.path.insert(0, _root)
