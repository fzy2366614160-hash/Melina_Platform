"""项目级图片 Workspace。"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from uuid import uuid4

try:
    from PIL import Image

    _HAS_PIL = True
except ImportError:
    _HAS_PIL = False

_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}


@dataclass
class ImageAsset:
    id: str
    filename: str
    path: str
    thumbnail_path: str = ""
    caption: str = ""
    tags: List[str] = field(default_factory=list)
    used: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "filename": self.filename,
            "path": self.path,
            "thumbnail_path": self.thumbnail_path,
            "caption": self.caption,
            "tags": list(self.tags),
            "used": self.used,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> ImageAsset:
        return cls(
            id=str(data.get("id") or ""),
            filename=str(data.get("filename") or ""),
            path=str(data.get("path") or ""),
            thumbnail_path=str(data.get("thumbnail_path") or ""),
            caption=str(data.get("caption") or ""),
            tags=[str(x) for x in (data.get("tags") or [])],
            used=bool(data.get("used")),
        )


class ImageWorkspaceService:
    def __init__(self, project_dir: str) -> None:
        self._project_dir = project_dir
        self._images_dir = os.path.join(project_dir, "images")
        self._thumb_dir = os.path.join(project_dir, "images", ".thumbs")
        self._manifest_path = os.path.join(project_dir, "images", "workspace.json")
        os.makedirs(self._images_dir, exist_ok=True)
        os.makedirs(self._thumb_dir, exist_ok=True)

    def load_assets(self) -> List[ImageAsset]:
        if not os.path.isfile(self._manifest_path):
            return []
        try:
            with open(self._manifest_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            items = data.get("items") if isinstance(data, dict) else data
            if not isinstance(items, list):
                return []
            return [ImageAsset.from_dict(x) for x in items if isinstance(x, dict)]
        except Exception:
            return []

    def save_assets(self, assets: List[ImageAsset]) -> None:
        payload = {"version": 1, "items": [a.to_dict() for a in assets]}
        with open(self._manifest_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

    def import_folder(self, folder_path: str) -> List[ImageAsset]:
        folder = str(folder_path or "").strip()
        if not folder or not os.path.isdir(folder):
            raise FileNotFoundError(f"找不到文件夹: {folder}")

        existing = {a.filename: a for a in self.load_assets()}
        imported: List[ImageAsset] = []

        for name in sorted(os.listdir(folder)):
            ext = os.path.splitext(name)[1].lower()
            if ext not in _IMAGE_EXTS:
                continue
            src = os.path.join(folder, name)
            if not os.path.isfile(src):
                continue

            asset_id = f"img_{uuid4().hex[:10]}"
            dest_name = f"{asset_id}{ext}"
            dest_path = os.path.join(self._images_dir, dest_name)
            shutil.copy2(src, dest_path)

            thumb_path = self._make_thumbnail(dest_path, asset_id)
            caption = os.path.splitext(name)[0].replace("_", " ").replace("-", " ")

            asset = ImageAsset(
                id=asset_id,
                filename=name,
                path=dest_path,
                thumbnail_path=thumb_path,
                caption=caption,
                tags=self._guess_tags(caption),
            )
            existing[dest_name] = asset
            imported.append(asset)

        all_assets = list(existing.values())
        self.save_assets(all_assets)
        return imported

    def available_paths(self) -> List[str]:
        return [a.path for a in self.load_assets() if os.path.isfile(a.path) and not a.used]

    def mark_used(self, path: str) -> None:
        assets = self.load_assets()
        changed = False
        for a in assets:
            if a.path == path:
                a.used = True
                changed = True
        if changed:
            self.save_assets(assets)

    def _make_thumbnail(self, image_path: str, asset_id: str) -> str:
        thumb_path = os.path.join(self._thumb_dir, f"{asset_id}.jpg")
        if not _HAS_PIL:
            return image_path
        try:
            with Image.open(image_path) as im:
                im.thumbnail((240, 180))
                if im.mode in ("RGBA", "P"):
                    im = im.convert("RGB")
                im.save(thumb_path, "JPEG", quality=85)
            return thumb_path
        except Exception:
            return image_path

    def _guess_tags(self, caption: str) -> List[str]:
        words = [w for w in caption.split() if len(w) >= 2]
        return words[:5]
