"""Markdown Parser — 基于 markdown-it-py 的 token → AST 转换。"""

from __future__ import annotations

import uuid
from typing import Callable, List, Optional, Sequence

from markdown_it import MarkdownIt
from markdown_it.token import Token

from app.common.rich_document.ast import (
    Attachments,
    Block,
    BoldNode,
    CodeBlock,
    CodeBlockMetadata,
    CodeNode,
    DocumentAST,
    DocumentMetadata,
    HeadingBlock,
    HorizontalRuleBlock,
    ImageAttachment,
    ImageBlock,
    InlineNode,
    ItalicNode,
    LineBreakNode,
    LinkNode,
    ListBlock,
    ListItem,
    ParagraphBlock,
    QuoteBlock,
    SourceInfo,
    SourceSpan,
    TableBlock,
    TextNode,
    UnknownBlock,
    span_from_map,
)
from app.common.rich_document.parser.base import RichParser
from app.common.rich_document.parser.special_blocks import promote_fence
from app.common.rich_document.preprocess import PreprocessResult
from app.common.rich_document.types import InputFormat, PARSER_VERSION


class _TokenCursor:
    def __init__(
        self,
        tokens: Sequence[Token],
        attachments: Attachments,
        *,
        parse_nested: Optional[Callable[[str], List[Block]]] = None,
    ) -> None:
        self.tokens = list(tokens)
        self.i = 0
        self.attachments = attachments
        self._parse_nested = parse_nested

    def peek(self) -> Optional[Token]:
        if self.i >= len(self.tokens):
            return None
        return self.tokens[self.i]

    def advance(self) -> Optional[Token]:
        tok = self.peek()
        if tok is not None:
            self.i += 1
        return tok

    def parse_blocks(self, *, stop_types: Optional[set[str]] = None) -> List[Block]:
        blocks: List[Block] = []
        stop = stop_types or set()
        while self.i < len(self.tokens):
            tok = self.peek()
            if tok is None:
                break
            if tok.type in stop:
                break
            block = self._parse_block()
            if block is not None:
                blocks.append(block)
        return blocks

    def _parse_block(self) -> Optional[Block]:
        tok = self.peek()
        if tok is None:
            return None
        if tok.type == "heading_open":
            return self._parse_heading()
        if tok.type == "paragraph_open":
            return self._parse_paragraph()
        if tok.type in ("fence", "code_block"):
            return self._parse_code()
        if tok.type == "bullet_list_open":
            return self._parse_list(ordered=False)
        if tok.type == "ordered_list_open":
            return self._parse_list(ordered=True)
        if tok.type == "blockquote_open":
            return self._parse_quote()
        if tok.type == "hr":
            self.advance()
            return HorizontalRuleBlock(span=span_from_map(tok.map))
        if tok.type == "table_open":
            return self._parse_table()
        if tok.type == "html_block":
            raw = str(tok.content or "")
            self.advance()
            return UnknownBlock(raw=raw, reason="html_block", span=span_from_map(tok.map))
        self.advance()
        return UnknownBlock(raw=str(tok.content or tok.type), reason=f"unsupported_token:{tok.type}")

    def _parse_heading(self) -> HeadingBlock:
        open_tok = self.advance()
        inline_tok = self.advance()
        self.advance()  # heading_close
        level = 1
        if open_tok and open_tok.tag.startswith("h") and open_tok.tag[1:].isdigit():
            level = int(open_tok.tag[1:])
        inlines = parse_inline_tokens(inline_tok.children if inline_tok else [])
        return HeadingBlock(level=level, inlines=inlines, span=span_from_map(open_tok.map if open_tok else None))

    def _parse_paragraph(self) -> Block:
        open_tok = self.advance()
        inline_tok = self.advance()
        self.advance()  # paragraph_close
        children = inline_tok.children if inline_tok else []
        if len(children) == 1 and children[0].type == "image":
            return self._image_from_token(children[0], span=span_from_map(open_tok.map if open_tok else None))
        inlines = parse_inline_tokens(children)
        return ParagraphBlock(inlines=inlines, span=span_from_map(open_tok.map if open_tok else None))

    def _parse_code(self) -> Block:
        tok = self.advance()
        language = str(tok.info or "").strip().split()[0] if tok.info else ""
        content = str(tok.content or "")
        meta = CodeBlockMetadata(source_line_start=(tok.map[0] + 1) if tok.map else 0)
        span = span_from_map(tok.map)
        return promote_fence(
            language,
            content,
            meta,
            span,
            parse_nested=self._parse_nested,
        )

    def _parse_list(self, *, ordered: bool) -> ListBlock:
        open_tok = self.advance()
        items: List[ListItem] = []
        while self.peek() and self.peek().type == "list_item_open":
            self.advance()  # list_item_open
            item = self._parse_list_item()
            items.append(item)
            if self.peek() and self.peek().type == "list_item_close":
                self.advance()
        if self.peek() and self.peek().type in ("bullet_list_close", "ordered_list_close"):
            self.advance()
        return ListBlock(ordered=ordered, items=items, span=span_from_map(open_tok.map if open_tok else None))

    def _parse_list_item(self) -> ListItem:
        inlines: List[InlineNode] = []
        children: List[ListItem] = []
        while self.i < len(self.tokens):
            tok = self.peek()
            if tok is None or tok.type == "list_item_close":
                break
            if tok.type == "paragraph_open":
                p_open = self.advance()
                inline_tok = self.advance()
                self.advance()
                inlines = parse_inline_tokens(inline_tok.children if inline_tok else [])
                _ = p_open
            elif tok.type in ("bullet_list_open", "ordered_list_open"):
                nested = self._parse_list(ordered=(tok.type == "ordered_list_open"))
                if nested.items:
                    children.extend(nested.items)
            else:
                block = self._parse_block()
                if isinstance(block, ParagraphBlock):
                    inlines = list(block.inlines)
                else:
                    break
        return ListItem(inlines=inlines, children=children)

    def _parse_quote(self) -> QuoteBlock:
        open_tok = self.advance()
        children = self.parse_blocks(stop_types={"blockquote_close"})
        if self.peek() and self.peek().type == "blockquote_close":
            self.advance()
        return QuoteBlock(children=children, span=span_from_map(open_tok.map if open_tok else None))

    def _parse_table(self) -> TableBlock:
        open_tok = self.advance()
        headers: List[List[InlineNode]] = []
        rows: List[List[List[InlineNode]]] = []
        alignments: List[Optional[str]] = []

        if self.peek() and self.peek().type == "thead_open":
            self.advance()
            if self.peek() and self.peek().type == "tr_open":
                self.advance()
                while self.peek() and self.peek().type == "th_open":
                    self.advance()
                    inline_tok = self.advance()
                    self.advance()
                    headers.append(parse_inline_tokens(inline_tok.children if inline_tok else []))
                if self.peek() and self.peek().type == "tr_close":
                    self.advance()
            if self.peek() and self.peek().type == "thead_close":
                self.advance()

        if self.peek() and self.peek().type == "tbody_open":
            self.advance()
            while self.peek() and self.peek().type == "tr_open":
                self.advance()
                row: List[List[InlineNode]] = []
                while self.peek() and self.peek().type == "td_open":
                    self.advance()
                    inline_tok = self.advance()
                    self.advance()
                    row.append(parse_inline_tokens(inline_tok.children if inline_tok else []))
                rows.append(row)
                if self.peek() and self.peek().type == "tr_close":
                    self.advance()
            if self.peek() and self.peek().type == "tbody_close":
                self.advance()

        if self.peek() and self.peek().type == "table_close":
            self.advance()

        if open_tok and isinstance(open_tok.attrs, dict):
            raw_align = open_tok.attrs.get("align") or open_tok.attrs.get("style")
            if isinstance(raw_align, list):
                alignments = [str(x) if x else None for x in raw_align]
            elif isinstance(raw_align, str):
                alignments = [raw_align]

        return TableBlock(
            headers=headers,
            rows=rows,
            alignments=alignments,
            span=span_from_map(open_tok.map if open_tok else None),
        )

    def _image_from_token(self, tok: Token, *, span: Optional[SourceSpan]) -> ImageBlock:
        attrs = tok.attrs or {}
        src = str(attrs.get("src", "") or "")
        alt = str(tok.content or attrs.get("alt", "") or "")
        title = str(attrs.get("title", "") or "")
        attachment_id = f"img_{uuid.uuid4().hex[:12]}"
        self.attachments.add_image(
            ImageAttachment(id=attachment_id, src=src, alt=alt, title=title)
        )
        return ImageBlock(attachment_id=attachment_id, alt=alt, title=title, span=span)


