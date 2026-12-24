"""客户端安装包仓库。文件和版本清单都在 backend/data/releases。"""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

_VERSION = re.compile(r"[0-9A-Za-z][0-9A-Za-z._-]{0,31}")
_LOCK = threading.Lock()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _version_key(text: str) -> tuple:
    parts: List[int] = []
    for piece in str(text or "").split("."):
        digits = ""
        for ch in piece:
            if ch.isdigit():
                digits += ch
            else:
                break
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) or (0,)


def package_name(version: str) -> str:
    if not _VERSION.fullmatch(version or ""):
        raise ValueError("版本号只能含字母、数字、点和连字符")
    return f"Melina-{version}-win64.zip"


class ReleaseRepo:
    def __init__(self, root: str) -> None:
        self.root = os.path.abspath(root)
        self.files = os.path.join(self.root, "files")
        self.catalog_path = os.path.join(self.root, "catalog.json")
        os.makedirs(self.files, exist_ok=True)

    def _read(self) -> Dict[str, Any]:
        if not os.path.isfile(self.catalog_path):
            return {"current": "", "items": []}
        try:
            with open(self.catalog_path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception:
            return {"current": "", "items": []}
        if not isinstance(data, dict):
            return {"current": "", "items": []}
        items = data.get("items") if isinstance(data.get("items"), list) else []
        return {"current": str(data.get("current") or ""), "items": items}

    def _write(self, data: Dict[str, Any]) -> None:
        os.makedirs(self.root, exist_ok=True)
        temp = self.catalog_path + ".tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temp, self.catalog_path)

    def add_zip(self, version: str, notes: str, source: str, *, make_current: bool = True) -> str:
        name = package_name(version)
        if not os.path.isfile(source):
            raise ValueError("安装包文件不存在")
        dest = os.path.join(self.files, name)
        with _LOCK:
            shutil.copy2(source, dest)
            data = self._read()
            items = [item for item in data["items"] if str(item.get("version")) != version]
            items.append({
                "version": version,
                "file": name,
                "notes": notes or "",
                "created_at": _now(),
            })
            data["items"] = items
            if make_current or not data.get("current"):
                data["current"] = version
            self._write(data)
        return name

    def set_current(self, version: str) -> None:
        with _LOCK:
            data = self._read()
            if not any(str(item.get("version")) == version for item in data["items"]):
                raise ValueError("没有这个版本")
            data["current"] = version
            self._write(data)

    def file_path(self, name: str) -> Optional[str]:
        base = os.path.basename(name or "")
        if not re.fullmatch(r"Melina-[0-9A-Za-z][0-9A-Za-z._-]{0,31}-win64\.zip", base):
            return None
        path = os.path.abspath(os.path.join(self.files, base))
        if os.path.dirname(path) != os.path.abspath(self.files) or not os.path.isfile(path):
            return None
        return path

    def catalog(self) -> Dict[str, Any]:
        data = self._read()
        items = []
        for item in data["items"]:
            if not isinstance(item, dict):
                continue
            version = str(item.get("version") or "")
            filename = str(item.get("file") or "")
            if not version or not filename:
                continue
            items.append({
                "version": version,
                "file": filename,
                "notes": str(item.get("notes") or ""),
                "created_at": str(item.get("created_at") or ""),
            })
        items.sort(key=lambda item: _version_key(item["version"]), reverse=True)
        current = next((item for item in items if item["version"] == data.get("current")), None)
        if current is None and items:
            current = items[0]
        ready = current is not None and self.file_path(current["file"]) is not None
        return {
            "ready": ready,
            "version": "" if current is None else current["version"],
            "file": "" if current is None else current["file"],
            "notes": "" if current is None else current["notes"],
            "versions": [
                {"version": item["version"], "file": item["file"], "notes": item["notes"]}
                for item in items
            ],
        }
