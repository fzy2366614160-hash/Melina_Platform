"""Phase 1 占位 Dialog（Phase 2+ 替换为真实业务）。"""

from __future__ import annotations

from PySide2.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout

from app.apps.ppt_studio.ppt_studio_theme import ppt_header_btn
from app.apps.tasks.work_system_theme import DS_PAGE


class PptPlaceholderDialog(QDialog):
    def __init__(self, title: str, message: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(420, 200)
        self.setStyleSheet(f"QDialog {{ background:{DS_PAGE}; color:#e2e8f0; }}")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(16)

        t = QLabel(title)
        t.setStyleSheet("font-size:16px;font-weight:700;color:#ffffff;")
        lay.addWidget(t)

        msg = QLabel(message)
        msg.setWordWrap(True)
        msg.setStyleSheet("font-size:13px;color:#94a3b8;")
        lay.addWidget(msg)

        lay.addStretch(1)
        btn = QPushButton("知道了")
        btn.setStyleSheet(ppt_header_btn())
        btn.clicked.connect(self.accept)
        lay.addWidget(btn)
