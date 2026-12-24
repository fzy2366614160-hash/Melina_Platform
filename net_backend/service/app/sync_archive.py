"""家里的后端收下的数据包。Melina 删掉文件之后，别的电脑从这里下载。"""

from __future__ import annotations

import json
import os
import shutil
import sys
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

router = APIRouter(tags=["sync-archive"])


def _shared():
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "shared"))
    if root not in sys.path:
        sys.path.insert(0, root)
    import data_fingerprint
    import local_data_pref
    return data_fingerprint, local_data_pref


def _root() -> str:
    _, pref = _shared()
    return pref.resolve_user_data_dir(os.path.join(os.path.dirname(__file__), ".."))


def _state_path() -> str:
    folder = os.path.join(_root(), "_sync")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "state.json")


def _read_state() -> Dict[str, Any]:
    try:
        with open(_state_path(), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_state(data: Dict[str, Any]) -> None:
    path = _state_path()
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temp, path)


def _username(request: Request) -> str:
    return str(request.headers.get("x-melina-user") or request.headers.get("X-Melina-User") or "").strip()


def apply_package(username: str, manifest: Dict[str, Any], blob_for) -> Dict[str, Any]:
    """把中转柜里较新的一份写进数据目录。旧的不覆盖。"""
    fingerprint, _ = _shared()
    name = str(username or "").strip()
    revision = int(manifest.get("revision") or 0)
    state = _read_state()
    current = state.get(name) if isinstance(state.get(name), dict) else {}
    if revision <= int(current.get("revision") or 0):
        return {"applied": False, "revision": int(current.get("revision") or 0)}
    root = _root()
    files = manifest.get("files") if isinstance(manifest.get("files"), list) else []
    for item in files:
        if not isinstance(item, dict):
            continue
        rel = fingerprint.safe_relative(str(item.get("path") or ""))
        dest = fingerprint.destination_for(root, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        source = blob_for(str(item.get("sha256") or ""))
        temp = dest + ".syncpartial"
        with open(source, "rb") as incoming, open(temp, "wb") as outgoing:
            shutil.copyfileobj(incoming, outgoing)
        os.replace(temp, dest)
        blob_dir = os.path.join(root, "_sync", "blobs", name)
        os.makedirs(blob_dir, exist_ok=True)
        stored = os.path.join(blob_dir, str(item.get("sha256") or ""))
        if os.path.abspath(source) != os.path.abspath(stored):
            shutil.copy2(dest, stored)
    state[name] = {"revision": revision, "files": files}
    _write_state(state)
    return {"applied": True, "revision": revision}


def manifest_for(username: str) -> Dict[str, Any]:
    state = _read_state()
    current = state.get(username) if isinstance(state.get(username), dict) else {}
    return {
        "revision": int(current.get("revision") or 0),
        "files": current.get("files") if isinstance(current.get("files"), list) else [],
        "stored": True,
    }


@router.get("/api/sync/archive/manifest")
def archive_manifest(request: Request) -> Dict[str, Any]:
    name = _username(request)
    if not name:
        raise HTTPException(status_code=401, detail="缺少账号")
    return manifest_for(name)


@router.get("/api/sync/archive/blob/{sha256}")
def archive_blob(sha256: str, request: Request):
    name = _username(request)
    if not name:
        raise HTTPException(status_code=401, detail="缺少账号")
    path = os.path.join(_root(), "_sync", "blobs", name, sha256)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="家里的后端没有这份文件")
    return FileResponse(path)
