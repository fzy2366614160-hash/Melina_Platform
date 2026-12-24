"""Document Normalize — 语义 / 样式 / KCE 兼容三层。"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import List, Optional

from app.common.rich_document.ast import (
    Block,
    CodeBlock,
    DocumentAST,
    DocumentStyle,
    HeadingBlock,
    ListBlock,
    ListItem,
    ParagraphBlock,
    PlainTextBlock,
    QuoteBlock,
    TableBlock,
    TextNode,
    UnknownBlock,
)


@dataclass
class NormalizeOptions:
    default_font: str = "Microsoft YaHei UI"
    default_font_size: int = 15
    default_color: str = "#e2e8f0"
    line_height: float = 1.6
    paragraph_margin: int = 4
    tab_width: int = 4


class DocumentNormalizer:
    def normalize(self, ast: DocumentAST, options: Optional[NormalizeOptions] = None) -> DocumentAST:
        opts = options or NormalizeOptions()
        blocks = self._semantic_normalize_blocks(list(ast.blocks))
        style = DocumentStyle(
            default_font=opts.default_font,
            default_font_size=opts.default_font_size,
            default_color=opts.default_color,
            line_height=opts.line_height,
            paragraph_margin=opts.paragraph_margin,
            tab_width=opts.tab_width,
        )
        blocks = self._editor_compat(blocks, opts)
        return replace(
            ast,
            style=style,
            blocks=blocks,
        )

    def _semantic_normalize_blocks(self, blocks: List[Block]) -> List[Block]:
        out: List[Block] = []
        for block in blocks:
            normalized = self._semantic_normalize_block(block)
            if normalized is None:
                continue
            if out and self._is_empty_paragraph(out[-1]) and self._is_empty_paragraph(normalized):
                continue
            out.append(normalized)
        return out

    def _semantic_normalize_block(self, block: Block) -> Optional[Block]:
        if isinstance(block, HeadingBlock):
            level = max(1, min(6, int(block.level or 1)))
            return replace(block, level=level, inlines=list(block.inlines))
        if isinstance(block, ParagraphBlock):
            if not block.inlines:
                return ParagraphBlock(inlines=[TextNode(text="")], span=block.span)
            return replace(block, inlines=list(block.inlines))
        if isinstance(block, PlainTextBlock):
            return block
        if isinstance(block, TableBlock):
            return self._normalize_table(block)
        if isinstance(block, ListBlock):
            items = [self._normalize_list_item(x) for x in block.items]
            return replace(block, items=items)
        if isinstance(block, QuoteBlock):
            children = self._semantic_normalize_blocks(list(block.children))
            return replace(block, children=children)
        if isinstance(block, CodeBlock):
            return block
        return block

    def _normalize_table(self, block: TableBlock) -> Block:
        if not block.headers and not block.rows:
            return UnknownBlock(raw="", reason="empty_table")
        headers = block.headers or []
        rows = block.rows or []
        if not headers and rows:
            headers = rows[0]
            rows = rows[1:]
        col_count = len(headers)
        if col_count == 0:
            return UnknownBlock(raw="", reason="invalid_table")
        fixed_rows: List[List] = []
        for row in rows:
            cells = list(row[:col_count])
            while len(cells) < col_count:
                cells.append([TextNode(text="")])
            fixed_rows.append(cells)
        alignments = list(block.alignments[:col_count])
        while len(alignments) < col_count:
            alignments.append(None)
        return replace(block, headers=headers, rows=fixed_rows, alignments=alignments)

    def _normalize_list_item(self, item: ListItem) -> ListItem:
        children = [self._normalize_list_item(x) for x in item.children]
        return replace(item, inlines=list(item.inlines), children=children)

    def _editor_compat(self, blocks: List[Block], opts: NormalizeOptions) -> List[Block]:
        out: List[Block] = []
        for block in blocks:
            if isinstance(block, PlainTextBlock):
                out.append(replace(block, preserve_whitespace=True))
            else:
                out.append(block)
        _ = opts
        return out

    @staticmethod
    def _is_empty_paragraph(block: Block) -> bool:
        if not isinstance(block, ParagraphBlock):
            return False
        text = "".join(
            n.text for n in block.inlines if isinstance(n, TextNode)
        ).strip()
        return not text and len(block.inlines) <= 1
