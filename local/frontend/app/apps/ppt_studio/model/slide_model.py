"""Slide Structure Model — 所有 PPT 编辑围绕此结构，禁止直接操作 pptx。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List
from uuid import uuid4


class SlideType(str, Enum):
    COVER = "cover"
    TOC = "toc"
    CONTENT = "content"
    IMAGE_TEXT = "image_text"
    CHART = "chart"
    ENDING = "ending"
    UNKNOWN = "unknown"


class ElementKind(str, Enum):
    TITLE = "title"
    SUBTITLE = "subtitle"
    BODY = "body"
    IMAGE = "image"
    SHAPE = "shape"
    PLACEHOLDER = "placeholder"


def new_element_id() -> str:
    return f"el_{uuid4().hex[:10]}"


def new_slide_id() -> str:
    return f"sl_{uuid4().hex[:10]}"


@dataclass
class SlideElement:
    """单页内一个语义元素（非 UI 文本框）。"""

    id: str
    kind: ElementKind
    text: str = ""
    image_path: str = ""
    x: float = 5.0
    y: float = 10.0
    width: float = 90.0
    height: float = 15.0
    align: str = "left"
    meta: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind.value,
            "text": self.text,
            "image_path": self.image_path,
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "align": self.align,
            "meta": dict(self.meta or {}),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> SlideElement:
        kind_raw = str(data.get("kind", ElementKind.BODY.value))
        try:
            kind = ElementKind(kind_raw)
        except ValueError:
            kind = ElementKind.BODY
        return cls(
            id=str(data.get("id") or new_element_id()),
            kind=kind,
            text=str(data.get("text") or ""),
            image_path=str(data.get("image_path") or ""),
            x=float(data.get("x", 5.0)),
            y=float(data.get("y", 10.0)),
            width=float(data.get("width", 90.0)),
            height=float(data.get("height", 15.0)),
            align=str(data.get("align") or "left"),
            meta=dict(data.get("meta") or {}),
        )


@dataclass
class SlideStructure:
    """单页语义结构。"""

    id: str
    index: int
    slide_type: SlideType
    title: str = ""
    body: str = ""
    notes: str = ""
    layout_id: str = ""
    elements: List[SlideElement] = field(default_factory=list)
    image_ids: List[str] = field(default_factory=list)
    background: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "index": self.index,
            "slide_type": self.slide_type.value,
            "title": self.title,
            "body": self.body,
            "notes": self.notes,
            "layout_id": self.layout_id,
            "elements": [e.to_dict() for e in self.elements],
            "image_ids": list(self.image_ids),
            "background": dict(self.background or {}),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> SlideStructure:
        st_raw = str(data.get("slide_type", SlideType.UNKNOWN.value))
        try:
            slide_type = SlideType(st_raw)
        except ValueError:
            slide_type = SlideType.UNKNOWN
        elements_raw = data.get("elements")
        elements: List[SlideElement] = []
        if isinstance(elements_raw, list):
            elements = [SlideElement.from_dict(x) for x in elements_raw if isinstance(x, dict)]
        return cls(
            id=str(data.get("id") or new_slide_id()),
            index=int(data.get("index", 0)),
            slide_type=slide_type,
            title=str(data.get("title") or ""),
            body=str(data.get("body") or ""),
            notes=str(data.get("notes") or ""),
            layout_id=str(data.get("layout_id") or ""),
            elements=elements,
            image_ids=[str(x) for x in (data.get("image_ids") or [])],
            background=dict(data.get("background") or {}),
        )

    def primary_title(self) -> str:
        if self.title.strip():
            return self.title.strip()
        for el in self.elements:
            if el.kind in (ElementKind.TITLE, ElementKind.SUBTITLE) and el.text.strip():
                return el.text.strip()
        return f"幻灯片 {self.index + 1}"
