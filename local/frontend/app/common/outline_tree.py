"""大纲树形文本：行首 Tab = 一级缩进；树模式用 Word 式「● 」（两字宽）作节点标记。"""

from __future__ import annotations

from typing import List, Tuple

# 树节点：仅「● 」（2 字符宽）；缩进只靠行首 Tab，不再绘制 │ 连线
_TREE_BULLET = "● "
# 兼容旧版树形前缀（按长度从长到短匹配）
_TREE_LEGACY_PREFIXES = ("├── ", "└── ", _TREE_BULLET, "• ", "│ ")


def count_leading_tabs(text: str) -> int:
    n = 0
    for ch in text:
        if ch == "\t":
            n += 1
        else:
            break
    return n


def count_leading_indent_levels(text: str, *, ascii_tab_width: int = 4) -> int:
    """行首缩进层级：每个 \\t 或 ascii_tab_width 个连续空格为一层。"""
    n, i = 0, 0
    w = max(1, int(ascii_tab_width))
    while i < len(text):
        if text[i] == "\t":
            n += 1
            i += 1
        elif text[i] == " ":
            cnt = 0
            while i < len(text) and text[i] == " ":
                i += 1
                cnt += 1
            if cnt >= w:
                n += 1
            else:
                break
        else:
            break
    return n


def leading_raw_indent_chars(text: str, *, ascii_tab_width: int = 4) -> int:
    """行首 Tab/空格占用的字符数（不含树形 ● / │ 装饰）。"""
    i = 0
    w = max(1, int(ascii_tab_width))
    while i < len(text):
        if text[i] == "\t":
            i += 1
        elif text[i] == " ":
            cnt = 0
            while i < len(text) and text[i] == " ":
                i += 1
                cnt += 1
            if cnt >= w:
                continue
            break
        else:
            break
    return i


def split_leading_tabs(text: str) -> Tuple[int, str]:
    n = count_leading_tabs(text)
    return n, text[n:]


def strip_tree_branch_prefix(rest: str) -> str:
    s = rest
    while True:
        changed = False
        while s.startswith("│ "):
            s = s[2:]
            changed = True
        for prefix in _TREE_LEGACY_PREFIXES:
            if s.startswith(prefix):
                s = s[len(prefix) :]
                changed = True
                break
        if not changed:
            break
    return s.lstrip()


def tree_branch_char_span(rest: str) -> int:
    """缩进之后、正文之前的树形装饰前缀长度。"""
    n_tabs, tail = split_leading_tabs(rest)
    if not tail:
        return n_tabs
    stripped = strip_tree_branch_prefix(tail)
    return n_tabs + (len(tail) - len(stripped))


def indent_depth_for_tree(line: str, *, ascii_tab_width: int = 4) -> int:
    """
    树形层级：优先数行首 Tab（避免「1 个 Tab + 若干空格」被算成两层导致制表位过宽）。
    无 Tab 时再按 ascii_tab_width 个空格为一层。
    """
    n_tabs = count_leading_tabs(line)
    if n_tabs > 0:
        return n_tabs
    return count_leading_indent_levels(line, ascii_tab_width=ascii_tab_width)


def parse_outline_line(line: str, *, ascii_tab_width: int = 4) -> Tuple[int, str]:
    depth = indent_depth_for_tree(line, ascii_tab_width=ascii_tab_width)
    _, rest = split_leading_tabs(line)
    body = strip_tree_branch_prefix(rest)
    return depth, body


def is_last_sibling_at_depth(line_index: int, depth: int, depths: List[int]) -> bool:
    for j in range(line_index + 1, len(depths)):
        if depths[j] < depth:
            return True
        if depths[j] == depth:
            return False
    return True


def is_first_sibling_at_depth(line_index: int, depth: int, depths: List[int]) -> bool:
    for j in range(line_index - 1, -1, -1):
        if depths[j] < depth:
            return True
        if depths[j] == depth:
            return False
    return True


def tree_branch_prefix(
    depth: int,
    line_index: int,
    depths: List[int],
    *,
    prefer_last: bool = False,
) -> str:
    """树形行前缀（不含行首 Tab）：各级统一为 ● ，层级仅由 Tab 表达。"""
    del depth, line_index, depths, prefer_last
    return _TREE_BULLET


def format_lines_as_tree(lines: List[str], *, ascii_tab_width: int = 4) -> List[str]:
    if not lines:
        return []
    parsed = [parse_outline_line(ln, ascii_tab_width=ascii_tab_width) for ln in lines]
    depths = [p[0] for p in parsed]
    bodies = [p[1] for p in parsed]
    out: List[str] = []
    for i, (depth, body) in enumerate(zip(depths, bodies)):
        if not body.strip() and depth <= 0:
            out.append("")
            continue
        prefix = tree_branch_prefix(depth, i, depths)
        out.append("\t" * depth + prefix + body)
    return out


def format_text_block_as_tree(text: str, *, ascii_tab_width: int = 4) -> str:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(format_lines_as_tree(lines, ascii_tab_width=ascii_tab_width))


def new_line_after_enter(
    line_index: int,
    all_lines: List[str],
    *,
    tree_mode: bool,
    ascii_tab_width: int = 4,
) -> str:
    if line_index < 0 or line_index >= len(all_lines):
        return ""
    current_line = all_lines[line_index]
    depth = indent_depth_for_tree(current_line, ascii_tab_width=ascii_tab_width)
    if tree_mode:
        _, rest = split_leading_tabs(current_line)
        body = strip_tree_branch_prefix(rest)
        if not body.strip() and not rest.strip() and depth <= 0:
            return ""
        return "\t" * depth + _TREE_BULLET
    if depth <= 0:
        return ""
    return "\t" * depth
