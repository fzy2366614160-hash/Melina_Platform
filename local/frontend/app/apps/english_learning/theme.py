"""英语学习模块主题 — 收敛到平台字号/颜色，禁止第二套 DS。"""

from __future__ import annotations

from PySide2.QtWidgets import QFrame, QSizePolicy

from app.common.typography import (
    FONT_BODY,
    FONT_EMPH,
    FONT_FAMILY,
    FONT_H3,
    FONT_PAGE,
    FONT_XS,
    button_css,
    input_css,
    label_css,
)

# re-export for callers using el_theme.FONT_*
__all__ = [
    "FONT_BODY",
    "FONT_EMPH",
    "FONT_FAMILY",
    "FONT_H3",
    "FONT_PAGE",
    "FONT_XS",
]

# Colors (shell dark baseline)
BG_WINDOW = "#0b1220"
BG_PANEL = "#111827"
BG_INPUT = "#0f172a"
BORDER = "#334155"
BORDER_MUTED = "#475569"
TEXT = "#E2E8F0"
TEXT_SECONDARY = "#94A3B8"
TEXT_DIM = "#64748B"
ACCENT = "#93C5FD"
PRIMARY = "#2563eb"
PRIMARY_HOVER = "#1d4ed8"
GHOST_LINK = "#c7d2fe"
OK = "#22c55e"
DANGER = "#ef4444"
WARN = "#fbbf24"


def card_frame_qss() -> str:
    return (
        f"QFrame {{ background:{BG_PANEL}; color:{TEXT}; border:none; border-radius:0px; }}"
        "QLabel { background:transparent; border:none; }"
    )


def section_card() -> QFrame:
    fr = QFrame()
    fr.setStyleSheet(card_frame_qss())
    fr.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
    fr.setMinimumHeight(120)
    return fr


def lemma_label_css() -> str:
    return label_css(FONT_PAGE, TEXT, weight=800)


def meta_label_css() -> str:
    return label_css(FONT_EMPH, TEXT_SECONDARY)


def section_title_css() -> str:
    return label_css(FONT_H3, ACCENT, weight=800)


def body_label_css(*, muted: bool = False) -> str:
    return label_css(FONT_BODY, TEXT_SECONDARY if muted else TEXT, extra="line-height:1.5;")


def tip_label_css(*, color: str = TEXT_SECONDARY) -> str:
    return label_css(FONT_XS, color)


def syn_button_qss() -> str:
    return (
        f"QPushButton {{ background:transparent; color:{GHOST_LINK}; border:none; border-radius:0px; "
        f"padding:4px 10px; font-family:'{FONT_FAMILY}'; font-size:{FONT_BODY}px; text-decoration:underline; }}"
        f"QPushButton:hover {{ color:{ACCENT}; }}"
    )


def btn_primary_qss() -> str:
    return (
        f"QPushButton {{ font-family:'{FONT_FAMILY}'; font-size:{FONT_BODY}px; font-weight:700; "
        f"color:white; background:{PRIMARY}; border:none; border-radius:8px; "
        f"padding:0px 14px; min-height:36px; max-height:36px; }}"
        f"QPushButton:hover {{ background:{PRIMARY_HOVER}; }}"
        "QPushButton:disabled { background:#475569; color:#94a3b8; }"
    )


def btn_ghost_qss() -> str:
    return (
        f"QPushButton {{ font-family:'{FONT_FAMILY}'; font-size:{FONT_BODY}px; font-weight:700; "
        f"color:{TEXT}; background:#334155; border:1px solid {BORDER_MUTED}; border-radius:8px; "
        f"padding:0px 14px; min-height:36px; max-height:36px; }}"
        "QPushButton:hover { background:#475569; }"
    )


def dialog_input_qss() -> str:
    return input_css(FONT_BODY, TEXT, BG_INPUT, BORDER, padding="10px 12px")


def dialog_tip_css() -> str:
    return label_css(FONT_XS, TEXT_SECONDARY)
