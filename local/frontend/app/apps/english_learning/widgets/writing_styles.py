"""写作模块共享 QSS（WritingApp / BlockFlowEditor  canonical）。"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_H3, FONT_PAGE

CSS_BORDERLESS = (
    "QTextEdit { background:transparent; color:#e2e8f0; border:none; "
    "padding:10px 6px; font-size:" + str(FONT_H3) + "px; }"
)

CSS_TITLE = (
    "QTextEdit { background:transparent; color:#f8fafc; border:none; "
    "padding:2px 2px; font-size:" + str(FONT_PAGE) + "px; font-weight:800; }"
)

CSS_FIELD = (
    "QTextEdit, QLineEdit, QComboBox { background:#0f172a; color:#e2e8f0; "
    "border:1px solid #334155; border-radius:8px; padding:8px 10px; font-size:"
    + str(FONT_BODY) + "px; }"
)

BTN_PRIMARY = (
    "QPushButton { background:#2563eb; color:#ffffff; border:none; border-radius:6px; "
    "padding:8px 16px; min-height:36px; font-size:" + str(FONT_BODY) + "px; font-weight:700; }"
    "QPushButton:hover { background:#1d4ed8; }"
    "QPushButton:disabled { background:#334155; color:#94a3b8; }"
)

BTN_GHOST = (
    "QPushButton { background:#1e293b; color:#e2e8f0; border:1px solid #475569; "
    "border-radius:6px; padding:8px 16px; min-height:36px; font-size:" + str(FONT_BODY) + "px; }"
    "QPushButton:hover { border-color:#3b82f6; }"
)

CSS_BORDERLESS_COMPACT = (
    "QTextEdit { background:transparent; color:#e2e8f0; border:none; "
    "padding:8px 4px; font-size:" + str(FONT_BODY) + "px; }"
)

BTN_PRIMARY_COMPACT = (
    "QPushButton { background:#2563eb; color:white; border:none; border-radius:6px; "
    "padding:8px 12px; min-height:36px; font-size:" + str(FONT_BODY) + "px; font-weight:700; }"
    "QPushButton:hover { background:#1d4ed8; }"
)

BTN_GHOST_COMPACT = (
    "QPushButton { background:#1e293b; color:#e2e8f0; border:1px solid #475569; "
    "border-radius:6px; padding:8px 12px; min-height:36px; font-size:" + str(FONT_BODY) + "px; }"
)
