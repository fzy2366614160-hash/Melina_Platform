"""Agent API 请求/响应模型。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: str
    content: str


class AgentChatRequest(BaseModel):
    app_id: str = Field(..., description="应用 id，与 system_role.app_id 对齐")
    role_id: str = Field("", description="system_role id，可空则按 app_layers 默认")
    message: str
    history: List[ChatMessage] = Field(default_factory=list)
    triggers: List[str] = Field(default_factory=list, description="Layer 5 条件键")
    skill_ids: List[str] = Field(default_factory=list, description="显式加载的 skill")
    config: Dict[str, Any] = Field(default_factory=dict)


class AgentChatResponse(BaseModel):
    content: str
    stats: Dict[str, Any] = Field(default_factory=dict)
    meta: Dict[str, Any] = Field(default_factory=dict)


class AgentJobRequest(BaseModel):
    """一次性作业。messages 由功能页面准备，模型与用量由 run_job 统一处理。"""

    messages: List[ChatMessage] = Field(default_factory=list)
    scene: str = "job"
    role_id: str = ""
    temperature: float = 0.2
    max_tokens: Optional[int] = None
    word_links: bool = False


class AgentSceneRequest(BaseModel):
    params: Dict[str, Any] = Field(default_factory=dict)
    app_id: str = ""


class AgentSceneResponse(BaseModel):
    ok: bool
    scene_id: str
    content: str = ""
    error: str = ""
    refresh_apps: List[str] = Field(default_factory=list)
    extra: Dict[str, Any] = Field(default_factory=dict)
