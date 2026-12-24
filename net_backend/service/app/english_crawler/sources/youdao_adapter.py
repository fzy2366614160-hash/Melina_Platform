"""有道词典爬虫适配器。

优先轻量 HTTP 抓取 dict.youdao.com/result?word=...&lang=en；
失败再回退 Playwright 打开同 URL（及旧 /w/ 页）。
提取：英式/美式音标、词性+中文释义、柯林斯（若有）、双语例句。
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from app.english_crawler.sources.base_adapter import BaseDictAdapter


def _json_headword(payload: Any) -> str:
    """有道这次实际返回的词。jsonapi_s 会把别的词条塞回来，不能当成查询词。"""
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


def _looks_blocked(html: str) -> bool:
    """有道限流或验证页：没有词条，不能当成「这个词不存在」。"""
    text = html or ""
    if "请求过于频繁" in text or "访问频繁" in text or "验证码" in text:
        return True
    low = text.lower()
    return "captcha" in low or "access denied" in low


# 从渲染后的 window.__NUXT__ 中直接取出柯林斯对象（已由浏览器解析变量引用）
_NUXT_COLLINS_JS = (
    "() => { try {"
    "  var n = window.__NUXT__;"
    "  var wd = n && n.data && n.data[0] && n.data[0].wordData;"
    "  return wd ? (wd.collins || null) : null;"
    "} catch(e) { return null; } }"
)

# 点击「柯林斯」标签，使其成为可见的当前 section（柯林斯内容需点击后才渲染）
_CLICK_COLLINS_JS = (
    "() => {"
    "  try {"
    "    var els = Array.prototype.slice.call(document.querySelectorAll('a,button,li,span,div,td'));"
    "    for (var i=0;i<els.length;i++){"
    "      var el = els[i];"
    "      var txt = (el.textContent||'').replace(/\\s+/g,'').trim();"
    "      var dt = (el.getAttribute && (el.getAttribute('data-tab')||el.getAttribute('data-type')||''))||'';"
    "      if ((txt==='柯林斯' || txt==='柯林斯词典' || dt.toLowerCase().indexOf('collins')>=0) && el.offsetParent!==null){"
    "        el.click(); return true;"
    "      }"
    "    }"
    "  } catch(e){}"
    "  return false;"
    "}"
)

# 读取柯林斯 section 内的纯英文解释句（排除含中文的释义/例句翻译）
_EXTRACT_COLLINS_JS = (
    "() => {"
    "  function engOnly(s){"
    "    if(!s) return false;"
    "    if(/[\\u4e00-\\u9fff]/.test(s)) return false;"
    "    s = s.trim();"
    "    if(s.length < 12) return false;"
    "    return /^[\\x20-\\x7E]+$/.test(s);"
    "  }"
    "  var root = document.querySelector('#collinsResult') || document.querySelector('.collins')"
    "    || document.querySelector('#collins') || document.querySelector('[data-tab=\"collins\"]');"
    "  var out = [];"
    "  if (root){"
    "    root.querySelectorAll('p,li,.collinsMajorTrans,.example').forEach(function(el){"
    "      var t = (el.textContent||'').replace(/\\s+/g,' ').trim();"
    "      if (engOnly(t)) out.push(t);"
    "    });"
    "  }"
    "  if (!out.length){"
    "    document.querySelectorAll('.collinsMajorTrans').forEach(function(el){"
    "      var t = (el.textContent||'').replace(/\\s+/g,' ').trim();"
    "      if (engOnly(t)) out.push(t);"
    "    });"
    "  }"
    "  return out;"
    "}"
)


def _unescape_js(s: str) -> str:
    """还原 JS 字符串转义（\\u003C -> <、\\\" -> \"、\\/ -> / 等）。"""
    s = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s)
    return (
        s.replace('\\"', '"')
        .replace('\\/', "/")
        .replace("\\n", " ")
        .replace("\\t", " ")
        .replace("\\\\", "\\")
    )


