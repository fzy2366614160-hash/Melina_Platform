"""Observability — 辅助监控（≤15%）。"""

from __future__ import annotations

from PySide2.QtWidgets import QLabel, QVBoxLayout, QWidget

from app.apps.llm.studio.context import StudioContext


class ObservabilityPage(QWidget):
    def __init__(self, ctx: StudioContext, parent=None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.addWidget(QLabel("Events & Cost"))
        self._summary = QLabel("")
        self._summary.setWordWrap(True)
        lay.addWidget(self._summary)
        lay.addStretch(1)
        ctx.trace.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        stats = self._ctx.stats
        total = stats.get("total") if isinstance(stats.get("total"), dict) else {}
        last = stats.get("last_turn") if isinstance(stats.get("last_turn"), dict) else {}
        errors = sum(1 for t in self._ctx.trace.items if t.get("status") == "error")
        self._summary.setText(
            f"Total tokens: {total.get('total_tokens', 0)}\n"
            f"Last turn: {last.get('total_tokens', 0)} tokens\n"
            f"Trace errors: {errors}\n"
            f"Trace entries: {len(self._ctx.trace.items)}\n\n"
            "Full cost dashboards are intentionally de-emphasized in Runtime Studio."
        )
