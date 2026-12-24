"""登录永远打到 Melina。业务数据直连本机后端。"""

from __future__ import annotations

import os

DEFAULT_HTTP_API_BASE = "http://melina.com.cn"
_LOCAL = "http://127.0.0.1:8765"


def auth_http_base() -> str:
    """账号、版本清单都在 Melina 上，不跟业务数据走。"""
    return os.getenv("MELINA_AUTH_BASE", DEFAULT_HTTP_API_BASE).rstrip("/")


def _local_backend() -> str:
    return os.getenv("LLM_BACKEND_URL", _LOCAL).rstrip("/")


def backend_http_base() -> str:
    """业务 API。Melina 只负责确认账号，确认之后直连本机后端。"""
    return _local_backend()
