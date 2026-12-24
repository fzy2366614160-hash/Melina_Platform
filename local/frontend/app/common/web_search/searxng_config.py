"""SearXNG 基址与超时 — 从 env / agent config 读取，禁止在 UI 层硬编码。"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional, Tuple

_DEFAULT_BASE = "http://127.0.0.1:8888"
_DEFAULT_TIMEOUT = 20


def _load_agent_config() -> Dict[str, Any]:
    try:
        from app.common.data_paths import agent_path, resolve_data_directory

        path = agent_path(resolve_data_directory(), "config.json")
        if not os.path.isfile(path):
            return {}
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def resolve_searxng_settings(config: Optional[Dict[str, Any]] = None) -> Tuple[str, int]:
    """返回 (base_url, timeout_sec)。优先级：参数 > env > agent config > 默认。"""
    cfg = dict(config or _load_agent_config())
    base = (
        str(os.getenv("LLM_SEARXNG_URL", "") or "").strip()
        or str(cfg.get("searxng_base_url") or cfg.get("searxng_url") or "").strip()
        or _DEFAULT_BASE
    ).rstrip("/")
    raw_timeout = os.getenv("LLM_SEARXNG_TIMEOUT", "") or cfg.get("searxng_timeout_sec") or _DEFAULT_TIMEOUT
    try:
        timeout = max(5, int(raw_timeout))
    except (TypeError, ValueError):
        timeout = _DEFAULT_TIMEOUT
    return base, timeout
