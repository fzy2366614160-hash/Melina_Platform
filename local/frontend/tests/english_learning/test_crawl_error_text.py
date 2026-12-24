"""查词失败时不要把 HTTP 原文摆到词卡上。"""

from __future__ import annotations

import unittest

from app.apps.english_learning.vocab_crawler import (
    prefer_gloss,
    public_crawl_error,
    youdao_json_entry,
)


class CrawlErrorTextTests(unittest.TestCase):
    def test_http_500_becomes_a_short_sentence(self) -> None:
        raw = (
            "Server error '500 Internal Server Error' for url "
            "'http://melina.com.cn/api/english-crawler/word' For more information check: "
            "https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/500"
        )
        note = public_crawl_error(raw)
        self.assertNotIn("http", note.lower())
        self.assertNotIn("500", note)
        self.assertIn("再试一次", note)

    def test_rate_limit_sentence_stays(self) -> None:
        raw = "词典站点暂时没有返回释义，可能被限流了，请稍后再试"
        self.assertEqual(public_crawl_error(raw), raw)

    def test_timeout_is_named(self) -> None:
        self.assertIn("超时", public_crawl_error("timed out"))

    def test_server_failure_uses_the_direct_entry(self) -> None:
        backend = {
            "lemma": "ballote",
            "error": "Server error '500 Internal Server Error' for url 'http://melina.com.cn/api/english-crawler/word'",
            "meanings": [],
        }
        direct = youdao_json_entry("ballote", {
            "ec": {"word": [{"usphone": "bəˈləʊt", "ukphone": "bəˈləʊt", "trs": [
                {"tr": [{"l": {"i": ["n. 假荆芥属植物"]}}]}
            ]}]},
        })
        chosen = prefer_gloss(backend, direct)
        self.assertTrue(chosen["meanings"])
        self.assertFalse(str(chosen.get("error") or "").strip())
        self.assertIn("假荆芥", chosen["meanings"][0]["definition"])

    def test_homepage_examples_stay_at_three(self) -> None:
        payload = {
            "ec": {"word": [{"usphone": "ʃeɪv", "trs": [{"tr": [{"l": {"i": ["v. 刮"]}}]}]}]},
            "blng_sents": {"sentence-pair": [
                {"sentence": "He shaved his beard.", "sentence-translation": "他刮了胡子。"},
                {"sentence": "She shaved the cheese.", "sentence-translation": "她把奶酪削成薄片。"},
                {"sentence": "We shaved ten seconds off.", "sentence-translation": "我们缩短了十秒。"},
                {"sentence": "This fourth sentence should wait.", "sentence-translation": "第四句先不放。"},
            ]},
        }
        entry = youdao_json_entry("shave", payload)
        self.assertIsNotNone(entry)
        self.assertEqual(len(entry["examples"]), 3)
        self.assertEqual(entry["examples"][0]["zh"], "他刮了胡子。")

    def test_homepage_block_uses_blng_sents_part(self) -> None:
        payload = {
            "ec": {"word": [{"trs": [{"tr": [{"l": {"i": ["n. 脊椎动物"]}}]}]}]},
            "blng_sents_part": {"sentence-pair": [
                {"sentence": "Most vertebrate brains are split.", "sentence-translation": "大多数脊椎动物的脑是分开的。"},
                {"sentence": "Fish are vertebrate animals.", "sentence-translation": "鱼是脊椎动物。"},
                {"sentence": "A vertebrate has a backbone.", "sentence-translation": "脊椎动物有脊柱。"},
                {"sentence": "This fourth sentence should wait.", "sentence-translation": "第四句先不放。"},
            ]},
        }
        entry = youdao_json_entry("vertebrate", payload)
        self.assertEqual(len(entry["examples"]), 3)
        self.assertIn("脊椎", entry["examples"][0]["zh"])

    def test_rejects_a_different_headword(self) -> None:
        payload = {
            "input": "z",
            "ec": {"word": [{"usphone": "ziː", "ukphone": "zed", "trs": [
                {"tr": [{"l": {"i": ["n. 英语字母表的第二十六个字母"]}}]}
            ]}]},
        }
        self.assertIsNone(youdao_json_entry("striking", payload))
        payload["input"] = "striking"
        entry = youdao_json_entry("striking", payload)
        self.assertIsNotNone(entry)
        self.assertEqual(entry["headword"], "striking")
        self.assertIn("字母", entry["meanings"][0]["definition"])


if __name__ == "__main__":
    unittest.main()
