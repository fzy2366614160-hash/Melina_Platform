"""Renderer 公共工具 — 语义 HTML + Theme 注入。"""

from __future__ import annotations

from html import escape
from typing import Dict, List, Optional

from app.common.rich_document.ast import (
    Attachments,
    BoldNode,
    CodeNode,
    InlineNode,
    ItalicNode,
    LineBreakNode,
    LinkNode,
    TextNode,
)
from app.common.rich_document.themes.base import ThemeTokens
from app.common.rich_document.types import CalloutKind


def callout_border_color(theme: ThemeTokens, kind: CalloutKind) -> str:
    mapping = {
        CalloutKind.NOTE: theme.callout_note,
        CalloutKind.TIP: theme.callout_tip,
        CalloutKind.WARNING: theme.callout_warning,
        CalloutKind.IMPORTANT: theme.callout_important,
    }
    return mapping.get(kind, theme.callout_note)


def render_tag(
    tag: str,
    content: str,
    *,
    class_name: str = "",
    theme: Optional[ThemeTokens] = None,
    styles: Optional[Dict[str, str]] = None,
    attrs: Optional[Dict[str, str]] = None,
) -> str:
    style_map = dict(styles or {})
    if theme is not None and "color" not in style_map and tag in ("p", "span", "div", "li", "td", "th"):
        if tag != "div" or class_name.startswith("rd-"):
            pass
    style_parts = [f"{k}:{v}" for k, v in style_map.items() if v]
    attr_parts: List[str] = []
    if class_name:
        attr_parts.append(f'class="{escape(class_name, quote=True)}"')
    if style_parts:
        attr_parts.append(f'style="{";".join(style_parts)}"')
    for key, val in (attrs or {}).items():
        if val is not None:
            attr_parts.append(f'{key}="{escape(str(val), quote=True)}"')
    attrs_str = (" " + " ".join(attr_parts)) if attr_parts else ""
    return f"<{tag}{attrs_str}>{content}</{tag}>"


def render_inlines(nodes: List[InlineNode], theme: ThemeTokens) -> str:
    parts: List[str] = []
    for node in nodes:
        parts.append(_render_inline(node, theme))
    return "".join(parts)


def _render_inline(node: InlineNode, theme: ThemeTokens) -> str:
    if isinstance(node, TextNode):
        return escape(node.text)
    if isinstance(node, CodeNode):
        return render_tag(
            "code",
            escape(node.text),
            class_name="rd-inline-code",
            styles={
                "background": theme.inline_code_bg,
                "padding": "1px 5px",
                "border-radius": "4px",
                "font-family": theme.font_mono,
                "font-size": "0.92em",
            },
        )
    if isinstance(node, BoldNode):
        inner = render_inlines(node.children, theme)
        return render_tag("strong", inner, class_name="rd-bold")
    if isinstance(node, ItalicNode):
        inner = render_inlines(node.children, theme)
        return render_tag("em", inner, class_name="rd-italic")
    if isinstance(node, LinkNode):
        label = escape(node.text or node.href)
        return render_tag(
            "a",
            label,
            class_name="rd-link",
            styles={"color": theme.link, "text-decoration": "none"},
            attrs={"href": node.href or "#"},
        )
    if isinstance(node, LineBreakNode):
        return "<br/>"
    return ""


def lookup_image_src(attachments: Attachments, attachment_id: str) -> str:
    for img in attachments.images:
        if img.id == attachment_id:
            return img.src
    return ""
