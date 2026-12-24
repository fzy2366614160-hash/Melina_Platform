"""Rich Parser 注册表。"""

from __future__ import annotations

from typing import Dict

from app.common.rich_document.parser.base import RichParser
from app.common.rich_document.parser.markdown_parser import MarkdownParser
from app.common.rich_document.parser.plain_parser import PlainTextParser
from app.common.rich_document.types import InputFormat


class ParserRegistry:
    def __init__(self) -> None:
        self._parsers: Dict[str, RichParser] = {
            InputFormat.MARKDOWN.value: MarkdownParser(),
            InputFormat.PLAIN.value: PlainTextParser(),
        }

    def register(self, input_format: InputFormat, parser: RichParser) -> None:
        self._parsers[input_format.value] = parser

    def get(self, input_format: InputFormat) -> RichParser:
        parser = self._parsers.get(input_format.value)
        if parser is None:
            return self._parsers[InputFormat.MARKDOWN.value]
        return parser
