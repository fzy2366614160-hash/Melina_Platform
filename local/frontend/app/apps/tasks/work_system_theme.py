"""任务模块统一主题 — work_system / task_mgmt / side panel 单源 DS。

颜色对齐 shell 深色基线；字号走平台 14/16/18/20/22/24。
根容器须 setObjectName，再用 ws_global_qss(root_name) 作用域铺色。
"""

from __future__ import annotations

from app.common.typography import (
    FONT_BODY,
    FONT_EMPH,
    FONT_FAMILY,
    FONT_H2,
    FONT_H3,
    FONT_PAGE,
    FONT_XS,
    label_css,
)

# —— Colors (shell dark baseline) ——
DS_PAGE = "#0F141C"
DS_CARD = "#151B26"
DS_INPUT = "#1E2633"
DS_BORDER = "#2A3446"
DS_PRIMARY = "#3B82F6"
DS_SUCCESS = "#10B981"
DS_DANGER = "#EF4444"
DS_WARNING = "#F59E0B"
DS_PURPLE = "#8B5CF6"
DS_TEXT = "#E2E8F0"
DS_MUTED = "#94A3B8"
DS_DIM = "#64748B"
DS_RADIUS = 8
DS_CARD_RADIUS = 12
DS_BTN_H = 36
DS_CARD_PAD = 20
DS_SP = (8, 16, 24, 32)

# Platform font aliases used by task_mgmt constants
FILTER_TAB_FONT_PX = FONT_EMPH  # 18
FILTER_TAB_BTN_H = DS_BTN_H + 4
SIDE_CARD_TITLE_FONT_PX = FONT_H2  # 22
SIDE_ROW_FONT_PX = FONT_BODY  # 16

PROJECT_COLORS = ["#8B5CF6", "#3B82F6", "#10B981", "#F59E0B", "#EF4444", "#06B6D4", "#EC4899"]

TAG_COLORS = {
    "routine": "#8B5CF6",
    "work": "#EF4444",
    "growth": "#38BDF8",
    "misc": "#64748B",
    "overdue": "#EF4444",
    "today": DS_PRIMARY,
    "short": "#22C55E",
    "long": DS_PRIMARY,
}

TAG_SOFT_BG = {
    "routine": "rgba(139,92,246,0.20)",
    "work": "rgba(239,68,68,0.20)",
    "growth": "rgba(56,189,248,0.20)",
    "misc": "rgba(100,116,139,0.28)",
    "overdue": "rgba(239,68,68,0.20)",
    "today": "rgba(59,130,246,0.20)",
    "short": "rgba(34,197,94,0.20)",
    "long": "rgba(59,130,246,0.20)",
}

SECTION_BORDER_COLOR = {
    "overdue": "rgba(239,68,68,0.30)",
    "today": "rgba(59,130,246,0.28)",
    "short": "rgba(34,197,94,0.28)",
    "routine": "rgba(139,92,246,0.30)",
    "long": "rgba(59,130,246,0.28)",
}

SECTION_GRADIENT_QSS = {
    "overdue": (
        "background: qlineargradient(x1:0,y1:0,x2:0,y2:1, "
        "stop:0 rgba(239,68,68,0.28), stop:1 rgba(15,20,28,0));"
    ),
    "today": (
        "background: qlineargradient(x1:0,y1:0,x2:0,y2:1, "
        "stop:0 rgba(59,130,246,0.28), stop:1 rgba(15,20,28,0));"
    ),
    "short": (
        "background: qlineargradient(x1:0,y1:0,x2:0,y2:1, "
        "stop:0 rgba(34,197,94,0.24), stop:1 rgba(15,20,28,0));"
    ),
    "routine": (
        "background: qlineargradient(x1:0,y1:0,x2:0,y2:1, "
        "stop:0 rgba(139,92,246,0.28), stop:1 rgba(15,20,28,0));"
    ),
    "long": (
        "background: qlineargradient(x1:0,y1:0,x2:0,y2:1, "
        "stop:0 rgba(249,115,22,0.28), stop:1 rgba(15,20,28,0));"
    ),
}


