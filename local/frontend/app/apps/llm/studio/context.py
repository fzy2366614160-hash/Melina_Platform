"""Studio 共享上下文。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from app.apps.llm.studio.event_bus import RuntimeEventBus
from app.apps.llm.studio.stores.catalog_store import CatalogStore
from app.apps.llm.studio.stores.role_store import RoleStore
from app.apps.llm.studio.stores.selection_store import SelectionStore
from app.apps.llm.studio.stores.skill_store import SkillStore
from app.apps.llm.studio.stores.trace_store import TraceStore
from app.common.agent.client import AgentClient
from app.common.storage import JsonStorage


@dataclass
class StudioContext:
    project_root: str
    storage: JsonStorage
    selection: SelectionStore
    roles: RoleStore
    catalog: CatalogStore
    skills: SkillStore
    trace: TraceStore
    events: RuntimeEventBus
    agent: AgentClient = field(default_factory=AgentClient)
    agent_shell: Any = None

    @property
    def stats(self) -> dict:
        return self.storage.load_stats()

    def save_stats(self, stats: dict) -> None:
        self.storage.save_stats(stats)
