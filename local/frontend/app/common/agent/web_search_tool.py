# -*- coding: utf-8 -*-
"""平台 Agent 工具：网络搜索（mcp_websearch_*）。

让整个平台的 Agent（不止英语场景）都能通过工具联网检索英文知识文章、抓取正文。
底层复用 app.common.web_search.search_service（SearXNG + LLM 改写/过滤 + 正文抽取），
与英语阅读/听力应用共用同一套能力。

注册方式（参照 knowledge_tools.py）：
  - mcp_websearch_tool_definitions() 提供工具定义
  - execute_mcp_websearch_tool(name, arguments, runtime) 执行
并在 app.common.agent.tools / service 中接入。
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from app.common.web_search import fetch_article_text, search_web


class WebSearchMcpRuntime:
    """网络搜索工具运行时：持有大模型配置（供 smart 模式改写/过滤）。"""

    def __init__(self, llm_config: Optional[Dict[str, Any]] = None) -> None:
        # llm_config: 平台统一模型配置 {api_key, base_url, model}
        self._llm = llm_config or {}

    def search(self, args: Dict[str, Any]) -> Dict[str, Any]:
        query = str(args.get("query", "") or "").strip()
        if not query:
            return {"ok": False, "error": "query 不能为空"}
        num = int(args.get("num_results", 8) or 8)
        language = str(args.get("language", "auto") or "auto")
        smart = bool(args.get("smart", False))
        domains = args.get("restrict_domains") or None
        if domains is not None:
            domains = [str(d) for d in domains if str(d).strip()]
        out = search_web(
            query,
            num_results=num,
            smart=smart,
            llm_config=self._llm if smart else None,
            language=language,
            restrict_domains=domains,
        )
        if not out.get("ok"):
            return {"ok": False, "error": out.get("error", "搜索失败"),
                    "results": [], "query": query}
        return {
            "ok": True,
            "query": query,
            "adjusted_query": out.get("adjusted_query", query),
            "count": len(out.get("results", [])),
            "results": out.get("results", []),
            "intent": out.get("intent"),
        }

    def fetch(self, args: Dict[str, Any]) -> Dict[str, Any]:
        url = str(args.get("url", "") or "").strip()
        if not url:
            return {"ok": False, "error": "url 不能为空"}
        art = fetch_article_text(url)
        if art.get("error") and not art.get("markdown") and not art.get("text"):
            return {"ok": False, "error": art.get("error"), "url": url}
        body = art.get("markdown") or art.get("text") or ""
        return {
            "ok": True,
            "title": art.get("title", ""),
            "url": url,
            "length": len(body),
            "markdown": body[:8000],
        }


def mcp_websearch_tool_definitions() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "mcp_websearch_search",
                "description": (
                    "调用平台搜索引擎，检索教程、百科和知识文章。"
                    "返回 {title,url,content,host,tags} 列表；可用于回答实时/长尾事实、"
                    "补充知识库之外的信息。smart=true 会用大模型改写检索词并过滤低质结果（需配置 LLM）。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "检索词（可中文或英文）"},
                        "num_results": {"type": "integer", "description": "期望返回条数，默认 8"},
                        "language": {"type": "string", "description": "搜索语言：auto / en / zh-CN"},
                        "smart": {"type": "boolean", "description": "是否启用大模型意图改写+结果过滤，默认 false"},
                        "restrict_domains": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "仅保留这些域名的结果（如 ['wikipedia.org','nasa.gov']）",
                        },
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_websearch_fetch",
                "description": "抓取指定网址的正文（Markdown/纯文本），用于精读某篇文章。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "description": "文章链接"},
                    },
                    "required": ["url"],
                },
            },
        },
    ]


def execute_mcp_websearch_tool(
    name: str,
    arguments: Dict[str, Any],
    runtime: Optional[WebSearchMcpRuntime],
) -> Optional[str]:
    if runtime is None:
        return None
    args = arguments or {}
    if name == "mcp_websearch_search":
        payload = runtime.search(args)
    elif name == "mcp_websearch_fetch":
        payload = runtime.fetch(args)
    else:
        return None
    try:
        return json.dumps(payload, ensure_ascii=False)
    except TypeError:
        return json.dumps({"ok": False, "error": "serialization failed"}, ensure_ascii=False)