def parse_inline_tokens(tokens: Optional[Sequence[Token]]) -> List[InlineNode]:
    if not tokens:
        return []
    return _merge_inline_formatting(tokens)


def _merge_inline_formatting(tokens: Sequence[Token]) -> List[InlineNode]:
    """第二遍扫描，处理 strong/em/link 嵌套。"""
    out: List[InlineNode] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.type == "text":
            out.append(TextNode(text=str(tok.content or "")))
            i += 1
            continue
        if tok.type == "code_inline":
            out.append(CodeNode(text=str(tok.content or "")))
            i += 1
            continue
        if tok.type in ("softbreak", "hardbreak"):
            out.append(LineBreakNode())
            i += 1
            continue
        if tok.type == "strong_open":
            inner, i = _collect_until(tokens, i + 1, "strong_close")
            out.append(BoldNode(children=parse_inline_tokens(inner)))
            i += 1
            continue
        if tok.type == "em_open":
            inner, i = _collect_until(tokens, i + 1, "em_close")
            out.append(ItalicNode(children=parse_inline_tokens(inner)))
            i += 1
            continue
        if tok.type == "link_open":
            href = ""
            if isinstance(tok.attrs, dict):
                href = str(tok.attrs.get("href", "") or "")
            inner, i = _collect_until(tokens, i + 1, "link_close")
            children = parse_inline_tokens(inner)
            text = "".join(
                c.text for c in children if isinstance(c, TextNode)
            ) or href
            out.append(LinkNode(text=text, href=href))
            i += 1
            continue
        if tok.content:
            out.append(TextNode(text=str(tok.content)))
        i += 1
    return out


