"""Rich Document — 统一富文档解析与渲染引擎。"""

from app.common.rich_document.ast import DocumentAST
from app.common.rich_document.benchmark import (
    BenchmarkReport,
    BenchmarkSample,
    format_report,
    run_default_benchmarks,
    run_parse_benchmark,
    run_pipeline_benchmark,
    run_render_benchmark,
)
from app.common.rich_document.cache import CacheOptions, CacheStats, RichDocumentCache
from app.common.rich_document.engine import RichDocumentEngine, get_engine
from app.common.rich_document.normalize import DocumentNormalizer, NormalizeOptions
from app.common.rich_document.preprocess import PreProcessor, PreprocessResult
from app.common.rich_document.renderer import DocumentRenderer, MessageRenderer
from app.common.rich_document.themes import CHAT_DARK, DOCUMENT_DARK, ThemeTokens
from app.common.rich_document.types import BlockType, InputFormat, PARSER_VERSION

__all__ = [
    "BenchmarkReport",
    "BenchmarkSample",
    "BlockType",
    "CHAT_DARK",
    "CacheOptions",
    "CacheStats",
    "DOCUMENT_DARK",
    "DocumentAST",
    "DocumentNormalizer",
    "DocumentRenderer",
    "InputFormat",
    "MessageRenderer",
    "NormalizeOptions",
    "PARSER_VERSION",
    "PreProcessor",
    "PreprocessResult",
    "RichDocumentCache",
    "RichDocumentEngine",
    "ThemeTokens",
    "format_report",
    "get_engine",
    "run_default_benchmarks",
    "run_parse_benchmark",
    "run_pipeline_benchmark",
    "run_render_benchmark",
]
