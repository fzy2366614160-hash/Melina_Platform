# -*- coding: utf-8 -*-
"""平台级网络搜索能力包（供英语阅读/听力与整个平台 Agent 复用）。

对外主要入口见 search_service.py：
  - search_web(...)        联网检索（SearXNG）+ 可选的 LLM 意图改写与结果过滤
  - fetch_article_text(...) 抓取网页正文（Markdown / 纯文本）
  - ensure_searxng_running() 确保本地 SearXNG 已启动
"""
from app.common.web_search.search_service import (  # noqa: F401
    DEFAULT_ARTICLE_SOURCES,
    ensure_searxng_running,
    fetch_article_text,
    host_of,
    search_web,
)
from app.common.web_search.searxng_config import resolve_searxng_settings  # noqa: F401

__all__ = [
    "search_web",
    "fetch_article_text",
    "ensure_searxng_running",
    "resolve_searxng_settings",
    "host_of",
    "DEFAULT_ARTICLE_SOURCES",
]
