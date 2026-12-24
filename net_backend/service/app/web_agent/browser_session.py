"""Playwright 浏览器会话 — 后台线程管理。"""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

from app.web_agent.conversation_store import ConversationStore
from app.web_agent.playwright_client import PHASE_LABELS, ReplyResult, WebChatClient

HEADLESS_LOGIN_REQUIRED_MSG = "未登录，请选择浏览器可视并登录"
BROWSER_CLOSED_MSG = "浏览器已关闭，请重新连接"


@dataclass
class SessionStatus:
    state: str = "idle"  # idle | starting | ready | login_required | error | stopped
    message: str = ""
    logged_in: bool = False
    phase: str = "idle"
    phase_label: str = ""
    stream_text: str = ""
    stream_html: str = ""
    show_browser: bool = True


@dataclass
class _Command:
    action: str
    payload: Dict[str, Any]
    result_queue: Optional[queue.Queue] = None


class BrowserSession:
    """单个网页助手的 Playwright 会话，运行在独立线程。"""

    def __init__(self, assistant_id: str, chat_url: str, data_dir: str) -> None:
        self.assistant_id = assistant_id
        self.chat_url = chat_url
        self.data_dir = data_dir
        self._client: Optional[WebChatClient] = None
        self._thread: Optional[threading.Thread] = None
        self._cmd_queue: queue.Queue = queue.Queue()
        self._stop_event = threading.Event()
        self._status = SessionStatus()
        self._lock = threading.Lock()
        self._show_browser = True

    def configure(self, *, show_browser: bool = True) -> None:
        self._show_browser = show_browser

    @property
    def show_browser(self) -> bool:
        return self._show_browser

    @property
    def status(self) -> SessionStatus:
        with self._lock:
            return SessionStatus(
                state=self._status.state,
                message=self._status.message,
                logged_in=self._status.logged_in,
                phase=self._status.phase,
                phase_label=self._status.phase_label,
                stream_text=self._status.stream_text,
                stream_html=self._status.stream_html,
                show_browser=self._show_browser,
            )

    def _set_status(self, **kwargs: Any) -> None:
        with self._lock:
            for k, v in kwargs.items():
                setattr(self._status, k, v)

    def _is_browser_alive(self) -> bool:
        return bool(self._client and self._client.is_page_alive())

    def is_operational(self) -> bool:
        """线程存活、页面可用且处于可对话状态。"""
        if not self._thread or not self._thread.is_alive():
            return False
        if not self._is_browser_alive():
            return False
        return self.status.state in ("ready", "login_required")

    def _on_browser_closed(self) -> None:
        self._set_status(
            state="error",
            message=BROWSER_CLOSED_MSG,
            logged_in=False,
        )

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            if self._is_browser_alive() and self.status.state in (
                "starting",
                "ready",
                "login_required",
            ):
                return
            self.stop()
        self._stop_event.clear()
        self._set_status(
            state="starting",
            message="正在启动浏览器...",
            show_browser=self._show_browser,
        )
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._cmd_queue.put(_Command("shutdown", {}))
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=8.0)
        self._set_status(state="stopped", message="会话已停止", logged_in=False)

    def _run(self) -> None:
        client: Optional[WebChatClient] = None
        try:
            client = WebChatClient(self.chat_url, self.data_dir)
            self._client = client

            # 后台模式：无登录 cookie 时不启动浏览器（豆包不支持无头 shell）
            if not self._show_browser and not WebChatClient.has_saved_auth_cookies(
                client.storage_file
            ):
                self._set_status(
                    state="error",
                    message=HEADLESS_LOGIN_REQUIRED_MSG,
                    logged_in=False,
                )
                return

            logged_in = client.launch(show_window=self._show_browser)
            client.bind_lifecycle_handlers(self._on_browser_closed)

            if not logged_in:
                if not self._show_browser:
                    self._set_status(
                        state="error",
                        message=HEADLESS_LOGIN_REQUIRED_MSG,
                        logged_in=False,
                    )
                    return
                self._set_status(
                    state="login_required",
                    message="请在浏览器窗口中完成登录",
                    logged_in=False,
                )
                logged_in = client.wait_for_manual_login(
                    on_poll=lambda s: self._set_status(message=f"等待登录... ({s})"),
                )

            if not logged_in:
                self._set_status(state="error", message="登录失败或超时", logged_in=False)
                return

            store = ConversationStore.load(client._conv_path)
            if not store.conversations:
                conv = store.create()
                client.set_active_conversation(conv.id)

            self._set_status(
                state="ready",
                message="已连接，可以开始对话",
                logged_in=True,
            )

            while not self._stop_event.is_set():
                if not self._is_browser_alive():
                    self._set_status(
                        state="error",
                        message=BROWSER_CLOSED_MSG,
                        logged_in=False,
                    )
                    break
                try:
                    cmd = self._cmd_queue.get(timeout=0.3)
                except queue.Empty:
                    continue
                if cmd.action == "shutdown":
                    break
                self._handle_command(cmd)

        except Exception as exc:
            msg = str(exc)
            if "has been closed" in msg:
                msg = BROWSER_CLOSED_MSG
            self._set_status(state="error", message=msg, logged_in=False)
        finally:
            if client:
                try:
                    client.close(intentional=True)
                except Exception:
                    pass
            self._client = None

    def _handle_command(self, cmd: _Command) -> None:
        try:
            if not self._is_browser_alive():
                err = BROWSER_CLOSED_MSG
                if cmd.result_queue:
                    cmd.result_queue.put({"ok": False, "error": err})
                self._set_status(state="error", message=err, logged_in=False)
                return
            if cmd.action == "send":
                result = self._do_send(cmd.payload.get("message", ""))
                if cmd.result_queue:
                    cmd.result_queue.put(result)
            elif cmd.action == "new_chat":
                ok, msg = self._do_new_chat()
                if cmd.result_queue:
                    cmd.result_queue.put({"ok": ok, "message": msg})
            elif cmd.action == "switch":
                ok, msg = self._do_switch(cmd.payload.get("conv_id", ""))
                if cmd.result_queue:
                    cmd.result_queue.put(
                        {
                            "ok": ok,
                            "message": msg,
                            "conv_id": cmd.payload.get("conv_id", ""),
                        }
                    )
        except Exception as exc:
            if cmd.result_queue:
                cmd.result_queue.put({"ok": False, "error": str(exc)})

    def _do_send(self, message: str) -> Dict[str, Any]:
        if not self._client:
            return {"ok": False, "error": "浏览器未启动"}
        if not self._is_browser_alive():
            return {"ok": False, "error": BROWSER_CLOSED_MSG}

        def on_stream(text: str, html: str) -> None:
            self._set_status(
                stream_text=text,
                stream_html=html,
                phase=self._status.phase or "generating",
            )

        def on_status(phase: str, label: str) -> None:
            self._set_status(
                phase=phase,
                phase_label=label or PHASE_LABELS.get(phase, phase),
                message=label or PHASE_LABELS.get(phase, phase),
            )

        self._set_status(phase="idle", phase_label=PHASE_LABELS["idle"], stream_text="", stream_html="")
        store = ConversationStore.load(self._client._conv_path)
        conv = store.get_active()
        prev_title = conv.title if conv else ""

        result: ReplyResult = self._client.send_message(
            message, on_stream=on_stream, on_status=on_status
        )

        if result.ok:
            store = ConversationStore.load(self._client._conv_path)
            conv = store.get_active()
            new_title = self._client.get_active_conversation_title()
            if conv and new_title and new_title != prev_title:
                store.rename_if_changed(conv.id, new_title)
            self._set_status(
                phase="completed",
                phase_label=PHASE_LABELS["completed"],
                message="就绪",
            )
            return {
                "ok": True,
                "content": result.text,
                "html": result.html,
                "images": result.images,
                "conversation_id": self._client._active_conv_id,
            }
        self._set_status(message=f"错误: {result.error}")
        return {"ok": False, "error": result.error or "发送失败"}

    def _do_new_chat(self) -> tuple[bool, str]:
        if not self._client:
            return False, "浏览器未启动"
        if not self._is_browser_alive():
            return False, BROWSER_CLOSED_MSG
        ok, err = self._client.click_new_conversation()
        if not ok:
            return False, err
        store = ConversationStore.load(self._client._conv_path)
        conv = store.create()
        self._client.set_active_conversation(conv.id)
        return True, conv.id

    def _do_switch(self, conv_id: str) -> tuple[bool, str]:
        if not self._client:
            return False, "浏览器未启动"
        if not self._is_browser_alive():
            return False, BROWSER_CLOSED_MSG
        store = ConversationStore.load(self._client._conv_path)
        conv = store.get_by_id(conv_id)
        if not conv:
            return False, "对话不存在"
        ok, err = self._client.open_conversation_by_title(conv.title)
        if not ok:
            return False, err
        self._client.set_active_conversation(conv_id)
        store.set_active(conv_id)
        return True, ""

    def send_message(self, message: str, timeout: float = 320.0) -> Dict[str, Any]:
        if not self.is_operational():
            return {"ok": False, "error": BROWSER_CLOSED_MSG}
        result_q: queue.Queue = queue.Queue()
        self._cmd_queue.put(_Command("send", {"message": message}, result_q))
        try:
            return result_q.get(timeout=timeout)
        except queue.Empty:
            return {"ok": False, "error": "等待回复超时"}

    def new_conversation(self, timeout: float = 30.0) -> Dict[str, Any]:
        if not self.is_operational():
            return {"ok": False, "error": BROWSER_CLOSED_MSG}
        result_q: queue.Queue = queue.Queue()
        self._cmd_queue.put(_Command("new_chat", {}, result_q))
        try:
            return result_q.get(timeout=timeout)
        except queue.Empty:
            return {"ok": False, "error": "创建对话超时"}

    def switch_conversation(self, conv_id: str, timeout: float = 30.0) -> Dict[str, Any]:
        if not self.is_operational():
            return {"ok": False, "error": BROWSER_CLOSED_MSG}
        result_q: queue.Queue = queue.Queue()
        self._cmd_queue.put(_Command("switch", {"conv_id": conv_id}, result_q))
        try:
            return result_q.get(timeout=timeout)
        except queue.Empty:
            return {"ok": False, "error": "切换对话超时"}


