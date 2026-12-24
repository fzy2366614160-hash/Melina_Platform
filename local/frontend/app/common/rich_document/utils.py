"""Rich Document 工具函数。"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

_FENCE_OPEN = re.compile(r"^(?P<indent>[ \t]*)(?P<marker>`{3,}|~{3,})(?P<lang>[a-zA-Z0-9_+#.-]*)\s*$")

_MD_HEADING = re.compile(r"^#{1,6}\s+\S")
_MD_UL = re.compile(r"^\s*[-*+]\s+\S")
_MD_OL = re.compile(r"^\s*\d+\.\s+\S")
_MD_TABLE = re.compile(r"^\s*\|.+\|\s*$")
_MD_HR = re.compile(r"^\s*([-*_])\s*\1\s*\1\s*$")
_MD_BLOCKQUOTE = re.compile(r"^\s*>\s?")
_MD_BOLD = re.compile(r"\*\*.+?\*\*|__.+?__")
_MD_FENCE = re.compile(r"^(`{3,}|~{3,})")
_MD_LINK = re.compile(r"\[[^\]]+\]\([^)]+\)")


def normalize_newlines(text: str) -> str:
    return str(text or "").replace("\r\n", "\n").replace("\r", "\n")


def strip_bom(text: str) -> str:
    s = str(text or "")
    if s.startswith("\ufeff"):
        return s[1:]
    return s


def strip_zero_width(text: str) -> str:
    return re.sub(r"[\u200b\u200c\u200d\ufeff]", "", str(text or ""))


def collapse_blank_lines(text: str, *, max_consecutive: int = 2) -> str:
    if max_consecutive < 1:
        max_consecutive = 1
    lines = normalize_newlines(text).split("\n")
    out: List[str] = []
    blank_run = 0
    for line in lines:
        if not line.strip():
            blank_run += 1
            if blank_run <= max_consecutive:
                out.append("")
            continue
        blank_run = 0
        out.append(line)
    return "\n".join(out).strip("\n")


def looks_like_markdown(text: str) -> bool:
    s = normalize_newlines(text)
    if not s.strip():
        return False
    for line in s.split("\n"):
        stripped = line.rstrip()
        if not stripped:
            continue
        if (
            _MD_HEADING.match(stripped)
            or _MD_UL.match(stripped)
            or _MD_OL.match(stripped)
            or _MD_TABLE.match(stripped)
            or _MD_HR.match(stripped)
            or _MD_BLOCKQUOTE.match(stripped)
            or _MD_FENCE.match(stripped)
        ):
            return True
    if _MD_BOLD.search(s) or _MD_LINK.search(s):
        return True
    if "```" in s or "~~~" in s:
        return True
    return False


def looks_like_plaintext(text: str) -> bool:
    s = normalize_newlines(text)
    if not s.strip():
        return True
    if s.lstrip().startswith("```plain") or s.lstrip().startswith("```text"):
        return True
    if s.lstrip().startswith(":::plain"):
        return True
    tab_ratio = sum(1 for line in s.split("\n") if line.startswith("\t") or line.startswith("    ")) / max(
        len(s.split("\n")), 1
    )
    if tab_ratio >= 0.5 and not looks_like_markdown(s):
        return True
    return not looks_like_markdown(s)


def repair_fences(text: str) -> Tuple[str, List[str]]:
    """修复未闭合 fence；返回 (text, warnings)。"""
    warnings: List[str] = []
    lines = normalize_newlines(text).split("\n")
    out: List[str] = []
    open_marker: Optional[str] = None
    open_lang = ""
    for line in lines:
        m = _FENCE_OPEN.match(line)
        if m:
            marker = m.group("marker")
            if open_marker is None:
                open_marker = marker
                open_lang = m.group("lang") or ""
                out.append(line)
            elif marker == open_marker:
                open_marker = None
                open_lang = ""
                out.append(line)
            else:
                out.append(line)
            continue
        out.append(line)
    if open_marker is not None:
        warnings.append(f"unclosed fence ({open_marker}{open_lang}) auto-closed")
        out.append(open_marker)
    return "\n".join(out), warnings


def unwrap_plain_fence(text: str) -> Optional[str]:
    s = normalize_newlines(text).strip("\n")
    m = re.match(r"^(`{3,}|~{3,})(plain|text)\s*\n([\s\S]*?)\n\1\s*$", s)
    if m:
        return m.group(3)
    return None
