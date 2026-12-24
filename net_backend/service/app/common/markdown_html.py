"""Markdown → HTML：GFM 围栏代码块、标题、列表、行内格式。"""

from __future__ import annotations

import re
from html import escape
from typing import List, Literal, Tuple

Theme = Literal["chat", "document"]

_FENCE_OPEN = re.compile(r"^(?P<indent>[ \t]*)(?P<marker>`{3,}|~{3,})(?P<lang>[a-zA-Z0-9_+#.-]*)\s*$")
_INLINE_CODE = re.compile(r"`([^`\n]+?)`")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)")
_HEADER = re.compile(r"^(#{1,6})\s+(.+)$")
_UL_ITEM = re.compile(r"^(\s*)[-*+]\s+(.+)$")
_OL_ITEM = re.compile(r"^(\s*)\d+\.\s+(.+)$")

_KW = {
    "python": {
        "def", "class", "import", "from", "return", "if", "elif", "else", "for", "while",
        "try", "except", "finally", "with", "as", "yield", "lambda", "pass", "break",
        "continue", "raise", "True", "False", "None", "and", "or", "not", "in", "is",
        "async", "await",
    },
    "java": {
        "public", "private", "protected", "class", "interface", "extends", "implements",
        "static", "final", "void", "int", "long", "double", "float", "boolean", "char",
        "byte", "short", "if", "else", "for", "while", "do", "switch", "case", "break",
        "continue", "return", "new", "this", "super", "import", "package", "try", "catch",
        "finally", "throw", "throws", "true", "false", "null",
    },
    "javascript": {
        "const", "let", "var", "function", "return", "if", "else", "for", "while", "do",
        "switch", "case", "break", "continue", "class", "extends", "import", "export",
        "from", "async", "await", "try", "catch", "finally", "throw", "new", "this",
        "true", "false", "null", "undefined", "typeof", "instanceof",
    },
}


def _inline_format(text: str) -> str:
    s = escape(text)
    s = _INLINE_CODE.sub(r'<code style="background:rgba(127,127,127,.15);padding:1px 5px;border-radius:4px;font-family:Consolas,monospace;font-size:0.92em;">\1</code>', s)
    s = _BOLD.sub(r"<strong>\1</strong>", s)
    s = _ITALIC.sub(r"<em>\1</em>", s)
    return s


def _highlight_code(code: str, lang: str) -> str:
    lang_key = lang.lower().split("-")[0].split("+")[0] if lang else ""
    keywords = _KW.get(lang_key, set())
    if not keywords:
        return escape(code)
    parts: List[str] = []
    token_re = re.compile(r'("[^"\\]*(?:\\.[^"\\]*)*"|\'[^\'\\]*(?:\\.[^\'\\]*)*\'|\b\w+\b|\s+|[^\w\s"\'])')
    for tok in token_re.findall(code):
        if tok in keywords:
            parts.append(f'<span style="color:#c678dd;">{escape(tok)}</span>')
        elif tok.startswith(('"', "'")):
            parts.append(f'<span style="color:#98c379;">{escape(tok)}</span>')
        else:
            parts.append(escape(tok))
    return "".join(parts)


def _code_block_html(code: str, lang: str, *, theme: Theme) -> str:
    lang_label = (lang or "code").strip() or "code"
    highlighted = _highlight_code(code.rstrip("\n"), lang_label)
    if theme == "chat":
        return (
            f'<div style="margin:6px 0;border-radius:8px;overflow:hidden;'
            f'border:1px solid #2A3446;background:#0f172a;">'
            f'<div style="display:flex;align-items:center;justify-content:space-between;'
            f'padding:5px 12px;background:#1e293b;border-bottom:1px solid #2A3446;">'
            f'<span style="color:#94A3B8;font-size:12px;font-family:sans-serif;">{escape(lang_label)}</span>'
            f'</div>'
            f'<pre style="margin:0;padding:12px 14px;overflow-x:auto;white-space:pre-wrap;'
            f'word-break:break-word;font-family:Consolas,Monaco,monospace;font-size:13px;'
            f'line-height:1.55;color:#e2e8f0;background:transparent;">{highlighted}</pre>'
            f'</div>'
        )
    return (
        f'<div style="margin:4px 0;border-radius:6px;overflow:hidden;'
        f'border:1px solid #d0d7de;background:#f6f8fa;">'
        f'<div style="padding:4px 10px;background:#eaeef2;font-size:12px;color:#57606a;'
        f'font-family:sans-serif;">{escape(lang_label)}</div>'
        f'<pre style="margin:0;padding:10px 12px;white-space:pre-wrap;word-break:break-word;'
        f'font-family:Consolas,Monaco,monospace;font-size:13px;line-height:1.5;color:#24292f;">'
        f'{highlighted}</pre></div>'
    )


