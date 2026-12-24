"""服务器管理入口：python local/frontend/server_admin.py"""

from __future__ import annotations

import os
import sys

_FRONTEND = os.path.dirname(os.path.abspath(__file__))
if _FRONTEND not in sys.path:
    sys.path.insert(0, _FRONTEND)

from app.apps.server_admin.server_admin_window import main  # noqa: E402


if __name__ == "__main__":
    main()
