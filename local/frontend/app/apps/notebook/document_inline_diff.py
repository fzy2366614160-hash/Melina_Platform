"""Cursor 式内联 diff：在文稿内高亮待改区域，Accept 后局部替换（保留其余格式）。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide2.QtCore import QEvent, QPoint, QObject, Qt, Signal
from PySide2.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide2.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.apps.notebook.document_edit_utils import apply_replacements_in_editor
from app.common.typography import FONT_SM, FONT_XS, label_css


class DocumentInlineDiffController(QWidget):
    """内联 diff 浮层；父控件为编辑区 viewport。"""
    """附着在 QTextEdit 上的内联 diff 控制器（工具条浮在编辑区右下角）。"""

    accepted = Signal(object)
    rejected = Signal(object)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._editor: Optional[QTextEdit] = None
        self._action: Dict[str, Any] = {}
        self._base_selections: List = []

        self.setVisible(False)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            "DocumentInlineDiffController { background:#0b1220; border:1px solid #1e3a5f; "
            "border-radius:10px; padding:6px 8px; }"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(6)

        self._lbl_summary = QLabel("")
        self._lbl_summary.setWordWrap(True)
        self._lbl_summary.setStyleSheet(label_css(FONT_SM, "#93c5fd", weight=700))
        root.addWidget(self._lbl_summary, 0)

        self._lbl_hint = QLabel("")
        self._lbl_hint.setWordWrap(True)
        self._lbl_hint.setMaximumHeight(72)
        self._lbl_hint.setStyleSheet(
            label_css(FONT_XS, "#94a3b8", extra="font-family:Consolas,'Microsoft YaHei UI',monospace;")
        )
        root.addWidget(self._lbl_hint, 0)

        row = QHBoxLayout()
        row.addStretch(1)
        self._btn_reject = QPushButton("Undo")
        self._btn_accept = QPushButton("Keep")
        btn_style = "QPushButton { padding:5px 12px; border-radius:6px; font-weight:700; min-height:26px; }"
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
        row.addWidget(self._btn_reject, 0)
        row.addWidget(self._btn_accept, 0)
        root.addLayout(row)

    def bind_editor(self, editor: Optional[QTextEdit]) -> None:
        if self._editor is not None and self._editor is not editor:
            if self._editor.viewport() is not None:
                self._editor.viewport().removeEventFilter(self)
            self.clear()
        self._editor = editor
        if editor is not None:
            self.setParent(editor.viewport())
            editor.viewport().installEventFilter(self)
            self.raise_()
            self._reposition()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # type: ignore[override]
        if (
            self._editor is not None
            and obj is self._editor.viewport()
            and event.type() == QEvent.Resize
            and self.isVisible()
        ):
            self._reposition()
        return super().eventFilter(obj, event)

    def show_proposal(self, editor: QTextEdit, action: Dict[str, Any]) -> None:
        if not isinstance(action, dict) or action.get("action") != "propose_edit":
            return
        self.bind_editor(editor)
        assert self._editor is not None
        self._action = dict(action)
        self._base_selections = list(self._editor.extraSelections())
        self._apply_inline_highlights()
        summary = str(action.get("summary", "") or "文稿修改")
        self._lbl_summary.setText(summary)
        self._lbl_hint.setText(self._build_change_hint(action))
        self.setVisible(True)
        self._reposition()

    def clear(self) -> None:
        self._action = {}
        if self._editor is not None:
            self._editor.setExtraSelections(self._base_selections)
        self._base_selections = []
        self.setVisible(False)

    def current_action(self) -> Dict[str, Any]:
        return dict(self._action)

    def _reposition(self) -> None:
        if self._editor is None:
            return
        margin = 10
        vp = self._editor.viewport()
        w = min(360, max(280, vp.width() - margin * 2))
        self.setFixedWidth(w)
        self.adjustSize()
        x = max(margin, vp.width() - self.width() - margin)
        y = max(margin, vp.height() - self.height() - margin)
        self.move(QPoint(x, y))

    def _build_change_hint(self, action: Dict[str, Any]) -> str:
        lines: List[str] = []
        for idx, item in enumerate(action.get("replacements") or []):
            if not isinstance(item, dict):
                continue
            old_text = str(item.get("old_text", "") or "")
            new_text = str(item.get("new_text", "") or "")
            old_preview = old_text.replace("\n", " ↵ ")[:80]
            new_preview = new_text.replace("\n", " ↵ ")[:80]
            lines.append(f"− {old_preview}")
            lines.append(f"+ {new_preview}")
            if idx >= 2:
                lines.append("…")
                break
        return "\n".join(lines) if lines else "（无有效替换块）"

    def _apply_inline_highlights(self) -> None:
        if self._editor is None:
            return
        doc = self._editor.document()
        extra = list(self._base_selections)
        del_fmt = QTextCharFormat()
        del_fmt.setBackground(QColor("#450a0a"))
        del_fmt.setForeground(QColor("#fecaca"))
        del_fmt.setProperty(QTextCharFormat.FullWidthSelection, True)
        for item in self._action.get("replacements") or []:
            if not isinstance(item, dict):
                continue
            old_text = str(item.get("old_text", "") or "")
            if not old_text:
                continue
            found = doc.find(old_text, 0)
            if found.isNull():
                continue
            if not extra or len(extra) == len(self._base_selections):
                self._editor.setTextCursor(found)
                self._editor.ensureCursorVisible()
            sel_del = QTextEdit.ExtraSelection()
            sel_del.format = del_fmt
            sel_del.cursor = found
            extra.append(sel_del)
        self._editor.setExtraSelections(extra)

    def _emit_accept(self) -> None:
        if not self._action or self._editor is None:
            self.clear()
            return
        action = dict(self._action)
        self._editor.setExtraSelections(self._base_selections)
        self._base_selections = []
        apply_replacements_in_editor(self._editor, action.get("replacements") or [])
        self.accepted.emit(action)
        self.clear()

    def _emit_reject(self) -> None:
        if self._action:
            self.rejected.emit(dict(self._action))
        self.clear()
