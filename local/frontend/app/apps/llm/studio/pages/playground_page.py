"""Playground — Agent Debug（弱化聊天）。"""

from __future__ import annotations

from typing import Any, Dict, List

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
    QMessageBox,
)

from app.apps.llm.studio.context import StudioContext
from app.apps.llm.studio.workers import PlaygroundChatThread
from app.common.agent.role_runtime import resolve_role_limits


class PlaygroundPage(QWidget):
    def __init__(self, ctx: StudioContext, parent=None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._history: List[Dict[str, Any]] = []
        self._thread = None
        self._stats = ctx.stats

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        head = QLabel("Agent Playground")
        head.setStyleSheet("font-size:18px;font-weight:700;color:#e6edf3;")
        lay.addWidget(head)
        sub = QLabel("Debug roles and runtime — not the primary workspace.")
        sub.setObjectName("StudioMuted")
        lay.addWidget(sub)

        bar = QHBoxLayout()
        self._role_combo = QComboBox()
        bar.addWidget(QLabel("Role"))
        bar.addWidget(self._role_combo, 1)
        self._btn_send = QPushButton("Run Chat")
        self._btn_send.setObjectName("StudioPrimaryBtn")
        self._btn_send.clicked.connect(self._send)
        self._btn_clear = QPushButton("Clear")
        self._btn_clear.setObjectName("StudioGhostBtn")
        self._btn_clear.clicked.connect(self._clear)
        bar.addWidget(self._btn_send)
        bar.addWidget(self._btn_clear)
        lay.addLayout(bar)

        split = QSplitter(Qt.Horizontal)
        self._chat = QPlainTextEdit()
        self._chat.setReadOnly(True)
        self._trace = QPlainTextEdit()
        self._trace.setReadOnly(True)
        split.addWidget(self._chat)
        split.addWidget(self._trace)
        split.setSizes([360, 640])
        lay.addWidget(split, 1)

        self._input = QPlainTextEdit()
        self._input.setPlaceholderText("Test message…")
        self._input.setMaximumHeight(80)
        lay.addWidget(self._input)

        ctx.roles.changed.connect(self._reload_roles)
        self._reload_roles()

    def _reload_roles(self) -> None:
        self._role_combo.clear()
        for r in self._ctx.roles.roles:
            self._role_combo.addItem(str(r.get("name", r.get("id", ""))), str(r.get("id", "")))
        active = self._ctx.roles.active_id
        idx = self._role_combo.findData(active)
        if idx >= 0:
            self._role_combo.setCurrentIndex(idx)

    def _clear(self) -> None:
        self._history.clear()
        self._chat.clear()
        self._trace.clear()

    def _send(self) -> None:
        text = self._input.toPlainText().strip()
        if not text:
            return
        if self._thread and self._thread.isRunning():
            QMessageBox.information(self, "Busy", "Previous run in progress.")
            return
        role_id = str(self._role_combo.currentData() or "")
        role = self._ctx.roles.find(role_id)
        if not role:
            QMessageBox.warning(self, "Role", "Select a role.")
            return
        model = self._ctx.roles.find_model(str(role.get("model_id", "")))
        if not model or not str(model.get("api_key", "")).strip():
            QMessageBox.warning(self, "Model", "Role has no valid model.")
            return
        memory = max(0, int(role.get("memory_turns", 10) or 10))
        req_history = self._history[-(memory * 2) :] if memory else []
        app_id = str(role.get("app_id", "llm_chat") or "llm_chat")
        config = {
            "enable_function_call": True,
            "llm_output_token_limit": resolve_role_limits(role)["output_token_limit"],
            "temperature": 0.7,
        }
        role_payload = dict(role)
        self._chat.appendPlainText(f"\n[user] {text}")
        self._input.clear()
        self._pending_user = text
        self._btn_send.setEnabled(False)
        self._thread = PlaygroundChatThread(
            model_info=model,
            role_info=role_payload,
            config=config,
            stats=self._stats,
            history=req_history,
            user_input=text,
            project_root=self._ctx.project_root,
            app_id=app_id,
            role_id=role_id,
        )
        self._thread.success.connect(self._on_success)
        self._thread.error.connect(self._on_error)
        self._thread.finished.connect(lambda: self._btn_send.setEnabled(True))
        self._thread.start()

    def _on_success(self, answer: str, new_stats: object, meta: object) -> None:
        self._chat.appendPlainText(f"[assistant] {answer}")
        user_text = getattr(self, "_pending_user", "")
        if user_text:
            self._history.append({"role": "user", "content": user_text})
        self._history.append({"role": "assistant", "content": answer})
        if isinstance(new_stats, dict):
            self._stats = dict(new_stats)
            self._ctx.save_stats(self._stats)
        m = meta if isinstance(meta, dict) else {}
        trace = str(m.get("execution_trace", "") or "")
        self._trace.setPlainText(trace)
        tid = self._ctx.trace.add(
            mode="chat_runtime",
            title=f"Chat {self._role_combo.currentText()}",
            status="ok",
            detail=trace,
            meta=m,
        )
        self._ctx.events.emit_chat_run({"role_id": str(self._role_combo.currentData() or ""), "trace_id": tid})
        self._ctx.events.emit_trace({"id": tid, "title": "Chat", "status": "ok"})
        refresh = normalize_refresh_apps(m.get("refresh_apps"))
        if refresh:
            self._ctx.events.emit_refresh_apps(refresh)
            if self._ctx.agent_shell:
                dispatch_desktop_refresh(self._ctx.agent_shell, refresh)

    def _on_error(self, message: str) -> None:
        self._chat.appendPlainText(f"[error] {message}")
        self._ctx.trace.add(mode="chat_runtime", title="Chat error", status="error", detail=message)
        self._ctx.events.emit_error(message)
