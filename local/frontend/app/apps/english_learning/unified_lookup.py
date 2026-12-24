# -*- coding: utf-8 -*-
"""
统一查询引擎：单词 / 短语 / 句子

数据来源优先级：
1. 本地词库（workspace 中已有数据）
2. 后端 english-crawler（/api/english-crawler/word）
3. 句子翻译经 /api/english-crawler/sentence-translate

设计原则：
- 所有查询首先经过 classify_query 判定类型
- 单词/短语走爬虫 + 本地库；句子仅爬翻译
- 返回统一 WordInfo 结构，上层按 kind 分流
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Any, Dict, List, Optional

from app.apps.english_learning import model as elm


# ── 查询类型判定 ──────────────────────────────────────────────────────────────

_PUNCT_RE = re.compile(r"[.!?。！？]")
_WORD_TOKEN_RE = re.compile(r"[A-Za-z]")


class QueryKind(str, Enum):
    WORD = "word"
    PHRASE = "phrase"
    SENTENCE = "sentence"

    @property
    def label(self) -> str:
        return {
            QueryKind.WORD: "单词",
            QueryKind.PHRASE: "短语",
            QueryKind.SENTENCE: "句子",
        }[self]

    @property
    def book_name(self) -> str:
        return {
            QueryKind.WORD: "单词表",
            QueryKind.PHRASE: "短语表",
            QueryKind.SENTENCE: "例句表",
        }[self]

    @property
    def tab_key(self) -> str:
        """对应主窗口的 section key"""
        return {
            QueryKind.WORD: "words",
            QueryKind.PHRASE: "phrases",
            QueryKind.SENTENCE: "sentences",
        }[self]


def normalize_lookup_text(text: str) -> str:
    """划词查单词或短语时去掉大写。整句保留原样，朗读还用原文。"""
    s = (text or "").replace("\u2029", " ").strip()
    if not s:
        return ""
    if classify_query(s) == QueryKind.SENTENCE:
        return s
    return s.lower()


def classify_query(text: str) -> QueryKind:
    """
    判定查询文本属于 单词 / 短语 / 句子：
      - 单词：仅 1 个英文词元（如 hello、Network.）
      - 句子：词元数 > 4，或含有句末标点（. ! ? 及中文标点）
      - 短语：其余情况（2~4 个词元且无句末标点）
    """
    s = (text or "").strip()
    if not s:
        return QueryKind.WORD
    tokens = [t for t in re.split(r"\s+", s) if _WORD_TOKEN_RE.search(t)]
    n = len(tokens)
    if n <= 1:
        return QueryKind.WORD
    if n > 4:
        return QueryKind.SENTENCE
    if _PUNCT_RE.search(s):
        return QueryKind.SENTENCE
    return QueryKind.PHRASE


# ── 后端爬虫客户端（/api/english-crawler）────────────────────────────────────

_CHROME_RE = re.compile(r"语速|英式发音|美式发音|^发音(?:\s|$)")
_FORM_RE = re.compile(
    r"^(第三人称单数|现在分词|过去式|过去分词|复数|名词复数|比较级|最高级)\s+(.+)$"
)
_BOOK_TITLE_RE = re.compile(r"^《[^》]{2,40}》$")


def _clean_example_en(en: str) -> str:
    """与有道解析一致：去掉高亮拆开后的空格，避免同一句被收两次。"""
    text = re.sub(r"\s+", " ", (en or "").strip())
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)
    text = re.sub(r"([(\[])\s+", r"\1", text)
    text = re.sub(r"\s+([)\]])", r"\1", text)
    text = re.sub(r"([A-Za-z0-9])\s*-\s*([A-Za-z0-9])", r"\1-\2", text)
    text = re.sub(r"([A-Za-z])\s+'\s*([A-Za-z])", r"\1'\2", text)
    return text.strip()


def _clean_phonetic(value: str) -> str:
    """音标里如果混进「英 / 美」标签，只留下斜杠内的音标。"""
    text = str(value or "").strip()
    if not text:
        return ""
    if "/" in text:
        parts = [p.strip() for p in text.split("/") if p.strip()]
        for part in parts:
            if part in {"英", "美", "UK", "US", "uk", "us"}:
                continue
            if any(ch.isalpha() for ch in part):
                return f"/{part}/"
        return ""
    if text in {"英", "美", "/英/", "/美/"}:
        return ""
    return text


def _sanitize_crawled_word(data: Dict[str, Any]) -> Dict[str, Any]:
    """丢掉有道播放器文案、词形误入释义、词典署名被当成例句。"""
    meanings: List[Dict[str, Any]] = []
    forms: List[Dict[str, str]] = list(data.get("forms") or []) if isinstance(data.get("forms"), list) else []
    for item in data.get("meanings") or []:
        if not isinstance(item, dict):
            continue
        pos = str(item.get("pos") or "").strip()
        definition = str(item.get("definition") or "").strip()
        blob = f"{pos} {definition}".strip()
        if _CHROME_RE.search(blob) or _CHROME_RE.search(definition):
            continue
        form_m = _FORM_RE.match(definition) or _FORM_RE.match(blob)
        if form_m:
            forms.append({"label": form_m.group(1), "word": form_m.group(2).strip()})
            continue
        if definition:
            meanings.append(item)
    examples: List[Dict[str, Any]] = []
    seen_en = set()
    for ex in data.get("examples") or []:
        if not isinstance(ex, dict):
            continue
        en = _clean_example_en(str(ex.get("en") or ""))
        if _BOOK_TITLE_RE.match(en) or len(re.findall(r"[A-Za-z]", en)) < 8:
            continue
        key = en.lower()
        if key in seen_en:
            continue
        seen_en.add(key)
        item = dict(ex)
        item["en"] = en
        examples.append(item)
    collins = []
    for c in data.get("collins") or []:
        if isinstance(c, dict):
            text = str(c.get("text") or c.get("gloss") or "").strip()
        else:
            text = str(c or "").strip()
        if _BOOK_TITLE_RE.match(text):
            continue
        if text:
            collins.append(c if isinstance(c, dict) else {"text": text})
    data["meanings"] = meanings
    data["forms"] = forms[:8]
    data["examples"] = examples
    data["collins"] = collins[:8]
    data["phonetic_uk"] = _clean_phonetic(str(data.get("phonetic_uk") or ""))
    data["phonetic_us"] = _clean_phonetic(str(data.get("phonetic_us") or ""))
    return data


def _fetch_word_via_backend(word: str) -> Dict[str, Any]:
    """经 backend english-crawler 爬取；返回结构与 CrawlerClient.crawl_word 一致。"""
    from app.apps.english_learning.vocab_crawler import CrawlerClient

    lemma = (word or "").strip()
    empty: Dict[str, Any] = {
        "lemma": lemma,
        "phonetic_uk": "",
        "phonetic_us": "",
        "meanings": [],
        "examples": [],
        "synonyms": [],
        "confusing": [],
        "collins": [],
        "error": "",
    }
    if not lemma:
        empty["error"] = "空查询"
        return empty
    client = CrawlerClient()
    client.timeout = 8.0
    data = client.crawl_word(lemma)
    if not isinstance(data, dict):
        empty["error"] = "爬虫无响应"
        return empty
    data.setdefault("lemma", lemma)
    data.setdefault("error", str(data.get("error") or ""))
    return _sanitize_crawled_word(data)


def _fetch_sentence_translation(sentence: str) -> str:
    from app.apps.english_learning.vocab_crawler import CrawlerClient

    return CrawlerClient().translate_sentence(sentence)


# ── 统一查询服务 ─────────────────────────────────────────────────────────────

class UnifiedLookupService:
    """
    统一查词服务：单词 / 短语 / 句子。

    用法：
        svc = UnifiedLookupService(workspace)
        result = svc.lookup("give up")
        # result = {
        #     "found": True/False,
        #     "kind": QueryKind.WORD/PHRASE/SENTENCE,
        #     "source": "local|crawler|none",
        #     "word": {word_dict} 或 None,
        #     "translation": str (句子翻译),
        #     "error": str,
        #     "in_library": bool (是否已在本地库),
        # }
    """

    def __init__(self, workspace: Dict[str, Any]) -> None:
        self._ws = workspace

    def lookup(self, text: str) -> Dict[str, Any]:
        text = (text or "").strip()
        if not text:
            return {"found": False, "kind": QueryKind.WORD, "source": "none",
                    "word": None, "translation": "", "error": "空查询", "in_library": False}

        kind = classify_query(text)

        # ── 先查本地库 ──
        local_hit = self._find_local(text, kind)
        if local_hit:
            return {
                "found": True,
                "kind": kind,
                "source": "local",
                "word": local_hit,
                "translation": str(local_hit.get("translation", "") or ""),
                "error": "",
                "in_library": True,
            }

        # ── 按类型爬取 ──
        if kind == QueryKind.SENTENCE:
            return self._lookup_sentence(text)

        result = self._lookup_word_or_phrase(text, kind)
        # 未收藏时，额外校验「例句表」是否以该词/短语为依赖词；
        # 若是，把其精选例句作为本地数据链接进搜索结果（详见方法说明）。
        self._maybe_link_dependency_examples(result, text, kind)
        return result

    def _maybe_link_dependency_examples(
        self, result: Dict[str, Any], text: str, kind: QueryKind
    ) -> None:
        """未收藏场景下：校验例句表是否以该词/短语为依赖词，并把精选例句链接进结果。

        背景（数据 bug）：
          用户在未收藏某单词时，于「例句表」收藏了它的若干例句
          （这些例句记录的 dependency == 该单词）。此时该单词并不在本地词库，
          原逻辑只走爬虫、不会回查例句表，导致搜索该词时「精选例句」区为空；
          必须等用户先收藏该词、再手动加例句，精选例句才被录入。

        修复：
          - 未收藏（in_library=False）时，扫描 sentences_v2 中 dependency == 词/短语 的例句；
          - 把命中的例句 ID 写回结果词条对象的 starred_example_ids，使展示层
            （get_starred_examples）自然将其渲染进「精选例句」区，视为本地数据；
          - 若外部爬取无结果但例句表存在本地依赖例句，则用最小词条壳承载这些本地例句，
            保证离线/未联网时本地数据仍可被搜索发现；
          - 后续用户收藏该词时，这个已链接的对象会随 _pending_lookup 入库，
            精选例句自动留存（与「收藏后再加例句才录入」效果一致，但自动完成）。
        短语表应用同样走此逻辑（短语壳同样含 starred_example_ids）。
        """
        if result.get("in_library"):
            return
        sents = self._ws.get("sentences_v2") or []
        if not sents:
            return

        dep = text.strip().lower()
        matched = elm.sentences_for_dependency(sents, dep)
        if not matched:
            return

        item = result.get("word")
        if item is None:
            # 外部爬取无结果，但例句表有本地依赖例句：用最小壳承载，确保本地数据可见
            if kind == QueryKind.PHRASE:
                item = self._default_phrase_shell(text)
            else:
                item = elm.default_word_shell(text)
            item["starred_example_ids"] = []
            result["word"] = item
            result["found"] = True
            result["source"] = "local_dependency"
            result["error"] = ""

        ids = item.get("starred_example_ids")
        if not isinstance(ids, list):
            ids = []
            item["starred_example_ids"] = ids
        existing = {str(x) for x in ids}
        for s in matched:
            sid = str(s.get("id", ""))
            if sid and sid not in existing:
                ids.append(sid)
                existing.add(sid)

    def _find_local(self, text: str, kind: QueryKind) -> Optional[Dict[str, Any]]:
        """在本地库中查找。"""
        if kind == QueryKind.WORD:
            w = elm.find_word_by_lemma(self._ws.get("words") or [], text)
            # 只有「已收藏(favorited)」的词才走本地；已取消收藏的词一律视为未收藏，
            # 走远程爬取，避免取消收藏后再次搜索仍返回旧的本地释义。
            if w and w.get("favorited"):
                return w
            return None
        elif kind == QueryKind.PHRASE:
            return self._find_phrase_by_text(text)
        elif kind == QueryKind.SENTENCE:
            return self._find_sentence_by_text(text)
        return None

    def _find_phrase_by_text(self, text: str) -> Optional[Dict[str, Any]]:
        t = text.strip().lower()
        for p in self._ws.get("phrases") or []:
            if isinstance(p, dict) and str(p.get("text", "")).strip().lower() == t:
                return p
        return None

    def _find_sentence_by_text(self, text: str) -> Optional[Dict[str, Any]]:
        t = text.strip().lower()
        for s in self._ws.get("sentences_v2") or []:
            if isinstance(s, dict) and str(s.get("en", "")).strip().lower() == t:
                return s
        return None

    def _lookup_word_or_phrase(self, text: str, kind: QueryKind) -> Dict[str, Any]:
        """爬取单词或短语。"""
        try:
            data = _fetch_word_via_backend(text)
        except Exception as e:
            return {
                "found": False, "kind": kind, "source": "crawler",
                "word": None, "translation": "", "error": str(e), "in_library": False,
            }

        if data.get("error"):
            return {
                "found": False, "kind": kind, "source": "crawler",
                "word": None, "translation": "", "error": data["error"], "in_library": False,
            }

        # 构建词条结构
        if kind == QueryKind.WORD:
            word = elm.default_word_shell(text)
        else:
            word = self._default_phrase_shell(text)

        self._apply_crawler_data(word, data)

        has_content = bool(
            word.get("meanings") or data.get("phonetic_uk") or data.get("phonetic_us")
        )
        return {
            "found": has_content,
            "kind": kind,
            "source": "crawler",
            "word": word if has_content else None,
            "translation": "",
            "error": "" if has_content else f"未找到「{text}」",
            "in_library": False,
            "raw_examples": data.get("examples") or [],
        }

    def _lookup_sentence(self, text: str) -> Dict[str, Any]:
        """爬取句子翻译。"""
        translation = _fetch_sentence_translation(text)
        return {
            "found": bool(translation),
            "kind": QueryKind.SENTENCE,
            "source": "crawler",
            "word": None,
            "translation": translation,
            "error": "" if translation else f"未找到「{text}」的翻译",
            "in_library": False,
            "sentence_text": text,
        }

    @staticmethod
    def _default_phrase_shell(text: str) -> Dict[str, Any]:
        """短语默认结构。"""
        return {
            "id": elm.new_id("ph"),
            "text": text.strip()[:200],
            "kind": "phrase",
            "lemma": text.strip()[:200],  # 兼容 word 结构
            "phonetic_uk": "",
            "phonetic_us": "",
            "pos_summary": "",
            "meanings": [],
            "dependency": "",          # 依赖词
            "audio_path": "",
            "notes": "",
            "custom_definition": False,
            "favorited": False,
            "created_at": elm.new_id("t"),  # 用作时间戳
            "source": "crawler",
            "synonym_refs": [],
            "confusing_refs": [],
            "writing_replacements": [],
            "starred_example_ids": [],
        }

    @staticmethod
    def _apply_crawler_data(word: Dict[str, Any], data: Dict[str, Any]) -> None:
        """将爬虫数据填充到 word/phrase 结构中。"""
        from app.apps.english_learning.vocab_crawler import apply_crawler_data
        apply_crawler_data(word, data, replace_lists=True)
        # 保存原始例句（用于右侧例句面板）
        raw_examples = data.get("examples") or []
        if raw_examples:
            word["_raw_examples"] = raw_examples


# ── 向后兼容别名（backend 化后旧名仍被 wordbook/cards/reader 等引用）────────

def _fetch_youdao_word(word: str) -> Dict[str, Any]:
    """兼容旧名：有道爬取已迁 backend english-crawler。"""
    return _fetch_word_via_backend(word)


def _fetch_youdao_sentence_translation(sentence: str) -> str:
    """兼容旧名：句子翻译已迁 backend sentence-translate。"""
    return _fetch_sentence_translation(sentence)


UnifiedLookup = UnifiedLookupService
