"""网页 Agent 后台任务线程。"""

from __future__ import annotations

import time
from typing import Any, Dict, Optional

import json

import httpx
from PySide2.QtCore import QThread, Signal

from app.apps.web_agent.api_client import WebAgentApiClient

HEADLESS_LOGIN_REQUIRED_MSG = "未登录，请选择浏览器可视并登录"


class SessionStartThread(QThread):
    finished_ok = Signal(dict)
    failed = Signal(str)
    headless_login_required = Signal()

    def __init__(
        self,
        client: WebAgentApiClient,
        assistant_id: str,
        *,
        show_browser: bool = True,
    ) -> None:
        super().__init__()
        self._client = client
        self._assistant_id = assistant_id
        self._show_browser = show_browser
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            if self._cancelled:
                return
            self._client.start_session(self._assistant_id, show_browser=self._show_browser)
            for _ in range(120):
                if self._cancelled:
                    try:
                        self._client.stop_session(self._assistant_id)
                    except Exception:
                        pass
                    return
                status = self._client.session_status(self._assistant_id)
                state = status.get("state", "")
                message = str(status.get("message") or "")
                if state == "ready":
                    self.finished_ok.emit(status)
                    return
                if state == "login_required":
                    self.finished_ok.emit(status)
                    return
                if state in ("error", "stopped"):
                    if message == HEADLESS_LOGIN_REQUIRED_MSG:
                        self.headless_login_required.emit()
                        return
                    self.failed.emit(message or "启动失败")
                    return
                time.sleep(0.5)
            self.failed.emit("浏览器启动超时")
        except Exception as exc:
            if not self._cancelled:
                self.failed.emit(str(exc))


class SessionStopThread(QThread):
    finished_ok = Signal()
    failed = Signal(str)

    def __init__(self, client: WebAgentApiClient, assistant_id: str) -> None:
        super().__init__()
        self._client = client
        self._assistant_id = assistant_id

    def run(self) -> None:
        try:
            self._client.stop_session(self._assistant_id)
            self.finished_ok.emit()
        except Exception as exc:
            self.failed.emit(str(exc))


class StatusPollThread(QThread):
    status_updated = Signal(dict)

    def __init__(self, client: WebAgentApiClient, assistant_id: str) -> None:
        super().__init__()
        self._client = client
        self._assistant_id = assistant_id
        self._running = True

    def stop(self) -> None:
        self._running = False

    def run(self) -> None:
        while self._running:
            try:
                status = self._client.session_status(self._assistant_id)
                self.status_updated.emit(status)
            except Exception:
                pass
            time.sleep(0.4)


class ChatThread(QThread):
    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(
        self,
        client: WebAgentApiClient,
        assistant_id: str,
        message: str,
        conversation_id: Optional[str] = None,
    ) -> None:
        super().__init__()
        self._client = client
        self._assistant_id = assistant_id
        self._message = message
        self._conversation_id = conversation_id

    def run(self) -> None:
        try:
            result = self._client.chat(
                self._assistant_id,
                self._message,
                conversation_id=self._conversation_id,
            )
            self.finished_ok.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))


class LoadDataThread(QThread):
    assistants_loaded = Signal(list)
    conversations_loaded = Signal(list)
    conversation_loaded = Signal(dict)
    failed = Signal(str)

    def __init__(
        self,
        client: WebAgentApiClient,
        *,
        load_assistants: bool = False,
        assistant_id: str = "",
        load_conversations: bool = False,
        conv_id: str = "",
    ) -> None:
        super().__init__()
        self._client = client
        self._assistant_id = assistant_id
        self._conv_id = conv_id
        self._load_assistants = load_assistants
        self._load_conversations = load_conversations

    def run(self) -> None:
        try:
            if self._load_assistants:
                self.assistants_loaded.emit(self._client.list_assistants())
            if self._load_conversations and self._assistant_id:
                self.conversations_loaded.emit(self._client.list_conversations(self._assistant_id))
            if self._assistant_id and self._conv_id:
                self.conversation_loaded.emit(
                    self._client.get_conversation(self._assistant_id, self._conv_id)
                )
        except Exception as exc:
            self.failed.emit(str(exc))


