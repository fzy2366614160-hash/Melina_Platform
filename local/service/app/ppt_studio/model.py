"""PPT Studio 共享数据结构（与桌面端 project.json 对齐）。"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


SlideTypeLiteral = Literal["cover", "toc", "content", "image_text", "chart", "ending", "unknown"]
ElementKindLiteral = Literal["title", "subtitle", "body", "image", "shape", "placeholder"]


class SlideElementModel(BaseModel):
    id: str
    kind: ElementKindLiteral = "body"
    text: str = ""
    image_path: str = ""
    x: float = 5.0
    y: float = 10.0
    width: float = 90.0
    height: float = 15.0
    align: str = "left"
    meta: Dict[str, Any] = Field(default_factory=dict)


class SlideStructureModel(BaseModel):
    id: str
    index: int = 0
    slide_type: SlideTypeLiteral = "unknown"
    title: str = ""
    body: str = ""
    notes: str = ""
    layout_id: str = ""
    elements: List[SlideElementModel] = Field(default_factory=list)
    image_ids: List[str] = Field(default_factory=list)


class PptProjectModel(BaseModel):
    version: int = 1
    id: str
    title: str = "未命名演示文稿"
    theme_id: str = ""
    slides: List[SlideStructureModel] = Field(default_factory=list)
    source_path: str = ""
    created_at: str = ""
    updated_at: str = ""
    meta: Dict[str, Any] = Field(default_factory=dict)


class TextToPlanRequest(BaseModel):
    project_id: str
    text: str
    title: str = ""


class SlidePlanItemModel(BaseModel):
    slide_type: SlideTypeLiteral
    title: str
    body: str = ""
    layout_id: str = ""
    image_id: str = ""


class SlidePlanModel(BaseModel):
    outline_title: str
    items: List[SlidePlanItemModel] = Field(default_factory=list)


class ApplyPlanRequest(BaseModel):
    project_id: str
    plan: SlidePlanModel
    replace: bool = True


class EditSlideRequest(BaseModel):
    project_id: str
    slide_index: int
    instruction: str
