"""安装包放在 Melina 这台机器上，不放进业务后端。"""

from __future__ import annotations

import importlib.util
import os
from typing import Any, Dict

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from account_routes import require_admin
from release_repo import ReleaseRepo, package_name

router = APIRouter(tags=["releases"])
_repo: ReleaseRepo | None = None


def bind_repo(repo: ReleaseRepo) -> None:
    global _repo
    _repo = repo


def _repo_or_503() -> ReleaseRepo:
    if _repo is None:
        raise HTTPException(status_code=503, detail="安装包仓库还没准备好")
    return _repo


def _source_root() -> str:
    env = os.getenv("MELINA_SOURCE_ROOT", "").strip()
    if env and os.path.isfile(os.path.join(env, "scripts", "package_client.py")):
        return env
    here = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    if os.path.isfile(os.path.join(here, "scripts", "package_client.py")):
        return here
    return ""


class ReleaseBody(BaseModel):
    version: str
    notes: str = ""


class CurrentBody(BaseModel):
    version: str
    kind: str = "client"


@router.get("/release.json")
def release_json() -> Dict[str, Any]:
    return _repo_or_503().catalog()


@router.get("/download/{name}")
def download_release(name: str):
    path = _repo_or_503().file_path(name)
    if path is None:
        raise HTTPException(status_code=404, detail="安装包还没有放上服务器")
    return FileResponse(path, filename=os.path.basename(path), media_type="application/zip")


@router.get("/api/releases")
def list_releases(_: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    return _repo_or_503().catalog()


@router.post("/api/releases/current")
def make_current(payload: CurrentBody, _: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    try:
        _repo_or_503().set_current(payload.version.strip(), payload.kind or "client")
        from version_store import save_required_version

        save_required_version(payload.version.strip())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _repo_or_503().catalog()


@router.post("/api/releases/upload")
async def upload_release(
    version: str = Form(...),
    notes: str = Form(""),
    kind: str = Form("client"),
    file: UploadFile = File(...),
    _: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, Any]:
    repo = _repo_or_503()
    try:
        filename = package_name(version.strip(), kind or "client")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    dest = os.path.join(repo.files, filename + ".partial")
    try:
        with open(dest, "wb") as handle:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
        repo.add_zip(version.strip(), notes, dest, kind=kind or "client")
        from version_store import save_required_version

        save_required_version(version.strip())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        if os.path.isfile(dest):
            os.remove(dest)
    return repo.catalog()


@router.post("/api/releases/build")
def build_release(payload: ReleaseBody, _: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    root = _source_root()
    if not root:
        raise HTTPException(status_code=400, detail="这台机器上没有客户端源码。请在开发电脑打包后，用上传把 zip 放上来。")
    spec = importlib.util.spec_from_file_location("package_client", os.path.join(root, "scripts", "package_client.py"))
    if spec is None or spec.loader is None:
        raise HTTPException(status_code=400, detail="找不到打包脚本")
    module = importlib.util.module_from_spec(spec)
    repo = _repo_or_503()
    try:
        spec.loader.exec_module(module)
        zip_path = module.build(payload.version.strip())
        repo.add_zip(payload.version.strip(), payload.notes, str(zip_path))
        from version_store import save_required_version

        save_required_version(payload.version.strip())
    except (ValueError, SystemExit) as exc:
        raise HTTPException(status_code=400, detail=str(exc) or "打包失败") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc) or "打包失败") from exc
    return repo.catalog()
