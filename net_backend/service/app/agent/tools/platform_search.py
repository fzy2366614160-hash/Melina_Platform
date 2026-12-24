"""后端调用桌面里已有的平台搜索引擎，不再另写一套检索。"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import types
from typing import Any, Dict


def _load_search():
    cached = sys.modules.get("app.common.web_search.search_service")
    if cached is not None and hasattr(cached, "search_web"):
        return cached
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", ".."))
    package = os.path.join(root, "local", "frontend", "app", "common", "web_search")
    parent = sys.modules.get("app.common.web_search")
    if parent is None:
        parent = types.ModuleType("app.common.web_search")
        parent.__path__ = [package]
        sys.modules["app.common.web_search"] = parent
    config_name = "app.common.web_search.searxng_config"
    if config_name not in sys.modules:
        spec = importlib.util.spec_from_file_location(config_name, os.path.join(package, "searxng_config.py"))
        if spec is None or spec.loader is None:
            raise RuntimeError("找不到平台搜索配置")
        module = importlib.util.module_from_spec(spec)
        sys.modules[config_name] = module
        spec.loader.exec_module(module)
    service_name = "app.common.web_search.search_service"
    spec = importlib.util.spec_from_file_location(service_name, os.path.join(package, "search_service.py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("找不到平台搜索引擎")
    service = importlib.util.module_from_spec(spec)
    sys.modules[service_name] = service
    spec.loader.exec_module(service)
    return service


def run_web_search(name: str, args: Dict[str, Any]) -> str:
    payload = args if isinstance(args, dict) else {}
    try:
        engine = _load_search()
    except Exception as exc:
        return json.dumps({"ok": False, "error": f"搜索引擎没有装上：{exc}"}, ensure_ascii=False)
    try:
        if name == "mcp_websearch_search":
            query = str(payload.get("query") or "").strip()
            if not query:
                return json.dumps({"ok": False, "error": "query 不能为空"}, ensure_ascii=False)
            found = engine.search_web(
                query,
                num_results=int(payload.get("num_results") or 6),
                smart=bool(payload.get("smart", False)),
                language=str(payload.get("language") or "auto"),
                restrict_domains=payload.get("restrict_domains") or None,
            )
            results = []
            for row in (found.get("results") or [])[:8]:
                if not isinstance(row, dict):
                    continue
                results.append(
                    {
                        "title": row.get("title") or "",
                        "url": row.get("url") or "",
                        "content": str(row.get("content") or "")[:240],
                        "host": row.get("host") or "",
                    }
                )
            return json.dumps(
                {
                    "ok": bool(found.get("ok")),
                    "query": found.get("query") or query,
                    "error": found.get("error") or "",
                    "results": results,
                },
                ensure_ascii=False,
            )
        if name == "mcp_websearch_fetch":
            url = str(payload.get("url") or "").strip()
            if not url:
                return json.dumps({"ok": False, "error": "url 不能为空"}, ensure_ascii=False)
            article = engine.fetch_article_text(url)
            body = str(article.get("markdown") or article.get("text") or "")
            if article.get("error") and not body:
                return json.dumps({"ok": False, "error": article.get("error"), "url": url}, ensure_ascii=False)
            return json.dumps(
                {
                    "ok": True,
                    "title": article.get("title") or "",
                    "url": url,
                    "markdown": body[:4000],
                },
                ensure_ascii=False,
            )
    except Exception as exc:
        return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)
    return json.dumps({"ok": False, "error": f"未知搜索工具 {name}"}, ensure_ascii=False)
