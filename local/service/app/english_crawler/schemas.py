"""爬虫服务的 Pydantic 数据模型。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class CrawlWordRequest(BaseModel):
    lemma: str = Field(..., description="要爬取的英文单词")
    sources: Optional[List[str]] = Field(
        default=None, description="指定数据源，如 ['youdao','iciba']；为空则全部尝试"
    )
    use_cache: bool = Field(default=True, description="是否使用本地缓存")


class CrawlExamplesRequest(BaseModel):
    lemma: str = Field(...)
    max_count: int = Field(default=10, ge=1, le=20)


class SentenceTranslateRequest(BaseModel):
    text: str = Field(..., description="待翻译英文句子")
    timeout_sec: float = Field(default=15.0, ge=3.0, le=45.0)


class OcrTranslateRequest(BaseModel):
    image_base64: str = Field(..., description="截图的 base64 编码（不带 data: 前缀）")
    target_lang: str = Field(default="zh", description="目标语言")


class CrawlResult(BaseModel):
    lemma: str
    phonetic_us: str = ""
    phonetic_uk: str = ""
    pos_summary: str = ""
    meanings: List[Dict[str, Any]] = Field(default_factory=list)
    synonyms: List[Dict[str, Any]] = Field(default_factory=list)
    examples: List[Dict[str, Any]] = Field(default_factory=list)
    source: str = ""
    raw_sources: List[str] = Field(default_factory=list)
    notes: str = ""
