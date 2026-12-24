"""桌面端入口：加载仓库 shared/day_board.py（与后端工具同一份逻辑）。"""

from __future__ import annotations

from types import ModuleType

from app.common import shared_modules


def day_board() -> ModuleType:
    return shared_modules.load("day_board")
