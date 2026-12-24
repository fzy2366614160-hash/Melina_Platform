"""管理员上传新的 Melina 程序。首页和接口都不对普通账号开放。"""

from __future__ import annotations

import json
import os
import zipfile
from datetime import datetime
from io import BytesIO
from typing import Any, Dict

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from account_routes import require_admin
from settings import data_dir
from version_store import required_client_version, save_required_version

router = APIRouter(tags=["melina-update"])

_EXE_NAMES = {"melina.exe", "melina"}


def update_dir() -> str:
    folder = data_dir() / "melina-update"
    folder.mkdir(parents=True, exist_ok=True)
    return str(folder)


def pending_path() -> str:
    return os.path.join(update_dir(), "pending.json")


def incoming_exe_path() -> str:
    return os.path.join(update_dir(), "Melina.exe")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _read_pending() -> Dict[str, Any]:
    path = pending_path()
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_pending(payload: Dict[str, Any]) -> None:
    path = pending_path()
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temp, path)


def _extract_exe(filename: str, payload: bytes) -> bytes:
    name = os.path.basename(filename or "").strip()
    lower = name.lower()
    if lower.endswith(".exe"):
        if not payload:
            raise ValueError("上传的程序是空的")
        return payload
    if not lower.endswith(".zip"):
        raise ValueError("请上传 Melina.exe，或里面有 Melina.exe 的 zip")
    try:
        with zipfile.ZipFile(BytesIO(payload)) as archive:
            chosen = ""
            for item in archive.namelist():
                base = os.path.basename(item).lower()
                if base in _EXE_NAMES or base == "melina.exe":
                    chosen = item
                    break
            if not chosen:
                raise ValueError("zip 里没有 Melina.exe")
            data = archive.read(chosen)
    except zipfile.BadZipFile as exc:
        raise ValueError("这个 zip 读不出来") from exc
    if not data:
        raise ValueError("zip 里的 Melina.exe 是空的")
    return data


@router.get("/api/melina/update")
def melina_update_status(_: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    pending = _read_pending()
    return {
        "pending": bool(pending.get("pending")),
        "received_at": str(pending.get("received_at") or ""),
        "version": str(pending.get("version") or required_client_version()),
        "detail": str(pending.get("detail") or ""),
    }


@router.post("/api/melina/update")
async def upload_melina_package(
    file: UploadFile = File(...),
    version: str = Form(...),
    _: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, Any]:
    try:
        from version_store import normalize_version

        typed = normalize_version(version)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    raw = await file.read()
    try:
        exe = _extract_exe(file.filename or "", raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    dest = incoming_exe_path()
    temp = dest + ".partial"
    with open(temp, "wb") as handle:
        handle.write(exe)
    os.replace(temp, dest)
    save_required_version(typed)
    _write_pending(
        {
            "pending": True,
            "received_at": _now(),
            "exe": dest,
            "version": typed,
            "detail": "已收下新程序，等重启服务替换当前 Melina",
        }
    )
    return {
        "ok": True,
        "pending": True,
        "version": typed,
        "detail": "已收下新程序。重启服务会停掉当前 Melina、换上新程序；新程序起不来就回到旧程序。",
    }
