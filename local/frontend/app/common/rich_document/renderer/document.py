"""Document Renderer — 可编辑 HTML，供 KnowledgeContentEdit 加载。"""

from __future__ import annotations

from html import escape
from typing import List, Optional

from app.common.rich_document.ast import (
    Attachments,
    Block,
    CalloutBlock,
    CodeBlock,
    DocumentAST,
    HeadingBlock,
    HorizontalRuleBlock,
    ImageBlock,
    JsonBlock,
    LatexBlock,
    ListBlock,
    ListItem,
    MermaidBlock,
    ParagraphBlock,
    PlainTextBlock,
    QuoteBlock,
    TableBlock,
    ThinkBlock,
    ToolCallBlock,
    UnknownBlock,
)
from app.common.rich_document.renderer.base import callout_border_color, lookup_image_src, render_inlines, render_tag
from app.common.rich_document.types import CalloutKind
from app.common.rich_document.themes.base import ThemeTokens
from app.common.rich_document.themes.document_dark import DOCUMENT_DARK


class DocumentRenderer:
    def __init__(self, theme: Optional[ThemeTokens] = None) -> None:
        self.theme = theme or DOCUMENT_DARK

    def render(self, ast: DocumentAST) -> str:
        if not ast.blocks:
            return ""
        style = ast.style
        theme = self.theme
        base_style = (
            f"font-family:{style.default_font or theme.font_family};"
            f"font-size:{style.default_font_size or theme.font_size}px;"
            f"color:{style.default_color or theme.text};"
            f"line-height:{style.line_height or theme.line_height};"
        )
        inner: List[str] = []
        for block in ast.blocks:
            inner.append(self._render_block(block, ast.attachments, theme, style.paragraph_margin))
        body = "".join(inner)
        return f'<div class="rd-document" style="{base_style}">{body}</div>'

    def _render_block(
        self,
        block: Block,
        attachments: Attachments,
        theme: ThemeTokens,
        paragraph_margin: int,
    ) -> str:
        pm = paragraph_margin or theme.paragraph_margin
        if isinstance(block, HeadingBlock):
            sizes = {1: 22, 2: 20, 3: 18, 4: 16, 5: 15, 6: 14}
            size = sizes.get(block.level, 15)
            inner = render_inlines(block.inlines, theme)
            return render_tag(
                f"h{block.level}",
                inner,
                class_name="rd-heading",
                styles={
                    "margin": f"{pm + 6}px 0 {pm}px",
                    "font-size": f"{size}px",
                    "font-weight": "700",
                    "color": theme.text,
                },
            )
        if isinstance(block, ParagraphBlock):
            inner = render_inlines(block.inlines, theme)
            if not inner:
                inner = "<br/>"
            return render_tag(
                "p",
                inner,
                class_name="rd-paragraph",
                styles={"margin": f"{pm}px 0", "line-height": str(theme.line_height), "color": theme.text},
            )
        if isinstance(block, PlainTextBlock):
            text = block.text if block.preserve_whitespace else block.text.strip()
            return render_tag(
                "pre",
                escape(text),
                class_name="rd-plain",
                attrs={"data-preserve-whitespace": "true"},
                styles={
                    "margin": f"{pm}px 0",
                    "white-space": "pre-wrap",
                    "word-break": "break-word",
                    "font-family": theme.font_mono,
                    "font-size": f"{theme.font_size}px",
                    "color": theme.text,
                    "background": "transparent",
                    "border": "none",
                    "padding": "0",
                },
            )
        if isinstance(block, CodeBlock):
            return self._render_code(block, theme, pm)
        if isinstance(block, TableBlock):
            return self._render_table(block, theme, pm)
        if isinstance(block, ListBlock):
            return self._render_list(block, theme, pm)
        if isinstance(block, QuoteBlock):
            inner = "".join(
                self._render_block(child, attachments, theme, pm) for child in block.children
            )
            return render_tag(
                "blockquote",
                inner,
                class_name="rd-quote",
                styles={
                    "margin": f"{pm}px 0",
                    "padding": "8px 12px",
                    "border-left": f"3px solid {theme.quote_border}",
                    "background": theme.quote_bg,
                    "color": theme.text,
                },
            )
        if isinstance(block, ImageBlock):
            src = lookup_image_src(attachments, block.attachment_id)
            alt = escape(block.alt or "")
            return render_tag(
                "p",
                f'<img class="rd-image" src="{escape(src, quote=True)}" alt="{alt}" />',
                class_name="rd-image-wrap",
                styles={"margin": f"{pm}px 0"},
            )
        if isinstance(block, HorizontalRuleBlock):
            return (
                f'<hr class="rd-hr" style="margin:{pm + 4}px 0;border:none;'
                f'border-top:1px solid {theme.hr_color};"/>'
            )
        if isinstance(block, CalloutBlock):
            inner = "".join(
                self._render_block(child, attachments, theme, pm) for child in block.children
            )
            border = callout_border_color(theme, block.kind)
            labels = {
                CalloutKind.NOTE: "Note",
                CalloutKind.TIP: "Tip",
                CalloutKind.WARNING: "Warning",
                CalloutKind.IMPORTANT: "Important",
            }
            label = labels.get(block.kind, "Note")
            title = render_tag(
                "div",
                escape(label),
                class_name="rd-callout-title",
                styles={"font-weight": "700", "margin-bottom": "6px", "color": border},
            )
            return render_tag(
                "div",
                title + inner,
                class_name=f"rd-callout rd-callout-{block.kind.value}",
                styles={
                    "margin": f"{pm}px 0",
                    "padding": "10px 12px",
                    "border-left": f"3px solid {border}",
                    "background": theme.quote_bg,
                    "color": theme.text,
                },
                attrs={"data-callout": block.kind.value},
            )
        if isinstance(block, ThinkBlock):
            return render_tag(
                "pre",
                escape(block.content),
                class_name="rd-think",
                attrs={"data-collapsed": "true" if block.collapsed_default else "false"},
                styles={
                    "margin": f"{pm}px 0",
                    "padding": "10px 12px",
                    "background": theme.code_bg,
                    "border": f"1px solid {theme.code_border}",
                    "border-radius": "6px",
                    "white-space": "pre-wrap",
                    "color": theme.muted,
                    "font-family": theme.font_mono,
                },
            )
        if isinstance(block, ToolCallBlock):
            body = escape(block.args_json or block.result or "")
            return render_tag(
                "pre",
                body,
                class_name="rd-tool",
                attrs={"data-tool": block.name or "tool"},
                styles={
                    "margin": f"{pm}px 0",
                    "padding": "10px 12px",
                    "background": theme.code_bg,
                    "border": f"1px solid {theme.code_border}",
                    "border-radius": "6px",
                    "white-space": "pre-wrap",
                    "font-family": theme.font_mono,
                    "color": theme.code_text,
                },
            )
        if isinstance(block, JsonBlock):
            return render_tag(
                "pre",
                escape(block.raw),
                class_name="rd-json",
                styles={
                    "margin": f"{pm}px 0",
                    "padding": "10px 12px",
                    "background": theme.code_bg,
                    "border": f"1px solid {theme.code_border}",
                    "border-radius": "6px",
                    "white-space": "pre-wrap",
                    "font-family": theme.font_mono,
                    "color": theme.code_text,
                },
            )
        if isinstance(block, MermaidBlock):
            return render_tag(
                "pre",
                escape(block.diagram),
                class_name="rd-mermaid",
                attrs={"data-language": "mermaid"},
                styles={
                    "margin": f"{pm}px 0",
                    "padding": "10px 12px",
                    "background": theme.code_bg,
                    "border": f"1px solid {theme.code_border}",
                    "border-radius": "6px",
                    "white-space": "pre-wrap",
                    "font-family": theme.font_mono,
                    "color": theme.code_text,
                },
            )
        if isinstance(block, LatexBlock):
            return render_tag(
                "pre",
                escape(block.content),
                class_name="rd-latex",
                styles={
                    "margin": f"{pm}px 0",
                    "padding": "10px 12px",
                    "background": theme.code_bg,
                    "white-space": "pre-wrap",
                    "font-family": theme.font_mono,
                },
            )
        if isinstance(block, UnknownBlock):
            raw = escape(block.raw or block.reason or "")
            return render_tag(
                "pre",
                raw,
                class_name="rd-unknown",
                styles={"margin": f"{pm}px 0", "color": theme.muted, "white-space": "pre-wrap"},
            )
        return ""

    def _render_code(self, block: CodeBlock, theme: ThemeTokens, pm: int) -> str:
        lang = (block.language or "code").strip() or "code"
        # Qt 文本框几乎不画 div 的边框，表格和等宽字才能把代码和正文分开。
        return (
            f'<table class="rd-code" data-language="{escape(lang)}" width="100%" '
            f'cellspacing="0" cellpadding="0" '
            f'style="margin:{pm}px 0; background-color:{theme.code_bg};">'
            f'<tr><td style="background-color:{theme.code_header_bg}; color:{theme.muted}; '
            f'padding:6px 10px; font-family:{theme.font_family};">{escape(lang)}</td></tr>'
            f'<tr><td style="border:1px solid {theme.code_border}; '
            f"background-color:{theme.code_bg}; color:{theme.code_text}; "
            f"font-family:Consolas; font-size:16px; padding:10px 12px;\">"
            f"{_qt_code_lines(block.content)}</td></tr></table>"
        )

    def _render_table(self, block: TableBlock, theme: ThemeTokens, pm: int) -> str:
        head_cells = []
        for col_idx, col in enumerate(block.headers):
            align = (block.alignments[col_idx] if col_idx < len(block.alignments) else None) or "left"
            head_cells.append(
                render_tag(
                    "th",
                    render_inlines(col, theme),
                    class_name="rd-th",
                    styles={
                        "border": f"1px solid {theme.table_border}",
                        "padding": "6px 10px",
                        "background": theme.table_header_bg,
                        "color": theme.text,
                        "text-align": align,
                    },
                )
            )
        rows_html: List[str] = []
        for row in block.rows:
            cells = []
            for col_idx, col in enumerate(row):
                align = (block.alignments[col_idx] if col_idx < len(block.alignments) else None) or "left"
                cells.append(
                    render_tag(
                        "td",
                        render_inlines(col, theme),
                        class_name="rd-td",
                        styles={
                            "border": f"1px solid {theme.table_border}",
                            "padding": "6px 10px",
                            "background": theme.table_cell_bg,
                            "color": theme.text,
                            "text-align": align,
                        },
                    )
                )
            rows_html.append(render_tag("tr", "".join(cells), class_name="rd-tr"))
        table_inner = render_tag("thead", render_tag("tr", "".join(head_cells)), class_name="rd-thead") + render_tag(
            "tbody", "".join(rows_html), class_name="rd-tbody"
        )
        return render_tag(
            "table",
            table_inner,
            class_name="rd-table",
            styles={
                "margin": f"{pm}px 0",
                "border-collapse": "collapse",
                "width": "100%",
            },
        )

    def _render_list(self, block: ListBlock, theme: ThemeTokens, pm: int) -> str:
        tag = "ol" if block.ordered else "ul"
        items = "".join(self._render_list_item(item, theme) for item in block.items)
        return render_tag(
            tag,
            items,
            class_name="rd-list",
            styles={
                "margin": f"{pm}px 0 {pm}px 20px",
                "color": theme.text,
                "line-height": str(theme.line_height),
            },
        )

    def _render_list_item(self, item: ListItem, theme: ThemeTokens) -> str:
        inner = render_inlines(item.inlines, theme)
        if item.children:
            nested = "".join(
                render_tag("li", render_inlines(ch.inlines, theme), class_name="rd-li")
                for ch in item.children
            )
            inner = inner + render_tag("ul", nested, class_name="rd-list-nested")
        return render_tag("li", inner or "<br/>", class_name="rd-li")


def _qt_code_lines(content: str) -> str:
    lines = []
    for raw in str(content or "").split("\n"):
        expanded = raw.replace("\t", "    ")
        lead = len(expanded) - len(expanded.lstrip(" "))
        lines.append("&nbsp;" * lead + escape(expanded[lead:]))
    return "<br>".join(lines) if lines else "<br>"
