# -*- coding: utf-8 -*-
"""逐句听力游标。像迭代器一样一次只停在一句上。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Sequence, Tuple


_ABBR = {
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc", "eg", "ie",
}
_SPLIT = re.compile(r"(?<=[.!?。！？])\s+")


def dictation_matches(typed: str, expected: str) -> bool:
    """听写比对：忽略大小写和标点。空的原文不算对。"""
    expected_words = re.findall(r"[a-z0-9']+", str(expected or "").lower())
    typed_words = re.findall(r"[a-z0-9']+", str(typed or "").lower())
    return bool(expected_words) and typed_words == expected_words


def split_listen_sentences(text: str) -> List[str]:
    """按句号切开。Mr. / Dr. 这类缩写不单独成句。"""
    plain = " ".join(str(text or "").replace("\n", " ").split())
    if not plain:
        return []
    pieces = [part.strip() for part in _SPLIT.split(plain) if part.strip()]
    out: List[str] = []
    buf = ""
    for piece in pieces:
        buf = f"{buf} {piece}".strip() if buf else piece
        words = buf.split()
        tail = words[-1].rstrip(".!?").lower() if words else ""
        if tail in _ABBR:
            continue
        out.append(buf)
        buf = ""
    if buf:
        out.append(buf)
    return out


@dataclass(frozen=True)
class SentenceStep:
    index: int
    total: int
    text: str
    row: int


class SentenceCursor:
    """index 从 -1 开始。next 前进一句，prev 退一句，repeat 留在当前句。"""

    def __init__(self, items: Sequence[Tuple[int, str]] | None = None) -> None:
        self._items: List[Tuple[int, str]] = list(items or [])
        self.index = -1

    def reset(self, items: Sequence[Tuple[int, str]]) -> None:
        self._items = [(int(row), str(text).strip()) for row, text in items if str(text).strip()]
        self.index = -1

    def __len__(self) -> int:
        return len(self._items)

    def current(self) -> SentenceStep | None:
        if not (0 <= self.index < len(self._items)):
            return None
        row, text = self._items[self.index]
        return SentenceStep(self.index, len(self._items), text, row)

    def next(self) -> SentenceStep | None:
        if not self._items or self.index + 1 >= len(self._items):
            return None
        self.index += 1
        return self.current()

    def prev(self) -> SentenceStep | None:
        if not self._items:
            return None
        if self.index <= 0:
            self.index = 0
        else:
            self.index -= 1
        return self.current()

    def repeat(self) -> SentenceStep | None:
        if self.index < 0:
            return self.next()
        return self.current()

    def jump_row(self, row: int) -> SentenceStep | None:
        """停到某一段的第一句。"""
        for idx, (item_row, _text) in enumerate(self._items):
            if item_row == row:
                self.index = idx
                return self.current()
        return None
