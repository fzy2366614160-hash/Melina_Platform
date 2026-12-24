"""网页 Agent API 请求/响应模型。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class AssistantCreatePayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    url: str = Field(..., min_length=4, max_length=512)


class AssistantUpdatePayload(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=64)
    url: Optional[str] = Field(None, min_length=4, max_length=512)


class ChatPayload(BaseModel):
    message: str = Field(..., min_length=1)
    conversation_id: Optional[str] = None


class ConversationCreatePayload(BaseModel):
    title: str = "新对话"


class SessionStartPayload(BaseModel):
    """启动浏览器会话；show_browser=False 时为无头模式（需已登录）。"""

    show_browser: bool = True
