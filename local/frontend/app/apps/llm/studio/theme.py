"""Runtime Studio 深色主题。"""

STUDIO_FONT_FAMILY = '"Microsoft YaHei UI", "PingFang SC", "Noto Sans SC", sans-serif'
STUDIO_FONT_MIN_PX = 16

STUDIO_OBJECT_COLORS = {
    "role": "#58a6ff",
    "scene": "#a371f7",
    "tool": "#3fb950",
    "skill": "#f0883e",
    "model": "#8b949e",
    "trace": "#79c0ff",
}

STUDIO_STYLESHEET = f"""
QWidget#StudioRoot, QWidget#StudioMain, QWidget#StudioPage {{
    background-color: #0d1117;
    color: #e6edf3;
    font-family: {STUDIO_FONT_FAMILY};
    font-size: {STUDIO_FONT_MIN_PX}px;
}}
QWidget#StudioNav {{
    background-color: #010409;
    border-right: 1px solid #30363d;
    font-size: {STUDIO_FONT_MIN_PX}px;
}}
QWidget#StudioInspector {{
    background-color: #161b22;
    border-left: 1px solid #30363d;
    font-size: {STUDIO_FONT_MIN_PX}px;
}}
QWidget#StudioConsole {{
    background-color: #0d1117;
    border-top: 1px solid #30363d;
    font-size: {STUDIO_FONT_MIN_PX}px;
}}
QWidget#StudioStatusBar {{
    background-color: #161b22;
    border-bottom: 1px solid #30363d;
    font-size: {STUDIO_FONT_MIN_PX}px;
}}
QLabel#StudioTitle {{
    font-size: 18px;
    font-weight: 700;
    color: #e6edf3;
    padding: 8px 12px;
}}
QLabel#StudioSection {{
    font-size: {STUDIO_FONT_MIN_PX}px;
    font-weight: 700;
    color: #8b949e;
    padding: 12px 12px 4px 12px;
}}
QLabel#StudioMuted {{
    color: #8b949e;
    font-size: {STUDIO_FONT_MIN_PX}px;
}}
QListWidget#StudioNavList {{
    background: transparent;
    border: none;
    outline: none;
    font-size: {STUDIO_FONT_MIN_PX}px;
}}
QListWidget#StudioNavList::item {{
    padding: 8px 12px;
    border-radius: 6px;
    margin: 2px 8px;
    color: #c9d1d9;
}}
QListWidget#StudioNavList::item:selected {{
    background-color: #21262d;
    color: #58a6ff;
}}
QFrame#StudioCard {{
    background-color: #161b22;
    border: 1px solid #30363d;
    border-radius: 8px;
    font-size: {STUDIO_FONT_MIN_PX}px;
}}
QPushButton#StudioPrimaryBtn {{
    background-color: #238636;
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 8px 14px;
    font-weight: 600;
    font-size: {STUDIO_FONT_MIN_PX}px;
}}
QPushButton#StudioPrimaryBtn:hover {{
    background-color: #2ea043;
}}
QPushButton#StudioGhostBtn {{
    background-color: #21262d;
    color: #e6edf3;
    border: 1px solid #30363d;
    border-radius: 6px;
    padding: 6px 12px;
    font-size: {STUDIO_FONT_MIN_PX}px;
}}
QPushButton#StudioGhostBtn:hover {{
    background-color: #30363d;
}}
QPlainTextEdit, QTextEdit, QLineEdit, QComboBox, QSpinBox {{
    background-color: #0d1117;
    color: #e6edf3;
    border: 1px solid #30363d;
    border-radius: 6px;
    padding: 6px;
    font-size: {STUDIO_FONT_MIN_PX}px;
    selection-background-color: #264f78;
}}
QListWidget, QTreeWidget {{
    background-color: #0d1117;
    border: 1px solid #30363d;
    border-radius: 6px;
    font-size: {STUDIO_FONT_MIN_PX}px;
}}
QCheckBox {{
    spacing: 8px;
    color: #c9d1d9;
    font-size: {STUDIO_FONT_MIN_PX}px;
}}
QLabel {{
    font-size: {STUDIO_FONT_MIN_PX}px;
}}
QScrollBar:vertical {{
    background: #0d1117;
    width: 10px;
}}
QScrollBar::handle:vertical {{
    background: #30363d;
    border-radius: 4px;
    min-height: 24px;
}}
QSplitter::handle {{
    background-color: #21262d;
}}
"""
