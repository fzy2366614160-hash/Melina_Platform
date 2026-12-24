"""客户端安装包仓库。文件和版本清单都在仓库 data/releases。"""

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


def package_name(version: str, kind: str = "client") -> str:
    if not _VERSION.fullmatch(version or ""):
        raise ValueError("版本号只能含字母、数字、点和连字符")
    if kind not in ("client", "local"):
        raise ValueError("安装包只有前端和本地前后端两种")
    prefix = "MelinaLocal" if kind == "local" else "Melina"
    return f"{prefix}-{version}-win64.zip"


class ReleaseRepo:
    def __init__(self, root: str) -> None:
        self.root = os.path.abspath(root)
        self.files = os.path.join(self.root, "files")
        self.catalog_path = os.path.join(self.root, "catalog.json")
        os.makedirs(self.files, exist_ok=True)

    def _read(self) -> Dict[str, Any]:
        if not os.path.isfile(self.catalog_path):
            return {"current": "", "current_local": "", "items": []}
        try:
            with open(self.catalog_path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception:
            return {"current": "", "current_local": "", "items": []}
        if not isinstance(data, dict):
            return {"current": "", "current_local": "", "items": []}
        items = data.get("items") if isinstance(data.get("items"), list) else []
        return {
            "current": str(data.get("current") or ""),
            "current_local": str(data.get("current_local") or ""),
            "items": items,
        }

    def _write(self, data: Dict[str, Any]) -> None:
        os.makedirs(self.root, exist_ok=True)
        temp = self.catalog_path + ".tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temp, self.catalog_path)

    def add_zip(self, version: str, notes: str, source: str, *, kind: str = "client", make_current: bool = True) -> str:
        name = package_name(version, kind)
        if not os.path.isfile(source):
            raise ValueError("安装包文件不存在")
        dest = os.path.join(self.files, name)
        with _LOCK:
            shutil.copy2(source, dest)
            data = self._read()
            items = [
                item for item in data["items"]
                if not (str(item.get("version")) == version and str(item.get("kind") or "client") == kind)
            ]
            items.append({
                "version": version,
                "kind": kind,
                "file": name,
                "notes": notes or "",
                "created_at": _now(),
            })
            data["items"] = items
            current_key = "current_local" if kind == "local" else "current"
            if make_current or not data.get(current_key):
                data[current_key] = version
            self._write(data)
        return name

    def set_current(self, version: str, kind: str = "client") -> None:
        with _LOCK:
            data = self._read()
            if not any(
                str(item.get("version")) == version and str(item.get("kind") or "client") == kind
                for item in data["items"]
            ):
                raise ValueError("没有这个版本")
            if kind == "local":
                data["current_local"] = version
            else:
                data["current"] = version
            self._write(data)

    def file_path(self, name: str) -> Optional[str]:
        base = os.path.basename(name or "")
        if not re.fullmatch(r"Melina(?:Local)?-[0-9A-Za-z][0-9A-Za-z._-]{0,31}-win64\.zip", base):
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
                "kind": str(item.get("kind") or "client"),
                "file": filename,
                "notes": str(item.get("notes") or ""),
                "created_at": str(item.get("created_at") or ""),
            })
        items.sort(key=lambda item: _version_key(item["version"]), reverse=True)
        client_items = [item for item in items if item["kind"] != "local"]
        local_items = [item for item in items if item["kind"] == "local"]

        def _current(pool, selected):
            found = next((item for item in pool if item["version"] == selected), None)
            if found is None and pool:
                found = pool[0]
            ready = found is not None and self.file_path(found["file"]) is not None
            return found, ready

        current, ready = _current(client_items, data.get("current"))
        local, local_ready = _current(local_items, data.get("current_local"))
        return {
            "ready": ready,
            "version": "" if current is None else current["version"],
            "file": "" if current is None else current["file"],
            "notes": "" if current is None else current["notes"],
            "versions": [
                {
                    "version": item["version"],
                    "kind": item["kind"],
                    "file": item["file"],
                    "notes": item["notes"],
                    "created_at": item["created_at"],
                }
                for item in client_items
            ],
            "local": {
                "ready": local_ready,
                "version": "" if local is None else local["version"],
                "file": "" if local is None else local["file"],
                "notes": "" if local is None else local["notes"],
                "versions": [
                    {
                        "version": item["version"],
                        "kind": "local",
                        "file": item["file"],
                        "notes": item["notes"],
                        "created_at": item["created_at"],
                    }
                    for item in local_items
                ],
            },
        }
