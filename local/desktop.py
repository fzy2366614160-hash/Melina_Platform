"""local 应用的桌面前端。由 local/run.py 拉起。"""

from __future__ import annotations

import os
import sys

_FRONTEND = os.path.abspath(os.path.join(os.path.dirname(__file__), "frontend"))
if _FRONTEND not in sys.path:
    sys.path.insert(0, _FRONTEND)

from app.common.runtime_mode import prepare_runtime  # noqa: E402

prepare_runtime()

from app.main import run_app  # noqa: E402

if __name__ == "__main__":
    run_app()
