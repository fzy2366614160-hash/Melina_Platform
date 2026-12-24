"""project.json 读写。"""

from __future__ import annotations

import json
import os
import shutil
from typing import Any, Dict, List, Optional

from app.apps.ppt_studio.model.project_model import PptProject, default_blank_project
from app.common.storage import JsonStorage


class ProjectStore:
    def __init__(self, storage: JsonStorage) -> None:
        self._storage = storage

    def project_json_path(self, project_id: str) -> str:
        return os.path.join(self._storage.ppt_project_dir(project_id), "project.json")

    def project_dir(self, project_id: str) -> str:
        return self._storage.ppt_project_dir(project_id)

    def images_dir(self, project_id: str) -> str:
        path = os.path.join(self.project_dir(project_id), "images")
        os.makedirs(path, exist_ok=True)
        return path

    def layouts_dir(self, project_id: str) -> str:
        path = os.path.join(self.project_dir(project_id), "layouts")
        os.makedirs(path, exist_ok=True)
        return path

    def load(self, project_id: str) -> Optional[PptProject]:
        pid = str(project_id or "").strip()
        if not pid:
            return None
        path = self.project_json_path(pid)
        if not os.path.isfile(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return None
            return PptProject.from_dict(data)
        except Exception:
            return None

    def save(self, project: PptProject) -> None:
        project.touch()
        project.reindex_slides()
        path = self.project_json_path(project.id)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(project.to_dict(), f, ensure_ascii=False, indent=2)

    def create_blank(self, title: str = "新建演示文稿", project_id: str = "") -> PptProject:
        project = default_blank_project(title=title, project_id=project_id)
        self.save(project)
        return project

    def list_projects(self) -> List[Dict[str, Any]]:
        root = self._storage.ppt_studio_projects_dir
        out: List[Dict[str, Any]] = []
        if not os.path.isdir(root):
            return out
        for name in os.listdir(root):
            path = os.path.join(root, name, "project.json")
            if not os.path.isfile(path):
                continue
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    out.append(
                        {
                            "id": str(data.get("id") or name),
                            "title": str(data.get("title") or "未命名"),
                            "updated_at": str(data.get("updated_at") or ""),
                            "slide_count": len(data.get("slides") or []),
                        }
                    )
            except Exception:
                continue
        out.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)
        return out

    def copy_source_pptx(self, project_id: str, source_path: str) -> str:
        """将源 pptx 复制到项目目录，返回相对路径。"""
        ext = os.path.splitext(source_path)[1] or ".pptx"
        dest = os.path.join(self.project_dir(project_id), f"source{ext}")
        shutil.copy2(source_path, dest)
        return os.path.basename(dest)

    def export_pptx_path(self, project_id: str) -> str:
        return os.path.join(self.project_dir(project_id), "export.pptx")
