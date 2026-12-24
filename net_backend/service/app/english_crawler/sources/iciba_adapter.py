"""爱词霸（iciba）爬虫适配器。

目标页：https://www.iciba.com/word/{lemma}
提取：音标、释义、例句。
"""

from __future__ import annotations

from typing import Any, Dict, List

from app.english_crawler.sources.base_adapter import BaseDictAdapter


class IcibaAdapter(BaseDictAdapter):
    source_name = "iciba"
    url_template = "https://www.iciba.com/word/{lemma}"

    async def _do_crawl(self, page, lemma: str) -> Dict[str, Any]:
        url = self.build_url(lemma)
        await page.goto(url, wait_until="domcontentloaded", timeout=20000)
        await page.wait_for_timeout(1000)

        result: Dict[str, Any] = {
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

        # 音标
        try:
            uk_node = await page.query_selector(".BaseWord .word_pron .symbol")
            us_node = await page.query_selector(".BaseWord .word_pron:nth-child(2) .symbol")
            if uk_node:
                result["phonetic_uk"] = self._safe_text(uk_node)
            if us_node:
                result["phonetic_us"] = self._safe_text(us_node)
        except Exception:
            pass

        # 释义
        try:
            def_nodes = await page.query_selector_all(".dict_summary ul li, .Main_meanings li")
            meanings: List[Dict[str, Any]] = []
            for li in def_nodes[:5]:
                text = self._safe_text(li)
                if not text:
                    continue
                pos, definition = self._split_pos_def(text)
                if definition:
                    meanings.append(
                        {
                            "pos": pos,
                            "definition": definition,
                            "frequency_rank": len(meanings) + 1,
                            "examples": [],
                        }
                    )
            result["meanings"] = meanings
        except Exception:
            pass

        # 例句
        try:
            ex_nodes = await page.query_selector_all(".sentence-item, .Examples li")
            raw_ex: List[Dict[str, str]] = []
            for node in ex_nodes[:10]:
                en_node = await node.query_selector(".en, .sentence-en")
                zh_node = await node.query_selector(".zh, .sentence-cn")
                en = self._safe_text(en_node)
                zh = self._safe_text(zh_node)
                if en:
                    raw_ex.append({"en": en, "zh": zh})
            result["examples"] = self._to_examples(raw_ex)
        except Exception:
            pass

        return result

    @staticmethod
    def _split_pos_def(text: str) -> tuple[str, str]:
        """把 'n. 进步；进展' 拆成 ('n.', '进步；进展')。"""
        text = text.strip()
        for sep in (". ", "."):
            idx = text.find(sep)
            if 0 < idx < 12:
                return text[: idx + 1].strip(), text[idx + 1 :].strip()
        return "", text
