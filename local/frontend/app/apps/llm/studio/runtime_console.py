"""Runtime Console / Trace 底部面板。"""

from __future__ import annotations

from PySide2.QtWidgets import QLabel, QPlainTextEdit, QVBoxLayout, QWidget


class RuntimeConsole(QWidget):
    def __init__(self, ctx, parent=None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self.setObjectName("StudioConsole")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 2, 8, 4)
        lay.setSpacing(2)
        head = QLabel("运行控制台 — 场景与对话的执行日志将显示在此")
        head.setStyleSheet("font-size:16px;font-weight:600;color:#8b949e;")
        lay.addWidget(head)
        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(500)
        self._log.setPlaceholderText("等待场景或对话运行…")
        self._log.setFixedHeight(52)
        lay.addWidget(self._log)
        ctx.trace.changed.connect(self._sync_traces)
        ctx.events.trace.connect(self._on_event_trace)
        ctx.events.error.connect(lambda m: self.append(f"[错误] {m}"))
        ctx.events.scene_run.connect(lambda p: self.append(f"[场景] {p.get('scene_id', '')} 成功={p.get('ok')}"))
        ctx.events.chat_run.connect(lambda p: self.append(f"[对话] 角色={p.get('role_id', '')}"))

    def append(self, line: str) -> None:
        self._log.appendPlainText(str(line or ""))

    def _on_event_trace(self, payload: dict) -> None:
        self.append(f"[追踪] {payload.get('title', '')} ({payload.get('status', '')})")

    def _sync_traces(self) -> None:
        items = self._ctx.trace.items[:8]
        if not items:
            return
        latest = items[0]
        self.append(f"── {latest.get('time', '')} {latest.get('title', '')} [{latest.get('status', '')}]")
