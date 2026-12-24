"""Studio 页面。"""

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

__all__ = [
    "DashboardPage",
    "ModelsPage",
    "MultimodalModelsPage",
    "ObservabilityPage",
    "PlaceholderPage",
    "PlaygroundPage",
    "RoleStudioPage",
    "SceneStudioPage",
    "SkillStudioPage",
    "ToolRegistryPage",
    "TracePage",
]
