"""网页 Agent 深色主题 — 对齐 Runtime Studio 风格。"""

from __future__ import annotations

WA_FONT = '"Microsoft YaHei UI", "PingFang SC", "Noto Sans SC", sans-serif'
WA_FONT_PX = 15

BG_ROOT = "#0d1117"
BG_PANEL = "#161b22"
BG_NAV = "#010409"
BG_INPUT = "#0d1117"
BORDER = "#30363d"
TEXT = "#e6edf3"
TEXT_MUTED = "#8b949e"
ACCENT = "#58a6ff"
ACCENT_GREEN = "#3fb950"
ACCENT_ORANGE = "#f0883e"
PRIMARY_BTN = "#238636"
PRIMARY_BTN_HOVER = "#2ea043"

PHASE_COLORS = {
    "idle": TEXT_MUTED,
    "searching": ACCENT_ORANGE,
    "generating": ACCENT,
    "completed": ACCENT_GREEN,
}

SIDEBAR_ASSISTANT_W = 220
SIDEBAR_CONV_W = 240


def wa_global_qss() -> str:
    return f"""
QWidget#WebAgentRoot {{
    background-color: {BG_ROOT};
    color: {TEXT};
    font-family: {WA_FONT};
    font-size: {WA_FONT_PX}px;
}}
QWidget#WebAgentSidebar, QWidget#WebAgentConvSidebar {{
    background-color: {BG_NAV};
    border-right: 1px solid {BORDER};
}}
QWidget#WebAgentChatPanel {{
    background-color: {BG_ROOT};
}}
QWidget#WebAgentStatusBar {{
    background-color: {BG_PANEL};
    border-bottom: 1px solid {BORDER};
}}
QLabel#WebAgentTitle {{
    font-size: 17px;
    font-weight: 700;
    color: {TEXT};
    padding: 10px 12px 4px 12px;
}}
QLabel#WebAgentSection {{
    font-size: 13px;
    font-weight: 600;
    color: {TEXT_MUTED};
    padding: 8px 12px 4px 12px;
}}
QLabel#WebAgentMuted {{
    color: {TEXT_MUTED};
    font-size: 13px;
}}
QLabel#WebAgentStatus {{
    color: {TEXT_MUTED};
    font-size: 13px;
    padding: 6px 12px;
}}
QListWidget#WebAgentList {{
    background: transparent;
    border: none;
    outline: none;
    font-size: {WA_FONT_PX}px;
}}
QListWidget#WebAgentList::item {{
    padding: 9px 12px;
    border-radius: 6px;
    margin: 2px 8px;
    color: #c9d1d9;
}}
QListWidget#WebAgentList::item:selected {{
    background-color: #21262d;
    color: {ACCENT};
}}
QListWidget#WebAgentList::item:hover {{
    background-color: #161b22;
}}
QPushButton#WebAgentPrimaryBtn {{
    background-color: {PRIMARY_BTN};
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 8px 14px;
    font-weight: 600;
    font-size: {WA_FONT_PX}px;
}}
QPushButton#WebAgentPrimaryBtn:hover {{
    background-color: {PRIMARY_BTN_HOVER};
}}
QPushButton#WebAgentPrimaryBtn:disabled {{
    background-color: #21262d;
    color: {TEXT_MUTED};
}}
QPushButton#WebAgentGhostBtn {{
    background-color: #21262d;
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px 12px;
    font-size: {WA_FONT_PX}px;
}}
QPushButton#WebAgentGhostBtn:hover {{
    background-color: {BORDER};
}}
QPushButton#WebAgentIconBtn {{
    background: transparent;
    color: {TEXT_MUTED};
    border: none;
    border-radius: 4px;
    padding: 4px 8px;
    font-size: 13px;
}}
QPushButton#WebAgentIconBtn:hover {{
    background-color: #21262d;
    color: {TEXT};
}}
QCheckBox#WebAgentCheck {{
    color: {TEXT_MUTED};
    font-size: 13px;
    spacing: 6px;
    padding: 4px 12px;
}}
QCheckBox#WebAgentCheck::indicator {{
    width: 14px;
    height: 14px;
    border: 1px solid {BORDER};
    border-radius: 3px;
    background: {BG_INPUT};
}}
QCheckBox#WebAgentCheck::indicator:checked {{
    background: {PRIMARY_BTN};
    border-color: {PRIMARY_BTN};
}}
QLineEdit, QTextEdit, QPlainTextEdit {{
    background-color: {BG_INPUT};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 8px 10px;
    font-size: {WA_FONT_PX}px;
    selection-background-color: #264f78;
}}
QTextBrowser#WebAgentChatView {{
    background-color: {BG_ROOT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 10px;
    font-size: {WA_FONT_PX}px;
}}
QFrame#WebAgentCard {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER};
    border-radius: 8px;
}}
QSplitter::handle {{
    background-color: #21262d;
    width: 2px;
}}
QScrollBar:vertical {{
    background: {BG_ROOT};
    width: 10px;
}}
QScrollBar::handle:vertical {{
    background: {BORDER};
    border-radius: 4px;
    min-height: 24px;
}}
"""
