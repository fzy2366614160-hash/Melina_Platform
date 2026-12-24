"""智能体：薄客户端 + 桌面门面（优先后端 Agent API）。"""

from app.common.agent.client import AgentChatResult, AgentClient, AgentSceneResult
from app.common.agent.service import AgentService

__all__ = ["AgentService", "AgentClient", "AgentChatResult", "AgentSceneResult"]
