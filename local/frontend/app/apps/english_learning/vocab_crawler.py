"""爬虫客户端：调用后端 /api/english-crawler 接口爬取单词信息。

不使用 AI，纯 Playwright/HTTP 爬取。结果可直接合并到 Word 模型。
API 基址默认 backend_http_base()；config.crawler.base_url 可显式覆盖。
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

import httpx

from app.apps.english_learning.config import get_crawler_config
from app.common.backend_http_base import backend_http_base


def public_crawl_error(detail: str) -> str:
    """给界面看的失败说明。不带网址、状态码和异常原文。"""
    text = str(detail or "").strip()
    low = text.lower()
    if not text:
        return "这次没有取到释义。请再试一次。"
    if "timeout" in low or "timed out" in low or "超时" in text:
        return "查词超时了，请再试一次。"
    noisy = (
        "server error" in low
        or "internal server error" in low
        or "traceback" in low
        or "http://" in low
        or "https://" in low
        or "status/5" in low
        or "exception" in low
    )
    if noisy or len(text) > 160:
        return "词典服务这次没有回应，请再试一次。"
    return text


def gloss_ready(data: Any) -> bool:
    """有释义，且没有失败说明。带 error 的结果界面会当成没查到。"""
    if not isinstance(data, dict) or str(data.get("error") or "").strip():
        return False
    for item in data.get("meanings") or []:
        if isinstance(item, dict) and str(item.get("definition") or "").strip():
            return True
    return False


def prefer_gloss(backend: Any, direct: Any) -> Dict[str, Any]:
    """后端没给释义时，用本机直接查到的词条。"""
    if gloss_ready(backend):
        return dict(backend)
    if gloss_ready(direct):
        return dict(direct)
    if isinstance(backend, dict):
        data = dict(backend)
        data["error"] = public_crawl_error(str(data.get("error") or ""))
        data.setdefault("meanings", [])
        data.setdefault("examples", [])
        return data
    if isinstance(direct, dict):
        return dict(direct)
    return {"meanings": [], "examples": [], "error": "这次没有取到释义。请再试一次。"}


def _split_pos(text: str) -> tuple:
    raw = text.strip()
    matched = re.match(r"^([A-Za-z]+\.)\s+(.+)$", raw)
    if matched and len(matched.group(1)) < 12:
        return matched.group(1), matched.group(2).strip()
    return "", raw


def json_headword(payload: Any) -> str:
    """有道这次实际返回的词。对不上查询词时不能拿来显示。"""
    if not isinstance(payload, dict):
        return ""
    raw = str(payload.get("input") or "").strip()
    if raw.lower().startswith("lj:"):
        raw = raw[3:].strip()
    if raw:
        return raw
    words = ((payload.get("ec") or {}).get("word") or [])
    if not words or not isinstance(words[0], dict):
        return ""
    phrase = words[0].get("return-phrase")
    if isinstance(phrase, dict):
        inner = phrase.get("i")
        if inner in (None, ""):
            inner = phrase.get("l")
        if isinstance(inner, dict):
            inner = inner.get("i")
        return str(inner or "").strip()
    if isinstance(phrase, str):
        return phrase.strip()
    return ""


def youdao_json_entry(lemma: str, payload: Any) -> Optional[Dict[str, Any]]:
    """从有道 jsonapi 的英汉结果里取出释义。"""
    if not isinstance(payload, dict):
        return None
    head = json_headword(payload)
    if head and head.lower() != lemma.strip().lower():
        return None
    words = ((payload.get("ec") or {}).get("word") or [])
    if not words or not isinstance(words[0], dict):
        return None
    word = words[0]
    meanings: List[Dict[str, Any]] = []
    seen = set()
    for wrap in word.get("trs") or []:
        if not isinstance(wrap, dict):
            continue
        for tr in wrap.get("tr") or []:
            if not isinstance(tr, dict):
                continue
            items = ((tr.get("l") or {}).get("i") or [])
            if isinstance(items, str):
                items = [items]
            for raw in items:
                text = re.sub(r"\s+", " ", str(raw or "")).strip()
                if not text:
                    continue
                pos, definition = _split_pos(text)
                definition = definition or text
                key = definition.lower()
                if key in seen:
                    continue
                seen.add(key)
                meanings.append({
                    "pos": pos,
                    "definition": definition,
                    "frequency_rank": len(meanings) + 1,
                    "examples": [],
                })
                if len(meanings) >= 8:
                    break
    if not meanings:
        return None
    examples = blng_examples(payload, limit=3)

    def _phone(value: Any) -> str:
        phone = str(value or "").strip().strip("/")
        return f"/{phone}/" if phone else ""

    return {
        "lemma": lemma.strip(),
        "headword": head or lemma.strip(),
        "phonetic_us": _phone(word.get("usphone")),
        "phonetic_uk": _phone(word.get("ukphone")),
        "meanings": meanings,
        "examples": examples,
        "error": "",
    }


_YOUDAO_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
}


def blng_examples(payload: Any, limit: int = 3) -> List[Dict[str, str]]:
    """有道双语例句。查词首页通常只要前几条。"""
    if not isinstance(payload, dict) or limit <= 0:
        return []
    block = payload.get("blng_sents") or payload.get("blng_sents_part") or {}
    if not isinstance(block, dict):
        return []
    pairs = block.get("sentence-pair") or []
    out: List[Dict[str, str]] = []
    seen = set()
    for pair in pairs:
        if not isinstance(pair, dict):
            continue
        en = re.sub(r"<[^>]+>", "", str(pair.get("sentence") or ""))
        en = re.sub(r"\s+", " ", en).strip()
        zh = re.sub(r"\s+", " ", str(pair.get("sentence-translation") or "")).strip()
        letters = re.findall(r"[A-Za-z]", en)
        if len(letters) < 8:
            continue
        key = en.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append({"en": en, "zh": zh, "source": "network"})
        if len(out) >= limit:
            break
    return out


def _youdao_ec(lemma: str) -> Any:
    """只查英汉释义。和例句捆在一次请求里时，有道会把例句丢掉。"""
    dicts = json.dumps({"count": 1, "dicts": [["ec"]]}, separators=(",", ":"))
    return httpx.get(
        "https://dict.youdao.com/jsonapi",
        params={"jsonversion": "2", "client": "mobile", "q": lemma, "dicts": dicts},
        timeout=8.0,
        headers=_YOUDAO_HEADERS,
    )


def _youdao_more_examples(lemma: str, example_count: int) -> Any:
    """例句接口单独要。和释义捆在一起时，有道不返回例句。"""
    dicts = json.dumps(
        {"count": max(example_count, 3), "dicts": [["blng_sents"]]},
        separators=(",", ":"),
    )
    return httpx.get(
        "https://dict.youdao.com/jsonapi",
        params={"jsonversion": "2", "client": "mobile", "q": lemma, "dicts": dicts},
        timeout=8.0,
        headers=_YOUDAO_HEADERS,
    )


def _homepage_example_rows(lemma: str, limit: int = 3):
    """首页三条例句。词头对不上、或这次没带例句段，就再要一次。"""
    wanted = lemma.strip().lower()
    for _ in range(2):
        try:
            resp = _youdao_more_examples(lemma, limit)
        except Exception:
            return None
        if resp.status_code in (403, 429, 503):
            return "blocked"
        if resp.status_code != 200:
            return None
        try:
            payload = resp.json()
        except Exception:
            return None
        head = json_headword(payload).lower()
        if head and head != wanted:
            continue
        block = payload.get("blng_sents") or payload.get("blng_sents_part")
        if isinstance(block, dict):
            return blng_examples(payload, limit=limit)
    return None


def _blng_rows(lemma: str, limit: int) -> List[Dict[str, str]]:
    wanted = lemma.strip().lower()
    for _ in range(2):
        try:
            resp = _youdao_more_examples(lemma, limit)
        except Exception:
            return []
        if resp.status_code != 200:
            return []
        try:
            payload = resp.json()
        except Exception:
            return []
        head = json_headword(payload).lower()
        if head and head != wanted:
            continue
        block = payload.get("blng_sents") or payload.get("blng_sents_part")
        if isinstance(block, dict):
            return blng_examples(payload, limit=limit)
    return []


def ensure_homepage_examples(data: Dict[str, Any]) -> Dict[str, Any]:
    """释义已经有了、例句还是空的，就只补查词首页那三条，不再一次拉满。"""
    if not gloss_ready(data) or data.get("examples_more"):
        return data
    current = [item for item in (data.get("examples") or []) if isinstance(item, dict) and str(item.get("en") or "").strip()]
    if current:
        return data
    lemma = str(data.get("lemma") or "").strip()
    if not lemma:
        return data
    rows = _homepage_example_rows(lemma, limit=3)
    if rows == "blocked":
        blocked = dict(data)
        blocked["examples_blocked"] = True
        return blocked
    if rows is None:
        return data
    merged = dict(data)
    merged["_homepage_examples_checked"] = True
    merged.pop("examples_blocked", None)
    if rows:
        merged["examples"] = rows
        merged["error"] = ""
    return merged


def fetch_more_examples(lemma: str, limit: int = 12) -> List[Dict[str, str]]:
    """用户点「查看更多例句」时，再向例句接口要一批。"""
    text = str(lemma or "").strip()
    if not text:
        return []
    return _blng_rows(text, limit)


def _fanyi_text(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    block = payload.get("fanyi")
    if isinstance(block, dict):
        for key in ("tran", "translation", "tgt"):
            text = re.sub(r"\s+", " ", str(block.get(key) or "")).strip()
            if text:
                return text
    return ""


def direct_youdao_translation(text: str) -> str:
    """短语和句子的中文。一次翻译请求，不走单词释义接口。"""
    query = str(text or "").strip()
    if not query:
        return ""
    dicts = json.dumps({"count": 1, "dicts": [["fanyi"]]}, separators=(",", ":"))
    try:
        resp = httpx.get(
            "https://dict.youdao.com/jsonapi",
            params={"jsonversion": "2", "client": "mobile", "q": query, "dicts": dicts},
            timeout=8.0,
            headers=_YOUDAO_HEADERS,
        )
    except Exception:
        return ""
    if resp.status_code != 200:
        return ""
    try:
        return _fanyi_text(resp.json())
    except Exception:
        return ""


def lookup_reader_selection(text: str) -> Dict[str, Any]:
    """阅读划词：单词查释义，短语和句子查翻译。"""
    from app.apps.english_learning.unified_lookup import QueryKind, classify_query

    query = str(text or "").strip()
    kind = classify_query(query)
    if kind == QueryKind.WORD:
        gloss = direct_youdao_gloss(query)
        out = dict(gloss) if isinstance(gloss, dict) else {}
        out["kind"] = QueryKind.WORD
        return out
    translation = direct_youdao_translation(query)
    if kind == QueryKind.PHRASE and not translation:
        gloss = direct_youdao_gloss(query)
        if isinstance(gloss, dict) and gloss.get("meanings"):
            out = dict(gloss)
            out["kind"] = QueryKind.PHRASE
            out["translation"] = ""
            return out
    error = "" if translation else "这次没有取到翻译。请再试一次。"
    return {
        "lemma": query,
        "kind": kind,
        "phonetic_uk": "",
        "phonetic_us": "",
        "meanings": [],
        "examples": [],
        "translation": translation,
        "error": error,
    }


def direct_youdao_gloss(lemma: str) -> Dict[str, Any]:
    """划词只要释义。一次英汉请求，不再等后台，也不再补例句。"""
    text = str(lemma or "").strip()
    empty: Dict[str, Any] = {
        "lemma": text,
        "phonetic_uk": "",
        "phonetic_us": "",
        "meanings": [],
        "examples": [],
        "error": "",
    }
    if not text:
        empty["error"] = "空查询"
        return empty
    try:
        resp = _youdao_ec(text)
    except Exception:
        empty["error"] = "词典服务这次没有回应，请再试一次。"
        return empty
    if resp.status_code in (403, 429, 503):
        empty["error"] = "词典站点暂时没有返回释义，可能被限流了，请稍后再试"
        return empty
    if resp.status_code != 200:
        empty["error"] = "词典服务这次没有回应，请再试一次。"
        return empty
    try:
        entry = youdao_json_entry(text, resp.json())
    except Exception:
        entry = None
    if not entry:
        empty["error"] = "这次没有取到释义。请再试一次。"
        return empty
    return entry


def direct_youdao_lookup(lemma: str) -> Dict[str, Any]:
    """后端没回应或没给释义时，本机直接问有道 jsonapi，再补首页例句。"""
    entry = direct_youdao_gloss(lemma)
    if not (entry.get("meanings") or []):
        return entry
    rows = _homepage_example_rows(str(entry.get("lemma") or lemma), limit=3)
    if isinstance(rows, list) and rows:
        merged = dict(entry)
        merged["examples"] = rows
        return merged
    return entry


class CrawlerClient:
    """调用后端爬虫 API 的 HTTP 客户端。"""

    def __init__(self, base_url: str = "") -> None:
        cfg = get_crawler_config()
        resolved = (base_url or cfg.get("base_url", "") or backend_http_base()).rstrip("/")
        self.base_url = resolved
        self.timeout = float(cfg.get("timeout", 30))

    def crawl_word(
        self,
        lemma: str,
        *,
        sources: Optional[List[str]] = None,
        use_cache: bool = True,
    ) -> Dict[str, Any]:
        """爬取单词完整信息。后端失败时改由本机直接问词典。"""
        backend: Dict[str, Any]
        try:
            resp = httpx.post(
                f"{self.base_url}/api/english-crawler/word",
                json={
                    "lemma": lemma,
                    "sources": sources,
                    "use_cache": use_cache,
                },
                timeout=self.timeout,
            )
            resp.raise_for_status()
            body = resp.json()
            data = body.get("data", {}) if isinstance(body, dict) and body.get("ok") else {}
            backend = data if isinstance(data, dict) else {}
            if not backend:
                backend = {
                    "lemma": lemma,
                    "error": "词典服务这次没有回应，请再试一次。",
                    "meanings": [],
                    "examples": [],
                }
        except Exception as e:  # noqa: BLE001
            backend = {
                "lemma": lemma,
                "error": public_crawl_error(str(e)),
                "meanings": [],
                "examples": [],
            }
        if gloss_ready(backend):
            return ensure_homepage_examples(backend)
        return ensure_homepage_examples(prefer_gloss(backend, direct_youdao_lookup(lemma)))

    def crawl_examples(self, lemma: str, max_count: int = 10) -> List[Dict[str, str]]:
        try:
            resp = httpx.post(
                f"{self.base_url}/api/english-crawler/examples",
                json={"lemma": lemma, "max_count": max_count},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            return resp.json().get("examples", [])
        except Exception:
            return []

    def clear_cache(self) -> bool:
        try:
            resp = httpx.delete(f"{self.base_url}/api/english-crawler/cache", timeout=10)
            return resp.status_code == 200
        except Exception:
            return False

    def translate_sentence(self, text: str, *, timeout: float | None = None) -> str:
        """整句翻译；失败返回空字符串。"""
        sentence = str(text or "").strip()
        if not sentence:
            return ""
        try:
            resp = httpx.post(
                f"{self.base_url}/api/english-crawler/sentence-translate",
                json={"text": sentence, "timeout_sec": float(timeout or self.timeout)},
                timeout=float(timeout or self.timeout),
            )
            resp.raise_for_status()
            body = resp.json()
            if body.get("ok"):
                return str(body.get("translation") or "")
        except Exception:
            pass
        return ""


# ---------------------------------------------------------------------------
# 爬取结果 -> Word 模型合并
# ---------------------------------------------------------------------------

def _ref_term(item: Any) -> str:
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        return str(item.get("term") or item.get("word") or item.get("text") or "").strip()
    return ""


def apply_crawler_data(word: Dict[str, Any], data: Dict[str, Any], *, replace_lists: bool = True) -> None:
    """将爬虫返回的数据合并到学习卡片词条（就地修改）。

    若 word.custom_definition=True，则跳过释义覆盖（仍可补音标/例句/同义词）。
    """
    w = str(data.get("lemma", "") or "").strip()
    if w:
        word["lemma"] = w[:120]
    word["source"] = "crawler"

    uk = str(data.get("phonetic_uk", "") or "").strip()
    us = str(data.get("phonetic_us", "") or "").strip()
    if uk:
        word["phonetic_uk"] = uk[:96]
    if us:
        word["phonetic_us"] = us[:96]

    custom = bool(word.get("custom_definition"))

    # 释义 —— 自定义释义后不爬取覆盖
    if not custom:
        meanings_out: List[Dict[str, Any]] = []
        for item in (data.get("meanings") or [])[:8]:
            if not isinstance(item, dict):
                continue
            pos = str(item.get("pos", "") or "").strip()
            definition = str(item.get("definition", "") or "").strip()
            if not (pos or definition):
                continue
            meanings_out.append(
                {
                    "id": "",
                    "pos": pos,
                    "definition": definition,
                    "frequency_rank": int(item.get("frequency_rank", len(meanings_out) + 1)),
                    "examples": [],
                }
            )
        if meanings_out:
            if replace_lists:
                word["meanings"] = meanings_out
            else:
                word.setdefault("meanings", [])
                if isinstance(word["meanings"], list):
                    word["meanings"].extend(meanings_out)

        poses = [str(m.get("pos", "")).strip() for m in (word.get("meanings") or []) if isinstance(m, dict)]
        poses = [p for p in poses if p]
        word["pos_summary"] = " / ".join(list(dict.fromkeys(poses))[:4])

    # 柯林斯
    collins = data.get("collins") or []
    if isinstance(collins, list) and collins and not custom:
        # 结构化列表（详情面板富渲染用）：[{label, gloss, related, text}]
        word["collins"] = [
            c for c in collins[:12]
            if isinstance(c, dict) and str(c.get("text", "") or "").strip()
        ] or word.get("collins", [])
        bits = []
        for c in collins[:3]:
            if isinstance(c, dict):
                t = str(c.get("text", "") or "").strip()
                if t:
                    bits.append(t)
            elif isinstance(c, str) and c.strip():
                bits.append(c.strip())
        if bits:
            word["collins_text"] = "\n".join(bits)[:2000]

    # 例句 —— 合并到第一个释义；标记 source=network
    examples_raw = data.get("examples") or []
    if isinstance(examples_raw, list) and examples_raw:
        ex_list: List[Dict[str, Any]] = []
        for ex in examples_raw[:10]:
            if isinstance(ex, dict):
                en = str(ex.get("en", "") or "").strip()
                zh = str(ex.get("zh", "") or "").strip()
                if en:
                    ex_list.append(
                        {
                            "id": "",
                            "en": en,
                            "zh": zh,
                            "source": str(ex.get("source", "") or "network") or "network",
                        }
                    )
        if ex_list:
            if word.get("meanings") and isinstance(word["meanings"], list) and word["meanings"]:
                m0 = word["meanings"][0]
                if custom or not replace_lists:
                    m0.setdefault("examples", [])
                    if isinstance(m0["examples"], list):
                        existing = {
                            (str(x.get("en", "")).strip().lower())
                            for x in m0["examples"]
                            if isinstance(x, dict)
                        }
                        for ex in ex_list:
                            if ex["en"].lower() not in existing:
                                m0["examples"].append(ex)
                else:
                    m0["examples"] = ex_list[:10]

    # 同义词 → synonym_refs
    syn_out: List[Dict[str, str]] = []
    for item in (data.get("synonyms") or [])[:8]:
        term = _ref_term(item)
        if not term:
            continue
        note = ""
        if isinstance(item, dict):
            note = str(item.get("note", "") or "").strip()[:200]
        syn_out.append({"word_id": "", "term": term[:80], "note": note})
    if syn_out:
        if replace_lists or not word.get("synonym_refs"):
            word["synonym_refs"] = syn_out[:5]
        else:
            existing = {
                str(x.get("term", "")).strip().lower()
                for x in (word.get("synonym_refs") or [])
                if isinstance(x, dict)
            }
            merged = list(word.get("synonym_refs") or [])
            for ref in syn_out:
                if ref["term"].lower() not in existing:
                    merged.append(ref)
            word["synonym_refs"] = merged[:5]

    # 易混词 → confusing_refs
    conf_raw = data.get("confusing") or data.get("confusing_words") or []
    conf_out: List[Dict[str, str]] = []
    for item in conf_raw[:5]:
        term = _ref_term(item)
        if not term:
            continue
        note = ""
        if isinstance(item, dict):
            note = str(item.get("note", "") or item.get("diff", "") or "").strip()[:300]
        conf_out.append({"word_id": "", "term": term[:80], "note": note})
    if conf_out:
        if replace_lists or not word.get("confusing_refs"):
            word["confusing_refs"] = conf_out[:3]
        else:
            word.setdefault("confusing_refs", [])
            if isinstance(word["confusing_refs"], list):
                word["confusing_refs"].extend(conf_out)
                word["confusing_refs"] = word["confusing_refs"][:3]

    # 写作替换
    wr_raw = data.get("writing_replacements") or []
    wr_out: List[Dict[str, str]] = []
    for item in wr_raw[:8]:
        if not isinstance(item, dict):
            continue
        frm = str(item.get("from", "") or "").strip()
        to = str(item.get("to", "") or "").strip()
        if not frm or not to:
            continue
        wr_out.append(
            {
                "from": frm[:80],
                "to": to[:80],
                "note": str(item.get("note", "") or "").strip()[:200],
            }
        )
    if wr_out:
        if replace_lists or not word.get("writing_replacements"):
            word["writing_replacements"] = wr_out
        else:
            word.setdefault("writing_replacements", [])
            if isinstance(word["writing_replacements"], list):
                word["writing_replacements"].extend(wr_out)
