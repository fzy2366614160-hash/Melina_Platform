"""洞察天下主题 — 单源色板 + 平台字号（14/16/18/20/22/24）。"""

from __future__ import annotations

from app.common.typography import (
    FONT_BODY,
    FONT_EMPH,
    FONT_FAMILY,
    FONT_H3,
    FONT_PAGE,
    FONT_XS,
    label_css,
)

# Dark (default)
PAGE = "#0F141C"
INPUT = "#1E2633"
CARD = "#151B26"
BORDER = "#2A3446"
PRIMARY = "#3B82F6"
TEXT = "#E2E8F0"
MUTED = "#94A3B8"
DIM = "#64748B"
HOVER = "#273449"
DISABLED_BG = "#151c2c"
ACCENT_INFO = "#93C5FD"
OK = "#22C55E"
DANGER = "#EF4444"
DEBUG_BG = "#0f172a"
DEBUG_FG = "#9ecbff"

# Light pair
LIGHT_PAGE = "#f6f8fa"
LIGHT_INPUT = "#ffffff"
LIGHT_TEXT = "#1f2937"
LIGHT_MUTED = "#6b7280"
LIGHT_SELECTED = "#e5e7eb"
LIGHT_SELECTED_TEXT = "#374151"

# Semantic accents for feed rows (display.py)
ACCENT_DEFAULT = DIM
ACCENT_RIGHTS = "#f8fafc"
ACCENT_BIZ = "#eab308"
ACCENT_TECH = "#8b5cf6"
ACCENT_ME = "#22c55e"
ACCENT_CN = "#ef4444"
ACCENT_WEST = PRIMARY


def brand_title_css() -> str:
    return label_css(FONT_PAGE, TEXT, weight=700)


def brand_sub_css() -> str:
    return label_css(FONT_XS, MUTED)


def loading_css(*, bold: bool = False) -> str:
    return label_css(FONT_BODY if not bold else FONT_BODY, ACCENT_INFO, weight=700 if bold else 400, extra="padding-left:8px;")


def btn_qss() -> str:
    return (
        f"QPushButton {{ font-family:'{FONT_FAMILY}'; background:{INPUT}; color:{TEXT}; border:none; "
        f"border-radius:8px; padding:8px 16px; font-size:{FONT_BODY}px; font-weight:500; }}"
        f"QPushButton:hover {{ background:{HOVER}; }}"
        f"QPushButton:disabled {{ color:{DIM}; background:{DISABLED_BG}; }}"
    )


def dark_main_qss() -> str:
    return (
        f"GlobalObservatoryWindow {{ background-color: {PAGE}; }}"
        f"QLabel {{ color: {TEXT}; }}"
        f"QLineEdit, QComboBox {{ background:{INPUT}; color:{TEXT}; border:none; "
        f"border-radius:8px; padding:6px 10px; min-height:36px; font-size:{FONT_BODY}px; }}"
        f"QPushButton {{ background:{INPUT}; color:{TEXT}; border:none; "
        f"border-radius:8px; padding:8px 16px; font-size:{FONT_BODY}px; font-weight:500; }}"
        f"QPushButton:hover {{ background:{HOVER}; }}"
        f"QTreeWidget {{ background:{PAGE}; color:{DIM}; border:none; font-size:{FONT_XS}px; outline:0; }}"
        f"QTreeWidget::item {{ padding:5px 4px; border:none; border-radius:4px; }}"
        f"QTreeWidget::item:hover {{ background:rgba(30,38,51,0.5); color:{MUTED}; }}"
        f"QTreeWidget::item:selected {{ background:rgba(30,38,51,0.75); color:{MUTED}; }}"
        f"QListWidget {{ background:{PAGE}; border:none; outline:0; }}"
        f"QListWidget::item {{ background:transparent; padding:0; border:none; }}"
        f"#obsFeedRow {{ background:transparent; }}"
        f"#obsFeedRow[hovered='true'] {{ background:rgba(30,38,51,0.55); }}"
        f"#obsFeedRow[selected='true'] {{ background:rgba(59,130,246,0.14); }}"
        f"QScrollArea {{ border:none; background:{PAGE}; }}"
        f"QTabBar::tab {{ background:transparent; color:{DIM}; padding:8px 16px; border:none; "
        f"font-size:{FONT_BODY}px; font-weight:600; }}"
        f"QTabBar::tab:selected {{ color:{TEXT}; background:rgba(30,38,51,0.6); border-radius:6px; }}"
        f"QSplitter::handle {{ background: {BORDER}; }}"
        f"QSplitter::handle:hover {{ background: {PRIMARY}; }}"
    )


def light_main_qss() -> str:
    return (
        f"GlobalObservatoryWindow {{ background-color: {LIGHT_PAGE}; }}"
        f"QLabel {{ color: {LIGHT_TEXT}; }}"
        f"QLineEdit, QComboBox {{ background:{LIGHT_INPUT}; color:{LIGHT_TEXT}; border:none; "
        f"border-radius:8px; padding:6px 10px; min-height:32px; font-size:{FONT_BODY}px; }}"
        f"QPushButton {{ background:{LIGHT_INPUT}; color:{LIGHT_TEXT}; border:1px solid #e5e7eb; "
        f"border-radius:8px; padding:8px 16px; font-size:{FONT_BODY}px; }}"
        f"QTreeWidget {{ background:{LIGHT_PAGE}; color:{LIGHT_MUTED}; border:none; font-size:{FONT_XS}px; }}"
        f"QTreeWidget::item:selected {{ background:{LIGHT_SELECTED}; color:{LIGHT_SELECTED_TEXT}; }}"
        f"QListWidget {{ background:{LIGHT_PAGE}; border:none; }}"
        f"QScrollArea {{ border:none; background:{LIGHT_PAGE}; }}"
        f"QSplitter::handle {{ background: #d1d5db; }}"
    )


def dialog_qss() -> str:
    return (
        f"QDialog {{ background:{PAGE}; color:{TEXT}; font-family:'{FONT_FAMILY}'; }}"
        f"QLabel {{ color:{TEXT}; }}"
        f"QLineEdit, QSpinBox, QComboBox {{ background:{INPUT}; color:{TEXT}; "
        f"border:1px solid {BORDER}; border-radius:8px; min-height:36px; padding:0 12px; "
        f"font-size:{FONT_BODY}px; }}"
        f"QPushButton {{ background:{CARD}; color:{TEXT}; border:1px solid {BORDER}; "
        f"border-radius:8px; min-height:36px; padding:0 16px; font-size:{FONT_BODY}px; }}"
        f"QPushButton:hover {{ background:{INPUT}; }}"
        f"QTableWidget {{ background:{CARD}; color:{TEXT}; border:1px solid {BORDER}; "
        f"gridline-color:{BORDER}; font-size:{FONT_BODY}px; }}"
        f"QHeaderView::section {{ background:{INPUT}; color:{MUTED}; border:none; padding:8px; "
        f"font-size:{FONT_XS}px; }}"
    )


def debug_plain_qss() -> str:
    return (
        f"QPlainTextEdit {{ background:{DEBUG_BG}; color:{DEBUG_FG}; "
        f"border:1px solid rgba(255,255,255,0.14); border-radius:10px; }}"
    )


# Re-exports
__all__ = [
    "FONT_BODY",
    "FONT_EMPH",
    "FONT_H3",
    "FONT_PAGE",
    "FONT_XS",
    "PAGE",
    "INPUT",
    "TEXT",
    "MUTED",
    "DIM",
    "PRIMARY",
    "label_css",
]
