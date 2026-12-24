"""PlainText Parser — 保留空白与缩进。"""

from __future__ import annotations

from app.common.rich_document.ast import DocumentAST, DocumentMetadata, PlainTextBlock, SourceInfo
from app.common.rich_document.parser.base import RichParser
from app.common.rich_document.preprocess import PreprocessResult
from app.common.rich_document.types import InputFormat, PARSER_VERSION


class PlainTextParser(RichParser):
    def parse(self, text: str, *, preprocess: PreprocessResult) -> DocumentAST:
        metadata = DocumentMetadata(
            parser_version=PARSER_VERSION,
            warnings=list(preprocess.warnings),
            content_kind="plain",
        )
        source = SourceInfo(
            raw_input=text,
            input_format=InputFormat.PLAIN.value,
            preprocess_version=preprocess.preprocess_version,
        )
        block = PlainTextBlock(text=text, preserve_whitespace=True)
        return DocumentAST(metadata=metadata, blocks=[block], source=source)