def _split_blocks(text: str) -> List[Tuple[str, str]]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: List[Tuple[str, str]] = []
    i = 0
    buf: List[str] = []

    def flush_text() -> None:
        nonlocal buf
        if buf:
            blocks.append(("text", "\n".join(buf)))
            buf = []

    while i < len(lines):
        m = _FENCE_OPEN.match(lines[i])
        if m:
            flush_text()
            marker = m.group("marker")
            lang = m.group("lang") or ""
            close_pat = re.compile(r"^\s*" + re.escape(marker) + r"\s*$")
            i += 1
            code_lines: List[str] = []
            while i < len(lines):
                if close_pat.match(lines[i]):
                    i += 1
                    break
                code_lines.append(lines[i])
                i += 1
            blocks.append(("code", lang + "\x00" + "\n".join(code_lines)))
            continue
        buf.append(lines[i])
        i += 1
    flush_text()
    return blocks


def _render_text_block(text: str, *, theme: Theme) -> str:
    if not text.strip():
        return ""
    color = "#E2E8F0" if theme == "chat" else "#24292f"
    parts: List[str] = []
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        hm = _HEADER.match(line)
        if hm:
            level = len(hm.group(1))
            size = {1: 20, 2: 18, 3: 16, 4: 15, 5: 14, 6: 13}.get(level, 14)
            parts.append(
                f'<p style="margin:10px 0 6px;font-size:{size}px;font-weight:700;color:{color};">'
                f'{_inline_format(hm.group(2).strip())}</p>'
            )
            i += 1
            continue
        um = _UL_ITEM.match(line)
        om = _OL_ITEM.match(line)
        if um or om:
            items: List[str] = []
            ordered = bool(om)
            while i < len(lines):
                um2 = _UL_ITEM.match(lines[i])
                om2 = _OL_ITEM.match(lines[i])
                if ordered and om2:
                    items.append(f"<li>{_inline_format(om2.group(2).strip())}</li>")
                    i += 1
                elif not ordered and um2:
                    items.append(f"<li>{_inline_format(um2.group(2).strip())}</li>")
                    i += 1
                else:
                    break
            tag = "ol" if ordered else "ul"
            parts.append(
                f'<{tag} style="margin:6px 0 6px 20px;color:{color};line-height:1.6;">'
                + "".join(items)
                + f"</{tag}>"
            )
            continue
        parts.append(
            f'<p style="margin:4px 0;line-height:1.65;color:{color};">{_inline_format(line)}</p>'
        )
        i += 1
    return "".join(parts)


def markdown_to_html(text: str, *, theme: Theme = "document") -> str:
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    if not raw.strip():
        return ""
    out: List[str] = []
    for kind, content in _split_blocks(raw):
        if kind == "code":
            lang, code = content.split("\x00", 1)
            out.append(_code_block_html(code, lang, theme=theme))
        else:
            out.append(_render_text_block(content, theme=theme))
    return "".join(out)


def markdown_to_storage_html(text: str) -> str:
    return markdown_to_html(text, theme="document")


def storage_html_to_plain(raw: str) -> str:
    import re as _re
    from html import unescape

    s = str(raw or "")
    if not s.strip():
        return ""
    if "<" not in s or ">" not in s:
        return s.replace("\r\n", "\n").replace("\r", "\n").strip()

    def _pre_repl(m: _re.Match) -> str:
        inner = _re.sub(r"<[^>]+>", "", m.group(1))
        return "\n```\n" + unescape(inner).strip("\n") + "\n```\n"

    s = _re.sub(r"(?is)<pre[^>]*>(.*?)</pre>", _pre_repl, s)
    s = _re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = _re.sub(r"(?i)</p\s*>", "\n", s)
    s = _re.sub(r"(?i)</div\s*>", "\n", s)
    s = _re.sub(r"(?i)</li\s*>", "\n", s)
    s = _re.sub(r"<[^>]+>", "", s)
    s = unescape(s)
    s = _re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()
