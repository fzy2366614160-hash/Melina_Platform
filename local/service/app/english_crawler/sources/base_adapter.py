"""词典爬虫适配器抽象基类。

每个具体词典网站实现一个子类，负责：
1. 打开搜索页（构造 URL）
2. 等待页面加载
3. 用 page.query_selector / page.evaluate 提取音标、释义、例句
4. 返回结构化字典
"""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional


class BaseDictAdapter:
    """所有词典源适配器的基类。"""

    #: 源名称（如 youdao / iciba / oald），子类必须覆盖
    source_name: str = "base"

    #: 搜索页 URL 模板，含 {lemma} 占位符
    url_template: str = ""

    def __init__(self, *, min_interval: float = 2.0) -> None:
        self._last_crawl_ts: float = 0.0
        self._min_interval = float(min_interval)
        self._throttle_lock = threading.Lock()

    def build_url(self, lemma: str) -> str:
        return self.url_template.format(lemma=lemma.strip())

    def throttle(self) -> None:
        """限流：两次对同一词典的请求至少隔 min_interval 秒。并发请求排队，不再一起打出去。"""
        with self._throttle_lock:
            wait = 0.0
            if self._last_crawl_ts > 0:
                wait = self._min_interval - (time.time() - self._last_crawl_ts)
                if wait < 0:
                    wait = 0.0
            self._last_crawl_ts = time.time() + wait
        if wait > 0:
            time.sleep(wait)

    async def crawl(self, page, lemma: str) -> Dict[str, Any]:
        """在给定 Playwright page 上爬取单词信息。

        子类应实现 _do_crawl，本方法负责限流 + 异常兜底。
        """
        self.throttle()
        try:
            data = await self._do_crawl(page, lemma)
            if not isinstance(data, dict):
                return self._empty(lemma)
            data.setdefault("source", self.source_name)
            data.setdefault("lemma", lemma.strip())
            return data
        except Exception as e:  # noqa: BLE001
            return {**self._empty(lemma), "error": f"{type(e).__name__}: {e}"}

    async def _do_crawl(self, page, lemma: str) -> Dict[str, Any]:
        raise NotImplementedError("子类必须实现 _do_crawl")

    def _empty(self, lemma: str) -> Dict[str, Any]:
        return {
            "lemma": lemma.strip(),
            "phonetic_us": "",
            "phonetic_uk": "",
            "pos_summary": "",
            "meanings": [],
            "synonyms": [],
            "examples": [],
            "source": self.source_name,
            "notes": "",
        }

    @staticmethod
    def _safe_text(node) -> str:
        """安全获取 Playwright ElementHandle 的文本。"""
        if node is None:
            return ""
        try:
            return node.inner_text().strip()
        except Exception:
            try:
                return node.text_content().strip()
            except Exception:
                return ""

    @staticmethod
    def _to_examples(raw: List[Any]) -> List[Dict[str, str]]:
        out: List[Dict[str, str]] = []
        for item in raw or []:
            if isinstance(item, dict):
                en = str(item.get("en", "") or "").strip()
                zh = str(item.get("zh", "") or "").strip()
                if en:
                    out.append({"en": en, "zh": zh})
            elif isinstance(item, str) and item.strip():
                out.append({"en": item.strip(), "zh": ""})
        return out
