"""Rich Document LRU 缓存 — AST 与 HTML 渲染结果。"""

from __future__ import annotations

import hashlib
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Generic, Optional, TypeVar

from app.common.rich_document.ast import DocumentAST
from app.common.rich_document.types import PARSER_VERSION, PREPROCESS_VERSION

T = TypeVar("T")

RENDERER_VERSION = "0.2.0"
ENGINE_CACHE_VERSION = f"{PARSER_VERSION}:{PREPROCESS_VERSION}:{RENDERER_VERSION}"


@dataclass
class CacheStats:
    ast_hits: int = 0
    ast_misses: int = 0
    document_html_hits: int = 0
    document_html_misses: int = 0
    message_html_hits: int = 0
    message_html_misses: int = 0

    @property
    def total_hits(self) -> int:
        return self.ast_hits + self.document_html_hits + self.message_html_hits

    @property
    def total_misses(self) -> int:
        return self.ast_misses + self.document_html_misses + self.message_html_misses

    def to_dict(self) -> dict[str, int]:
        return {
            "ast_hits": self.ast_hits,
            "ast_misses": self.ast_misses,
            "document_html_hits": self.document_html_hits,
            "document_html_misses": self.document_html_misses,
            "message_html_hits": self.message_html_hits,
            "message_html_misses": self.message_html_misses,
            "total_hits": self.total_hits,
            "total_misses": self.total_misses,
        }


@dataclass
class CacheOptions:
    enabled: bool = True
    max_ast_entries: int = 256
    max_html_entries: int = 512


class _LRUCache(Generic[T]):
    def __init__(self, maxsize: int) -> None:
        self._maxsize = max(1, int(maxsize))
        self._data: OrderedDict[str, T] = OrderedDict()

    def get(self, key: str) -> Optional[T]:
        if key not in self._data:
            return None
        self._data.move_to_end(key)
        return self._data[key]

    def set(self, key: str, value: T) -> None:
        if key in self._data:
            self._data.move_to_end(key)
        self._data[key] = value
        while len(self._data) > self._maxsize:
            self._data.popitem(last=False)

    def clear(self) -> None:
        self._data.clear()

    def __len__(self) -> int:
        return len(self._data)


def _digest(parts: Any) -> str:
    h = hashlib.sha256()
    for part in parts:
        h.update(str(part).encode("utf-8"))
        h.update(b"\x1f")
    return h.hexdigest()


def ast_cache_key(raw: str, *, input_format: Optional[str], source_model: Optional[str]) -> str:
    return _digest([ENGINE_CACHE_VERSION, "ast", raw, input_format or "", source_model or ""])


def ast_content_key(ast: DocumentAST) -> str:
    return _digest([ENGINE_CACHE_VERSION, "ast-content", ast.to_dict()])


def document_html_cache_key(
    ast: DocumentAST,
    *,
    theme_name: str,
    normalize: bool,
) -> str:
    return _digest(
        [
            ENGINE_CACHE_VERSION,
            "doc-html",
            ast_content_key(ast),
            theme_name,
            "1" if normalize else "0",
        ]
    )


def message_html_cache_key(ast: DocumentAST, *, theme_name: str) -> str:
    return _digest([ENGINE_CACHE_VERSION, "msg-html", ast_content_key(ast), theme_name])


def clone_ast(ast: DocumentAST) -> DocumentAST:
    return DocumentAST.from_dict(ast.to_dict())


@dataclass
class RichDocumentCache:
    options: CacheOptions = field(default_factory=CacheOptions)
    stats: CacheStats = field(default_factory=CacheStats)

    def __post_init__(self) -> None:
        self._ast = _LRUCache[DocumentAST](self.options.max_ast_entries)
        self._document_html = _LRUCache[str](self.options.max_html_entries)
        self._message_html = _LRUCache[str](self.options.max_html_entries)

    def get_ast(self, key: str) -> Optional[DocumentAST]:
        if not self.options.enabled:
            return None
        hit = self._ast.get(key)
        if hit is not None:
            self.stats.ast_hits += 1
            return clone_ast(hit)
        self.stats.ast_misses += 1
        return None

    def put_ast(self, key: str, ast: DocumentAST) -> None:
        if not self.options.enabled:
            return
        self._ast.set(key, clone_ast(ast))

    def get_document_html(self, key: str) -> Optional[str]:
        if not self.options.enabled:
            return None
        hit = self._document_html.get(key)
        if hit is not None:
            self.stats.document_html_hits += 1
            return hit
        self.stats.document_html_misses += 1
        return None

    def put_document_html(self, key: str, html: str) -> None:
        if not self.options.enabled:
            return
        self._document_html.set(key, html)

    def get_message_html(self, key: str) -> Optional[str]:
        if not self.options.enabled:
            return None
        hit = self._message_html.get(key)
        if hit is not None:
            self.stats.message_html_hits += 1
            return hit
        self.stats.message_html_misses += 1
        return None

    def put_message_html(self, key: str, html: str) -> None:
        if not self.options.enabled:
            return
        self._message_html.set(key, html)

    def clear(self) -> None:
        self._ast.clear()
        self._document_html.clear()
        self._message_html.clear()
        self.stats = CacheStats()
