"""AI Runtime Studio 主壳。"""

from __future__ import annotations

from PySide2.QtCore import Qt
from PySide2.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSplitter, QStackedWidget, QSizePolicy, QVBoxLayout, QWidget

from app.apps.llm.studio.context import StudioContext
from app.apps.llm.studio.event_bus import RuntimeEventBus
from app.apps.llm.studio.inspector_panel import InspectorPanel
from app.apps.llm.studio.nav_sidebar import NavSidebar
from app.apps.llm.studio.pages.dashboard_page import DashboardPage
from app.apps.llm.studio.pages.models_page import ModelsPage
from app.apps.llm.studio.pages.multimodal_page import MultimodalModelsPage
from app.apps.llm.studio.pages.observability_page import ObservabilityPage
from app.apps.llm.studio.pages.placeholder_page import PlaceholderPage
from app.apps.llm.studio.pages.playground_page import PlaygroundPage
from app.apps.llm.studio.pages.role_studio_page import RoleStudioPage
from app.apps.llm.studio.pages.scene_studio_page import SceneStudioPage
from app.apps.llm.studio.pages.skill_studio_page import SkillStudioPage
from app.apps.llm.studio.pages.tool_registry_page import ToolRegistryPage
from app.apps.llm.studio.pages.trace_page import TracePage
from app.apps.llm.studio.runtime_console import RuntimeConsole
from app.apps.llm.studio.stores.catalog_store import CatalogStore
from app.apps.llm.studio.stores.role_store import RoleStore
from app.apps.llm.studio.stores.skill_store import SkillStore
from app.apps.llm.studio.stores.selection_store import SelectionStore
from app.apps.llm.studio.stores.trace_store import TraceStore
from app.apps.llm.studio.theme import STUDIO_STYLESHEET
from app.common.agent.client import AgentClient
from app.common.storage import JsonStorage


class StudioShell(QWidget):
    """Runtime Studio 根布局。"""

    def __init__(self, project_root: str, agent_shell=None, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("StudioRoot")
        storage = JsonStorage(project_root)
        self._ctx = StudioContext(
            project_root=project_root,
            storage=storage,
            selection=SelectionStore(),
            roles=RoleStore(storage),
            catalog=CatalogStore(),
            skills=SkillStore(),
            trace=TraceStore(),
            events=RuntimeEventBus(),
            agent=AgentClient(),
            agent_shell=agent_shell,
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._status = QWidget()
        self._status.setObjectName("StudioStatusBar")
        status_lay = QHBoxLayout(self._status)
        status_lay.setContentsMargins(12, 6, 12, 6)
        self._status_label = QLabel("Agent 运行时工作台")
        self._page_titles = {
            "dashboard": "总览",
            "scenes": "场景",
            "workflows": "工作流",
            "scheduler": "调度器",
            "roles": "角色配置",
            "models": "模型管理",
            "multimodal": "多模态",
            "tools": "工具注册表",
            "skills": "技能库",
            "trace": "运行追踪",
            "observe": "事件与成本",
            "playground": "Agent 调试",
        }
        self._status_role = QLabel("")
        self._status_role.setObjectName("StudioMuted")
        status_lay.addWidget(self._status_label)
        status_lay.addStretch(1)
        status_lay.addWidget(self._status_role)
        root.addWidget(self._status)

        main_split = QSplitter(Qt.Horizontal)

        self._nav = NavSidebar()
        self._nav.page_selected.connect(self._show_page)
        main_split.addWidget(self._nav)

        center_split = QSplitter(Qt.Horizontal)
        self._stack = QStackedWidget()
        self._stack.setObjectName("StudioMain")
        self._stack.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._pages = {
            "dashboard": DashboardPage(self._ctx),
            "scenes": SceneStudioPage(self._ctx),
            "workflows": PlaceholderPage(self._ctx, "工作流", "workflow_runtime 骨架，用于配置多步骤流程。"),
            "scheduler": PlaceholderPage(self._ctx, "调度器", "场景定时任务与调度规则。"),
            "roles": RoleStudioPage(self._ctx),
            "models": ModelsPage(self._ctx),
            "multimodal": MultimodalModelsPage(self._ctx),
            "tools": ToolRegistryPage(self._ctx),
            "skills": SkillStudioPage(self._ctx),
            "trace": TracePage(self._ctx),
            "observe": ObservabilityPage(self._ctx),
            "playground": PlaygroundPage(self._ctx),
        }
        for page_id, widget in self._pages.items():
            self._stack.addWidget(widget)
        self._page_index = {pid: i for i, pid in enumerate(self._pages.keys())}
        center_split.addWidget(self._stack)

        self._inspector = InspectorPanel(self._ctx)
        center_split.addWidget(self._inspector)
        center_split.setSizes([900, 320])
        main_split.addWidget(center_split)
        main_split.setSizes([220, 1200])

        vert = QSplitter(Qt.Vertical)
        vert.setChildrenCollapsible(True)
        vert.addWidget(main_split)
        self._console = RuntimeConsole(self._ctx)
        self._console.setMinimumHeight(36)
        vert.addWidget(self._console)
        vert.setStretchFactor(0, 1)
        vert.setStretchFactor(1, 0)
        vert.setSizes([900, 56])
        root.addWidget(vert, 1)

        self.setStyleSheet(STUDIO_STYLESHEET)
        self._pages["dashboard"].set_navigate(self._navigate)
        self._ctx.roles.active_changed.connect(self._update_status)
        self._ctx.roles.changed.connect(self._update_status)
        self._ctx.catalog.reload()
        self._show_page("dashboard")
        self._update_status()

    @property
    def context(self) -> StudioContext:
        return self._ctx

    def _navigate(self, page_id: str) -> None:
        self._nav.select_page(page_id)
        self._show_page(page_id)

    def open_page(self, page_id: str) -> None:
        self._navigate(page_id)

    def _show_page(self, page_id: str) -> None:
        idx = self._page_index.get(page_id)
        if idx is not None:
            self._stack.setCurrentIndex(idx)
            self._status_label.setText(f"运行时 · {self._page_titles.get(page_id, page_id)}")

    def _update_status(self, *_args) -> None:
        role = self._ctx.roles.active_role()
        if role:
            self._status_role.setText(f"当前角色：{role.get('name', '')}")
        else:
            self._status_role.setText("未选择角色")

    def activate(self) -> None:
        """嵌入主窗口时刷新 catalog。"""
        self._ctx.catalog.reload()
        self._ctx.roles.reload()
        self._ctx.skills.changed.connect(lambda: self._ctx.catalog.reload())
