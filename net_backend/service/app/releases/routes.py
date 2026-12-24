"""网站上的下载和发包。安装包存在家里的后端仓库，经隧道取出。"""

from __future__ import annotations

import importlib.util
import os
from typing import Any, Dict

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.data_layout import DataLayout
from app.users.routes import require_admin

router = APIRouter(tags=["releases"])


def release_repo():
    from app.releases.store import ReleaseRepo

    return ReleaseRepo(DataLayout().path("releases"))


def _repo_root() -> str:
    here = os.path.abspath(os.path.dirname(__file__))
    return os.path.abspath(os.path.join(here, "..", "..", "..", ".."))


class ReleaseBody(BaseModel):
    version: str
    notes: str = ""


class CurrentBody(BaseModel):
    version: str


@router.get("/release.json")
def release_json() -> Dict[str, Any]:
    return release_repo().catalog()


@router.get("/download/{name}")
def download_release(name: str):
    path = release_repo().file_path(name)
    if path is None:
        raise HTTPException(status_code=404, detail="安装包还没有放上服务器")
    return FileResponse(path, filename=os.path.basename(path), media_type="application/zip")


@router.get("/api/releases")
def list_releases(_: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    return release_repo().catalog()


@router.post("/api/releases/current")
def make_current(payload: CurrentBody, _: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    try:
        release_repo().set_current(payload.version.strip())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return release_repo().catalog()


@router.post("/api/releases/upload")
async def upload_release(
    version: str = Form(...),
    notes: str = Form(""),
    file: UploadFile = File(...),
    _: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, Any]:
    repo = release_repo()
    try:
        from app.releases.store import package_name

        filename = package_name(version.strip())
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
        repo.add_zip(version.strip(), notes, dest)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        if os.path.isfile(dest):
            os.remove(dest)
    return repo.catalog()


@router.post("/api/releases/build")
def build_release(payload: ReleaseBody, _: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    """用这台机器上的仓库打一个干净的桌面包，放进安装包仓库。"""
    version = payload.version.strip()
    root = _repo_root()
    spec = importlib.util.spec_from_file_location("package_client", os.path.join(root, "scripts", "package_client.py"))
    if spec is None or spec.loader is None:
        raise HTTPException(status_code=500, detail="打包程序不在这台机器上")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
        zip_path = module.build(version)
        release_repo().add_zip(version, payload.notes, str(zip_path))
    except (ValueError, SystemExit) as exc:
        raise HTTPException(status_code=400, detail=str(exc) or "打包失败") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc) or "打包失败") from exc
    return release_repo().catalog()
