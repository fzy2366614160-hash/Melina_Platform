"""PPT Studio UI 主题（PySide2 + QSS，对齐设计图深色 IDE 风）。"""

from __future__ import annotations

from app.apps.tasks.work_system_theme import (
    DS_BORDER,
    DS_CARD,
    DS_INPUT,
    DS_MUTED,
    DS_PAGE,
    DS_PRIMARY,
    DS_PURPLE,
    DS_RADIUS,
    DS_CARD_RADIUS,
    DS_TEXT,
    DS_WARNING,
)

PPT_ORANGE = "#F97316"
PPT_PURPLE = "#7C3AED"
PPT_BLUE = "#2563EB"
PPT_PRIMARY = "#3B82F6"
PPT_SIDEBAR = "#0f1219"
PPT_HEADER = "#141820"
PPT_STATUS = "#0d1017"
FONT_FAMILY = "Microsoft YaHei UI"


def ppt_global_qss() -> str:
    return (
        f"QWidget#pptStudioRoot {{ background:{DS_PAGE}; color:{DS_TEXT}; font-family:'{FONT_FAMILY}'; }}"
        f"QScrollArea {{ background:transparent; border:none; }}"
        f"QLabel {{ color:{DS_TEXT}; background:transparent; }}"
        f"QTreeWidget {{ background:transparent; border:none; outline:none; font-size:13px; color:{DS_MUTED}; }}"
        f"QTreeWidget::item {{ padding:6px 4px; border-radius:6px; }}"
        f"QTreeWidget::item:selected {{ background:{DS_INPUT}; color:{DS_TEXT}; }}"
        f"QTreeWidget::item:hover {{ background:{DS_CARD}; }}"
        f"QScrollBar:vertical {{ width:6px; background:transparent; }}"
        f"QScrollBar::handle:vertical {{ background:{DS_BORDER}; border-radius:3px; min-height:24px; }}"
        f"QScrollBar:horizontal {{ height:6px; background:transparent; }}"
        f"QScrollBar::handle:horizontal {{ background:{DS_BORDER}; border-radius:3px; min-width:24px; }}"
        f"QSlider::groove:horizontal {{ height:4px; background:{DS_BORDER}; border-radius:2px; }}"
        f"QSlider::handle:horizontal {{ width:14px; margin:-5px 0; background:{DS_PRIMARY}; border-radius:7px; }}"
    )


def ppt_header_btn() -> str:
    return (
        f"QPushButton {{ background:{DS_CARD}; color:{DS_TEXT}; border:1px solid {DS_BORDER};"
        f"border-radius:{DS_RADIUS}px; min-height:34px; padding:0 14px; font-size:13px; font-weight:600; }}"
        f"QPushButton:hover {{ background:{DS_INPUT}; border-color:{DS_PRIMARY}; }}"
    )


def ppt_ghost_link() -> str:
    return (
        f"QPushButton {{ background:transparent; color:{DS_PRIMARY}; border:none;"
        f"font-size:12px; font-weight:600; padding:4px 8px; text-align:left; }}"
        f"QPushButton:hover {{ color:#60a5fa; }}"
    )


def ppt_card_base() -> str:
    return (
        f"background:{DS_CARD}; border:1px solid {DS_BORDER}; border-radius:{DS_CARD_RADIUS}px;"
    )


def ppt_mode_card(accent: str) -> str:
    return (
        f"QFrame#pptModeCard {{ {ppt_card_base()} border-top:3px solid {accent}; }}"
        f"QFrame#pptModeCard:hover {{ border-color:{accent}; background:{DS_INPUT}; }}"
    )


def ppt_quick_tile() -> str:
    return (
        f"QFrame#pptQuickTile {{ background:{DS_CARD}; border:1px solid {DS_BORDER};"
        f"border-radius:{DS_RADIUS}px; }}"
        f"QFrame#pptQuickTile:hover {{ border-color:{DS_PRIMARY}; background:{DS_INPUT}; }}"
    )


def ppt_template_thumb() -> str:
    return (
        f"QFrame#pptTemplateThumb {{ background:{DS_INPUT}; border:1px solid {DS_BORDER};"
        f"border-radius:{DS_RADIUS}px; }}"
        f"QFrame#pptTemplateThumb:hover {{ border-color:{DS_PRIMARY}; }}"
    )


def ppt_drawer_panel() -> str:
    return (
        f"QFrame#pptTemplateDrawer {{ background:{DS_CARD}; border-left:1px solid {DS_BORDER}; }}"
    )
