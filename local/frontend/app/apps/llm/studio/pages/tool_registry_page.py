"""Tool Registry — Runtime Capability Control。"""

from __future__ import annotations

from PySide2.QtCore import Qt
from PySide2.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from app.apps.llm.studio.context import StudioContext
from app.apps.llm.studio.widgets.cards import badge, status_dot, studio_card

_RISK_LABELS = {"read": "只读", "write": "写入", "delete": "删除·需确认"}
_RISK_COLORS = {"read": "#1f6f43", "write": "#9a6700", "delete": "#b62324"}


class ToolRegistryPage(QWidget):
    def __init__(self, ctx: StudioContext, parent=None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self.setObjectName("StudioPage")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        self._body = QWidget()
        self._body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        scroll.setWidget(self._body)
        outer.addWidget(scroll)
        self._grid = QGridLayout(self._body)
        self._grid.setContentsMargins(16, 16, 16, 16)
        self._grid.setSpacing(12)
        ctx.catalog.loaded.connect(self.refresh)
        ctx.roles.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        head = QLabel("Tool Registry")
        head.setStyleSheet("font-size:20px;font-weight:700;color:#e6edf3;")
        self._grid.addWidget(head, 0, 0, 1, 2)
        sub = QLabel("Runtime capability permissions — tools are registered in backend Python code.")
        sub.setObjectName("StudioMuted")
        self._grid.addWidget(sub, 1, 0, 1, 2)
        row = 2
        col = 0
        for t in self._ctx.catalog.tools:
            tid = str(t.get("id", ""))
            card, lay = studio_card(tid, str(t.get("description", "")))
            meta = QHBoxLayout()
            meta.addWidget(status_dot(t.get("handler_status", "ok") == "ok"))
            meta.addWidget(badge(str(t.get("group", "")), "#21262d"))
            if t.get("scene_only"):
                meta.addWidget(badge("scene_only", "#6e40c9"))
            risk = str(t.get("risk") or "")
            if risk:
                meta.addWidget(badge(_RISK_LABELS.get(risk, risk), _RISK_COLORS.get(risk, "#21262d")))
            meta.addStretch(1)
            lay.addLayout(meta)
            roles = self._ctx.roles.roles_using_tool(tid)
            lay.addWidget(QLabel(f"Used by: {', '.join(roles) or '—'}"))
            lay.addWidget(QLabel(f"permissions: {', '.join(t.get('permissions') or [])}"))
            btn_row = QHBoxLayout()
            btn_schema = QPushButton("Schema")
            btn_schema.setObjectName("StudioGhostBtn")
            btn_schema.clicked.connect(lambda _=False, x=tid: self._ctx.selection.select("tool", x, self._ctx.catalog.tool_by_id(x) or {}))
            btn_row.addWidget(btn_schema)
            btn_row.addStretch(1)
            lay.addLayout(btn_row)
            card.mousePressEvent = lambda _e, x=tid: self._ctx.selection.select("tool", x, self._ctx.catalog.tool_by_id(x) or {})
            self._grid.addWidget(card, row, col)
            col += 1
            if col > 1:
                col = 0
                row += 1