def ws_global_qss(root_object_name: str = "workSystemRoot") -> str:
    """仅对命名根铺底；禁止裸 QWidget { background }。"""
    return (
        f"QWidget#{root_object_name}, QDialog#{root_object_name} {{ "
        f"background:{DS_PAGE}; color:{DS_TEXT}; font-family:'{FONT_FAMILY}'; }}"
        f"QWidget#{root_object_name} QScrollArea {{ background:transparent; border:none; }}"
        f"QWidget#{root_object_name} QLabel {{ color:{DS_TEXT}; background:transparent; }}"
        f"QWidget#{root_object_name} QLineEdit, "
        f"QWidget#{root_object_name} QSpinBox, "
        f"QWidget#{root_object_name} QDateEdit, "
        f"QWidget#{root_object_name} QComboBox {{"
        f"  background:{DS_INPUT}; color:{DS_TEXT}; border:1px solid {DS_BORDER};"
        f"  border-radius:{DS_RADIUS}px; min-height:{DS_BTN_H}px; padding:0 12px; "
        f"  font-size:{FONT_BODY}px;"
        f"}}"
        f"QWidget#{root_object_name} QPlainTextEdit, "
        f"QWidget#{root_object_name} QTextEdit {{"
        f"  background:{DS_INPUT}; color:{DS_TEXT}; border:1px solid {DS_BORDER};"
        f"  border-radius:{DS_RADIUS}px; padding:8px; font-size:{FONT_BODY}px;"
        f"}}"
        f"QWidget#{root_object_name} QPushButton {{"
        f"  background:{DS_CARD}; color:{DS_TEXT}; border:1px solid {DS_BORDER};"
        f"  border-radius:{DS_RADIUS}px; min-height:{DS_BTN_H}px; padding:0 14px; "
        f"  font-size:{FONT_BODY}px; font-weight:600;"
        f"}}"
        f"QWidget#{root_object_name} QPushButton:hover {{ background:{DS_INPUT}; }}"
        f"QWidget#{root_object_name} QPushButton:disabled {{ color:{DS_MUTED}; }}"
        f"QWidget#{root_object_name} QCheckBox::indicator {{ width:16px; height:16px; "
        f"  border:1px solid {DS_BORDER}; border-radius:4px; background:{DS_INPUT}; }}"
        f"QWidget#{root_object_name} QCheckBox::indicator:checked {{ "
        f"  background:{DS_PRIMARY}; border-color:{DS_PRIMARY}; }}"
        f"QWidget#{root_object_name} QScrollBar:vertical {{ width:6px; background:transparent; }}"
        f"QWidget#{root_object_name} QScrollBar::handle:vertical {{ "
        f"  background:{DS_BORDER}; border-radius:3px; min-height:24px; }}"
        f"QWidget#{root_object_name} QTabWidget::pane {{ border:1px solid {DS_BORDER}; "
        f"  border-radius:{DS_CARD_RADIUS}px; background:{DS_CARD}; }}"
        f"QWidget#{root_object_name} QTabBar::tab {{ color:{DS_MUTED}; padding:8px 16px; "
        f"  font-size:{FONT_BODY}px; font-weight:600; border:none; }}"
        f"QWidget#{root_object_name} QTabBar::tab:selected {{ color:{DS_TEXT}; "
        f"  border-bottom:2px solid {DS_PRIMARY}; }}"
        f"QWidget#{root_object_name} QMenu {{ background:{DS_CARD}; color:{DS_TEXT}; "
        f"  border:1px solid {DS_BORDER}; padding:{DS_SP[0]}px; }}"
        f"QWidget#{root_object_name} QMenu::item {{ padding:8px 16px; border-radius:{DS_RADIUS}px; }}"
        f"QWidget#{root_object_name} QMenu::item:selected {{ background:{DS_INPUT}; }}"
        f"QWidget#{root_object_name} #taskListScroll QLabel {{ background:transparent; border:none; }}"
        f"QWidget#{root_object_name} #taskListScroll QCheckBox {{ background:transparent; border:none; spacing:8px; }}"
        f"QWidget#{root_object_name} #taskListScroll QCheckBox::indicator {{ width:16px; height:16px; "
        f"  border:1px solid {DS_BORDER}; border-radius:4px; background:{DS_INPUT}; }}"
        f"QWidget#{root_object_name} #taskListScroll QCheckBox::indicator:checked {{ "
        f"  background:{DS_PRIMARY}; border-color:{DS_PRIMARY}; }}"
        f"QWidget#{root_object_name} #taskListScroll QProgressBar {{ border:none; background:{DS_INPUT}; "
        f"  border-radius:4px; max-height:6px; }}"
        f"QWidget#{root_object_name} #taskListScroll QProgressBar::chunk {{ "
        f"  background:{DS_PRIMARY}; border-radius:4px; }}"
        f"QWidget#{root_object_name} QSplitter::handle {{ background:{DS_BORDER}; }}"
        f"QWidget#{root_object_name} QSplitter::handle:hover {{ background:{DS_PRIMARY}; }}"
    )