_CHROME_RE = re.compile(r"语速|英式发音|美式发音|^发音(?:\s|$)")
_FORM_RE = re.compile(
    r"^(第三人称单数|现在分词|过去式|过去分词|复数|名词复数|比较级|最高级)\s+(.+)$"
)
_BOOK_TITLE_RE = re.compile(r"^《[^》]{2,40}》$")


def clean_example_en(en: str) -> str:
    """去掉高亮标签拆开后留下的空格，让同一句能对上。

    有道把关键词包在标签里，取文本时会变成 "companion ." 或 "five- acre"。
    """
    text = re.sub(r"\s+", " ", (en or "").strip())
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)
    text = re.sub(r"([(\[])\s+", r"\1", text)
    text = re.sub(r"\s+([)\]])", r"\1", text)
    text = re.sub(r"([A-Za-z0-9])\s*-\s*([A-Za-z0-9])", r"\1-\2", text)
    text = re.sub(r"([A-Za-z])\s+'\s*([A-Za-z])", r"\1'\2", text)
    return text.strip()


def _is_player_chrome(text: str) -> bool:
    t = re.sub(r"\s+", " ", (text or "").strip())
    if not t:
        return True
    if _CHROME_RE.search(t):
        return True
    if t in {"0.5x", "1.0X", "1.0x", "1.5X", "1.5x"}:
        return True
    return False


def _split_form(text: str) -> Optional[Dict[str, str]]:
    m = _FORM_RE.match(re.sub(r"\s+", " ", (text or "").strip()))
    if not m:
        return None
    word = m.group(2).strip()
    if not re.search(r"[A-Za-z]", word):
        return None
    return {"label": m.group(1), "word": word}


def _clean_collins_tran(tran: str) -> str:
    """去掉 <b> 标签，并截掉尾部中文翻译，只保留英文解释句子。"""
    txt = re.sub(r"<[^>]+>", "", tran or "")
    m = re.search(r"[\u4e00-\u9fff]", txt)
    if m:
        txt = txt[: m.start()]
    return re.sub(r"\s+", " ", txt).strip()


