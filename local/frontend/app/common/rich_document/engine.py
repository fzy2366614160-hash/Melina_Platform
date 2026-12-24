"""RichDocumentEngine — 统一解析与渲染入口。"""

from __future__ import annotations

from typing import Optional

from app.common.rich_document.ast import DocumentAST
from app.common.rich_document.cache import (
    CacheOptions,
    RichDocumentCache,
    ast_cache_key,
    document_html_cache_key,
    message_html_cache_key,
)
from app.common.rich_document.normalize import DocumentNormalizer, NormalizeOptions
from app.common.rich_document.parser import ParserRegistry
from app.common.rich_document.preprocess import PreProcessor
from app.common.rich_document.renderer.document import DocumentRenderer
from app.common.rich_document.renderer.message import MessageRenderer
from app.common.rich_document.themes.base import ThemeTokens
from app.common.rich_document.types import PARSER_VERSION


class RichDocumentEngine:
    VERSION = PARSER_VERSION

    def __init__(self, *, cache_options: Optional[CacheOptions] = None) -> None:
        self.preprocessor = PreProcessor()
        self.registry = ParserRegistry()
        self.normalizer = DocumentNormalizer()
        self.document_renderer = DocumentRenderer()
        self.message_renderer = MessageRenderer()
        self.cache = RichDocumentCache(options=cache_options or CacheOptions())

    def parse(
        self,
        raw: str,
        *,
        input_format: Optional[str] = None,
        source_model: Optional[str] = None,
        use_cache: bool = True,
    ) -> DocumentAST:
        key = ast_cache_key(raw, input_format=input_format, source_model=source_model)
        if use_cache:
            cached = self.cache.get_ast(key)
            if cached is not None:
                return cached

        preprocess_result = self.preprocessor.run(raw, input_format=input_format)
        parser = self.registry.get(preprocess_result.input_format)
        ast = parser.parse(preprocess_result.text, preprocess=preprocess_result)
        ast.source.raw_input = raw
        ast.source.input_format = preprocess_result.input_format.value
        if source_model:
            ast.metadata.source_model = source_model
        if preprocess_result.warnings:
            ast.metadata.warnings = list(dict.fromkeys([*ast.metadata.warnings, *preprocess_result.warnings]))

        if use_cache:
            self.cache.put_ast(key, ast)
        return ast

    def render_document(
        self,
        ast: DocumentAST,
        *,
        theme: Optional[ThemeTokens] = None,
        normalize: bool = True,
        normalize_options: Optional[NormalizeOptions] = None,
        use_cache: bool = True,
    ) -> str:
        renderer = DocumentRenderer(theme=theme) if theme else self.document_renderer
        theme_name = renderer.theme.name
        html_key = document_html_cache_key(ast, theme_name=theme_name, normalize=normalize)
        if use_cache:
            cached = self.cache.get_document_html(html_key)
            if cached is not None:
                return cached

        doc_ast = self.normalizer.normalize(ast, normalize_options) if normalize else ast
        html = renderer.render(doc_ast)
        if use_cache:
            self.cache.put_document_html(html_key, html)
        return html

    def render_message(
        self,
        ast: DocumentAST,
        *,
        theme: Optional[ThemeTokens] = None,
        use_cache: bool = True,
    ) -> str:
        renderer = MessageRenderer(theme=theme) if theme else self.message_renderer
        theme_name = renderer.theme.name
        html_key = message_html_cache_key(ast, theme_name=theme_name)
        if use_cache:
            cached = self.cache.get_message_html(html_key)
            if cached is not None:
                return cached

        html = renderer.render(ast)
        if use_cache:
            self.cache.put_message_html(html_key, html)
        return html

    def to_document_html(
        self,
        raw: str,
        *,
        input_format: Optional[str] = None,
        source_model: Optional[str] = None,
        theme: Optional[ThemeTokens] = None,
        use_cache: bool = True,
    ) -> str:
        ast = self.parse(
            raw,
            input_format=input_format,
            source_model=source_model,
            use_cache=use_cache,
        )
        return self.render_document(ast, theme=theme, use_cache=use_cache)

    def to_message_html(
        self,
        raw: str,
        *,
        input_format: Optional[str] = None,
        source_model: Optional[str] = None,
        theme: Optional[ThemeTokens] = None,
        use_cache: bool = True,
    ) -> str:
        ast = self.parse(
            raw,
            input_format=input_format,
            source_model=source_model,
            use_cache=use_cache,
        )
        return self.render_message(ast, theme=theme, use_cache=use_cache)

    def clear_cache(self) -> None:
        self.cache.clear()


_default_engine: Optional[RichDocumentEngine] = None


def get_engine(*, reset: bool = False) -> RichDocumentEngine:
    global _default_engine
    if reset or _default_engine is None:
        _default_engine = RichDocumentEngine()
    return _default_engine
