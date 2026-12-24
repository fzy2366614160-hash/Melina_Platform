"""爬虫调度服务：管理 Playwright 浏览器会话 + 多源合并 + 缓存。"""

from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import time
from typing import Any, Dict, List, Optional

from app.data_layout import DataLayout

# 适配器
from app.english_crawler.sources.youdao_adapter import YoudaoAdapter, clean_example_en
from app.english_crawler.sources.free_dictionary import fetch_free_dictionary
from app.english_crawler.sources.iciba_adapter import IcibaAdapter
from app.english_crawler.sources.oald_adapter import OaldAdapter


def _example_count(data: Any) -> int:
    count = 0
    for ex in (data or {}).get("examples") or []:
        if isinstance(ex, dict) and str(ex.get("en") or "").strip():
            count += 1
    return count


def _has_meanings(data: Any) -> bool:
    """有可用释义。限流空页、超时和报错都不算查到。"""
    if not isinstance(data, dict) or str(data.get("error") or "").strip():
        return False
    for item in data.get("meanings") or []:
        if isinstance(item, dict) and str(item.get("definition") or "").strip():
            return True
    return False


_crawler_loop: Optional[asyncio.AbstractEventLoop] = None
_crawler_loop_guard = threading.Lock()


def run_crawler(coro: Any, timeout: float = 45) -> Any:
    """爬虫协程固定跑在同一条事件循环上，避免浏览器绑在已经关掉的循环里。"""
    loop = _crawler_event_loop()
    fut = asyncio.run_coroutine_threadsafe(coro, loop)
    try:
        return fut.result(timeout=timeout)
    except Exception:
        fut.cancel()
        raise


def _crawler_event_loop() -> asyncio.AbstractEventLoop:
    global _crawler_loop
    with _crawler_loop_guard:
        if _crawler_loop is not None and _crawler_loop.is_running() and not _crawler_loop.is_closed():
            return _crawler_loop
        loop = asyncio.new_event_loop()
        started = threading.Event()

        def _spin() -> None:
            asyncio.set_event_loop(loop)
            loop.call_soon(started.set)
            loop.run_forever()

        threading.Thread(target=_spin, name="english-crawler-loop", daemon=True).start()
        started.wait(timeout=2)
        _crawler_loop = loop
        return loop


def crawl_unavailable(lemma: str) -> Dict[str, Any]:
    return {
        "lemma": str(lemma or "").strip(),
        "phonetic_us": "",
        "phonetic_uk": "",
        "meanings": [],
        "examples": [],
        "error": "词典服务这次没有回应，请再试一次",
    }


def _split_pos_def(text: str) -> tuple[str, str]:
    text = text.strip()
    for sep in (". ", "."):
        idx = text.find(sep)
        if 0 < idx < 12:
            return text[: idx + 1].strip(), text[idx + 1 :].strip()
    return "", text


