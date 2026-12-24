"""Agent 子系统入口（Agent Runtime 平台）。"""

from app.agent.config.config_loader import AgentConfigLoader
from app.agent.context.layer_builder import LayerBuilder
from app.agent.runtime.chat_runtime import ChatRuntime
from app.agent.runtime.scene_runtime import SceneRuntime, SceneScheduler
from app.agent.runtime.workflow_runtime import WorkflowRuntime
from app.agent.schemas import (
    AgentChatRequest,
    AgentChatResponse,
    AgentJobRequest,
    AgentSceneRequest,
    AgentSceneResponse,
)

# 向后兼容
SceneRunner = SceneRuntime
ContextBuilder = LayerBuilder

__all__ = [
    "AgentConfigLoader",
    "AgentChatRequest",
    "AgentChatResponse",
    "AgentJobRequest",
    "AgentSceneRequest",
    "AgentSceneResponse",
    "ChatRuntime",
    "SceneRuntime",
    "SceneRunner",
    "SceneScheduler",
    "WorkflowRuntime",
    "LayerBuilder",
    "ContextBuilder",
]
