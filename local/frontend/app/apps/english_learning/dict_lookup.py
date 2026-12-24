"""有道式查词 + 划词服务。

查询优先级：本地词库 → 爬虫爬取（有道等）。
支持：
1. 搜索栏联想（本地词库前缀匹配）
2. 单词完整查询（本地 + 爬虫）
3. 划词查询（剪贴板监听模式）
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional


class DictLookupService:
    """查词服务：聚合本地词库 + 爬虫。"""

    def __init__(self, workspace: Dict[str, Any]) -> None:
        self._ws = workspace

    # ---------- 搜索联想 ----------

    def suggest(self, query: str, limit: int = 10) -> List[Dict[str, str]]:
        """本地词库前缀匹配，返回 [{lemma, pos_summary, definition_preview}]。"""
        q = query.strip().lower()
        if not q:
            return []
        words = self._ws.get("words") or []
        results: List[Dict[str, str]] = []
        # 优先前缀匹配
        for w in words:
            if not isinstance(w, dict):
                continue
            lemma = str(w.get("lemma", "") or "").strip().lower()
            if lemma.startswith(q):
                results.append(self._word_brief(w))
        # 其次包含匹配
        if len(results) < limit:
            for w in words:
                if not isinstance(w, dict):
                    continue
                lemma = str(w.get("lemma", "") or "").strip().lower()
                if q in lemma and not lemma.startswith(q):
                    results.append(self._word_brief(w))
                if len(results) >= limit:
                    break
        return results[:limit]

    def _word_brief(self, w: Dict[str, Any]) -> Dict[str, str]:
        meanings = w.get("meanings") or []
        preview = ""
        if isinstance(meanings, list) and meanings:
            m0 = meanings[0]
            if isinstance(m0, dict):
                preview = str(m0.get("definition", "") or "")[:40]
        return {
            "lemma": str(w.get("lemma", "") or ""),
            "pos_summary": str(w.get("pos_summary", "") or ""),
            "definition_preview": preview,
        }

    # ---------- 完整查询 ----------

    def lookup(
        self,
        lemma: str,
        *,
        prefer_source: str = "local",
    ) -> Dict[str, Any]:
        """查询单词完整信息。

        Args:
            lemma: 单词
            prefer_source: 'local'/'auto' 本地优先 | 'crawler' 强制爬取

        Returns:
            {
                "found": bool,
                "source": "local|crawler|none",
                "word": {完整词条结构} 或 None,
                "error": ""
            }
        """
        lemma = lemma.strip()
        if not lemma:
            return {"found": False, "source": "none", "word": None, "error": "空查询"}

        # 1. 本地词库。只有已经有释义的词才直接用本地；
        # 过滤时收藏进来的空壳没有释义，不能当成「已经查过」。
        if prefer_source in ("local", "auto"):
            local = self._find_local(lemma)
            if local and (local.get("meanings") or local.get("phonetic_uk") or local.get("phonetic_us")):
                return {"found": True, "source": "local", "word": local, "error": ""}

        # 2. 爬虫
        if prefer_source in ("local", "auto", "crawler"):
            crawler_data = self._crawl(lemma)
            if crawler_data and not crawler_data.get("error"):
                word = self._crawler_to_word(crawler_data)
                return {"found": True, "source": "crawler", "word": word, "error": ""}
            err = ""
            if isinstance(crawler_data, dict):
                err = str(crawler_data.get("error", "") or "")
            return {
                "found": False,
                "source": "crawler",
                "word": None,
                "error": err or f"未找到「{lemma}」",
            }

        return {"found": False, "source": "none", "word": None, "error": "未找到"}

    def _find_local(self, lemma: str) -> Optional[Dict[str, Any]]:
        from app.apps.english_learning.model import find_word_by_lemma

        return find_word_by_lemma(self._ws.get("words") or [], lemma)

    def _crawl(self, lemma: str) -> Optional[Dict[str, Any]]:
        from app.apps.english_learning.vocab_crawler import CrawlerClient

        try:
            return CrawlerClient().crawl_word(lemma)
        except Exception as e:  # noqa: BLE001
            return {"lemma": lemma, "error": str(e), "meanings": [], "examples": []}

    @staticmethod
    def _crawler_to_word(data: Dict[str, Any]) -> Dict[str, Any]:
        from app.apps.english_learning.model import default_word_shell
        from app.apps.english_learning.vocab_crawler import apply_crawler_data

        word = default_word_shell(str(data.get("lemma", "")))
        apply_crawler_data(word, data)
        return word


def _has_gloss(word: Any) -> bool:
    return isinstance(word, dict) and bool(
        word.get("meanings") or word.get("phonetic_uk") or word.get("phonetic_us")
    )


def lookup_dict_query(text: str, workspace: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """查词页用。本地已有释义就直接用，否则本机问词典。

    不走后台爬虫。那条请求要等几十秒，而且以前是在界面线程上发的。
    """
    from app.apps.english_learning.model import default_word_shell, find_word_by_lemma
    from app.apps.english_learning.unified_lookup import QueryKind, classify_query
    from app.apps.english_learning.vocab_crawler import (
        apply_crawler_data,
        direct_youdao_lookup,
        gloss_ready,
        lookup_reader_selection,
    )

    query = str(text or "").strip()
    if not query:
        return {"found": False, "word": None, "translation": "", "error": "空查询", "source": "none"}
    ws = workspace if isinstance(workspace, dict) else {}
    if classify_query(query) != QueryKind.WORD:
        fetched = lookup_reader_selection(query)
        if not isinstance(fetched, dict):
            fetched = {}
        translation = str(fetched.get("translation") or "").strip()
        if gloss_ready(fetched):
            word = default_word_shell(str(fetched.get("lemma") or query))
            apply_crawler_data(word, fetched)
            return {
                "found": True,
                "word": word,
                "translation": translation,
                "error": "",
                "source": "youdao",
            }
        if translation:
            return {
                "found": True,
                "word": None,
                "translation": translation,
                "error": "",
                "source": "youdao",
            }
        return {
            "found": False,
            "word": None,
            "translation": "",
            "error": str(fetched.get("error") or "").strip() or f"未找到「{query}」",
            "source": "youdao",
        }

    local = find_word_by_lemma(ws.get("words") or [], query)
    if _has_gloss(local):
        return {"found": True, "word": local, "translation": "", "error": "", "source": "local"}
    data = direct_youdao_lookup(query)
    if gloss_ready(data):
        word = default_word_shell(str(data.get("lemma") or query))
        apply_crawler_data(word, data)
        return {"found": True, "word": word, "translation": "", "error": "", "source": "youdao"}
    err = str((data or {}).get("error") or "").strip() if isinstance(data, dict) else ""
    return {
        "found": False,
        "word": None,
        "translation": "",
        "error": err or f"未找到「{query}」",
        "source": "youdao",
    }


# ---------------------------------------------------------------------------
# 划词查询（剪贴板监听模式）
# ---------------------------------------------------------------------------

class ClipboardSelector:
    """剪贴板监听式划词。

    使用方式（在主窗口或小窗口中）：
        selector = ClipboardSelector(qapp)
        selector.word_selected.connect(on_word)  # 剪贴板出现英文单词时触发
        selector.enable()  # 启用监听
        selector.disable()  # 停止监听

    实现：监听 QApplication.clipboard().dataChanged，
    若剪贴板内容为纯英文单词/短语（长度 <= 80），触发信号。
    """

    def __init__(self, qapp) -> None:
        self._qapp = qapp
        self._enabled = False
        self._clip = qapp.clipboard() if qapp else None

        from PySide2.QtCore import QObject, Signal

        class _Emitter(QObject):
            word_selected = Signal(str)
            text_selected = Signal(str)

        self._emitter = _Emitter()
        self.word_selected = self._emitter.word_selected
        self.text_selected = self._emitter.text_selected

    @property
    def emitter(self):
        return self._emitter

    def enable(self) -> None:
        if self._enabled or self._clip is None:
            return
        self._clip.dataChanged.connect(self._on_clipboard_changed)
        self._enabled = True

    def disable(self) -> None:
        if not self._enabled or self._clip is None:
            return
        try:
            self._clip.dataChanged.disconnect(self._on_clipboard_changed)
        except Exception:
            pass
        self._enabled = False

    @property
    def enabled(self) -> bool:
        return self._enabled

    def _on_clipboard_changed(self) -> None:
        if not self._enabled or self._clip is None:
            return
        try:
            text = self._clip.text().strip()
        except Exception:
            return
        if not text or len(text) > 200:
            return
        if self._is_english_text(text):
            if " " not in text and len(text) <= 60:
                self.word_selected.emit(text)
            else:
                self.text_selected.emit(text)

    @staticmethod
    def _is_english_text(text: str) -> bool:
        if not text:
            return False
        en_count = sum(1 for c in text if c.isascii() and c.isalpha())
        total = sum(1 for c in text if c.isalpha())
        if total == 0:
            return False
        return en_count / total > 0.6
