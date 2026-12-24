"""网页 Agent — 通过 Playwright 与外部网页 AI 对话。"""

from app.web_agent.router import router as web_agent_router
from app.web_agent.web_agent import WebAgent, WebAgentChatResult

__all__ = ["web_agent_router", "WebAgent", "WebAgentChatResult"]
