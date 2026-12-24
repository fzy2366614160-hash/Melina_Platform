"""Fence / 特殊块提升 — 将 code fence 升级为专用 AST Block。"""

from __future__ import annotations

import json
import re
from typing import Callable, List, Optional

from app.common.rich_document.ast import (
    Block,
    CalloutBlock,
    CodeBlock,
    CodeBlockMetadata,
    JsonBlock,
    LatexBlock,
    MermaidBlock,
    PlainTextBlock,
    SourceSpan,
    ThinkBlock,
    ToolCallBlock,
)
from app.common.rich_document.types import CalloutKind, CodeKind


def code_kind_for_language(language: str) -> CodeKind:
    lang = (language or "").strip().lower().split("-")[0]
    mapping = {
        "json": CodeKind.JSON,
        "sql": CodeKind.SQL,
        "shell": CodeKind.SHELL,
        "bash": CodeKind.SHELL,
        "sh": CodeKind.SHELL,
        "mermaid": CodeKind.MERMAID,
        "plain": CodeKind.PLAIN,
        "text": CodeKind.PLAIN,
    }
    return mapping.get(lang, CodeKind.CODE)


_CALLOUT_KINDS = {
    "note": CalloutKind.NOTE,
    "tip": CalloutKind.TIP,
    "warning": CalloutKind.WARNING,
    "important": CalloutKind.IMPORTANT,
    "caution": CalloutKind.WARNING,
}


def promote_fence(
    language: str,
    content: str,
    metadata: CodeBlockMetadata,
    span: Optional[SourceSpan],
    *,
    parse_nested: Optional[Callable[[str], List[Block]]] = None,
) -> Block:
    lang = (language or "").strip().lower()
    body = _strip_trailing_newline(content)

    if lang == "think":
        return ThinkBlock(content=body, collapsed_default=True, span=span)

    if lang == "tool":
        return parse_tool_content(body, span=span)

    if lang == "json":
        return parse_json_content(body, span=span)

    if lang == "mermaid":
        return MermaidBlock(diagram=body, span=span)

    if lang in ("latex", "tex"):
        return LatexBlock(content=body, display_mode=True, span=span)

    if lang.startswith("callout-"):
        kind_key = lang.split("-", 1)[1] if "-" in lang else "note"
        return parse_callout(kind_key, body, span=span, parse_nested=parse_nested)

    return CodeBlock(
        language=language,
        content=body,
        metadata=metadata,
        kind=code_kind_for_language(language),
        span=span,
    )


def parse_json_content(content: str, *, span: Optional[SourceSpan] = None) -> JsonBlock:
    raw = content.strip()
    parsed: Optional[dict] = None
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            parsed = obj
        raw = json.dumps(obj, ensure_ascii=False, indent=2)
    except json.JSONDecodeError:
        pass
    return JsonBlock(raw=raw, parsed=parsed, span=span)


def parse_tool_content(content: str, *, span: Optional[SourceSpan] = None) -> ToolCallBlock:
    raw = content.strip()
    name = ""
    args_json = raw
    result = ""
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            name = str(
                data.get("name")
                or data.get("tool")
                or data.get("function")
                or data.get("tool_name")
                or ""
            )
            args = data.get("arguments") or data.get("args") or data.get("parameters")
            if args is not None:
                args_json = json.dumps(args, ensure_ascii=False, indent=2)
            if data.get("result") is not None:
                result = json.dumps(data.get("result"), ensure_ascii=False, indent=2)
            elif data.get("output") is not None:
                result = str(data.get("output"))
    except json.JSONDecodeError:
        xml_name = re.search(r"<name>\s*([^<]+)\s*</name>", raw, re.IGNORECASE)
        if xml_name:
            name = xml_name.group(1).strip()
    return ToolCallBlock(name=name or "tool", args_json=args_json, result=result, span=span)


def parse_callout(
    kind_key: str,
    content: str,
    *,
    span: Optional[SourceSpan] = None,
    parse_nested: Optional[Callable[[str], List[Block]]] = None,
) -> CalloutBlock:
    kind = _CALLOUT_KINDS.get(kind_key.lower(), CalloutKind.NOTE)
    if parse_nested is not None and content.strip():
        children = parse_nested(content)
    else:
        children = [PlainTextBlock(text=content, preserve_whitespace=False)]
    return CalloutBlock(kind=kind, children=children, span=span)


def _strip_trailing_newline(content: str) -> str:
    if content.endswith("\n"):
        return content[:-1]
    return content
