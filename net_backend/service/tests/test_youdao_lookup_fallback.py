"""划词查词不能在轻量请求落空时直接宣布没搜到。"""

from __future__ import annotations

import asyncio

from app.english_crawler.crawler_service import CrawlerService, run_crawler
from app.english_crawler.sources.youdao_adapter import YoudaoAdapter


_APPLE = {
    "ec": {
        "word": [{
            "usphone": "ˈæp(ə)l",
            "ukphone": "ˈæp(ə)l",
            "trs": [{"tr": [{"l": {"i": ["n. 苹果"]}}]}],
            "wfs": [{"wf": {"name": "复数", "value": "apples"}}],
        }]
    }
}


def test_jsonapi_entry_has_meaning() -> None:
    entry = YoudaoAdapter()._entry_from_jsonapi("apple", _APPLE)
    assert entry is not None
    assert entry["meanings"][0]["definition"] == "苹果"
    assert entry["phonetic_us"] == "/ˈæp(ə)l/"
    assert entry["forms"][0]["word"] == "apples"


def test_fast_miss_still_opens_dictionary() -> None:
    """页面和 jsonapi 都没拿到释义时，必须继续打开词典，不能直接返回空结果。"""
    svc = CrawlerService()
    youdao = svc._adapters["youdao"]
    original = youdao.crawl_http_fast
    youdao.crawl_http_fast = lambda _lemma: None  # type: ignore[method-assign]

    opened = {"n": 0}

    async def _opened():
        opened["n"] += 1
        raise RuntimeError("browser-opened")

    original_page = svc._new_page
    svc._new_page = _opened  # type: ignore[method-assign]
    try:
        result = asyncio.run(svc.crawl_word("zzqxlookup", use_cache=False))
        assert opened["n"] == 1
        assert isinstance(result, dict)
        assert result.get("meanings") or result.get("error")
    finally:
        youdao.crawl_http_fast = original  # type: ignore[method-assign]
        svc._new_page = original_page  # type: ignore[method-assign]


def test_crawler_keeps_one_event_loop() -> None:
    async def _loop_id():
        return id(asyncio.get_running_loop())

    assert run_crawler(_loop_id()) == run_crawler(_loop_id())
