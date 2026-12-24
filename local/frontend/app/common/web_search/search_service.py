# -*- coding: utf-8 -*-
"""
平台级网络搜索服务：封装 SearXNG 检索 + 大模型意图改写/结果过滤 + 文章抓取。

设计目标
--------
让整个平台的 Agent（不止英语场景）都能调用本服务获取实时/长尾网络信息：
  - 搜索：search_web(...)
  - 抓取正文：fetch_article_text(url)
  - 站点管理：DEFAULT_ARTICLE_SOURCES（百科/新闻/科普白名单，用于 site: 限定与结果过滤）

LLM 改写/过滤复用 English_Component/reading_engine/article/agent 的
rewrite_query / filter_results（「摘选必要代码」），需要大模型配置：
  cfg = {"translator": {"api_key", "api_base", "model_name"}}
缺配置或模型调用失败时**优雅降级**——退回原词检索 / 不过滤，绝不拖垮基础检索。
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional

from urllib.parse import urlparse

from app.common.web_search.searxng_config import resolve_searxng_settings


# ── 定位 English_Component（reading_engine / searxng_core 所在目录）───────────────
def _find_english_component() -> Optional[str]:
    cur = os.path.dirname(os.path.abspath(__file__))
    for _ in range(10):
        cand = os.path.join(cur, "English_Component")
        if os.path.isdir(cand):
            return cand
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    # 兜底：pyside 在 English_Component 同级目录
    return None


_EC = _find_english_component()
if _EC and _EC not in sys.path:
    sys.path.insert(0, _EC)


# ── SearXNG 客户端 / 启动器 ──────────────────────────────────────────────────────
def _import_searxng():
    from searxng_core import SearXNGClient, Launcher  # type: ignore
    return SearXNGClient, Launcher


def ensure_searxng_running(
    base_url: str | None = None,
    timeout: int | None = None,
    *,
    llm_config: Optional[Dict[str, Any]] = None,
) -> bool:
    """确保 SearXNG 实例已在配置的 base_url 运行；未运行则尝试拉起。"""
    resolved_base, _ = resolve_searxng_settings(llm_config)
    base = (base_url or resolved_base).rstrip("/")
    boot_timeout = 60 if timeout is None else max(10, int(timeout))
    try:
        _, Launcher = _import_searxng()
    except Exception:
        return False
    try:
        launcher = Launcher()
        return launcher.ensure_running(base_url=base, timeout=boot_timeout)
    except TypeError:
        try:
            return launcher.ensure_running(timeout=boot_timeout)
        except Exception:
            return False
    except Exception:
        return False


# ── 文章来源白名单（百科 / 新闻 / 科普 / 学习…）────────────────────────────────────
DEFAULT_ARTICLE_SOURCES = [
    {"name": "维基百科", "domain": "wikipedia.org", "category": "百科", "enabled": True},
    {"name": "简易维基", "domain": "simple.wikipedia.org", "category": "百科", "enabled": True},
    {"name": "大英百科", "domain": "britannica.com", "category": "百科", "enabled": True},
    {"name": "VOA 慢速英语", "domain": "learningenglish.voanews.com", "category": "学习", "enabled": True},
    {"name": "BBC 英语教学", "domain": "bbc.co.uk", "category": "学习", "enabled": True},
    {"name": "NPR 新闻", "domain": "npr.org", "category": "新闻", "enabled": False},
    {"name": "史密森尼", "domain": "smithsonianmag.com", "category": "科普", "enabled": True},
    {"name": "国家地理", "domain": "nationalgeographic.com", "category": "自然", "enabled": True},
    {"name": "NASA", "domain": "nasa.gov", "category": "科普", "enabled": True},
    {"name": "科学日报", "domain": "sciencedaily.com", "category": "科普", "enabled": True},
    {"name": "万物之理", "domain": "howstuffworks.com", "category": "科普", "enabled": True},
    {"name": "历史频道", "domain": "history.com", "category": "历史", "enabled": True},
]


def host_of(url: str) -> str:
    """返回 url 的主机名（去 www. 前缀，小写）。"""
    try:
        h = urlparse(url or "").netloc.lower()
    except Exception:
        return ""
    if h.startswith("www."):
        h = h[4:]
    return h


def _build_site_clause(domains: List[str], max_n: int = 12) -> str:
    doms = [d.strip().lower().lstrip("*").rstrip("/") for d in (domains or [])][:max_n]
    doms = [d for d in doms if d]
    if not doms:
        return ""
    return "(" + " OR ".join(f"site:{d}" for d in doms) + ")"


def _is_allowed(url: str, domains: List[str]) -> bool:
    host = host_of(url)
    if not host:
        return False
    for d in domains:
        d = d.strip().lower().lstrip("*").rstrip("/")
        if not d:
            continue
        if host == d or host.endswith("." + d):
            return True
    return False


# ── LLM 改写 / 过滤（来自 reading_engine/article/agent，优雅降级）─────────────────
def _import_agent():
    from reading_engine.article.agent import (  # type: ignore
        rewrite_query,
        filter_results,
    )
    return rewrite_query, filter_results


def _translator_cfg_from_llm(llm_config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """把平台统一的 LLM 配置转成 agent 所需的 translator 结构。"""
    if not isinstance(llm_config, dict):
        return {"translator": {}}
    return {
        "translator": {
            "api_key": str(llm_config.get("api_key") or llm_config.get("api_key") or ""),
            "api_base": str(llm_config.get("base_url") or llm_config.get("api_base") or ""),
            "model_name": str(llm_config.get("model") or llm_config.get("model_name") or ""),
        }
    }


# ── 原始检索 ─────────────────────────────────────────────────────────────────────
def _raw_search(query: str, num_results: int, base_url: str,
                language: str, timeout: int, time_range: str = None) -> List[Dict[str, Any]]:
    try:
        SearXNGClient, _ = _import_searxng()
    except Exception as e:  # 依赖缺失直接透出
        raise RuntimeError(f"搜索后端不可用：{e}") from e
    client = SearXNGClient(base_url)
    kwargs: Dict[str, Any] = {
        "num_results": max(num_results, 5),
        "language": language or "auto",
    }
    if time_range:
        kwargs["time_range"] = time_range
    try:
        res = client.search(query, timeout=timeout, **kwargs)
    except TypeError:
        res = client.search(query, **kwargs)
    for r in res:
        r.setdefault("host", host_of(r.get("url", "")))
    return res


# ── 对外主入口 ──────────────────────────────────────────────────────────────────
def search_web(
    query: str,
    num_results: int = 8,
    *,
    smart: bool = False,
    llm_config: Optional[Dict[str, Any]] = None,
    base_url: str | None = None,
    language: str = "auto",
    site_clause: str = "",
    restrict_domains: Optional[List[str]] = None,
    timeout: int | None = None,
    searxng_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """联网检索（SearXNG），可选 LLM 智能增强。

    Args:
        query: 检索词（可中可英）
        num_results: 期望返回条数
        smart: 是否用大模型做「意图识别 → 检索词改写」与「结果过滤+打标」
        llm_config: 平台统一 LLM 配置 {api_key, base_url, model}
        base_url: SearXNG 地址
        language: 搜索语言（auto/en/zh-CN…）
        site_clause: 显式 site: 限定子句（如 "(site:a.com OR site:b.com)"）
        restrict_domains: 启用域白名单（结果仅保留这些域），与 site_clause 二选一更稳妥
        timeout: 单次请求超时（秒）

    Returns:
        {"ok": bool, "query": str, "adjusted_query": str, "results": [...],
         "intent": dict|None, "report": dict, "error": str}
    """
    q = (query or "").strip()
    if not q:
        return {"ok": False, "error": "query 不能为空", "results": []}

    resolved_base, resolved_timeout = resolve_searxng_settings(searxng_config or llm_config)
    base_url = (base_url or resolved_base).rstrip("/")
    timeout = resolved_timeout if timeout is None else max(5, int(timeout))

    # 域白名单 → site: 子句
    if not site_clause and restrict_domains:
        site_clause = _build_site_clause(restrict_domains)

    report: Dict[str, Any] = {
        "input": q, "adjusted_query": "", "intent": None,
        "tiers": [], "agent_filter": None, "expanded": False,
        "final_count": 0, "error": None,
    }

    try:
        primary_q = f"{q} {site_clause}".strip() if site_clause else q
        primary = _raw_search(primary_q, num_results, base_url, language, timeout)
    except Exception as e:
        return {"ok": False, "error": str(e), "results": [], "report": report}

    report["adjusted_query"] = primary_q
    report["tiers"].append({"name": "主搜索", "query": primary_q, "results": primary})

    intent = None
    if smart and llm_config:
        try:
            rewrite_query, filter_results = _import_agent()
            cfg = _translator_cfg_from_llm(llm_config)
            if cfg["translator"].get("api_key"):
                intent = rewrite_query(q, cfg)
                new_q = intent.get("query") or q
                if new_q and new_q != q:
                    smart_q = f"{new_q} {site_clause}".strip() if site_clause else new_q
                    smart_res = _raw_search(smart_q, num_results, base_url, language, timeout)
                    report["tiers"].append({"name": "智能改写搜索", "query": smart_q, "results": smart_res})
                    if smart_res:
                        primary = smart_res
                        report["adjusted_query"] = smart_q
        except Exception as e:
            intent = {"query": q, "intent": "", "tags": [], "difficulty": "",
                      "_warn": str(e)}

    # 过滤 + 打标
    collected: List[Dict[str, Any]] = []
    seen = set()
    kept = None
    if smart and intent is not None and llm_config:
        try:
            _, filter_results = _import_agent()
            cfg = _translator_cfg_from_llm(llm_config)
            if cfg["translator"].get("api_key"):
                filt = filter_results(primary, intent.get("intent", "") or q, cfg)
                report["agent_filter"] = filt
                kept = filt.get("keep", set())
        except Exception as e:
            report["agent_filter"] = {"error": str(e)}

    def _add(results, expanded):
        for r in results:
            u = r.get("url", "")
            if u and u in seen:
                continue
            if restrict_domains and not _is_allowed(u, restrict_domains):
                continue
            seen.add(u)
            collected.append({"raw": r, "tags": [], "expanded": expanded})

    if kept is not None:
        _add([r for i, r in enumerate(primary) if i in kept], False)
    else:
        _add(primary, False)

    # 不足则放宽（去掉 site 限定、加大返回量）
    if len(collected) < num_results:
        try:
            relaxed = _raw_search(q, num_results, base_url, language, timeout)
            report["tiers"].append({"name": "扩展搜索（去掉 site 限定）", "query": q, "results": relaxed})
            _add(relaxed, True)
        except Exception:
            pass

    # 汇总标签
    af = report.get("agent_filter")
    if isinstance(af, dict) and isinstance(af.get("tags"), dict):
        tagmap = af["tags"]
        for e in collected:
            if e["expanded"]:
                continue
            u = e["raw"].get("url", "")
            for i, pr in enumerate(primary):
                if pr.get("url") == u and i in tagmap:
                    e["tags"] = list(tagmap[i])[:4]
                    break

    final = collected[:num_results]
    report["expanded"] = any(e["expanded"] for e in final)
    report["final_count"] = len(final)

    entries = [{
        "title": r["raw"].get("title", ""),
        "url": r["raw"].get("url", ""),
        "content": (r["raw"].get("content") or "")[:400],
        "host": r["raw"].get("host", ""),
        "engine": r["raw"].get("engine", ""),
        "tags": r["tags"],
    } for r in final]

    return {
        "ok": True,
        "query": q,
        "adjusted_query": report["adjusted_query"],
        "results": entries,
        "intent": intent,
        "report": report,
        "error": "",
    }


# ── 文章抓取（正文抽取）────────────────────────────────────────────────────────────
def fetch_article_text(url: str, timeout: int = 25) -> Dict[str, Any]:
    """抓取 url 并抽取正文（Markdown / 纯文本）。

    Returns:
        {"title": str, "url": str, "markdown": str, "text": str, "error": str}
    """
    try:
        from reading_engine.article.reader import fetch_article  # type: ignore
    except Exception as e:
        return {"title": "", "url": url, "markdown": "", "text": "", "error": f"抓取模块不可用：{e}"}
    try:
        return fetch_article(url, timeout=timeout)
    except Exception as e:  # 不应抛，但兜底
        return {"title": "", "url": url, "markdown": "", "text": "", "error": str(e)}