class CursorLoadThread(QThread):
    connection_loaded = Signal(dict)
    projects_loaded = Signal(list)
    conversations_loaded = Signal(dict)
    agent_loaded = Signal(dict)
    messages_loaded = Signal(dict)
    failed = Signal(str)

    def __init__(
        self,
        client: WebAgentApiClient,
        *,
        project_id: str = "",
        agent_id: str = "",
        scope: str = "open",
    ) -> None:
        super().__init__()
        self._client = client
        self._project_id = project_id
        self._agent_id = agent_id
        self._scope = scope

    def run(self) -> None:
        try:
            if self._scope == "agent":
                if self._agent_id:
                    self.agent_loaded.emit(self._client.cursor_agent(self._agent_id))
                return
            if self._scope == "project":
                if self._project_id:
                    self.conversations_loaded.emit(self._client.cursor_project_conversations(self._project_id))
                return
            connection = self._client.cursor_connection()
            self.connection_loaded.emit(connection)
            if not connection.get("key_configured"):
                return
            self.projects_loaded.emit(self._client.cursor_projects())
            if self._project_id:
                self.conversations_loaded.emit(self._client.cursor_project_conversations(self._project_id))
        except Exception as exc:
            self.failed.emit(str(exc))


class CursorSaveKeyThread(QThread):
    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(self, client: WebAgentApiClient, api_key: str) -> None:
        super().__init__()
        self._client = client
        self._api_key = api_key

    def run(self) -> None:
        try:
            self.finished_ok.emit(self._client.cursor_save_key(self._api_key))
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            self._api_key = ""


class CursorSendThread(QThread):
    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(
        self,
        client: WebAgentApiClient,
        text: str,
        *,
        project_id: str = "",
        agent_id: str = "",
        steer: bool = False,
    ) -> None:
        super().__init__()
        self._client = client
        self._text = text
        self._project_id = project_id
        self._agent_id = agent_id
        self._steer = steer

    def run(self) -> None:
        try:
            if self._agent_id:
                result = self._client.cursor_send_agent(self._agent_id, self._text, steer=self._steer)
            elif self._project_id:
                result = self._client.cursor_send_project(self._project_id, self._text, steer=self._steer)
            else:
                raise RuntimeError("请先选择一个项目或对话")
            self.finished_ok.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))


class CursorStreamThread(QThread):
    event_received = Signal(dict)
    failed = Signal(str)
    closed = Signal()

    def __init__(self, client: WebAgentApiClient, agent_id: str) -> None:
        super().__init__()
        self._client = client
        self._agent_id = agent_id
        self._running = True
        self._response = None

    def stop(self) -> None:
        self._running = False
        response = self._response
        if response is not None:
            try:
                response.close()
            except Exception:
                pass

    def run(self) -> None:
        url = self._client.base_url.rstrip("/") + "/api/cursor/agents/" + self._agent_id + "/stream"
        event = "message"
        data_lines = []
        try:
            with httpx.Client(timeout=None) as client:
                with client.stream("GET", url, headers={"Accept": "text/event-stream"}) as response:
                    self._response = response
                    if response.status_code >= 400:
                        self.failed.emit("流式回复失败：" + str(response.status_code))
                        return
                    for line in response.iter_lines():
                        if not self._running:
                            return
                        if line == "":
                            if data_lines:
                                raw = "\n".join(data_lines)
                                try:
                                    payload = json.loads(raw) if raw else {}
                                except json.JSONDecodeError:
                                    payload = {"text": raw}
                                if not isinstance(payload, dict):
                                    payload = {"text": str(payload)}
                                self.event_received.emit({"event": event, "data": payload})
                            event = "message"
                            data_lines = []
                            continue
                        if line.startswith("event:"):
                            event = line[6:].strip() or "message"
                        elif line.startswith("data:"):
                            data_lines.append(line[5:].lstrip())
        except Exception as exc:
            if self._running:
                self.failed.emit(str(exc))
        finally:
            self._response = None
            self.closed.emit()
