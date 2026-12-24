"""Helpers so app left panels keep width when the shell right panel toggles."""

from __future__ import annotations

from typing import Optional, Sequence

from PySide2.QtWidgets import QSplitter


def configure_protected_left_splitter(
    splitter: QSplitter,
    *,
    left_index: int = 0,
    content_stretch: int = 1,
) -> None:
    """Left pane stretch=0 so parent width changes only compress content panes."""
    splitter.setChildrenCollapsible(False)
    count = splitter.count()
    for i in range(count):
        splitter.setStretchFactor(i, 0 if i == left_index else content_stretch)


def configure_protected_side_splitter(
    splitter: QSplitter,
    *,
    fixed_indices: Sequence[int],
    content_stretch: int = 1,
) -> None:
    splitter.setChildrenCollapsible(False)
    fixed = set(fixed_indices)
    for i in range(splitter.count()):
        splitter.setStretchFactor(i, 0 if i in fixed else content_stretch)


def reapply_splitter_left_width(
    splitter: QSplitter,
    left_w: Optional[int],
    *,
    left_index: int = 0,
    min_content: int = 200,
) -> Optional[int]:
    """Force left pane back to ``left_w``; returns the width actually applied."""
    if splitter is None or left_w is None or left_w < 160:
        return None
    sizes = list(splitter.sizes())
    if left_index >= len(sizes):
        return None
    total = sum(sizes) if sum(sizes) > 0 else max(splitter.width(), left_w + min_content)
    left_w = int(left_w)
    rest = max(min_content, total - left_w)
    if len(sizes) == 2:
        sizes[left_index] = left_w
        sizes[1 - left_index] = rest
    else:
        others = [i for i in range(len(sizes)) if i != left_index]
        other_sum = sum(sizes[i] for i in others) or 1
        sizes[left_index] = left_w
        remain = max(min_content, total - left_w)
        for i in others:
            sizes[i] = max(1, int(round(remain * (sizes[i] / other_sum))))
    splitter.setSizes(sizes)
    return left_w
