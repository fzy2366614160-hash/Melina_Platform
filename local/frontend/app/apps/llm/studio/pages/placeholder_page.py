"""占位页 — Workflows / Scheduler。"""

from __future__ import annotations

from PySide2.QtWidgets import QLabel, QVBoxLayout, QWidget

from app.apps.llm.studio.context import StudioContext


class PlaceholderPage(QWidget):
    def __init__(self, ctx: StudioContext, title: str, hint: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("StudioPage")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 24)
        head = QLabel(title)
        head.setStyleSheet("font-size:20px;font-weight:700;color:#e6edf3;")
        lay.addWidget(head)
        sub = QLabel(hint)
        sub.setObjectName("StudioMuted")
        sub.setWordWrap(True)
        lay.addWidget(sub)
        lay.addStretch(1)
