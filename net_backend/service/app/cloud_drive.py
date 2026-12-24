"""按账号存放的云盘。文件落在云端后端数据目录，不进 Melina 账号库。"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, List

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from app.data_layout import DataLayout

router = APIRouter(prefix="/api/cloud-drive", tags=["cloud-drive"])

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+")
_MAX_BYTES = 20 * 1024 * 1024


def _username(request: Request) -> str:
    name = str(request.headers.get("x-melina-user") or "").strip()
    if not name:
        raise HTTPException(status_code=401, detail="云盘请求没有带到账号")
    return name


def _user_dir(username: str) -> str:
    safe = _SAFE_NAME.sub("_", username).strip("._")[:40] or "user"
    folder = os.path.join(DataLayout().root, "cloud_drive", safe)
    os.makedirs(folder, exist_ok=True)
    return folder


def _file_name(name: str) -> str:
    base = os.path.basename(str(name or "").strip())
    cleaned = _SAFE_NAME.sub("_", base).strip("._")
    if not cleaned or cleaned in (".", ".."):
        raise HTTPException(status_code=400, detail="文件名不能用")
    return cleaned[:120]


def _list(folder: str) -> List[Dict[str, Any]]:
    items = []
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        items.append({"name": name, "size": os.path.getsize(path)})
    return items


@router.get("/files")
def list_files(request: Request) -> Dict[str, Any]:
    folder = _user_dir(_username(request))
    return {"files": _list(folder)}


@router.post("/files")
async def upload_file(request: Request, file: UploadFile = File(...)) -> Dict[str, Any]:
    folder = _user_dir(_username(request))
    name = _file_name(file.filename or "")
    dest = os.path.join(folder, name)
    written = 0
    temp = dest + ".partial"
    try:
        with open(temp, "wb") as handle:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > _MAX_BYTES:
                    raise HTTPException(status_code=400, detail="单个文件不能超过 20MB")
                handle.write(chunk)
        os.replace(temp, dest)
    finally:
        if os.path.isfile(temp):
            os.remove(temp)
    return {"ok": True, "name": name, "size": written, "files": _list(folder)}


@router.get("/files/{name}")
def download_file(name: str, request: Request):
    folder = _user_dir(_username(request))
    path = os.path.join(folder, _file_name(name))
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="没有这个文件")
    return FileResponse(path, filename=os.path.basename(path))


@router.delete("/files/{name}")
def delete_file(name: str, request: Request) -> Dict[str, Any]:
    folder = _user_dir(_username(request))
    path = os.path.join(folder, _file_name(name))
    if os.path.isfile(path):
        os.remove(path)
    return {"ok": True, "files": _list(folder)}
