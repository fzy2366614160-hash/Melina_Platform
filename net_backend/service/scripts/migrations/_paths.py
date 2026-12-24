"""一次性数据迁移脚本共享路径。"""

from __future__ import annotations

import os


def repo_root() -> str:
    here = os.path.abspath(os.path.dirname(__file__))
    return os.path.abspath(os.path.join(here, "..", "..", "..", ".."))
