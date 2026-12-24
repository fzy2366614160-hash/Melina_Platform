"""Rich Document 公共类型定义。"""

from __future__ import annotations

from enum import Enum


class InputFormat(str, Enum):
    MARKDOWN = "markdown"
    PLAIN = "plain"
    HTML = "html"
    XML = "xml"


class BlockType(str, Enum):
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    PLAIN_TEXT = "plain_text"
    CODE = "code"
    TABLE = "table"
    LIST = "list"
    QUOTE = "quote"
    IMAGE = "image"
    HORIZONTAL_RULE = "horizontal_rule"
    CALLOUT = "callout"
    THINK = "think"
    TOOL_CALL = "tool_call"
    JSON = "json"
    MERMAID = "mermaid"
    LATEX = "latex"
    EMBEDDED_OBJECT = "embedded_object"
    UNKNOWN = "unknown"


class InlineType(str, Enum):
    TEXT = "text"
    BOLD = "bold"
    ITALIC = "italic"
    CODE = "code"
    LINK = "link"
    LINE_BREAK = "line_break"


class CodeKind(str, Enum):
    CODE = "code"
    JSON = "json"
    SQL = "sql"
    SHELL = "shell"
    MERMAID = "mermaid"
    PLAIN = "plain"


class CalloutKind(str, Enum):
    NOTE = "note"
    TIP = "tip"
    WARNING = "warning"
    IMPORTANT = "important"


PARSER_VERSION = "0.2.0"
PREPROCESS_VERSION = "0.2.0"
