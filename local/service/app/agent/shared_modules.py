"""加载仓库根目录 shared/ 下与桌面端共用的纯逻辑模块。"""

from __future__ import annotations

import importlib
import os
import sys
from types import ModuleType

_SHARED_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "shared"))


def load(name: str) -> ModuleType:
    if getattr(sys, "frozen", False):
        return importlib.import_module(name)
    if _SHARED_DIR not in sys.path:
        sys.path.insert(0, _SHARED_DIR)
    return importlib.import_module(name)
