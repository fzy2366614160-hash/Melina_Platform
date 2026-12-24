"""Rich Document AST 节点定义与序列化。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Optional, Tuple, Union

from app.common.rich_document.types import (
    BlockType,
    CalloutKind,
    CodeKind,
    InlineType,
    InputFormat,
    PARSER_VERSION,
)

InlineNode = Union[
    "TextNode",
    "BoldNode",
    "ItalicNode",
    "CodeNode",
    "LinkNode",
    "LineBreakNode",
]

Block = Union[
    "HeadingBlock",
    "ParagraphBlock",
    "PlainTextBlock",
    "CodeBlock",
    "TableBlock",
    "ListBlock",
    "QuoteBlock",
    "ImageBlock",
    "HorizontalRuleBlock",
    "CalloutBlock",
    "ThinkBlock",
    "ToolCallBlock",
    "JsonBlock",
    "MermaidBlock",
    "LatexBlock",
    "EmbeddedObjectBlock",
    "UnknownBlock",
]


@dataclass
class SourceSpan:
    start_line: int = 0
    end_line: int = 0
    start_col: int = 0
    end_col: int = 0

    def to_dict(self) -> Dict[str, int]:
        return {
            "start_line": self.start_line,
            "end_line": self.end_line,
            "start_col": self.start_col,
            "end_col": self.end_col,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SourceSpan":
        return cls(
            start_line=int(data.get("start_line", 0) or 0),
            end_line=int(data.get("end_line", 0) or 0),
            start_col=int(data.get("start_col", 0) or 0),
            end_col=int(data.get("end_col", 0) or 0),
        )


@dataclass
class DocumentMetadata:
    source_model: str = ""
    create_time: str = ""
    parser_version: str = PARSER_VERSION
    warnings: List[str] = field(default_factory=list)
    content_kind: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_model": self.source_model,
            "create_time": self.create_time,
            "parser_version": self.parser_version,
            "warnings": list(self.warnings),
            "content_kind": self.content_kind,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DocumentMetadata":
        return cls(
            source_model=str(data.get("source_model", "") or ""),
            create_time=str(data.get("create_time", "") or ""),
            parser_version=str(data.get("parser_version", PARSER_VERSION) or PARSER_VERSION),
            warnings=[str(x) for x in (data.get("warnings") or [])],
            content_kind=str(data.get("content_kind", "") or ""),
        )


@dataclass
class DocumentStyle:
    default_font: str = "Microsoft YaHei UI"
    default_font_size: int = 15
    default_color: str = "#e2e8f0"
    line_height: float = 1.6
    paragraph_margin: int = 4
    tab_width: int = 4

    def to_dict(self) -> Dict[str, Any]:
        return {
            "default_font": self.default_font,
            "default_font_size": self.default_font_size,
            "default_color": self.default_color,
            "line_height": self.line_height,
            "paragraph_margin": self.paragraph_margin,
            "tab_width": self.tab_width,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DocumentStyle":
        return cls(
            default_font=str(data.get("default_font", "Microsoft YaHei UI") or "Microsoft YaHei UI"),
            default_font_size=int(data.get("default_font_size", 15) or 15),
            default_color=str(data.get("default_color", "#e2e8f0") or "#e2e8f0"),
            line_height=float(data.get("line_height", 1.6) or 1.6),
            paragraph_margin=int(data.get("paragraph_margin", 4) or 4),
            tab_width=int(data.get("tab_width", 4) or 4),
        )


@dataclass
class ImageAttachment:
    id: str
    src: str
    mime: str = ""
    alt: str = ""
    title: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "src": self.src,
            "mime": self.mime,
            "alt": self.alt,
            "title": self.title,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ImageAttachment":
        return cls(
            id=str(data.get("id", "") or ""),
            src=str(data.get("src", "") or ""),
            mime=str(data.get("mime", "") or ""),
            alt=str(data.get("alt", "") or ""),
            title=str(data.get("title", "") or ""),
        )


@dataclass
class FileAttachment:
    id: str
    filename: str
    mime: str = ""
    path: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "filename": self.filename,
            "mime": self.mime,
            "path": self.path,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FileAttachment":
        return cls(
            id=str(data.get("id", "") or ""),
            filename=str(data.get("filename", "") or ""),
            mime=str(data.get("mime", "") or ""),
            path=str(data.get("path", "") or ""),
        )


@dataclass
class Attachments:
    images: List[ImageAttachment] = field(default_factory=list)
    files: List[FileAttachment] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "images": [x.to_dict() for x in self.images],
            "files": [x.to_dict() for x in self.files],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Attachments":
        return cls(
            images=[ImageAttachment.from_dict(x) for x in (data.get("images") or [])],
            files=[FileAttachment.from_dict(x) for x in (data.get("files") or [])],
        )

    def add_image(self, attachment: ImageAttachment) -> None:
        self.images.append(attachment)


@dataclass
class SourceInfo:
    raw_input: str = ""
    input_format: str = InputFormat.MARKDOWN.value
    preprocess_version: str = "0.1.0"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "raw_input": self.raw_input,
            "input_format": self.input_format,
            "preprocess_version": self.preprocess_version,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SourceInfo":
        return cls(
            raw_input=str(data.get("raw_input", "") or ""),
            input_format=str(data.get("input_format", InputFormat.MARKDOWN.value) or InputFormat.MARKDOWN.value),
            preprocess_version=str(data.get("preprocess_version", "0.1.0") or "0.1.0"),
        )


@dataclass
class TextNode:
    type: InlineType = InlineType.TEXT
    text: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"type": self.type.value, "text": self.text}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TextNode":
        return cls(text=str(data.get("text", "") or ""))


@dataclass
class BoldNode:
    type: InlineType = InlineType.BOLD
    children: List[InlineNode] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {"type": self.type.value, "children": [inline_to_dict(x) for x in self.children]}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BoldNode":
        return cls(children=[inline_from_dict(x) for x in (data.get("children") or [])])


@dataclass
class ItalicNode:
    type: InlineType = InlineType.ITALIC
    children: List[InlineNode] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {"type": self.type.value, "children": [inline_to_dict(x) for x in self.children]}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ItalicNode":
        return cls(children=[inline_from_dict(x) for x in (data.get("children") or [])])


@dataclass
class CodeNode:
    type: InlineType = InlineType.CODE
    text: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"type": self.type.value, "text": self.text}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CodeNode":
        return cls(text=str(data.get("text", "") or ""))


@dataclass
class LinkNode:
    type: InlineType = InlineType.LINK
    text: str = ""
    href: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"type": self.type.value, "text": self.text, "href": self.href}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "LinkNode":
        return cls(
            text=str(data.get("text", "") or ""),
            href=str(data.get("href", "") or ""),
        )


@dataclass
class LineBreakNode:
    type: InlineType = InlineType.LINE_BREAK

    def to_dict(self) -> Dict[str, Any]:
        return {"type": self.type.value}

    @classmethod
    def from_dict(cls, _data: Dict[str, Any]) -> "LineBreakNode":
        return cls()


@dataclass
class CodeBlockMetadata:
    highlightable: bool = True
    copyable: bool = True
    runnable: bool = False
    source_line_start: int = 0
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "highlightable": self.highlightable,
            "copyable": self.copyable,
            "runnable": self.runnable,
            "source_line_start": self.source_line_start,
            "extra": dict(self.extra),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CodeBlockMetadata":
        return cls(
            highlightable=bool(data.get("highlightable", True)),
            copyable=bool(data.get("copyable", True)),
            runnable=bool(data.get("runnable", False)),
            source_line_start=int(data.get("source_line_start", 0) or 0),
            extra=dict(data.get("extra") or {}),
        )


@dataclass
class HeadingBlock:
    type: BlockType = BlockType.HEADING
    level: int = 1
    inlines: List[InlineNode] = field(default_factory=list)
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "type": self.type.value,
            "level": self.level,
            "inlines": [inline_to_dict(x) for x in self.inlines],
        }
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "HeadingBlock":
        span_raw = data.get("span")
        return cls(
            level=int(data.get("level", 1) or 1),
            inlines=[inline_from_dict(x) for x in (data.get("inlines") or [])],
            span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None,
        )


@dataclass
class ParagraphBlock:
    type: BlockType = BlockType.PARAGRAPH
    inlines: List[InlineNode] = field(default_factory=list)
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "type": self.type.value,
            "inlines": [inline_to_dict(x) for x in self.inlines],
        }
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ParagraphBlock":
        span_raw = data.get("span")
        return cls(
            inlines=[inline_from_dict(x) for x in (data.get("inlines") or [])],
            span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None,
        )


@dataclass
class PlainTextBlock:
    type: BlockType = BlockType.PLAIN_TEXT
    text: str = ""
    preserve_whitespace: bool = True
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "type": self.type.value,
            "text": self.text,
            "preserve_whitespace": self.preserve_whitespace,
        }
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PlainTextBlock":
        span_raw = data.get("span")
        return cls(
            text=str(data.get("text", "") or ""),
            preserve_whitespace=bool(data.get("preserve_whitespace", True)),
            span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None,
        )


@dataclass
class CodeBlock:
    type: BlockType = BlockType.CODE
    language: str = ""
    content: str = ""
    metadata: CodeBlockMetadata = field(default_factory=CodeBlockMetadata)
    kind: CodeKind = CodeKind.CODE
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "type": self.type.value,
            "language": self.language,
            "content": self.content,
            "metadata": self.metadata.to_dict(),
            "kind": self.kind.value,
        }
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CodeBlock":
        span_raw = data.get("span")
        meta_raw = data.get("metadata") or {}
        kind_raw = str(data.get("kind", CodeKind.CODE.value) or CodeKind.CODE.value)
        try:
            kind = CodeKind(kind_raw)
        except ValueError:
            kind = CodeKind.CODE
        return cls(
            language=str(data.get("language", "") or ""),
            content=str(data.get("content", "") or ""),
            metadata=CodeBlockMetadata.from_dict(meta_raw if isinstance(meta_raw, dict) else {}),
            kind=kind,
            span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None,
        )


@dataclass
class TableBlock:
    type: BlockType = BlockType.TABLE
    headers: List[List[InlineNode]] = field(default_factory=list)
    rows: List[List[List[InlineNode]]] = field(default_factory=list)
    alignments: List[Optional[str]] = field(default_factory=list)
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "type": self.type.value,
            "headers": [[inline_to_dict(x) for x in col] for col in self.headers],
            "rows": [[[inline_to_dict(x) for x in col] for col in row] for row in self.rows],
            "alignments": list(self.alignments),
        }
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TableBlock":
        span_raw = data.get("span")
        headers = [
            [inline_from_dict(x) for x in col]
            for col in (data.get("headers") or [])
        ]
        rows = [
            [[inline_from_dict(x) for x in col] for col in row]
            for row in (data.get("rows") or [])
        ]
        return cls(
            headers=headers,
            rows=rows,
            alignments=[x if x is None else str(x) for x in (data.get("alignments") or [])],
            span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None,
        )


@dataclass
class ListItem:
    inlines: List[InlineNode] = field(default_factory=list)
    children: List["ListItem"] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "inlines": [inline_to_dict(x) for x in self.inlines],
            "children": [x.to_dict() for x in self.children],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ListItem":
        return cls(
            inlines=[inline_from_dict(x) for x in (data.get("inlines") or [])],
            children=[cls.from_dict(x) for x in (data.get("children") or [])],
        )


@dataclass
class ListBlock:
    type: BlockType = BlockType.LIST
    ordered: bool = False
    items: List[ListItem] = field(default_factory=list)
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "type": self.type.value,
            "ordered": self.ordered,
            "items": [x.to_dict() for x in self.items],
        }
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ListBlock":
        span_raw = data.get("span")
        return cls(
            ordered=bool(data.get("ordered", False)),
            items=[ListItem.from_dict(x) for x in (data.get("items") or [])],
            span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None,
        )


@dataclass
class QuoteBlock:
    type: BlockType = BlockType.QUOTE
    children: List[Block] = field(default_factory=list)
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "type": self.type.value,
            "children": [block_to_dict(x) for x in self.children],
        }
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "QuoteBlock":
        span_raw = data.get("span")
        return cls(
            children=[block_from_dict(x) for x in (data.get("children") or [])],
            span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None,
        )


@dataclass
class ImageBlock:
    type: BlockType = BlockType.IMAGE
    attachment_id: str = ""
    alt: str = ""
    title: str = ""
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "type": self.type.value,
            "attachment_id": self.attachment_id,
            "alt": self.alt,
            "title": self.title,
        }
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ImageBlock":
        span_raw = data.get("span")
        return cls(
            attachment_id=str(data.get("attachment_id", "") or ""),
            alt=str(data.get("alt", "") or ""),
            title=str(data.get("title", "") or ""),
            span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None,
        )


@dataclass
class HorizontalRuleBlock:
    type: BlockType = BlockType.HORIZONTAL_RULE
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"type": self.type.value}
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "HorizontalRuleBlock":
        span_raw = data.get("span")
        return cls(span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None)


@dataclass
class CalloutBlock:
    type: BlockType = BlockType.CALLOUT
    kind: CalloutKind = CalloutKind.NOTE
    children: List[Block] = field(default_factory=list)
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "type": self.type.value,
            "kind": self.kind.value,
            "children": [block_to_dict(x) for x in self.children],
        }
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CalloutBlock":
        span_raw = data.get("span")
        kind_raw = str(data.get("kind", CalloutKind.NOTE.value) or CalloutKind.NOTE.value)
        try:
            kind = CalloutKind(kind_raw)
        except ValueError:
            kind = CalloutKind.NOTE
        return cls(
            kind=kind,
            children=[block_from_dict(x) for x in (data.get("children") or [])],
            span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None,
        )


@dataclass
class ThinkBlock:
    type: BlockType = BlockType.THINK
    content: str = ""
    collapsed_default: bool = True
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "type": self.type.value,
            "content": self.content,
            "collapsed_default": self.collapsed_default,
        }
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ThinkBlock":
        span_raw = data.get("span")
        return cls(
            content=str(data.get("content", "") or ""),
            collapsed_default=bool(data.get("collapsed_default", True)),
            span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None,
        )


@dataclass
class ToolCallBlock:
    type: BlockType = BlockType.TOOL_CALL
    name: str = ""
    args_json: str = ""
    result: str = ""
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "type": self.type.value,
            "name": self.name,
            "args_json": self.args_json,
            "result": self.result,
        }
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ToolCallBlock":
        span_raw = data.get("span")
        return cls(
            name=str(data.get("name", "") or ""),
            args_json=str(data.get("args_json", "") or ""),
            result=str(data.get("result", "") or ""),
            span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None,
        )


@dataclass
class JsonBlock:
    type: BlockType = BlockType.JSON
    raw: str = ""
    parsed: Optional[Dict[str, Any]] = None
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "type": self.type.value,
            "raw": self.raw,
            "parsed": self.parsed,
        }
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "JsonBlock":
        span_raw = data.get("span")
        parsed = data.get("parsed")
        return cls(
            raw=str(data.get("raw", "") or ""),
            parsed=dict(parsed) if isinstance(parsed, dict) else None,
            span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None,
        )


@dataclass
class MermaidBlock:
    type: BlockType = BlockType.MERMAID
    diagram: str = ""
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"type": self.type.value, "diagram": self.diagram}
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MermaidBlock":
        span_raw = data.get("span")
        return cls(
            diagram=str(data.get("diagram", "") or ""),
            span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None,
        )


@dataclass
class LatexBlock:
    type: BlockType = BlockType.LATEX
    content: str = ""
    display_mode: bool = False
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "type": self.type.value,
            "content": self.content,
            "display_mode": self.display_mode,
        }
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "LatexBlock":
        span_raw = data.get("span")
        return cls(
            content=str(data.get("content", "") or ""),
            display_mode=bool(data.get("display_mode", False)),
            span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None,
        )


@dataclass
class EmbeddedObjectBlock:
    """Phase 2+ 预留：Chart / PDF / Video / Excel 等嵌入式对象。"""

    type: BlockType = BlockType.EMBEDDED_OBJECT
    object_type: str = ""
    object_id: str = ""
    payload: Dict[str, Any] = field(default_factory=dict)
    fallback_text: str = ""
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "type": self.type.value,
            "object_type": self.object_type,
            "object_id": self.object_id,
            "payload": dict(self.payload),
            "fallback_text": self.fallback_text,
        }
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EmbeddedObjectBlock":
        span_raw = data.get("span")
        return cls(
            object_type=str(data.get("object_type", "") or ""),
            object_id=str(data.get("object_id", "") or ""),
            payload=dict(data.get("payload") or {}),
            fallback_text=str(data.get("fallback_text", "") or ""),
            span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None,
        )


@dataclass
class UnknownBlock:
    type: BlockType = BlockType.UNKNOWN
    raw: str = ""
    reason: str = ""
    span: Optional[SourceSpan] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "type": self.type.value,
            "raw": self.raw,
            "reason": self.reason,
        }
        if self.span is not None:
            out["span"] = self.span.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "UnknownBlock":
        span_raw = data.get("span")
        return cls(
            raw=str(data.get("raw", "") or ""),
            reason=str(data.get("reason", "") or ""),
            span=SourceSpan.from_dict(span_raw) if isinstance(span_raw, dict) else None,
        )


@dataclass
class DocumentAST:
    metadata: DocumentMetadata = field(default_factory=DocumentMetadata)
    style: DocumentStyle = field(default_factory=DocumentStyle)
    attachments: Attachments = field(default_factory=Attachments)
    blocks: List[Block] = field(default_factory=list)
    source: SourceInfo = field(default_factory=SourceInfo)

    def walk(self) -> Iterator[Block]:
        yield from self.blocks

    def to_dict(self) -> Dict[str, Any]:
        return {
            "metadata": self.metadata.to_dict(),
            "style": self.style.to_dict(),
            "attachments": self.attachments.to_dict(),
            "blocks": [block_to_dict(x) for x in self.blocks],
            "source": self.source.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DocumentAST":
        return cls(
            metadata=DocumentMetadata.from_dict(data.get("metadata") or {}),
            style=DocumentStyle.from_dict(data.get("style") or {}),
            attachments=Attachments.from_dict(data.get("attachments") or {}),
            blocks=[block_from_dict(x) for x in (data.get("blocks") or [])],
            source=SourceInfo.from_dict(data.get("source") or {}),
        )


def inline_to_dict(node: InlineNode) -> Dict[str, Any]:
    return node.to_dict()  # type: ignore[union-attr]


def inline_from_dict(data: Dict[str, Any]) -> InlineNode:
    kind = str(data.get("type", InlineType.TEXT.value) or InlineType.TEXT.value)
    mapping = {
        InlineType.TEXT.value: TextNode.from_dict,
        InlineType.BOLD.value: BoldNode.from_dict,
        InlineType.ITALIC.value: ItalicNode.from_dict,
        InlineType.CODE.value: CodeNode.from_dict,
        InlineType.LINK.value: LinkNode.from_dict,
        InlineType.LINE_BREAK.value: LineBreakNode.from_dict,
    }
    factory = mapping.get(kind, TextNode.from_dict)
    return factory(data)


def block_to_dict(block: Block) -> Dict[str, Any]:
    return block.to_dict()  # type: ignore[union-attr]


def block_from_dict(data: Dict[str, Any]) -> Block:
    kind = str(data.get("type", BlockType.UNKNOWN.value) or BlockType.UNKNOWN.value)
    mapping = {
        BlockType.HEADING.value: HeadingBlock.from_dict,
        BlockType.PARAGRAPH.value: ParagraphBlock.from_dict,
        BlockType.PLAIN_TEXT.value: PlainTextBlock.from_dict,
        BlockType.CODE.value: CodeBlock.from_dict,
        BlockType.TABLE.value: TableBlock.from_dict,
        BlockType.LIST.value: ListBlock.from_dict,
        BlockType.QUOTE.value: QuoteBlock.from_dict,
        BlockType.IMAGE.value: ImageBlock.from_dict,
        BlockType.HORIZONTAL_RULE.value: HorizontalRuleBlock.from_dict,
        BlockType.CALLOUT.value: CalloutBlock.from_dict,
        BlockType.THINK.value: ThinkBlock.from_dict,
        BlockType.TOOL_CALL.value: ToolCallBlock.from_dict,
        BlockType.JSON.value: JsonBlock.from_dict,
        BlockType.MERMAID.value: MermaidBlock.from_dict,
        BlockType.LATEX.value: LatexBlock.from_dict,
        BlockType.EMBEDDED_OBJECT.value: EmbeddedObjectBlock.from_dict,
        BlockType.UNKNOWN.value: UnknownBlock.from_dict,
    }
    factory = mapping.get(kind, UnknownBlock.from_dict)
    return factory(data)


def span_from_map(token_map: Optional[List[int]]) -> Optional[SourceSpan]:
    if not token_map or len(token_map) < 2:
        return None
    return SourceSpan(start_line=int(token_map[0]), end_line=int(token_map[1]))
