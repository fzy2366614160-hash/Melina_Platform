"""PPT Studio 项目读写服务。"""

from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.data_layout import DataLayout
from app.ppt_studio.model import PptProjectModel


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class PptStudioService:
    def __init__(self, layout: Optional[DataLayout] = None) -> None:
        self._layout = layout or DataLayout()
        self._projects_root = self._layout.path("ppt_studio", "projects")
        os.makedirs(self._projects_root, exist_ok=True)

    def project_path(self, project_id: str) -> str:
        return os.path.join(self._projects_root, str(project_id or "").strip(), "project.json")

    def load_project(self, project_id: str) -> Optional[PptProjectModel]:
        path = self.project_path(project_id)
        if not os.path.isfile(path):
            return None
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return None
        return PptProjectModel.model_validate(data)

    def save_project(self, project: PptProjectModel) -> PptProjectModel:
        project.updated_at = _now()
        path = self.project_path(project.id)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(project.model_dump(), f, ensure_ascii=False, indent=2)
        return project

    def list_projects(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        if not os.path.isdir(self._projects_root):
            return out
        for name in os.listdir(self._projects_root):
            proj = self.load_project(name)
            if proj is None:
                continue
            out.append(
                {
                    "id": proj.id,
                    "title": proj.title,
                    "slide_count": len(proj.slides),
                    "updated_at": proj.updated_at,
                }
            )
        out.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)
        return out