def _collect_until(tokens: Sequence[Token], start: int, close_type: str) -> tuple[List[Token], int]:
    depth = 1
    open_type = close_type.replace("_close", "_open")
    inner: List[Token] = []
    i = start
    while i < len(tokens):
        tok = tokens[i]
        if tok.type == open_type:
            depth += 1
        elif tok.type == close_type:
            depth -= 1
            if depth == 0:
                return inner, i
        if depth > 0:
            inner.append(tok)
        i += 1
    return inner, i


class MarkdownParser(RichParser):
    def __init__(self) -> None:
        self._md = MarkdownIt("commonmark", {"breaks": False, "html": True})
        self._md.enable(["table", "strikethrough"])

    def _parse_nested_blocks(self, text: str, attachments: Attachments) -> List[Block]:
        tokens = self._md.parse(text)
        cursor = _TokenCursor(tokens, attachments, parse_nested=None)
        return cursor.parse_blocks()

    def parse(self, text: str, *, preprocess: PreprocessResult) -> DocumentAST:
        attachments = Attachments()
        parse_nested = lambda t: self._parse_nested_blocks(t, attachments)
        tokens = self._md.parse(text)
        cursor = _TokenCursor(tokens, attachments, parse_nested=parse_nested)
        blocks = cursor.parse_blocks()
        if not blocks and text.strip():
            blocks = [ParagraphBlock(inlines=[TextNode(text=text)])]
        metadata = DocumentMetadata(
            parser_version=PARSER_VERSION,
            warnings=list(preprocess.warnings),
            content_kind="markdown",
        )
        source = SourceInfo(
            raw_input=text,
            input_format=InputFormat.MARKDOWN.value,
            preprocess_version=preprocess.preprocess_version,
        )
        return DocumentAST(
            metadata=metadata,
            attachments=attachments,
            blocks=blocks,
            source=source,
        )
