"""Theme token 基类 — 颜色/字体由 UI 层选择并注入 Renderer。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ThemeTokens:
    name: str
    text: str
    muted: str
    code_bg: str
    code_border: str
    code_header_bg: str
    code_text: str
    table_border: str
    table_header_bg: str
    table_cell_bg: str
    quote_border: str
    quote_bg: str
    hr_color: str
    link: str
    inline_code_bg: str
    font_family: str
    font_mono: str
    font_size: int
    line_height: float
    paragraph_margin: int
    callout_note: str = "#3b82f6"
    callout_tip: str = "#22c55e"
    callout_warning: str = "#f59e0b"
    callout_important: str = "#a855f7"

    def inline(self, **extra: str) -> str:
        parts = [f"{k}:{v}" for k, v in extra.items() if v]
        return ";".join(parts)
