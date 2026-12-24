"""Runtime Trace Timeline。"""

from __future__ import annotations

from PySide2.QtCore import Qt
from PySide2.QtWidgets import QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from app.apps.llm.studio.context import StudioContext
from app.apps.llm.studio.widgets.cards import PipelineWidget


class TracePage(QWidget):
    def __init__(self, ctx: StudioContext, parent=None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self.setObjectName("StudioPage")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        head = QLabel("Runtime Trace")
        head.setStyleSheet("font-size:20px;font-weight:700;color:#e6edf3;")
        lay.addWidget(head)
        self._list = QListWidget()
        self._list.itemClicked.connect(self._on_select)
        lay.addWidget(self._list, 1)
        self._pipeline_host = QVBoxLayout()
        lay.addLayout(self._pipeline_host)
        ctx.trace.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        self._list.clear()
        for tr in self._ctx.trace.items:
            item = QListWidgetItem(f"{tr.get('time', '')}  {tr.get('title', '')}  [{tr.get('status', '')}]")
            item.setData(Qt.UserRole, str(tr.get("id", "")))
            self._list.addItem(item)
        if self._ctx.trace.items:
            self._list.setCurrentRow(0)
            self._show_trace(self._ctx.trace.items[0])

    def _on_select(self, item: QListWidgetItem) -> None:
        tid = str(item.data(Qt.UserRole) or "")
        tr = self._ctx.trace.get(tid)
        if tr:
            self._show_trace(tr)
            self._ctx.selection.select("trace", tid, tr)

    def _show_trace(self, tr: dict) -> None:
        while self._pipeline_host.count():
            item = self._pipeline_host.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        spans = tr.get("spans") or []
        labels = [str(s.get("label", s.get("type", ""))) for s in spans if isinstance(s, dict)]
        if labels:
            self._pipeline_host.addWidget(PipelineWidget(labels))
