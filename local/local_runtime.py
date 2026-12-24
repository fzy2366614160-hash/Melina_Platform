"""本地后端的运行环境。这个进程不打开隧道，也不抓取新闻。"""

from __future__ import annotations

import os
import sys

_TUNNEL_KEYS = (
    "TUNNEL_PROXY_WS_URL",
    "TUNNEL_AGENT_TOKEN",
    "TUNNEL_AGENT_DEBUG",
    "LOCAL_BACKEND_URL",
)


def local_data_dir() -> str:
    """用户指定的位置优先。没指定时，仓库里的包继续用 local/data。"""
    shared = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "shared"))
    if shared not in sys.path:
        sys.path.insert(0, shared)
    from local_data_pref import resolve_user_data_dir

    origin = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    return resolve_user_data_dir(origin)


def apply_local_runtime() -> None:
    """关掉隧道，只监听本机。新闻只从云端快照同步，不抓取订阅源。"""
    os.environ["MELINA_RUNTIME"] = "local"
    os.environ["MELINA_BACKEND_ROLE"] = "local"
    os.environ["LLM_DISABLE_TUNNEL"] = "1"
    for key in _TUNNEL_KEYS:
        os.environ.pop(key, None)
    os.environ["LLM_BACKEND_HOST"] = "127.0.0.1"
    os.environ["LLM_BACKEND_DATA_DIR"] = local_data_dir()


def is_local_runtime() -> bool:
    return os.getenv("MELINA_RUNTIME", "").strip().lower() == "local"
