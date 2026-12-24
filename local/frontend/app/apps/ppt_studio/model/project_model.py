"""PPT 项目模型 — project.json 持久化结构。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List
from uuid import uuid4

from app.apps.ppt_studio.model.slide_model import SlideStructure, new_slide_id


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def new_project_id() -> str:
    return f"proj_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:6]}"


@dataclass
class PptProject:
    id: str
    title: str
    theme_id: str = ""
    slides: List[SlideStructure] = field(default_factory=list)
    source_path: str = ""
    created_at: str = ""
    updated_at: str = ""
    meta: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": 1,
            "id": self.id,
            "title": self.title,
            "theme_id": self.theme_id,
            "slides": [s.to_dict() for s in self.slides],
            "source_path": self.source_path,
            "created_at": self.created_at or _now(),
            "updated_at": self.updated_at or _now(),
            "meta": dict(self.meta or {}),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> PptProject:
        slides_raw = data.get("slides")
        slides: List[SlideStructure] = []
        if isinstance(slides_raw, list):
            slides = [SlideStructure.from_dict(x) for x in slides_raw if isinstance(x, dict)]
        slides.sort(key=lambda s: s.index)
        return cls(
            id=str(data.get("id") or new_project_id()),
            title=str(data.get("title") or "未命名演示文稿"),
            theme_id=str(data.get("theme_id") or ""),
            slides=slides,
            source_path=str(data.get("source_path") or ""),
            created_at=str(data.get("created_at") or _now()),
            updated_at=str(data.get("updated_at") or _now()),
            meta=dict(data.get("meta") or {}),
        )

    @property
    def slide_count(self) -> int:
        return len(self.slides)

    def reindex_slides(self) -> None:
        for i, slide in enumerate(self.slides):
            slide.index = i

    def touch(self) -> None:
        self.updated_at = _now()


def default_blank_project(title: str = "新建演示文稿", project_id: str = "") -> PptProject:
    """状态 A：空白 PPT，无幻灯片。"""
    pid = str(project_id or new_project_id()).strip() or new_project_id()
    now = _now()
    return PptProject(
        id=pid,
        title=str(title or "新建演示文稿").strip() or "新建演示文稿",
        slides=[],
        created_at=now,
        updated_at=now,
        meta={"editor_state": "blank"},
    )
