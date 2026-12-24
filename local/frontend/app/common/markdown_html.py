"""Markdown → HTML 兼容层（委托 RichDocumentEngine）。

保留本模块公开 API，避免业务侧 import 路径变更。
`storage_html_to_plain` 仍在此维护。
"""

from __future__ import annotations

import re
from html import unescape
from typing import Literal

Theme = Literal["chat", "document"]


def markdown_to_html(text: str, *, theme: Theme = "document") -> str:
    from app.common.rich_document.engine import get_engine

    engine = get_engine()
    if theme == "chat":
        return engine.to_message_html(text)
    return engine.to_document_html(text)


def markdown_to_storage_html(text: str) -> str:
    """Agent 写入记录本/知识库时的存储格式。"""
    return markdown_to_html(text, theme="document")


def markdown_to_chat_html(text: str) -> str:
    """聊天区助手消息渲染。"""
    return markdown_to_html(text, theme="chat")


def storage_html_to_plain(raw: str) -> str:
    """从存储 HTML 还原为 Markdown 友好纯文本（保留代码块换行）。"""
    s = str(raw or "")
    if not s.strip():
        return ""
    if "<" not in s or ">" not in s:
        return s.replace("\r\n", "\n").replace("\r", "\n").strip()

    def _pre_repl(m: re.Match[str]) -> str:
        inner = re.sub(r"<[^>]+>", "", m.group(1))
        return "\n```\n" + unescape(inner).strip("\n") + "\n```\n"

    s = re.sub(r"(?is)<pre[^>]*>(.*?)</pre>", _pre_repl, s)
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</p\s*>", "\n", s)
    s = re.sub(r"(?i)</div\s*>", "\n", s)
    s = re.sub(r"(?i)</li\s*>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = unescape(s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()