def ws_btn_primary() -> str:
    return (
        f"QPushButton {{ background:{DS_PRIMARY}; color:#FFFFFF; border:1px solid {DS_PRIMARY};"
        f"border-radius:{DS_RADIUS}px; min-height:{DS_BTN_H}px; padding:0 16px; "
        f"font-size:{FONT_BODY}px; font-weight:600; }}"
        f"QPushButton:hover {{ background:#2563EB; }}"
    )


def ws_btn_ghost() -> str:
    return (
        f"QPushButton {{ background:transparent; color:{DS_MUTED}; border:1px solid {DS_BORDER};"
        f"border-radius:{DS_RADIUS}px; min-height:28px; padding:0 10px; font-size:{FONT_XS}px; }}"
        f"QPushButton:hover {{ color:{DS_TEXT}; border-color:{DS_PRIMARY}; }}"
    )


def ws_btn_secondary() -> str:
    return (
        f"QPushButton {{ background:{DS_CARD}; color:{DS_TEXT}; border:1px solid {DS_BORDER};"
        f"border-radius:{DS_RADIUS}px; min-height:{DS_BTN_H}px; padding:0 14px; font-size:{FONT_BODY}px; }}"
        f"QPushButton:hover {{ background:{DS_INPUT}; }}"
    )


def ws_btn_danger() -> str:
    return (
        f"QPushButton {{ background:{DS_CARD}; color:#FCA5A5; border:1px solid {DS_BORDER};"
        f"border-radius:{DS_RADIUS}px; min-height:{DS_BTN_H}px; padding:0 16px; font-size:{FONT_BODY}px; }}"
        f"QPushButton:hover {{ background:{DS_INPUT}; border-color:{DS_DANGER}; }}"
    )


def ws_card_qss() -> str:
    return f"background:{DS_CARD}; border:1px solid {DS_BORDER}; border-radius:{DS_CARD_RADIUS}px;"


def ws_stat_card_qss(accent: str) -> str:
    return (
        f"background:{DS_CARD}; border:1px solid {DS_BORDER}; border-radius:{DS_CARD_RADIUS}px; "
        f"border-left:3px solid {accent};"
    )


def ws_tag_qss(bg: str, fg: str = "#FFFFFF") -> str:
    return (
        f"QLabel {{ font-size:{FONT_XS}px; font-weight:600; color:{fg}; "
        f"background-color:{bg}; border:none; border-radius:4px; padding:2px 8px; }}"
    )


def ws_filter_tab(active: bool) -> str:
    if active:
        return (
            f"QPushButton {{ background:transparent; color:{DS_PRIMARY}; border:none; "
            f"border-bottom:2px solid {DS_PRIMARY}; padding:6px 12px; "
            f"font-size:{FONT_BODY}px; font-weight:700; }}"
        )
    return (
        f"QPushButton {{ background:transparent; color:{DS_MUTED}; border:none; "
        f"padding:6px 12px; font-size:{FONT_BODY}px; font-weight:600; }}"
        f"QPushButton:hover {{ color:{DS_TEXT}; }}"
    )


def ws_task_row_qss(overdue: bool = False) -> str:
    bg = "#2a1515" if overdue else DS_INPUT
    border = DS_DANGER if overdue else DS_BORDER
    return (
        f"QWidget#wsTaskRow {{ background:{bg}; border:1px solid {border}; "
        f"border-radius:{DS_RADIUS}px; }}"
        f"QWidget#wsTaskRow:hover {{ background:{DS_CARD}; }}"
        f"QWidget#wsTaskRow QLabel {{ background:transparent; border:none; }}"
    )


