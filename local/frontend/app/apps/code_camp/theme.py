"""代码训练营主题 — 平台字号 + GitHub 深色色板（模块既有风格，禁止第二套字号）。"""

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

# Colors — keep Code Camp GitHub-dark brand (P2: one theme module, not a second font scale)
BG_WINDOW = "#0d1117"
BG_PANEL = "#161b22"
BG_CARD = "#1c2128"
BG_INPUT = "#0d1117"
BORDER = "rgba(255,255,255,0.12)"
TEXT = "#e6edf3"
TEXT_MUTED = "#8b949e"
ACCENT = "#58a6ff"
PRIMARY = "#238636"
PRIMARY_HOVER = "#2ea043"
BTN_BG = "#21262d"
BTN_HOVER = "#30363d"
DISABLED = "#484f58"


def root_qss() -> str:
    return (
        f"CodeCampWindow, QWidget#codeCampRoot {{ background:{BG_WINDOW}; color:{TEXT}; "
        f"font-family:'{FONT_FAMILY}'; }}"
    )


def panel_frame_qss(*, right_border: bool = True) -> str:
    border = f"border-right:1px solid {BORDER};" if right_border else ""
    return f"QFrame {{ background:{BG_PANEL}; {border} }}"


def toolbar_qss() -> str:
    return f"background:{BG_PANEL}; border-bottom:1px solid {BORDER};"


def section_title_css() -> str:
    return label_css(FONT_XS, TEXT_MUTED, weight=700, extra="letter-spacing:1px; padding-bottom:4px;")


def doc_title_css() -> str:
    return label_css(FONT_EMPH, TEXT, weight=700)


def l2_title_css() -> str:
    return label_css(FONT_H3, TEXT, weight=700)


def body_css() -> str:
    return label_css(FONT_BODY, TEXT)


def muted_css() -> str:
    return label_css(FONT_XS, TEXT_MUTED)


def btn_qss() -> str:
    return (
        f"QPushButton {{ font-family:'{FONT_FAMILY}'; font-size:{FONT_BODY}px; background:{BTN_BG}; "
        f"color:{TEXT}; border:1px solid rgba(255,255,255,0.15); border-radius:6px; padding:6px 12px; }}"
        f"QPushButton:hover {{ background:{BTN_HOVER}; }}"
        f"QPushButton:disabled {{ color:{DISABLED}; }}"
    )


def btn_primary_qss() -> str:
    return (
        f"QPushButton {{ font-family:'{FONT_FAMILY}'; font-size:{FONT_BODY}px; font-weight:600; "
        f"background:{PRIMARY}; color:#fff; border:none; border-radius:6px; padding:8px 14px; }}"
        f"QPushButton:hover {{ background:{PRIMARY_HOVER}; }}"
        f"QPushButton:disabled {{ background:{BTN_BG}; color:{DISABLED}; }}"
    )


def btn_add_qss() -> str:
    return (
        f"QPushButton {{ font-family:'{FONT_FAMILY}'; font-size:{FONT_XS}px; background:transparent; "
        f"color:{TEXT_MUTED}; border:1px dashed rgba(255,255,255,0.18); border-radius:6px; padding:8px 10px; }}"
        f"QPushButton:hover {{ background:{BTN_BG}; color:{ACCENT}; border-color:{ACCENT}; }}"
    )


def lang_input_qss() -> str:
    return (
        f"QLineEdit {{ font-family:'{FONT_FAMILY}'; background:transparent; color:{ACCENT}; border:none; "
        f"padding:0; font-size:{FONT_XS}px; font-weight:700; }}"
        f"QLineEdit:focus {{ border-bottom:1px solid {ACCENT}; }}"
    )


def problem_node_qss(active: bool, passed: bool) -> str:
    if passed:
        bg = "#14532d"
        color = "#dcfce7"
        edge = "#4ade80" if active else "#166534"
        hover = "#166534"
    elif active:
        bg = "#1f3a5f"
        color = ACCENT
        edge = ACCENT
        hover = "#244872"
    else:
        bg = "transparent"
        color = TEXT_MUTED
        edge = "transparent"
        hover = BTN_BG
    return (
        f"QPushButton {{ font-family:'{FONT_FAMILY}'; background:{bg}; color:{color}; "
        f"border:none; border-left:3px solid {edge}; "
        f"border-radius:6px; padding:8px 10px; text-align:left; font-size:{FONT_BODY}px; }}"
        f"QPushButton:hover {{ background:{hover}; color:{TEXT}; }}"
    )


def tree_l1_qss(active: bool) -> str:
    """一级：考点。比题目行更高、字也大一档。"""
    bg = "#1f3a5f" if active else "transparent"
    color = ACCENT if active else TEXT
    edge = ACCENT if active else "transparent"
    hover = "#244872" if active else BTN_BG
    return (
        f"QPushButton {{ font-family:'{FONT_FAMILY}'; background:{bg}; color:{color}; "
        f"border:none; border-left:3px solid {edge}; "
        f"border-radius:6px; padding:10px 12px; text-align:left; font-size:{FONT_EMPH}px; font-weight:600; }}"
        f"QPushButton:hover {{ background:{hover}; color:{TEXT}; }}"
    )


def nav_btn_qss(active: bool, *, full_width: bool = False) -> str:
    bg = "#1f3a5f" if active else "transparent"
    color = ACCENT if active else TEXT_MUTED
    edge = ACCENT if active else "transparent"
    align = "left" if full_width else "center"
    hover = "#244872" if active else BTN_BG
    return (
        f"QPushButton {{ font-family:'{FONT_FAMILY}'; background:{bg}; color:{color}; "
        f"border:none; border-left:3px solid {edge}; "
        f"border-radius:6px; padding:8px 10px; text-align:{align}; font-size:{FONT_BODY}px; }}"
        f"QPushButton:hover {{ background:{hover}; color:{TEXT}; }}"
    )


def text_edit_qss() -> str:
    return (
        f"QPlainTextEdit {{ font-family:'{FONT_FAMILY}'; background:transparent; color:{TEXT}; "
        f"border:none; padding:0; font-size:{FONT_BODY}px; }}"
    )


def code_edit_qss() -> str:
    return (
        f"QPlainTextEdit {{ background:{BG_INPUT}; color:#c9d1d9; border:1px solid {BORDER}; "
        f"border-radius:6px; padding:8px; }}"
    )


def ask_input_qss() -> str:
    return (
        f"QLineEdit {{ font-family:'{FONT_FAMILY}'; font-size:{FONT_BODY}px; background:{BG_INPUT}; "
        f"color:{TEXT}; border:1px solid {BORDER}; border-radius:6px; padding:6px 10px; }}"
    )


def quiz_card_qss() -> str:
    return f"QFrame {{ background:{BG_CARD}; border:1px solid {BORDER}; border-radius:8px; margin-bottom:6px; }}"


# Re-exports for callers
__all__ = [
    "FONT_BODY",
    "FONT_EMPH",
    "FONT_H2",
    "FONT_H3",
    "FONT_PAGE",
    "FONT_XS",
    "BG_WINDOW",
    "BG_PANEL",
    "BG_CARD",
    "BORDER",
    "TEXT",
    "TEXT_MUTED",
    "ACCENT",
]
