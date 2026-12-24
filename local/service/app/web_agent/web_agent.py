"""WebAgent — 网页 Agent 对象，接口对齐平台 ChatRuntime 风格。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.web_agent.service import WebAgentService


@dataclass
class WebAgentChatResult:
    """与 AgentChatResponse 字段对齐的轻量结果。"""

    content: str
    html: str = ""
    conversation_id: Optional[str] = None
    phase: str = "completed"
    stats: Dict[str, Any] = field(default_factory=dict)
    meta: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.error is None


class WebAgent:
    """
    网页 Agent 对象。

    通过 Playwright 与外部网页上的 AI 助手对话。
    预留与 ChatRuntime / AgentService 统一的 chat 接口，便于后续编排。
    """

    app_id = "web_agent"

    def __init__(
        self,
        assistant_id: str,
        *,
        service: Optional[WebAgentService] = None,
        name: str = "",
        url: str = "",
    ) -> None:
        self.assistant_id = assistant_id
        self.name = name
        self.url = url
        self._service = service or WebAgentService()

    @classmethod
    def from_assistant(cls, assistant: Dict[str, Any], service: Optional[WebAgentService] = None) -> WebAgent:
        return cls(
            assistant_id=str(assistant.get("id", "")),
            service=service,
            name=str(assistant.get("name", "")),
            url=str(assistant.get("url", "")),
        )

    def start(self) -> Dict[str, Any]:
        return self._service.start_session(self.assistant_id)

    def stop(self) -> Dict[str, Any]:
        return self._service.stop_session(self.assistant_id)

    def status(self) -> Dict[str, Any]:
        return self._service.session_status(self.assistant_id)

    def chat(
        self,
        message: str,
        *,
        conversation_id: Optional[str] = None,
        history: Optional[List[Dict[str, str]]] = None,
    ) -> WebAgentChatResult:
        """发送消息并等待网页 Agent 回复。history 暂由网页侧维护。"""
        del history  # 网页 DOM 侧维护上下文，本地 history 仅作预留
        try:
            data = self._service.chat(self.assistant_id, message, conversation_id)
            return WebAgentChatResult(
                content=data.get("content", ""),
                html=data.get("html", ""),
                conversation_id=data.get("conversation_id"),
                phase=data.get("phase", "completed"),
                meta={"assistant_id": self.assistant_id, "provider": "playwright"},
            )
        except Exception as exc:
            return WebAgentChatResult(content="", error=str(exc))

    def list_conversations(self) -> List[Dict[str, Any]]:
        return self._service.list_conversations(self.assistant_id)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "assistant_id": self.assistant_id,
            "name": self.name,
            "url": self.url,
            "app_id": self.app_id,
        }