def ws_todo_section_qss(section_key: str) -> str:
    grad = SECTION_GRADIENT_QSS.get(section_key, "")
    border = SECTION_BORDER_COLOR.get(section_key, DS_BORDER)
    if grad:
        frame = f"border:1px solid {border}; border-radius:10px; padding:0; {grad}"
    else:
        frame = f"{ws_card_qss()} padding:0;"
    return (
        f"#todoSection {{ {frame} }}"
        f"#todoSection QWidget {{ background: transparent; border: none; }}"
        f"#todoSection QLabel {{ background: transparent; border: none; }}"
        f"#todoSection QCheckBox {{ background: transparent; border: none; }}"
    )


def ws_row_qss(object_name: str = "dsRow") -> str:
    return (
        f"QWidget#{object_name} {{ background:{DS_INPUT}; border:1px solid {DS_BORDER};"
        f"border-radius:{DS_RADIUS}px; }}"
        f"QWidget#{object_name}:hover {{ background:{DS_CARD}; }}"
        f"QWidget#{object_name} QLabel {{ background:transparent; border:none; }}"
        f"QWidget#{object_name} QCheckBox {{ background:transparent; }}"
    )


def ws_tag_outline_qss(tag_color: str) -> str:
    return (
        f"QLabel {{ font-size:{FONT_XS}px; font-weight:700; color:{tag_color}; "
        f"background-color:transparent; border:1px solid {tag_color}; "
        f"border-radius:4px; padding:2px 8px; }}"
    )


def ws_tag_soft_qss(tag_color: str, cat_key: str = "", *, compact: bool = False) -> str:
    bg = TAG_SOFT_BG.get(cat_key, "rgba(100,116,139,0.22)")
    size = FONT_XS
    pad = "0 3px" if compact else "2px 8px"
    radius = 2 if compact else 4
    return (
        f"QLabel {{ font-size:{size}px; font-weight:600; color:{tag_color}; "
        f"background-color:{bg}; border:none; border-radius:{radius}px; padding:{pad}; }}"
    )


def ws_side_checkbox_qss() -> str:
    return (
        f"QCheckBox {{ background:transparent; border:none; spacing:0; margin:0; padding:0; }}"
        f"QCheckBox::indicator {{ width:16px; height:16px; border:1px solid {DS_BORDER};"
        f"border-radius:3px; background:transparent; }}"
        f"QCheckBox::indicator:checked {{ background:{DS_PRIMARY}; border-color:{DS_PRIMARY}; }}"
    )


def ws_tab_button(checked: bool) -> str:
    if checked:
        return (
            f"QPushButton {{ background:{DS_PRIMARY}; color:#FFFFFF; border:1px solid {DS_PRIMARY};"
            f"border-radius:{DS_RADIUS}px; min-height:{DS_BTN_H}px; "
            f"padding:0 16px; font-size:{FONT_BODY}px; font-weight:600; }}"
        )
    return (
        f"QPushButton {{ background:{DS_CARD}; color:{DS_MUTED}; border:1px solid {DS_BORDER};"
        f"border-radius:{DS_RADIUS}px; min-height:{DS_BTN_H}px; "
        f"padding:0 16px; font-size:{FONT_BODY}px; font-weight:600; }}"
        f"QPushButton:hover {{ background:{DS_INPUT}; color:{DS_TEXT}; }}"
    )


# Compatibility aliases used by task_management_window
_ds_global_qss = lambda: ws_global_qss("taskMgmtRoot")  # noqa: E731
_ds_btn_primary = ws_btn_primary
_ds_btn_ghost = ws_btn_ghost
_ds_btn_danger = ws_btn_danger
_ds_card_frame_qss = ws_card_qss
_ds_todo_section_qss = ws_todo_section_qss
_ds_row_qss = ws_row_qss
_ds_tag_qss = lambda c: ws_tag_qss(c)  # noqa: E731
_ds_tag_qss_outline = ws_tag_outline_qss
_ds_tag_qss_soft = ws_tag_soft_qss
_ds_tab_button = ws_tab_button
_side_checkbox_qss = ws_side_checkbox_qss

PAGE_BG = DS_PAGE
DAILY_STYLE = ws_card_qss()
COMPANY_STYLE = DAILY_STYLE
NORMAL_STYLE = DAILY_STYLE
_SECTION_PLAIN_WRAP_QSS = "background: transparent; border: none;"
