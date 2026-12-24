"""Message Renderer — 聊天区只读 HTML。"""

from __future__ import annotations

from html import escape
from typing import Optional

from app.common.rich_document.ast import (
    Attachments,
    Block,
    CalloutBlock,
    CodeBlock,
    DocumentAST,
    JsonBlock,
    LatexBlock,
    MermaidBlock,
    ThinkBlock,
    ToolCallBlock,
)
from app.common.rich_document.renderer.base import callout_border_color, render_tag
from app.common.rich_document.renderer.document import DocumentRenderer
from app.common.rich_document.themes.base import ThemeTokens
from app.common.rich_document.themes.chat_dark import CHAT_DARK
from app.common.rich_document.types import CalloutKind


class MessageRenderer(DocumentRenderer):
    def __init__(self, theme: Optional[ThemeTokens] = None) -> None:
        super().__init__(theme=theme or CHAT_DARK)

    def render(self, ast: DocumentAST) -> str:
        if not ast.blocks:
            return ""
        theme = self.theme
        style = ast.style
        base_style = (
            f"font-family:{style.default_font or theme.font_family};"
            f"font-size:{theme.font_size}px;"
            f"color:{theme.text};"
            f"line-height:{theme.line_height};"
        )
        inner = "".join(
            self._render_block(block, ast.attachments, theme, theme.paragraph_margin)
            for block in ast.blocks
        )
        return f'<div class="rd-message" style="{base_style}">{inner}</div>'

    def _render_block(
        self,
        block: Block,
        attachments: Attachments,
        theme: ThemeTokens,
        paragraph_margin: int,
    ) -> str:
        pm = paragraph_margin or theme.paragraph_margin
        if isinstance(block, ThinkBlock):
            return self._render_collapsible(
                title="思考过程",
                body=escape(block.content),
                theme=theme,
                pm=pm,
                class_name="rd-think",
                open_by_default=not block.collapsed_default,
            )
        if isinstance(block, ToolCallBlock):
            title = f"工具调用：{block.name or 'tool'}"
            parts = []
            if block.args_json:
                parts.append(f"参数：\n{block.args_json}")
            if block.result:
                parts.append(f"结果：\n{block.result}")
            body = escape("\n\n".join(parts) if parts else block.args_json)
            return self._render_collapsible(
                title=title,
                body=body,
                theme=theme,
                pm=pm,
                class_name="rd-tool",
            )
        if isinstance(block, JsonBlock):
            return self._render_collapsible(
                title="JSON",
                body=escape(block.raw),
                theme=theme,
                pm=pm,
                class_name="rd-json",
            )
        if isinstance(block, MermaidBlock):
            return self._render_collapsible(
                title="Mermaid 图表",
                body=escape(block.diagram),
                theme=theme,
                pm=pm,
                class_name="rd-mermaid",
            )
        if isinstance(block, LatexBlock):
            return self._render_collapsible(
                title="LaTeX",
                body=escape(block.content),
                theme=theme,
                pm=pm,
                class_name="rd-latex",
            )
        if isinstance(block, CalloutBlock):
            border = callout_border_color(theme, block.kind)
            labels = {
                CalloutKind.NOTE: "Note",
                CalloutKind.TIP: "Tip",
                CalloutKind.WARNING: "Warning",
                CalloutKind.IMPORTANT: "Important",
            }
            inner = "".join(
                self._render_block(child, attachments, theme, pm) for child in block.children
            )
            return render_tag(
                "div",
                render_tag(
                    "div",
                    escape(labels.get(block.kind, "Note")),
                    class_name="rd-callout-title",
                    styles={"font-weight": "700", "margin-bottom": "6px", "color": border},
                )
                + inner,
                class_name=f"rd-callout rd-callout-{block.kind.value}",
                styles={
                    "margin": f"{pm}px 0",
                    "padding": "8px 10px",
                    "border-left": f"3px solid {border}",
                    "background": theme.quote_bg,
                },
                attrs={"data-callout": block.kind.value},
            )
        return super()._render_block(block, attachments, theme, pm)

    def _render_code(self, block: CodeBlock, theme: ThemeTokens, pm: int) -> str:
        lang = (block.language or "").strip().lower()
        if lang == "think":
            return self._render_collapsible(
                title="思考过程",
                body=escape(block.content),
                theme=theme,
                pm=pm,
                class_name="rd-think",
            )
        if lang == "tool":
            return self._render_collapsible(
                title="工具调用",
                body=escape(block.content),
                theme=theme,
                pm=pm,
                class_name="rd-tool",
            )
        if lang == "json":
            return self._render_collapsible(
                title="JSON",
                body=escape(block.content),
                theme=theme,
                pm=pm,
                class_name="rd-json",
            )
        if lang == "mermaid":
            return self._render_collapsible(
                title="Mermaid 图表",
                body=escape(block.content),
                theme=theme,
                pm=pm,
                class_name="rd-mermaid",
            )
        return super()._render_code(block, theme, pm)

    def _render_collapsible(
        self,
        *,
        title: str,
        body: str,
        theme: ThemeTokens,
        pm: int,
        class_name: str,
        open_by_default: bool = False,
    ) -> str:
        summary = render_tag(
            "summary",
            escape(title),
            class_name=f"{class_name}-summary",
            styles={"cursor": "pointer", "color": theme.muted, "font-weight": "700"},
        )
        content = render_tag(
            "div",
            body,
            class_name=f"{class_name}-body",
            styles={
                "margin-top": "6px",
                "white-space": "pre-wrap",
                "font-family": theme.font_mono,
                "font-size": "12px",
                "color": theme.code_text,
            },
        )
        open_attr = ' open="open"' if open_by_default else ""
        return (
            f'<details class="{class_name}" style="margin:{pm}px 0;padding:8px 10px;'
            f"background:{theme.code_bg};border:1px solid {theme.code_border};border-radius:8px;\""
            f"{open_attr}>{summary}{content}</details>"
        )
