"""右侧栏「网页对话模式」：走 web-agent API，不接平台 Agent/工具。"""

from __future__ import annotations

from html import escape
from typing import Any, Dict, List, Optional

from PySide2.QtCore import QObject, Signal, Slot
from PySide2.QtGui import QTextCursor
from PySide2.QtWidgets import QMessageBox, QTextEdit, QWidget

from app.apps.web_agent.api_client import WebAgentApiClient
from app.apps.web_agent.html_render import format_html_for_display
from app.apps.web_agent.theme import ACCENT_GREEN, PHASE_COLORS
from app.apps.web_agent.workers import (
    HEADLESS_LOGIN_REQUIRED_MSG,
    ChatThread,
    SessionStartThread,
    StatusPollThread,
)
from app.common.widgets.chat_scroll_follow import ChatScrollFollow

WEB_PANEL_STORAGE_PREFIX = "web_panel::"


def web_panel_storage_key(assistant_id: str) -> str:
    aid = str(assistant_id or "").strip() or "default"
    return f"{WEB_PANEL_STORAGE_PREFIX}{aid}"


class RightPanelWebModeController(QObject):
    """托管网页对话：连接浏览器、流式绘制、完成回调。"""

    statusChanged = Signal(str)
    sessionReadyChanged = Signal(bool)
    busyChanged = Signal(bool)
    assistantsLoaded = Signal(list)
    chatFinished = Signal(dict)
    chatFailed = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._client = WebAgentApiClient()
        self._assistant_id = ""
        self._assistant_name = "网页助手"
        self._conversation_id = ""
        self._session_ready = False
        self._connecting = False
        self._pending = False
        self._session_thread: Optional[SessionStartThread] = None
        self._poll_thread: Optional[StatusPollThread] = None
        self._chat_thread: Optional[ChatThread] = None
        self._chat_view: Optional[QTextEdit] = None
        self._scroll_follow: Optional[ChatScrollFollow] = None
        self._reply_anchor: Optional[int] = None
        self._reply_phase = "idle"
        self._reply_status = ""
        self._reply_text = ""
        self._reply_html = ""
        self._reply_done = False
        self._awaiting_fresh_stream = False
        self._host_for_dialogs: Optional[QWidget] = None

    @property
    def assistant_id(self) -> str:
        return self._assistant_id

    @property
    def assistant_name(self) -> str:
        return self._assistant_name

    @property
    def session_ready(self) -> bool:
        return self._session_ready

    @property
    def pending(self) -> bool:
        return self._pending

    @property
    def conversation_id(self) -> str:
        return self._conversation_id

    def set_conversation_id(self, conv_id: str) -> None:
        self._conversation_id = str(conv_id or "")

    def bind_chat_view(
        self,
        view: QTextEdit,
        host: QWidget,
        *,
        scroll_follow: Optional[ChatScrollFollow] = None,
    ) -> None:
        self._chat_view = view
        self._host_for_dialogs = host
        self._scroll_follow = scroll_follow

    def load_assistants(self) -> List[Dict[str, Any]]:
        items = self._client.list_assistants()
        self.assistantsLoaded.emit(items)
        return items

    def select_assistant(self, assistant_id: str, name: str = "") -> None:
        self._assistant_id = str(assistant_id or "").strip()
        if name:
            self._assistant_name = str(name)
        self._conversation_id = ""
        self._session_ready = False
        self.sessionReadyChanged.emit(False)

    def connect_session(self, *, show_browser: bool = True) -> None:
        if not self._assistant_id:
            self.statusChanged.emit("请先选择网页助手")
            return
        if self._connecting:
            return
        self._stop_poll()
        self._connecting = True
        self._session_ready = False
        self.sessionReadyChanged.emit(False)
        self.statusChanged.emit("正在连接浏览器…")
        self._session_thread = SessionStartThread(
            self._client,
            self._assistant_id,
            show_browser=show_browser,
        )
        self._session_thread.finished_ok.connect(self._on_session_ready)
        self._session_thread.failed.connect(self._on_session_failed)
        self._session_thread.headless_login_required.connect(self._on_headless_login)
        self._session_thread.start()

    def disconnect_session(self) -> None:
        if self._session_thread and self._session_thread.isRunning():
            self._session_thread.cancel()
            self._session_thread.wait(1500)
        self._stop_poll()
        if self._assistant_id and (self._session_ready or self._connecting):
            try:
                self._client.stop_session(self._assistant_id)
            except Exception:
                pass
        self._connecting = False
        self._session_ready = False
        self._pending = False
        self._awaiting_fresh_stream = False
        self.sessionReadyChanged.emit(False)
        self.busyChanged.emit(False)
        self.statusChanged.emit("已退出网页对话")

    def send_message(self, text: str) -> bool:
        msg = str(text or "").strip()
        if not msg:
            return False
        if not self._assistant_id:
            self.chatFailed.emit("未选择网页助手")
            return False
        if not self._session_ready:
            self.chatFailed.emit("请先连接浏览器（转入网页对话模式后自动连接）")
            return False
        if self._pending:
            return False
        self._pending = True
        self._awaiting_fresh_stream = True
        self.busyChanged.emit(True)
        self.statusChanged.emit("发送中…")
        if self._scroll_follow is not None:
            self._scroll_follow.enable()
        self._begin_live_reply()
        self._chat_thread = ChatThread(
            self._client,
            self._assistant_id,
            msg,
            conversation_id=self._conversation_id or None,
        )
        self._chat_thread.finished_ok.connect(self._on_chat_ok)
        self._chat_thread.failed.connect(self._on_chat_failed)
        self._chat_thread.start()
        return True

    def shutdown(self) -> None:
        self.disconnect_session()

    @Slot(dict)
    def _on_session_ready(self, status: dict) -> None:
        state = status.get("state", "")
        if state == "login_required":
            self._connecting = True
            self.statusChanged.emit("等待浏览器登录…")
            host = self._host_for_dialogs
            if host is not None:
                QMessageBox.information(
                    host,
                    "需要登录",
                    f"请在 Playwright 打开的浏览器中登录「{self._assistant_name}」。\n"
                    "登录成功后即可开始对话。",
                )
            self._start_poll()
            return
        self._connecting = False
        self._session_ready = True
        self.sessionReadyChanged.emit(True)
        self.statusChanged.emit(str(status.get("message") or "浏览器已连接"))
        self._start_poll()

    @Slot(str)
    def _on_session_failed(self, err: str) -> None:
        self._connecting = False
        self._session_ready = False
        self.sessionReadyChanged.emit(False)
        self.statusChanged.emit(f"连接失败: {err}")
        self.chatFailed.emit(err)

    @Slot()
    def _on_headless_login(self) -> None:
        self._connecting = False
        self._session_ready = False
        self.sessionReadyChanged.emit(False)
        self.statusChanged.emit(HEADLESS_LOGIN_REQUIRED_MSG)
        self.chatFailed.emit(HEADLESS_LOGIN_REQUIRED_MSG)

    def _start_poll(self) -> None:
        self._stop_poll()
        if not self._assistant_id:
            return
        self._poll_thread = StatusPollThread(self._client, self._assistant_id)
        self._poll_thread.status_updated.connect(self._on_status_poll)
        self._poll_thread.start()

    def _stop_poll(self) -> None:
        if self._poll_thread:
            self._poll_thread.stop()
            self._poll_thread.wait(2000)
            self._poll_thread = None

    @Slot(dict)
    def _on_status_poll(self, status: dict) -> None:
        state = status.get("state", "")
        message = str(status.get("message") or "")
        if state == "ready" and not self._session_ready:
            self._connecting = False
            self._session_ready = True
            self.sessionReadyChanged.emit(True)
            self.statusChanged.emit("登录成功，已连接")
        if state in ("error", "stopped"):
            if self._session_ready or self._connecting:
                detail = message or "浏览器连接已断开"
                self._connecting = False
                self._session_ready = False
                self.sessionReadyChanged.emit(False)
                self.statusChanged.emit(detail)
        if self._pending:
            phase = str(status.get("phase") or "idle")
            label = status.get("phase_label") or ""
            text = status.get("stream_text") or ""
            html = status.get("stream_html") or ""
            # 发送后、服务端清流前：丢弃上一轮 completed 残留，避免对话区闪回历史内容
            if self._awaiting_fresh_stream:
                if not text and not html:
                    self._awaiting_fresh_stream = False
                elif phase in ("searching", "generating"):
                    self._awaiting_fresh_stream = False
                elif phase == "completed":
                    if label:
                        self.statusChanged.emit(str(label))
                    return
            self._reply_phase = phase
            self._reply_status = str(label or "")
            if text or html:
                self._reply_text = text
                self._reply_html = html
                self._paint_live_reply()
            elif label:
                self._paint_live_reply()
            if label:
                self.statusChanged.emit(str(label))

    @Slot(dict)
    def _on_chat_ok(self, result: dict) -> None:
        self._pending = False
        self._awaiting_fresh_stream = False
        self._reply_done = True
        self._reply_text = str(result.get("content") or "")
        self._reply_html = str(result.get("html") or "")
        self._reply_phase = "completed"
        self._reply_status = "已完成"
        conv_id = str(result.get("conversation_id") or "")
        if conv_id:
            self._conversation_id = conv_id
        self._paint_live_reply()
        self._finalize_live_reply()
        self.busyChanged.emit(False)
        self.statusChanged.emit("已完成")
        self.chatFinished.emit(result)

    @Slot(str)
    def _on_chat_failed(self, err: str) -> None:
        self._pending = False
        self._awaiting_fresh_stream = False
        self._finalize_live_reply()
        self.busyChanged.emit(False)
        self.statusChanged.emit(f"失败: {err}")
        self.chatFailed.emit(err)

    def _begin_live_reply(self) -> None:
        view = self._chat_view
        if view is None:
            return
        cursor = view.textCursor()
        cursor.movePosition(QTextCursor.End)
        self._reply_anchor = cursor.position()
        self._reply_phase = "idle"
        self._reply_status = "等待回复"
        self._reply_text = ""
        self._reply_html = ""
        self._reply_done = False
        self._paint_live_reply()

    def _paint_live_reply(self) -> None:
        view = self._chat_view
        if view is None or self._reply_anchor is None:
            return
        prev = self._scroll_follow.snapshot() if self._scroll_follow is not None else None
        block = self._render_live_reply()
        cursor = view.textCursor()
        cursor.setPosition(self._reply_anchor)
        cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        cursor.removeSelectedText()
        cursor.insertHtml(block)
        if self._scroll_follow is not None:
            self._scroll_follow.preserve_or_follow(prev)
        else:
            sb = view.verticalScrollBar()
            sb.setValue(sb.maximum())

    def _finalize_live_reply(self) -> None:
        self._reply_anchor = None

    def _render_live_reply(self) -> str:
        name = self._assistant_name
        color = PHASE_COLORS.get(self._reply_phase, "#8b949e")
        status_text = self._reply_status or "处理中"
        if self._reply_text or self._reply_html:
            body = format_html_for_display(self._reply_html, self._reply_text)
        else:
            body = f'<span style="color:#8b949e;">等待 {escape(name)} 回复...</span>'
        done_line = ""
        if self._reply_done:
            done_line = (
                f'<div style="color:{ACCENT_GREEN};font-size:12px;margin-top:8px;">✓ 输出完成</div>'
            )
        return (
            f'<div style="margin:14px 0;">'
            f'<div style="color:{ACCENT_GREEN};font-weight:bold;margin-bottom:4px;">{escape(name)}</div>'
            f'<div style="color:{color};font-size:12px;margin-bottom:6px;">● {escape(status_text)}</div>'
            f'<div style="background:#161b22;padding:10px 12px;border-radius:8px;border:1px solid #30363d;">'
            f"{body}</div>{done_line}</div>"
        )
