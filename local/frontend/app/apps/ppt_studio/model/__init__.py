"""PPT Studio 数据模型（Slide Structure Model）。"""

from app.apps.ppt_studio.model.layout_model import LayoutSlot, LayoutTemplate
from app.apps.ppt_studio.model.project_model import PptProject, default_blank_project
from app.apps.ppt_studio.model.slide_model import (
    ElementKind,
    SlideElement,
    SlideStructure,
    SlideType,
)

__all__ = [
    "ElementKind",
    "LayoutSlot",
    "LayoutTemplate",
    "PptProject",
    "SlideElement",
    "SlideStructure",
    "SlideType",
    "default_blank_project",
]
