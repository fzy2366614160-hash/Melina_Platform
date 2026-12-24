"""云端后端负责抓取。本地后端只同步，不轮询订阅源。"""

from __future__ import annotations

import os


def backend_role() -> str:
    raw = str(os.getenv("MELINA_BACKEND_ROLE", "") or "").strip().lower()
    if raw in ("cloud", "local"):
        return raw
    if str(os.getenv("MELINA_RUNTIME", "") or "").strip().lower() == "local":
        return "local"
    return "local"


def crawl_enabled() -> bool:
    return backend_role() == "cloud"


def cloud_news_url() -> str:
    return str(os.getenv("MELINA_CLOUD_NEWS_URL", "") or "").strip().rstrip("/")


def cloud_news_token() -> str:
    return str(os.getenv("MELINA_CLOUD_NEWS_TOKEN", "") or "").strip()
