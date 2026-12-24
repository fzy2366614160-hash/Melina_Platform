"""英语爬虫 FastAPI 路由。

提供：
- POST /api/english-crawler/word       爬取单词信息
- POST /api/english-crawler/examples   仅爬取例句
- POST /api/english-crawler/ocr        截图 OCR + 翻译（占位）
- GET  /api/english-crawler/cache      查看缓存
- DELETE /api/english-crawler/cache     清空缓存
"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, HTTPException

from app.english_crawler.crawler_service import CrawlerService, crawl_unavailable, run_crawler
from app.english_crawler.schemas import (
    CrawlExamplesRequest,
    CrawlWordRequest,
    OcrTranslateRequest,
    SentenceTranslateRequest,
)
from app.english_crawler.sentence_translate import translate_sentence_youdao

_service = CrawlerService()
router = APIRouter(prefix="/api/english-crawler", tags=["english-crawler"])


@router.post("/word")
def crawl_word(body: CrawlWordRequest) -> Dict[str, Any]:
    """爬取单词完整信息（多源合并）。失败时仍返回说明，不把异常堆成 500。"""
    try:
        data = run_crawler(
            _service.crawl_word(
                body.lemma, sources=body.sources, use_cache=body.use_cache
            )
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception:
        data = crawl_unavailable(body.lemma)
    return {"ok": True, "data": data}


@router.post("/examples")
def crawl_examples(body: CrawlExamplesRequest) -> Dict[str, Any]:
    """仅爬取例句。"""
    try:
        data = run_crawler(_service.crawl_examples(body.lemma, max_count=body.max_count))
        return {"ok": True, "examples": data}
    except Exception:
        return {"ok": True, "examples": []}


@router.post("/sentence-translate")
def sentence_translate(body: SentenceTranslateRequest) -> Dict[str, Any]:
    """整句翻译（有道 lj-title / trans-container）。"""
    text = str(body.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="text 不能为空")
    translation = translate_sentence_youdao(text, timeout_sec=float(body.timeout_sec))
    return {"ok": bool(translation), "text": text, "translation": translation}


@router.post("/ocr")
def ocr_translate(body: OcrTranslateRequest) -> Dict[str, Any]:
    """截图 OCR + 翻译。

    TODO: 接入多模态大模型（如 GPT-4o / 通义千问 VL）做 OCR + 翻译。
    当前为占位，需要用户在配置文件中填入多模态模型的 API key。
    """
    # 占位：实际实现见 ai_analyzer 或独立 ocr_service
    raise HTTPException(
        status_code=501,
        detail="OCR 功能待配置多模态模型。请在 local/frontend/app/apps/english_learning/config.py 中填写 multimodal 配置。",
    )


@router.get("/cache")
def get_cache() -> Dict[str, Any]:
    """查看爬虫缓存。"""
    return _service._cache


@router.delete("/cache")
def clear_cache() -> Dict[str, Any]:
    """清空爬虫缓存。"""
    _service._cache = {"version": 1, "entries": {}}
    _service._save_cache()
    return {"ok": True}