class CrawlerService:
    """单例爬虫服务。

    使用一个共享的 Playwright 浏览器实例（懒加载），多源并发爬取后合并结果。
    结果缓存到 backend/data/english_learning/crawler_cache.json。
    """

    _instance: Optional["CrawlerService"] = None
    _lock = threading.Lock()

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, data_layout: Optional[DataLayout] = None) -> None:
        if getattr(self, "_initialized", False):
            return
        self._initialized = True

        self._data_layout = data_layout or DataLayout()
        self._cache_path = self._data_layout.app_path("english_learning", "crawler_cache.json")
        self._adapters: Dict[str, Any] = {
            "youdao": YoudaoAdapter(min_interval=2.0),
            "iciba": IcibaAdapter(min_interval=2.0),
            "oald": OaldAdapter(min_interval=3.0),
        }
        self._playwright = None
        self._browser = None
        self._browser_lock = threading.Lock()
        self._fetch_lock = threading.Lock()
        self._cache: Dict[str, Any] = self._load_cache()

    # ---------- 缓存 ----------

    def _load_cache(self) -> Dict[str, Any]:
        if not os.path.isfile(self._cache_path):
            return {"version": 1, "entries": {}}
        try:
            with open(self._cache_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {"version": 1, "entries": {}}

    def _save_cache(self) -> None:
        try:
            os.makedirs(os.path.dirname(self._cache_path), exist_ok=True)
            with open(self._cache_path, "w", encoding="utf-8") as f:
                json.dump(self._cache, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _cache_key(self, lemma: str) -> str:
        return lemma.strip().lower()

    def _get_cache(self, lemma: str) -> Optional[Dict[str, Any]]:
        key = self._cache_key(lemma)
        entry = self._cache.get("entries", {}).get(key)
        if not entry:
            return None
        # 缓存有效期 7 天。没有释义的旧记录是限流空页，丢掉后重新请求。
        data = entry.get("data")
        if time.time() - float(entry.get("ts", 0)) > 7 * 86400 or not _has_meanings(data):
            self._cache.get("entries", {}).pop(key, None)
            return None
        return data

    def _set_cache(self, lemma: str, data: Dict[str, Any]) -> None:
        if not _has_meanings(data):
            return
        self._cache.setdefault("entries", {})[self._cache_key(lemma)] = {
            "ts": time.time(),
            "data": data,
        }
        self._save_cache()

    # ---------- 浏览器会话 ----------

    async def _drop_browser(self) -> None:
        browser, playwright = self._browser, self._playwright
        self._browser = None
        self._playwright = None
        for closer in (getattr(browser, "close", None), getattr(playwright, "stop", None)):
            if closer is None:
                continue
            try:
                await closer()
            except Exception:
                pass

    async def _ensure_browser(self):
        """懒加载 Playwright + Chromium。已经断开的浏览器丢掉重开。"""
        browser = self._browser
        if browser is not None:
            try:
                if browser.is_connected():
                    return browser
            except Exception:
                pass
            await self._drop_browser()
        from playwright.async_api import async_playwright

        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(headless=True)
        return self._browser

    async def _open_page(self):
        browser = await self._ensure_browser()
        return await browser.new_page(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
        )

    async def _new_page(self):
        try:
            return await self._open_page()
        except Exception:
            await self._drop_browser()
            return await self._open_page()

    # ---------- 爬取 ----------

    async def crawl_word(
        self,
        lemma: str,
        *,
        sources: Optional[List[str]] = None,
        use_cache: bool = True,
    ) -> Dict[str, Any]:
        lemma = lemma.strip()
        if not lemma:
            raise ValueError("单词为空")

        if use_cache:
            cached = self._get_cache(lemma)
            if cached:
                # 旧缓存可能只有释义、没有例句。补一次再交给界面，避免一直显示「例句查不到」。
                if _example_count(cached) == 0 and not cached.get("examples_filled"):
                    youdao = self._adapters.get("youdao")
                    if (
                        youdao is not None
                        and hasattr(youdao, "top_up_examples")
                        and not (hasattr(youdao, "cooling_down") and youdao.cooling_down())
                    ):
                        with self._fetch_lock:
                            try:
                                cached["examples"] = youdao.top_up_examples(lemma, [], 10, throttle=True)
                            except Exception:
                                cached["examples"] = []
                        cached["examples_filled"] = True
                        self._set_cache(lemma, cached)
                cached["from_cache"] = True
                return cached

        target_sources = sources or ["youdao", "iciba"]
        adapters = [(name, self._adapters[name]) for name in target_sources if name in self._adapters]
        if not adapters:
            raise ValueError(f"未知数据源: {target_sources}")

        # 排队后再打有道。轻量请求拿到释义就返回。被限流时改走公开词典，不再开浏览器补枪。
        blocked = False
        with self._fetch_lock:
            youdao = self._adapters.get("youdao")
            if youdao is not None and hasattr(youdao, "crawl_http_fast") and (
                not sources or "youdao" in sources
            ):
                try:
                    fast = youdao.crawl_http_fast(lemma)
                except Exception:
                    fast = None
                if _has_meanings(fast):
                    self._set_cache(lemma, fast)
                    return fast
                blocked = isinstance(fast, dict) and str(fast.get("error") or "") == "blocked"
        if blocked:
            # 有道已经限流。不再开浏览器继续打它，改查公开英文词典。
            other = fetch_free_dictionary(lemma)
            if _has_meanings(other):
                # 不写入 7 天缓存。有道恢复后，下一次仍去要中文释义。
                return other
            return {
                "lemma": lemma,
                "phonetic_us": "",
                "phonetic_uk": "",
                "meanings": [],
                "examples": [],
                "error": "词典站点暂时没有返回释义，可能被限流了，请稍后再试",
            }

        try:
            page = await self._new_page()
        except Exception:
            other = fetch_free_dictionary(lemma)
            if _has_meanings(other):
                return other
            return crawl_unavailable(lemma)
        results: List[Dict[str, Any]] = []
        try:
            for name, adapter in adapters:
                try:
                    data = await adapter.crawl(page, lemma)
                    results.append(data)
                except Exception as e:  # noqa: BLE001
                    results.append({**adapter._empty(lemma), "error": str(e)})
        finally:
            try:
                await page.close()
            except Exception:
                pass

        merged = self._merge_results(lemma, results)
        # 合并柯林斯字段
        for r in results:
            if r.get("collins") and not merged.get("collins"):
                merged["collins"] = r.get("collins")
                break
        if _has_meanings(merged):
            self._set_cache(lemma, merged)
            return merged
        merged["error"] = "词典站点暂时没有返回释义，可能被限流了，请稍后再试"
        return merged

    async def crawl_examples(self, lemma: str, max_count: int = 10) -> List[Dict[str, str]]:
        data = await self.crawl_word(lemma, use_cache=True)
        return data.get("examples", [])[:max_count]

    # ---------- 多源合并 ----------

    def _merge_results(self, lemma: str, results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """多源合并：音标取有道，释义取最全源，例句取并集去重。"""
        if not results:
            return {
                "lemma": lemma,
                "phonetic_us": "",
                "phonetic_uk": "",
                "meanings": [],
                "examples": [],
                "source": "merged",
                "notes": "无可用结果",
            }

        # 过滤掉出错的结果
        valid = [r for r in results if not r.get("error") and (r.get("meanings") or r.get("examples"))]
        if not valid:
            valid = results

        # 音标：优先 youdao
        phonetic_us = ""
        phonetic_uk = ""
        for r in results:
            if r.get("source") == "youdao":
                phonetic_us = r.get("phonetic_us", "") or phonetic_us
                phonetic_uk = r.get("phonetic_uk", "") or phonetic_uk
        if not phonetic_us:
            for r in valid:
                if r.get("phonetic_us"):
                    phonetic_us = r["phonetic_us"]
                    break
        if not phonetic_uk:
            for r in valid:
                if r.get("phonetic_uk"):
                    phonetic_uk = r["phonetic_uk"]
                    break

        # 释义：取条目最多的源
        best_meanings = []
        for r in valid:
            if len(r.get("meanings", [])) > len(best_meanings):
                best_meanings = r.get("meanings", [])

        # 例句：并集去重
        seen_en: set = set()
        merged_examples: List[Dict[str, str]] = []
        for r in valid:
            for ex in r.get("examples", []):
                en = clean_example_en(str(ex.get("en", "")))
                if en and en.lower() not in seen_en:
                    seen_en.add(en.lower())
                    merged_examples.append({"en": en, "zh": ex.get("zh", "")})
                    if len(merged_examples) >= 10:
                        break
            if len(merged_examples) >= 10:
                break

        # 同义词：并集去重
        seen_syn: set = set()
        merged_synonyms: List[Dict[str, Any]] = []
        for r in valid:
            for syn in r.get("synonyms") or []:
                if isinstance(syn, dict):
                    term = str(syn.get("term") or syn.get("word") or "").strip()
                    note = str(syn.get("note", "") or "").strip()
                elif isinstance(syn, str):
                    term, note = syn.strip(), ""
                else:
                    continue
                if not term:
                    continue
                key = term.lower()
                if key in seen_syn:
                    continue
                seen_syn.add(key)
                merged_synonyms.append({"term": term, "note": note})
                if len(merged_synonyms) >= 8:
                    break
            if len(merged_synonyms) >= 8:
                break

        # 柯林斯：取第一条非空
        collins: List[Dict[str, str]] = []
        for r in valid:
            raw_c = r.get("collins") or []
            if isinstance(raw_c, list) and raw_c:
                for c in raw_c[:3]:
                    if isinstance(c, dict) and c.get("text"):
                        collins.append({"text": str(c["text"])[:500]})
                    elif isinstance(c, str) and c.strip():
                        collins.append({"text": c.strip()[:500]})
                if collins:
                    break

        from app.english_crawler.sources.youdao_adapter import (
            _BOOK_TITLE_RE,
            _is_player_chrome,
            _split_form,
        )

        clean_meanings: List[Dict[str, Any]] = []
        forms: List[Dict[str, str]] = []
        for m in best_meanings:
            if not isinstance(m, dict):
                continue
            blob = f"{m.get('pos', '')} {m.get('definition', '')}".strip()
            if _is_player_chrome(blob) or _is_player_chrome(str(m.get("definition") or "")):
                continue
            form = _split_form(str(m.get("definition") or "")) or _split_form(blob)
            if form:
                forms.append(form)
                continue
            clean_meanings.append(m)
        if not forms:
            for r in valid:
                raw_forms = r.get("forms") or []
                if isinstance(raw_forms, list) and raw_forms:
                    forms = [f for f in raw_forms if isinstance(f, dict)]
                    break
        best_meanings = clean_meanings
        merged_examples = [
            e for e in merged_examples
            if isinstance(e, dict)
            and not _BOOK_TITLE_RE.match(str(e.get("en") or "").strip())
            and len(re.findall(r"[A-Za-z]", str(e.get("en") or ""))) >= 8
        ]

        pos_summary = " / ".join(
            dict.fromkeys([str(m.get("pos", "")).strip() for m in best_meanings if m.get("pos")])
        )[:80]

        return {
            "lemma": lemma,
            "phonetic_us": phonetic_us,
            "phonetic_uk": phonetic_uk,
            "pos_summary": pos_summary,
            "meanings": best_meanings[:5],
            "forms": forms[:8],
            "synonyms": merged_synonyms,
            "collins": collins,
            "examples": merged_examples[:10],
            "source": "merged",
            "raw_sources": [r.get("source", "") for r in valid],
            "notes": "",
        }
