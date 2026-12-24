"""Skill Runtime：Registry 化 + 动态注入。"""

from __future__ import annotations

from typing import List, Optional, Set

from app.agent.config.config_loader import AgentConfigLoader, SkillDef


class SkillRegistry:
    def __init__(self, loader: Optional[AgentConfigLoader] = None) -> None:
        self._loader = loader or AgentConfigLoader()

    def list_for_app(self, app_id: str) -> List[SkillDef]:
        aid = str(app_id or "").strip()
        return [s for s in self._loader.list_skills() if not s.apps or aid in s.apps]

    def match_triggers(self, app_id: str, message: str, available_tools: Set[str]) -> List[str]:
        """用户原话命中 trigger_rules 且所需工具可用的 Skill，直接注入，不必等模型调用 load_skill。"""
        text = str(message or "")
        if not text:
            return []
        out: List[str] = []
        for s in self.list_for_app(app_id):
            if not any(t and t in text for t in s.trigger_rules):
                continue
            needed = {t for t in s.required_tools if t != "load_skill"}
            if needed and not (needed & available_tools):
                continue
            out.append(s.id)
        return out

    def get(self, skill_id: str) -> Optional[SkillDef]:
        return self._loader.get_skill(skill_id)

    def metadata(self, skill_id: str) -> dict:
        sk = self.get(skill_id)
        if sk is None:
            return {}
        return {
            "id": sk.id,
            "name": sk.name,
            "description": sk.description,
            "capabilities": sk.capabilities,
            "required_tools": sk.required_tools,
            "trigger_rules": sk.trigger_rules,
            "memory_policy": sk.memory_policy,
            "token_policy": sk.token_policy,
        }
