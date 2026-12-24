"""Layout 模板模型 — 模板 pptx 拆解为可复用 layout 集合。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List
from uuid import uuid4

from app.apps.ppt_studio.model.slide_model import ElementKind, SlideType


def new_layout_id() -> str:
    return f"ly_{uuid4().hex[:10]}"


@dataclass
class LayoutSlot:
    """布局槽位（占位符）。"""

    kind: ElementKind
    placeholder: str
    x: float
    y: float
    width: float
    height: float
    align: str = "left"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "kind": self.kind.value,
            "placeholder": self.placeholder,
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "align": self.align,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> LayoutSlot:
        kind_raw = str(data.get("kind", ElementKind.BODY.value))
        try:
            kind = ElementKind(kind_raw)
        except ValueError:
            kind = ElementKind.BODY
        return cls(
            kind=kind,
            placeholder=str(data.get("placeholder") or ""),
            x=float(data.get("x", 5.0)),
            y=float(data.get("y", 10.0)),
            width=float(data.get("width", 90.0)),
            height=float(data.get("height", 15.0)),
            align=str(data.get("align") or "left"),
        )


@dataclass
class LayoutTemplate:
    """单个 layout（来自模板库）。"""

    id: str
    name: str
    slide_type: SlideType
    slots: List[LayoutSlot] = field(default_factory=list)
    source_template_id: str = ""
    theme_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "slide_type": self.slide_type.value,
            "slots": [s.to_dict() for s in self.slots],
            "source_template_id": self.source_template_id,
            "theme_id": self.theme_id,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> LayoutTemplate:
        st_raw = str(data.get("slide_type", SlideType.CONTENT.value))
        try:
            slide_type = SlideType(st_raw)
        except ValueError:
            slide_type = SlideType.CONTENT
        slots_raw = data.get("slots")
        slots: List[LayoutSlot] = []
        if isinstance(slots_raw, list):
            slots = [LayoutSlot.from_dict(x) for x in slots_raw if isinstance(x, dict)]
        return cls(
            id=str(data.get("id") or new_layout_id()),
            name=str(data.get("name") or "未命名版式"),
            slide_type=slide_type,
            slots=slots,
            source_template_id=str(data.get("source_template_id") or ""),
            theme_id=str(data.get("theme_id") or ""),
        )


# 内置默认 layout（无模板导入时可用）
BUILTIN_LAYOUTS: List[LayoutTemplate] = [
    LayoutTemplate(
        id="builtin_cover",
        name="封面",
        slide_type=SlideType.COVER,
        slots=[
            LayoutSlot(ElementKind.TITLE, "{{TITLE}}", 10, 35, 80, 18, "center"),
            LayoutSlot(ElementKind.SUBTITLE, "{{SUBTITLE}}", 15, 55, 70, 10, "center"),
            LayoutSlot(ElementKind.BODY, "{{BODY}}", 20, 72, 60, 8, "center"),
        ],
    ),
    LayoutTemplate(
        id="builtin_toc",
        name="目录",
        slide_type=SlideType.TOC,
        slots=[
            LayoutSlot(ElementKind.TITLE, "{{TITLE}}", 8, 8, 84, 12, "left"),
            LayoutSlot(ElementKind.BODY, "{{BODY}}", 10, 25, 80, 65, "left"),
        ],
    ),
    LayoutTemplate(
        id="builtin_content",
        name="内容页",
        slide_type=SlideType.CONTENT,
        slots=[
            LayoutSlot(ElementKind.TITLE, "{{TITLE}}", 6, 6, 88, 12, "left"),
            LayoutSlot(ElementKind.BODY, "{{BODY}}", 8, 22, 84, 68, "left"),
        ],
    ),
    LayoutTemplate(
        id="builtin_image_text",
        name="图文页",
        slide_type=SlideType.IMAGE_TEXT,
        slots=[
            LayoutSlot(ElementKind.TITLE, "{{TITLE}}", 6, 6, 88, 12, "left"),
            LayoutSlot(ElementKind.BODY, "{{BODY}}", 6, 22, 45, 68, "left"),
            LayoutSlot(ElementKind.IMAGE, "{{IMAGE}}", 55, 22, 40, 68, "center"),
        ],
    ),
    LayoutTemplate(
        id="builtin_ending",
        name="结束页",
        slide_type=SlideType.ENDING,
        slots=[
            LayoutSlot(ElementKind.TITLE, "{{TITLE}}", 15, 40, 70, 15, "center"),
            LayoutSlot(ElementKind.BODY, "{{BODY}}", 20, 58, 60, 10, "center"),
        ],
    ),
]
