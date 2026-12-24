"""牛津高阶词典（OALD）在线版爬虫适配器。

目标页：https://www.oxfordlearnersdictionaries.com/definition/english/{lemma}
提取：英文释义（oxford_en）、英式/美式音标、英文例句。

注意：牛津官网有较强的反爬，可能需要 headless=False 或代理。
此处为框架占位，实际选择器需上线后调试。
"""

from __future__ import annotations

from typing import Any, Dict, List

from app.english_crawler.sources.base_adapter import BaseDictAdapter


class OaldAdapter(BaseDictAdapter):
    source_name = "oald"
    url_template = "https://www.oxfordlearnersdictionaries.com/definition/english/{lemma}"

    async def _do_crawl(self, page, lemma: str) -> Dict[str, Any]:
        url = self.build_url(lemma)
        await page.goto(url, wait_until="domcontentloaded", timeout=25000)
        await page.wait_for_timeout(1500)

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
            phon_node = await page.query_selector(".phon")
            if phon_node:
                phon_text = self._safe_text(phon_node)
                result["phonetic_uk"] = phon_text
                result["phonetic_us"] = phon_text
        except Exception:
            pass

        # 释义
        try:
            sense_nodes = await page.query_selector_all(".sense")
            meanings: List[Dict[str, Any]] = []
            for sense in sense_nodes[:4]:
                pos_node = await sense.query_selector(".pos")
                def_node = await sense.query_selector(".def")
                pos = self._safe_text(pos_node)
                definition_en = self._safe_text(def_node)
                if definition_en:
                    meanings.append(
                        {
                            "pos": pos,
                            "definition": definition_en,
                            "oxford_en": definition_en,
                            "frequency_rank": len(meanings) + 1,
                            "examples": [],
                        }
                    )
            result["meanings"] = meanings
        except Exception:
            pass

        # 例句
        try:
            ex_nodes = await page.query_selector_all(".examples .ex")
            raw_ex: List[Dict[str, str]] = []
            for node in ex_nodes[:10]:
                en = self._safe_text(node)
                if en:
                    raw_ex.append({"en": en, "zh": ""})
            result["examples"] = self._to_examples(raw_ex)
        except Exception:
            pass

        return result
