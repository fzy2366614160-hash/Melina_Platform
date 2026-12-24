"""Cursor 式文稿 diff 预览：Accept 后才写入编辑器。"""

from __future__ import annotations

from typing import Any, Dict, Optional

from PySide2.QtCore import Signal
from PySide2.QtWidgets import QHBoxLayout, QLabel, QPushButton, QTextEdit, QVBoxLayout, QWidget

from app.apps.notebook.document_edit_utils import build_diff_preview_html
from app.common.typography import FONT_BODY, FONT_SM, label_css


class DocumentDiffPreview(QWidget):
    accepted = Signal(object)
    rejected = Signal(object)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._action: Dict[str, Any] = {}
        self.setVisible(False)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        root.setSpacing(6)

        header = QHBoxLayout()
        self._lbl_title = QLabel("模型修改预览")
        self._lbl_title.setStyleSheet(label_css(FONT_SM, "#93c5fd", weight=700))
        header.addWidget(self._lbl_title, 0)
        header.addStretch(1)
        self._btn_reject = QPushButton("Reject")
        self._btn_accept = QPushButton("Accept")
        btn_style = (
            "QPushButton { padding:6px 14px; border-radius:6px; font-weight:700; min-height:28px; }"
        )
        self._btn_reject.setStyleSheet(
            btn_style + "QPushButton { background:#334155; color:#e2e8f0; border:1px solid #64748b; }"
            "QPushButton:hover { background:#475569; }"
        )
        self._btn_accept.setStyleSheet(
            btn_style + "QPushButton { background:#166534; color:#ecfdf5; border:1px solid #22c55e; }"
            "QPushButton:hover { background:#15803d; }"
        )
        self._btn_reject.clicked.connect(self._emit_reject)
        self._btn_accept.clicked.connect(self._emit_accept)
        header.addWidget(self._btn_reject, 0)
        header.addWidget(self._btn_accept, 0)
        root.addLayout(header)

        self._view = QTextEdit()
        self._view.setReadOnly(True)
        self._view.setMaximumHeight(220)
        self._view.setStyleSheet(
            "QTextEdit { background:#111827; color:#e2e8f0; border:1px solid #334155; "
            f"border-radius:8px; padding:8px; font-size:{FONT_BODY}px; }}"
        )
        root.addWidget(self._view, 0)

        self.setStyleSheet(
            "DocumentDiffPreview { background:#0b1220; border:1px solid #1e3a5f; border-radius:10px; padding:4px; }"
        )

    def show_proposal(self, action: Dict[str, Any]) -> None:
        if not isinstance(action, dict) or action.get("action") != "propose_edit":
            return
        self._action = dict(action)
        self._view.setHtml(build_diff_preview_html(self._action))
        self.setVisible(True)

    def clear(self) -> None:
        self._action = {}
        self._view.clear()
        self.setVisible(False)

    def current_action(self) -> Dict[str, Any]:
        return dict(self._action)

    def _emit_accept(self) -> None:
        if self._action:
            self.accepted.emit(dict(self._action))
        self.clear()

    def _emit_reject(self) -> None:
        if self._action:
            self.rejected.emit(dict(self._action))
        self.clear()
