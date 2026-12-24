"""网页 Agent 业务服务。"""

from __future__ import annotations

import os
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from app.data_layout import DataLayout
from app.repositories.json_repo import JsonRepository
from app.web_agent.browser_session import HEADLESS_LOGIN_REQUIRED_MSG, BrowserSessionManager
from app.web_agent.conversation_store import ConversationStore
from app.web_agent.model import sample_assistants

_layout = DataLayout()
_assistants_repo = JsonRepository(
    _layout.app_path("web_agent", "assistants.json"),
    default_data=sample_assistants(),
)
_sessions = BrowserSessionManager.instance()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _normalize_url(url: str) -> str:
    body = (url or "").strip()
    if not body:
        raise ValueError("网址不能为空")
    if not body.startswith(("http://", "https://")):
        body = "https://" + body
    parsed = urlparse(body)
    if not parsed.netloc:
        raise ValueError("网址格式无效")
    return body


def _assistant_data_dir(assistant_id: str) -> str:
    return _layout.path("web_agent", "sessions", assistant_id)


class WebAgentService:
    """网页助手 CRUD 与会话管理。"""

    def list_assistants(self) -> List[Dict[str, Any]]:
        data = _assistants_repo.load()
        items = data.get("assistants")
        rows = list(items) if isinstance(items, list) else []
        return self._ensure_cursor_assistant(data, rows)

    def _ensure_cursor_assistant(self, data: Dict[str, Any], rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        for item in rows:
            if item.get("id") == "grok-cursor":
                changed = False
                if item.get("kind") != "cursor":
                    item["kind"] = "cursor"
                    changed = True
                if item.get("name") != "grok-cursor":
                    item["name"] = "grok-cursor"
                    changed = True
                if item.get("url") != "https://api.cursor.com":
                    item["url"] = "https://api.cursor.com"
                    changed = True
                if changed:
                    data["assistants"] = rows
                    _assistants_repo.save(data)
                return rows
        rows.append(
            {
                "id": "grok-cursor",
                "name": "grok-cursor",
                "url": "https://api.cursor.com",
                "kind": "cursor",
                "created_at": _now(),
                "updated_at": _now(),
            }
        )
        data["assistants"] = rows
        _assistants_repo.save(data)
        return rows

    def get_assistant(self, assistant_id: str) -> Optional[Dict[str, Any]]:
        for item in self.list_assistants():
            if item.get("id") == assistant_id:
                return dict(item)
        return None

    def create_assistant(self, name: str, url: str) -> Dict[str, Any]:
        data = _assistants_repo.load()
        items = list(data.get("assistants") or [])
        item = {
            "id": str(uuid.uuid4()),
            "name": name.strip(),
            "url": _normalize_url(url),
            "created_at": _now(),
            "updated_at": _now(),
        }
        items.append(item)
        data["assistants"] = items
        _assistants_repo.save(data)
        os.makedirs(_assistant_data_dir(item["id"]), exist_ok=True)
        return item

    def update_assistant(self, assistant_id: str, *, name: Optional[str] = None, url: Optional[str] = None) -> Dict[str, Any]:
        data = _assistants_repo.load()
        items = list(data.get("assistants") or [])
        found = None
        for item in items:
            if item.get("id") != assistant_id:
                continue
            if name is not None:
                item["name"] = name.strip()
            if url is not None:
                item["url"] = _normalize_url(url)
            item["updated_at"] = _now()
            found = dict(item)
            break
        if not found:
            raise ValueError("助手不存在")
        data["assistants"] = items
        _assistants_repo.save(data)
        return found

    def delete_assistant(self, assistant_id: str) -> None:
        if assistant_id == "grok-cursor":
            raise ValueError("grok-cursor 是内置助手，不能删除")
        _sessions.stop(assistant_id)
        data = _assistants_repo.load()
        items = [i for i in (data.get("assistants") or []) if i.get("id") != assistant_id]
        data["assistants"] = items
        _assistants_repo.save(data)

    def start_session(self, assistant_id: str, *, show_browser: bool = True) -> Dict[str, Any]:
        assistant = self.get_assistant(assistant_id)
        if not assistant:
            raise ValueError("助手不存在")
        if assistant.get("kind") == "cursor" or assistant_id == "grok-cursor":
            return {"state": "ready", "message": "Cursor API 已就绪", "logged_in": True}
        data_dir = _assistant_data_dir(assistant_id)
        os.makedirs(data_dir, exist_ok=True)
        _sessions.start(assistant_id, assistant["url"], data_dir, show_browser=show_browser)
        return self.session_status(assistant_id)

    def stop_session(self, assistant_id: str) -> Dict[str, Any]:
        _sessions.stop(assistant_id)
        return {"state": "stopped", "message": "会话已停止"}

    def session_status(self, assistant_id: str) -> Dict[str, Any]:
        sess = _sessions.get(assistant_id)
        if not sess:
            return {"state": "idle", "message": "未启动", "logged_in": False}
        st = sess.status
        return {
            "state": st.state,
            "message": st.message,
            "logged_in": st.logged_in,
            "phase": st.phase,
            "phase_label": st.phase_label,
            "stream_text": st.stream_text,
            "stream_html": st.stream_html,
            "show_browser": st.show_browser,
        }

    def list_conversations(self, assistant_id: str) -> List[Dict[str, Any]]:
        path = os.path.join(_assistant_data_dir(assistant_id), "conversations.json")
        store = ConversationStore.load(path)
        return [
            {
                "id": c.id,
                "title": c.title,
                "updated_at": c.updated_at,
                "message_count": len(c.messages),
            }
            for c in store.sorted_conversations()
        ]

    def get_conversation(self, assistant_id: str, conv_id: str) -> Dict[str, Any]:
        path = os.path.join(_assistant_data_dir(assistant_id), "conversations.json")
        store = ConversationStore.load(path)
        conv = store.get_by_id(conv_id)
        if not conv:
            raise ValueError("对话不存在")
        return {
            "id": conv.id,
            "title": conv.title,
            "messages": [
                {"role": m.role, "text": m.text, "html": m.html}
                for m in conv.messages
            ],
        }

    def create_conversation(self, assistant_id: str, title: str = "新对话") -> Dict[str, Any]:
        sess = _sessions.get(assistant_id)
        if sess and sess.is_operational():
            result = sess.new_conversation()
            if result.get("ok"):
                return {"id": result.get("message"), "title": title}
            raise ValueError(result.get("error") or result.get("message") or "创建对话失败")
        if sess and sess.status.state in ("starting", "login_required"):
            raise ValueError("浏览器正在连接或等待登录，请稍后再试")
        raise ValueError("请先点击「连接浏览器」")

    def switch_conversation(self, assistant_id: str, conv_id: str) -> Dict[str, Any]:
        sess = _sessions.get(assistant_id)
        if sess and sess.is_operational():
            result = sess.switch_conversation(conv_id)
            if not result.get("ok"):
                raise ValueError(result.get("error") or result.get("message") or "切换失败")
        else:
            path = os.path.join(_assistant_data_dir(assistant_id), "conversations.json")
            store = ConversationStore.load(path)
            if not store.set_active(conv_id):
                raise ValueError("对话不存在")
        return self.get_conversation(assistant_id, conv_id)

    def _require_operational_session(self, assistant_id: str):
        sess = _sessions.get(assistant_id)
        if sess and sess.is_operational():
            return sess
        if sess and sess.status.state == "starting":
            raise RuntimeError("浏览器正在启动，请稍候")
        if sess and sess.status.message == HEADLESS_LOGIN_REQUIRED_MSG:
            raise RuntimeError(HEADLESS_LOGIN_REQUIRED_MSG)
        raise RuntimeError("请先点击「连接浏览器」")

    def chat(self, assistant_id: str, message: str, conversation_id: Optional[str] = None) -> Dict[str, Any]:
        assistant = self.get_assistant(assistant_id)
        if not assistant:
            raise ValueError("助手不存在")
        if assistant.get("kind") == "cursor" or assistant_id == "grok-cursor":
            raise RuntimeError("grok-cursor 请走 /api/cursor，不要走浏览器对话")
        sess = self._require_operational_session(assistant_id)

        if conversation_id:
            self.switch_conversation(assistant_id, conversation_id)

        result = sess.send_message(message)
        if not result.get("ok"):
            raise RuntimeError(result.get("error") or "发送失败")
        return {
            "content": result.get("content", ""),
            "html": result.get("html", ""),
            "conversation_id": result.get("conversation_id"),
            "phase": "completed",
        }
