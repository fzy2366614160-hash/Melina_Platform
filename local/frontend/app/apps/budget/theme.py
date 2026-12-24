"""AI 预算管理 — 浅色主题（对齐设计图）。"""

from __future__ import annotations

BG_PAGE = "#F3F4F6"
BG_CARD = "#FFFFFF"
BG_INPUT = "#F9FAFB"
BORDER = "#E5E7EB"
PRIMARY = "#3B82F6"
PRIMARY_DARK = "#2563EB"
SUCCESS = "#10B981"
DANGER = "#EF4444"
WARNING = "#F59E0B"
TEXT = "#111827"
TEXT_MUTED = "#6B7280"
TEXT_LIGHT = "#9CA3AF"
RADIUS = 8
CARD_RADIUS = 12
SIDEBAR_W = 200

CATEGORIES = ("餐饮", "交通", "购物", "零食", "娱乐")
CATEGORY_COLORS = {
    "餐饮": "#3B82F6",
    "交通": "#8B5CF6",
    "购物": "#F59E0B",
    "零食": "#10B981",
    "娱乐": "#EC4899",
}


def bm_global_qss() -> str:
    return (
        f"QWidget#budgetRoot {{ background:{BG_PAGE}; color:{TEXT}; }}"
        f"QLabel {{ color:{TEXT}; background:transparent; }}"
        f"QScrollArea {{ background:transparent; border:none; }}"
        f"QLineEdit, QSpinBox, QComboBox, QDateEdit {{"
        f"  background:{BG_INPUT}; color:{TEXT}; border:1px solid {BORDER};"
        f"  border-radius:{RADIUS}px; min-height:32px; padding:0 10px; font-size:13px;"
        f"}}"
        f"QPlainTextEdit, QTextEdit {{"
        f"  background:{BG_INPUT}; color:{TEXT}; border:1px solid {BORDER};"
        f"  border-radius:{RADIUS}px; padding:8px; font-size:13px;"
        f"}}"
        f"QPushButton {{"
        f"  background:{BG_CARD}; color:{TEXT}; border:1px solid {BORDER};"
        f"  border-radius:{RADIUS}px; min-height:32px; padding:0 14px; font-size:13px;"
        f"}}"
        f"QPushButton:hover {{ border-color:{PRIMARY}; color:{PRIMARY}; }}"
        f"QTableWidget {{ background:{BG_CARD}; border:1px solid {BORDER}; border-radius:{RADIUS}px; }}"
        f"QHeaderView::section {{ background:{BG_INPUT}; color:{TEXT_MUTED}; border:none; padding:6px; }}"
        f"QProgressBar {{ background:{BORDER}; border:none; border-radius:4px; height:8px; }}"
        f"QProgressBar::chunk {{ background:{PRIMARY}; border-radius:4px; }}"
        f"QScrollBar:vertical {{ width:6px; background:transparent; }}"
        f"QScrollBar::handle:vertical {{ background:{BORDER}; border-radius:3px; min-height:24px; }}"
    )


def bm_card_qss() -> str:
    return (
        f"background:{BG_CARD}; border:1px solid {BORDER}; border-radius:{CARD_RADIUS}px;"
    )


def bm_btn_primary() -> str:
    return (
        f"QPushButton {{ background:{PRIMARY}; color:#FFFFFF; border:none;"
        f"border-radius:{RADIUS}px; min-height:32px; padding:0 16px; font-weight:600; }}"
        f"QPushButton:hover {{ background:{PRIMARY_DARK}; }}"
    )


def bm_btn_ghost() -> str:
    return (
        f"QPushButton {{ background:transparent; color:{TEXT_MUTED}; border:1px solid {BORDER};"
        f"border-radius:{RADIUS}px; min-height:28px; padding:0 10px; font-size:12px; }}"
        f"QPushButton:hover {{ color:{PRIMARY}; border-color:{PRIMARY}; }}"
    )


def bm_sidebar_btn(active: bool = False) -> str:
    if active:
        return (
            f"QPushButton {{ background:#EFF6FF; color:{PRIMARY}; border:none;"
            f"border-radius:{RADIUS}px; min-height:40px; padding:0 12px; font-size:13px; font-weight:600; text-align:left; }}"
        )
    return (
        f"QPushButton {{ background:transparent; color:{TEXT_MUTED}; border:none;"
        f"border-radius:{RADIUS}px; min-height:40px; padding:0 12px; font-size:13px; text-align:left; }}"
        f"QPushButton:hover {{ background:{BG_INPUT}; color:{TEXT}; }}"
    )


def fen_to_yuan(fen: int) -> str:
    return f"{fen / 100:.2f}"