class BrowserSessionManager:
    """全局浏览器会话池。"""

    _instance: Optional[BrowserSessionManager] = None

    def __init__(self) -> None:
        self._sessions: Dict[str, BrowserSession] = {}

    @classmethod
    def instance(cls) -> BrowserSessionManager:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def get(self, assistant_id: str) -> Optional[BrowserSession]:
        return self._sessions.get(assistant_id)

    def ensure(self, assistant_id: str, chat_url: str, data_dir: str) -> BrowserSession:
        sess = self._sessions.get(assistant_id)
        if sess is None:
            sess = BrowserSession(assistant_id, chat_url, data_dir)
            self._sessions[assistant_id] = sess
        return sess

    def start(
        self,
        assistant_id: str,
        chat_url: str,
        data_dir: str,
        *,
        show_browser: bool = True,
    ) -> BrowserSession:
        sess = self.ensure(assistant_id, chat_url, data_dir)
        sess.configure(show_browser=show_browser)
        if sess._thread and sess._thread.is_alive():
            if sess.is_operational():
                return sess
            sess.stop()
        sess.start()
        return sess

    def stop(self, assistant_id: str) -> None:
        sess = self._sessions.get(assistant_id)
        if sess:
            sess.stop()

    def stop_all(self) -> None:
        for aid in list(self._sessions.keys()):
            self.stop(aid)