class YoudaoAdapter(BaseDictAdapter):
    source_name = "youdao"
    url_template = "https://dict.youdao.com/result?word={lemma}&lang=en"

    def build_url(self, lemma: str) -> str:
        return f"https://dict.youdao.com/result?word={quote(lemma.strip())}&lang=en"

    def cooling_down(self) -> bool:
        return time.time() < float(getattr(self, "_cool_until", 0) or 0)

    def _note_blocked(self) -> None:
        """有道已经限流。接下来一分钟不再请求，避免越点越封。"""
        self._cool_until = time.time() + 60

    def _blocked_result(self, lemma: str) -> Dict[str, Any]:
        return {
            "lemma": lemma.strip(),
            "phonetic_us": "",
            "phonetic_uk": "",
            "meanings": [],
            "examples": [],
            "error": "blocked",
            "source": self.source_name,
        }

    def crawl_http_fast(self, lemma: str) -> Optional[Dict[str, Any]]:
        """不经浏览器的快速抓取；失败返回 None，由上层回退 Playwright。"""
        try:
            import httpx
            from bs4 import BeautifulSoup  # type: ignore
        except ImportError:
            return None

        if self.cooling_down():
            return self._blocked_result(lemma)
        url = self.build_url(lemma)
        blocked = False
        parsed: Optional[Dict[str, Any]] = None
        try:
            self.throttle()
            resp = httpx.get(
                url,
                timeout=8.0,
                follow_redirects=True,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/120.0.0.0 Safari/537.36"
                    ),
                    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                },
            )
            if resp.status_code in (403, 429, 503) or _looks_blocked(resp.text):
                blocked = True
                self._note_blocked()
            elif len(resp.text) >= 200:
                parsed = self._parse_html(lemma, resp.text)
        except Exception:
            parsed = None
        if blocked:
            return self._blocked_result(lemma)
        if parsed and (parsed.get("meanings") or parsed.get("phonetic_uk") or parsed.get("phonetic_us")):
            examples = list(parsed.get("examples") or [])[:3]
            if len(examples) < 3 and not self.cooling_down():
                seen = {str(item.get("en") or "").strip().lower() for item in examples}
                for extra in self._fetch_blng_examples(lemma, 3):
                    key = str(extra.get("en") or "").strip().lower()
                    if not key or key in seen:
                        continue
                    seen.add(key)
                    examples.append(extra)
                    if len(examples) >= 3:
                        break
            parsed["examples"] = examples[:3]
            return parsed
        # 结果页经常是空壳，释义和首页三条例句在同一次 jsonapi 里。
        fetched = self._fetch_json_entry(lemma)
        if fetched:
            fetched["examples"] = (fetched.get("examples") or [])[:3]
            return fetched
        return None

    def _parse_html(self, lemma: str, html: str) -> Optional[Dict[str, Any]]:
        try:
            from bs4 import BeautifulSoup  # type: ignore
        except ImportError:
            return None

        soup = BeautifulSoup(html, "html.parser")
        result: Dict[str, Any] = {
            "lemma": lemma.strip(),
            "phonetic_us": "",
            "phonetic_uk": "",
            "pos_summary": "",
            "meanings": [],
            "collins": [],
            "synonyms": [],
            "examples": [],
            "source": self.source_name,
            "notes": "",
        }

        # 新版 result 页音标。无标签的重复行（紧跟在「英 /…/」后面的「/…/」）
        # 不能拿去填美式，否则美式会被英式音标盖掉。
        unknown_ipa: List[str] = []
        for node in soup.select(".per-phone, .phone_con .phonetic, .phonetic"):
            text = node.get_text(" ", strip=True)
            if not text:
                continue
            ipa = self._extract_ipa(text)
            if not ipa:
                continue
            low = text.lower()
            if "英" in text or "uk" in low:
                if not result["phonetic_uk"]:
                    result["phonetic_uk"] = ipa
            elif "美" in text or "us" in low:
                if not result["phonetic_us"]:
                    result["phonetic_us"] = ipa
            elif ipa not in unknown_ipa:
                unknown_ipa.append(ipa)
        if not result["phonetic_uk"] and unknown_ipa:
            result["phonetic_uk"] = unknown_ipa.pop(0)
        if not result["phonetic_us"] and unknown_ipa:
            result["phonetic_us"] = unknown_ipa[0]

        # 旧版
        for sel, key in (("#phEnList", "phonetic_uk"), ("#phAmList", "phonetic_us")):
            node = soup.select_one(sel)
            if node and not result[key]:
                result[key] = self._extract_ipa(node.get_text(" ", strip=True))

        meanings, forms = self._collect_meanings_and_forms(soup)
        result["meanings"] = meanings
        result["forms"] = forms
        result["pos_summary"] = " / ".join(
            dict.fromkeys([m["pos"] for m in meanings if m.get("pos")])
        )[:80]

        # 柯林斯：直接从客户端渲染数据（静态 HTML 中的 window.__NUXT__）提取英文解释句子列表
        result["collins"] = self._usable_collins(self._parse_collins_from_nuxt(html))

        raw_ex = self._collect_examples(soup)
        if len(raw_ex) < 3:
            seen = {str(e.get("en") or "").strip().lower() for e in raw_ex}
            for extra in self._examples_from_nuxt(html):
                key = str(extra.get("en") or "").strip().lower()
                if key and key not in seen:
                    seen.add(key)
                    raw_ex.append(extra)
                if len(raw_ex) >= 3:
                    break
        result["examples"] = self._to_examples(raw_ex)[:3]

        # 近义词 / 同义词
        syns: List[Dict[str, str]] = []
        for node in soup.select(
            ".syno .word-exp, .synonyms a, .word-syno a, "
            "#synonyms a, .trans-container .syno a, .near_words a, "
            ".syno-group a, .word-group a.point"
        ):
            term = node.get_text(" ", strip=True)
            if not term or len(term) > 40:
                continue
            # 过滤非英文词条
            if not re.search(r"[A-Za-z]", term):
                continue
            low = term.lower()
            if low == lemma.strip().lower():
                continue
            if any(s["term"].lower() == low for s in syns):
                continue
            syns.append({"term": term, "note": ""})
            if len(syns) >= 8:
                break
        # 文本块兜底：含「近义词」标题的段落
        if not syns:
            for block in soup.select(".syno, .synonyms, .near-word, .word-cont"):
                text = block.get_text(" ", strip=True)
                if "近义" not in text and "同义" not in text:
                    continue
                for m in re.finditer(r"\b([A-Za-z][A-Za-z\-']{1,30})\b", text):
                    term = m.group(1)
                    low = term.lower()
                    if low == lemma.strip().lower():
                        continue
                    if any(s["term"].lower() == low for s in syns):
                        continue
                    syns.append({"term": term, "note": ""})
                    if len(syns) >= 6:
                        break
                if syns:
                    break
        result["synonyms"] = syns

        # 无实质内容则视为失败，触发 Playwright 回退
        if not result["meanings"] and not result["examples"] and not result["phonetic_us"] and not result["phonetic_uk"]:
            return None
        return result

    async def _do_crawl(self, page, lemma: str) -> Dict[str, Any]:
        # 先试快速 HTTP（在同步线程中也可用；此处异步路径保留 Playwright）
        fast = self.crawl_http_fast(lemma)
        if fast:
            # 快速路径已拿到释义/音标；柯林斯需点击柯林斯 tab 后用渲染后的页面读取
            if not fast.get("collins"):
                try:
                    col = await self._enrich_collins(page, lemma)
                    if col:
                        fast["collins"] = col
                except Exception:
                    pass
            return fast

        result: Dict[str, Any] = {
            "lemma": lemma.strip(),
            "phonetic_us": "",
            "phonetic_uk": "",
            "pos_summary": "",
            "meanings": [],
            "collins": [],
            "synonyms": [],
            "examples": [],
            "source": self.source_name,
            "notes": "",
        }

        urls = [
            self.build_url(lemma),
            f"https://dict.youdao.com/w/{quote(lemma.strip())}",
        ]
        html = ""
        for url in urls:
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=12000)
                await page.wait_for_timeout(500)
                html = await page.content()
                parsed = self._parse_html(lemma, html)
                if parsed:
                    # 用渲染数据补充柯林斯（高频词 tran 为变量编码时更准确）
                    try:
                        col = await self._enrich_collins(page, lemma)
                        if col:
                            parsed["collins"] = col
                    except Exception:
                        pass
                    return parsed
            except Exception:
                continue

        # 最后尝试旧选择器直接从 page 读
        try:
            uk_node = await page.query_selector(".phonetic .uk .phonetic, #phEnList, .per-phone")
            us_node = await page.query_selector(".phonetic .us .phonetic, #phAmList")
            if uk_node:
                result["phonetic_uk"] = self._extract_ipa(self._safe_text(uk_node))
            if us_node:
                result["phonetic_us"] = self._extract_ipa(self._safe_text(us_node))
        except Exception:
            pass

        try:
            def_items = await page.query_selector_all(
                ".basic .word-exp, #phrsListTab .trans-container ul li"
            )
            meanings: List[Dict[str, Any]] = []
            for li in def_items:
                text = self._safe_text(li)
                if not text:
                    continue
                if _is_player_chrome(text) or _split_form(text):
                    continue
                pos, definition = self._split_pos_def(text)
                if definition and not _is_player_chrome(definition):
                    meanings.append(
                        {
                            "pos": pos,
                            "definition": definition,
                            "frequency_rank": len(meanings) + 1,
                            "examples": [],
                        }
                    )
            result["meanings"] = meanings[:8]
            result["pos_summary"] = " / ".join(
                dict.fromkeys([m["pos"] for m in meanings if m.get("pos")])
            )[:80]
        except Exception:
            pass

        # 柯林斯兜底：直接从已抓取的 HTML（window.__NUXT__）解析，避免误抓「专业释义」
        try:
            if html:
                result["collins"] = self._parse_collins_from_nuxt(html)
        except Exception:
            pass

        try:
            ex_nodes = await page.query_selector_all(
                ".blng_sents_part li, #bilingual ul li, .examples .sentence-pair"
            )
            raw_ex: List[Dict[str, str]] = []
            for node in ex_nodes:
                en_node = await node.query_selector(".sen-eng, .en")
                zh_node = await node.query_selector(".sen-ch, .zh")
                en = self._safe_text(en_node)
                zh = self._safe_text(zh_node)
                if self._usable_example(en):
                    raw_ex.append({"en": en, "zh": zh, "source": "network"})
                if len(raw_ex) >= 10:
                    break
            if len(raw_ex) < 10 and html:
                seen = {str(e.get("en") or "").strip().lower() for e in raw_ex}
                for extra in self._examples_from_nuxt(html):
                    key = str(extra.get("en") or "").strip().lower()
                    if key and key not in seen:
                        seen.add(key)
                        raw_ex.append(extra)
                    if len(raw_ex) >= 10:
                        break
            result["examples"] = self._to_examples(raw_ex)[:3]
        except Exception:
            pass

        return result

    def _fill_examples(self, lemma: str, data: Dict[str, Any]) -> None:
        """释义页经常没有例句。没凑满就再问一次双语例句接口，并记下已经补过。"""
        current = data.get("examples") or []
        filled = self.top_up_examples(lemma, current, 10, throttle=True)
        data["examples"] = filled
        data["examples_filled"] = True

    def top_up_examples(
        self, lemma: str, existing: List[Dict[str, str]], limit: int = 10, *, throttle: bool = True,
    ) -> List[Dict[str, str]]:
        """例句尽量凑满 limit 条。页面上通常只有 3 条，其余向有道双语例句接口补齐。"""
        out: List[Dict[str, str]] = []
        seen = set()
        for item in existing or []:
            if not isinstance(item, dict):
                continue
            en = clean_example_en(str(item.get("en") or ""))
            if not self._usable_example(en):
                continue
            key = en.lower()
            if key in seen:
                continue
            seen.add(key)
            out.append({
                "en": en,
                "zh": str(item.get("zh") or "").strip(),
                "source": item.get("source") or "network",
            })
            if len(out) >= limit:
                return out
        for extra in self._fetch_blng_examples(lemma, max(limit, 30), throttle=throttle):
            key = extra["en"].lower()
            if key in seen:
                continue
            seen.add(key)
            out.append(extra)
            if len(out) >= limit:
                break
        return out

    def _fetch_json_entry(self, lemma: str) -> Optional[Dict[str, Any]]:
        """有道 jsonapi 的英汉词条。页面 HTML 没有释义时，这是真正的查词。"""
        text = (lemma or "").strip()
        if not text:
            return None
        try:
            import httpx
        except ImportError:
            return None
        if self.cooling_down():
            return None
        try:
            self.throttle()
            dicts = json.dumps({"count": 1, "dicts": [["ec"]]}, separators=(",", ":"))
            resp = httpx.get(
                "https://dict.youdao.com/jsonapi",
                params={"jsonversion": "2", "client": "mobile", "q": text, "dicts": dicts},
                timeout=8.0,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/120.0.0.0 Safari/537.36"
                    ),
                },
            )
            if resp.status_code in (403, 429, 503):
                self._note_blocked()
                return None
            if resp.status_code != 200:
                return None
            payload = resp.json()
            head = _json_headword(payload)
            if head and head.lower() != text.lower():
                return None
            return self._entry_from_jsonapi(text, payload)
        except Exception:
            return None

    def _entry_from_jsonapi(self, lemma: str, payload: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(payload, dict):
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
                    if not text or _is_player_chrome(text):
                        continue
                    pos, definition = self._split_pos_def(text)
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
        forms: List[Dict[str, str]] = []
        for item in word.get("wfs") or []:
            wf = item.get("wf") if isinstance(item, dict) else None
            if not isinstance(wf, dict):
                continue
            label = str(wf.get("name") or "").strip()
            value = str(wf.get("value") or "").strip()
            if label and value:
                forms.append({"label": label, "word": value})
        return {
            "lemma": lemma.strip(),
            "phonetic_us": self._wrap_phone(word.get("usphone")),
            "phonetic_uk": self._wrap_phone(word.get("ukphone")),
            "pos_summary": " / ".join(dict.fromkeys(m["pos"] for m in meanings if m.get("pos")))[:80],
            "meanings": meanings,
            "forms": forms[:8],
            "collins": [],
            "synonyms": [],
            "examples": self._examples_from_blng_payload(payload, limit=3),
            "source": self.source_name,
            "notes": "",
        }

    @staticmethod
    def _wrap_phone(value: Any) -> str:
        text = str(value or "").strip()
        if not text:
            return ""
        if text.startswith("/") and text.endswith("/"):
            return text
        return f"/{text.strip('/')}/"

    def _fetch_blng_examples(self, lemma: str, limit: int, *, throttle: bool = True) -> List[Dict[str, str]]:
        text = (lemma or "").strip()
        if not text or limit <= 0:
            return []
        try:
            import httpx
        except ImportError:
            return []
        if self.cooling_down():
            return []
        dicts = json.dumps({"count": limit, "dicts": [["blng_sents"]]}, separators=(",", ":"))
        try:
            if throttle:
                self.throttle()
            resp = httpx.get(
                "https://dict.youdao.com/jsonapi",
                params={"jsonversion": "2", "client": "mobile", "q": text, "dicts": dicts},
                timeout=8.0,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/120.0.0.0 Safari/537.36"
                    ),
                },
            )
            if resp.status_code in (403, 429, 503):
                self._note_blocked()
                return []
            if resp.status_code != 200:
                return []
            payload = resp.json()
            head = _json_headword(payload)
            if head and head.lower() != text.lower():
                return []
            pairs = self._examples_from_blng_payload(payload, limit=limit)
        except Exception:
            return []
        return pairs

    @staticmethod
    def _examples_from_blng_payload(payload: Any, limit: int = 3) -> List[Dict[str, str]]:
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
            en = clean_example_en(re.sub(r"<[^>]+>", "", str(pair.get("sentence") or "")))
            zh = re.sub(r"\s+", " ", str(pair.get("sentence-translation") or "")).strip()
            if not YoudaoAdapter._usable_example(en):
                continue
            key = en.lower()
            if key in seen:
                continue
            seen.add(key)
            out.append({"en": en, "zh": zh, "source": "network"})
            if len(out) >= limit:
                break
        return out

    @staticmethod
    def _usable_example(en: str) -> bool:
        text = clean_example_en(en)
        if len(text) < 8 or _BOOK_TITLE_RE.match(text) or _is_player_chrome(text):
            return False
        letters = re.findall(r"[A-Za-z]", text)
        return len(letters) >= 8

    @staticmethod
    def _usable_collins(items: List[Dict[str, str]]) -> List[Dict[str, str]]:
        out: List[Dict[str, str]] = []
        for item in items or []:
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or item.get("gloss") or "").strip()
            if _BOOK_TITLE_RE.match(text) or _is_player_chrome(text):
                continue
            if len(re.findall(r"[A-Za-z]", text)) < 8 and not re.search(r"[\u4e00-\u9fff]", text):
                continue
            out.append(item)
        return out[:8]

    def _collect_meanings_and_forms(self, soup) -> tuple:
        meanings: List[Dict[str, Any]] = []
        forms: List[Dict[str, str]] = []
        seen_def = set()
        for node in soup.select(".basic .word-exp, #phrsListTab .trans-container ul li"):
            if node.find_parent(class_="blng_sents_part"):
                continue
            text = node.get_text(" ", strip=True)
            if not text or _is_player_chrome(text):
                continue
            form = _split_form(text)
            if form:
                forms.append(form)
                continue
            pos, definition = self._split_pos_def(text)
            if not definition or _is_player_chrome(definition):
                continue
            key = definition.lower()
            if key in seen_def:
                continue
            seen_def.add(key)
            meanings.append(
                {
                    "pos": pos,
                    "definition": definition,
                    "frequency_rank": len(meanings) + 1,
                    "examples": [],
                }
            )
            if len(meanings) >= 8:
                break
        if not forms:
            for li in soup.select("li"):
                if li.find_parent(class_="blng_sents_part"):
                    continue
                form = _split_form(li.get_text(" ", strip=True))
                if form and form not in forms:
                    forms.append(form)
                if len(forms) >= 8:
                    break
        return meanings, forms

    @classmethod
    def _collect_examples(cls, soup) -> List[Dict[str, str]]:
        raw: List[Dict[str, str]] = []
        seen = set()
        for node in soup.select(".blng_sents_part li, #bilingual ul li, .examples .sentence-pair"):
            en_node = node.select_one(".sen-eng, .en")
            zh_node = node.select_one(".sen-ch, .zh")
            en = clean_example_en(en_node.get_text(" ", strip=True) if en_node else "")
            zh = zh_node.get_text(" ", strip=True) if zh_node else ""
            if not cls._usable_example(en):
                continue
            key = en.lower()
            if key in seen:
                continue
            seen.add(key)
            raw.append({"en": en, "zh": zh, "source": "network"})
            if len(raw) >= 10:
                break
        return raw

    @staticmethod
    def _examples_from_nuxt(html: str) -> List[Dict[str, str]]:
        """静态页里可见例句经常只有几条，双语例句的完整列表在 __NUXT__ 里。"""
        out: List[Dict[str, str]] = []
        seen = set()
        pattern = re.compile(
            r'sentence:\s*"((?:[^"\\]|\\.)*)"\s*,\s*sentence-translation:\s*"((?:[^"\\]|\\.)*)"'
        )
        for en_raw, zh_raw in pattern.findall(html or ""):
            en = clean_example_en(_unescape_js(en_raw))
            zh = _unescape_js(zh_raw).strip()
            if not YoudaoAdapter._usable_example(en):
                continue
            key = en.lower()
            if key in seen:
                continue
            seen.add(key)
            out.append({"en": en, "zh": zh, "source": "network"})
            if len(out) >= 10:
                break
        return out

    @staticmethod
    def _extract_ipa(text: str) -> str:
        """从 '英/ˈprəʊɡres/' 这类文本中提取斜杠内的 IPA。"""
        t = text.strip()
        if "/" in t:
            parts = [p.strip() for p in t.split("/") if p.strip()]
            for p in parts:
                if p in {"英", "美", "UK", "US", "uk", "us"}:
                    continue
                if any(c.isalpha() for c in p):
                    return f"/{p}/"
        cleaned = t.replace("英", "").replace("美", "").strip()
        return cleaned

    @staticmethod
    def _split_pos_def(text: str) -> tuple:
        text = text.strip()
        for sep in (". ", "."):
            idx = text.find(sep)
            if 0 < idx < 12:
                return text[: idx + 1].strip(), text[idx + 1 :].strip()
        # 词性缩写开头：n. vt. adj.
        m = re.match(r"^([a-z]+\.)\s*(.+)$", text, flags=re.I)
        if m:
            return m.group(1), m.group(2).strip()
        return "", text

    async def _enrich_collins(self, page, lemma: str) -> List[Dict[str, str]]:
        """打开页面 → 点击「柯林斯」标签 → 读取客户端渲染后的柯林斯英文解释句。

        柯林斯内容需点击对应 tab 才会在 DOM 中渲染出来（否则是别的 section，
        这正是此前误抓「专业释义」的根因）。优先实时读取柯林斯专属容器；
        失败再回退到静态 HTML 的 window.__NUXT__ 解析。
        """
        try:
            await page.goto(self.build_url(lemma), wait_until="domcontentloaded", timeout=15000)
        except Exception:
            pass
        # 点击「柯林斯」标签，使其内容区渲染
        try:
            clicked = await page.evaluate(_CLICK_COLLINS_JS)
        except Exception:
            clicked = False
        try:
            await page.wait_for_timeout(800 if clicked else 400)
        except Exception:
            pass
        # 实时读取柯林斯英文解释句
        live: List[str] = []
        try:
            live = await page.evaluate(_EXTRACT_COLLINS_JS) or []
        except Exception:
            live = []
        if live:
            seen = set()
            uniq = []
            for g in live:
                k = g[:40]
                if k and k not in seen:
                    seen.add(k)
                    uniq.append({"label": "", "gloss": g, "related": "", "text": g})
            if uniq:
                return uniq[:12]
        # 兜底：静态 HTML 中的 window.__NUXT__
        try:
            html = await page.content()
        except Exception:
            html = ""
        if html:
            return self._parse_collins_from_nuxt(html)
        return []

    @staticmethod
    def _parse_collins_nuxt(collins) -> List[Dict[str, str]]:
        """解析 window.__NUXT__.data[0].wordData.collins（已由浏览器解析为普通对象）。"""
        out: List[Dict[str, str]] = []
        try:
            entries = (collins or {}).get("collins_entries") or []
            for ce in entries:
                node = ce.get("entries") or {}
                entry_list = node.get("entry") if isinstance(node, dict) else []
                for entry in (entry_list or []):
                    for t in (entry.get("tran_entry") or []):
                        pos = t.get("pos_entry") or {}
                        label = " ".join(
                            [x for x in [pos.get("pos_tips"), pos.get("pos")] if x]
                        ).strip()
                        gloss = _clean_collins_tran(t.get("tran") or "")
                        if gloss:
                            out.append(
                                {"label": label, "gloss": gloss, "related": "", "text": gloss}
                            )
        except Exception:
            pass
        seen = set()
        uniq = []
        for c in out:
            k = c["gloss"][:40]
            if k and k not in seen:
                seen.add(k)
                uniq.append(c)
        return uniq[:12]

    @staticmethod
    def _parse_collins_from_nuxt(html: str) -> List[Dict[str, str]]:
        """从静态 HTML 里的 window.__NUXT__ 提取柯林斯英文解释句子列表。

        柯林斯 section 是客户端渲染的，静态 HTML 中仅有 JSON 数据。
        tran_entry[].tran 多数情况下为字面量字符串（含 <b> 标签与尾部中文），
        用括号匹配 + 正则提取，避免误抓「专业释义」等其它 section。
        """
        out: List[Dict[str, str]] = []
        key = "collins:{collins_entries:"
        start = html.find(key)
        if start < 0:
            return out
        try:
            i = html.index("{", start + len("collins:"))
        except ValueError:
            return out
        depth = 0
        in_str = False
        esc = False
        end = -1
        j = i
        n = len(html)
        while j < n:
            c = html[j]
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = not in_str
            elif not in_str:
                if c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        end = j
                        break
            j += 1
        if end < 0:
            return out
        region = html[i:end]
        for m in re.finditer(r"tran_entry:\s*\[", region):
            nxt = region.find("tran_entry:", m.end())
            chunk = region[m.start() : nxt if nxt >= 0 else len(region)]
            pm = re.search(
                r'pos_entry:\s*\{\s*pos:\s*"([^"]*)"\s*,\s*pos_tips:\s*"([^"]*)"', chunk
            )
            pos = _unescape_js(pm.group(2)) if pm else ""
            tm = re.search(r'tran:\s*"((?:[^"\\]|\\.)*?)"', chunk)
            if not tm:
                continue
            gloss = _clean_collins_tran(_unescape_js(tm.group(1)))
            if gloss:
                out.append({"label": pos, "gloss": gloss, "related": "", "text": gloss})
        seen = set()
        uniq = []
        for c in out:
            k = c["gloss"][:40]
            if k and k not in seen:
                seen.add(k)
                uniq.append(c)
        return uniq[:12]
