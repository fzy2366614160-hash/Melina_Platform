"""对照网站上的版本清单，下载更新的安装包并在退出后替换当前目录。"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import zipfile
from typing import Any, Dict, Optional

import httpx

from app.common.backend_http_base import auth_http_base
from app.common.product_access_loader import client_version, product_access
from app.common.runtime_mode import executable_dir, is_frozen


def fetch_catalog(timeout: float = 4.0) -> Optional[Dict[str, Any]]:
    url = auth_http_base().rstrip("/") + "/release.json"
    try:
        response = httpx.get(url, timeout=timeout, follow_redirects=True)
        response.raise_for_status()
        data = response.json()
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def newer_version(remote: str, local: str) -> bool:
    access = product_access()
    remote_parts = access.parse_version(remote)
    local_parts = access.parse_version(local)
    return remote_parts > local_parts


def _download(url: str, dest: str, on_progress=None) -> None:
    with httpx.stream("GET", url, timeout=None, follow_redirects=True) as response:
        response.raise_for_status()
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        with open(dest, "wb") as handle:
            for chunk in response.iter_bytes(256 * 1024):
                if not chunk:
                    continue
                handle.write(chunk)
                done += len(chunk)
                if on_progress is not None and on_progress(done, total) is False:
                    raise RuntimeError("已取消下载")


def _looks_like_package(folder: str) -> bool:
    names = (
        "Melina.exe",
        "MelinaLocal.exe",
        "启动Melina.bat",
        os.path.join("local", "run.py"),
        os.path.join("pyside", "run.py"),
        os.path.join("backend", "MelinaBackend.exe"),
        os.path.join("frontend", "Melina.exe"),
    )
    return any(os.path.isfile(os.path.join(folder, name)) for name in names)


def pending_update(catalog: Dict[str, Any], *, local_install: bool, current: str) -> Optional[tuple]:
    """该装的版本和文件名。没有更新时返回 None。"""
    if not isinstance(catalog, dict):
        return None
    if local_install:
        info = catalog.get("local") if isinstance(catalog.get("local"), dict) else {}
        if not info.get("ready"):
            return None
        remote = str(info.get("version") or "").strip()
        filename = str(info.get("file") or "").strip()
    else:
        if not catalog.get("ready"):
            return None
        remote = str(catalog.get("version") or "").strip()
        filename = str(catalog.get("file") or "").strip()
    if not remote or not filename or not newer_version(remote, current):
        return None
    return remote, filename


def _stage_zip(zip_path: str) -> str:
    stage = tempfile.mkdtemp(prefix="melina-update-")
    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(stage)
    if _looks_like_package(stage):
        return stage
    nested = [
        os.path.join(stage, name)
        for name in os.listdir(stage)
        if os.path.isdir(os.path.join(stage, name))
    ]
    if len(nested) == 1 and _looks_like_package(nested[0]):
        return nested[0]
    raise RuntimeError("更新包里没有可安装的程序")


def install_dir() -> str:
    if is_frozen():
        return executable_dir()
    return os.path.abspath(os.getcwd())


def _is_dev_tree(folder: str) -> bool:
    return os.path.isdir(os.path.join(folder, "shared", "service", "app")) and os.path.isfile(os.path.join(folder, "local", "run.py"))


def _write_apply_script(source: str, dest: str) -> str:
    script = os.path.join(tempfile.gettempdir(), "melina-apply-update.bat")
    # 等当前进程退出后再覆盖。业务数据不在安装目录里。
    text = "\r\n".join([
        "@echo off",
        "set PID=%1",
        "set SRC=%~2",
        "set DEST=%~3",
        ":wait",
        'tasklist /FI "PID eq %PID%" | find "%PID%" >nul',
        "if not errorlevel 1 (",
        "  timeout /t 1 /nobreak >nul",
        "  goto wait",
        ")",
        "set N=0",
        ":copy",
        'xcopy "%SRC%\\*" "%DEST%\\" /E /Y /I >nul',
        "if not errorlevel 1 goto copied",
        "set /a N+=1",
        "if %N%==15 goto copied",
        "timeout /t 1 /nobreak >nul",
        "goto copy",
        ":copied",
        'if exist "%DEST%\\MelinaLocal.exe" (',
        '  start "" "%DEST%\\MelinaLocal.exe"',
        ') else if exist "%DEST%\\Melina.exe" (',
        '  start "" "%DEST%\\Melina.exe"',
        ") else (",
        '  start "" "%DEST%\\启动Melina.bat"',
        ")",
        "",
    ])
    with open(script, "w", encoding="utf-8") as handle:
        handle.write(text)
    return script


def _packaged_client() -> bool:
    if is_frozen():
        return True
    return os.getenv("MELINA_PACKAGED", "").strip().lower() in ("1", "true", "yes", "on")


def offer_update() -> bool:
    """有新版本并开始替换时返回 True，调用方应退出。开发仓库不覆盖自己。"""
    if not _packaged_client():
        return False
    if _is_dev_tree(install_dir()):
        return False
    from app.common.runtime_mode import local_package_root

    package_root = local_package_root()
    catalog = fetch_catalog()
    found = pending_update(
        catalog or {},
        local_install=bool(package_root),
        current=client_version(),
    )
    if found is None:
        return False
    remote, filename = found
    from PySide2.QtWidgets import QApplication, QMessageBox, QProgressDialog

    answer = QMessageBox.question(
        None,
        "更新",
        f"网站上有 {remote}，当前是 {client_version()}。要现在下载并替换这个目录里的程序吗？",
    )
    if answer != QMessageBox.Yes:
        return False
    url = auth_http_base().rstrip("/") + "/download/" + filename
    zip_path = os.path.join(tempfile.gettempdir(), filename)
    box = QProgressDialog(f"正在下载 {remote}", "取消", 0, 100, None)
    box.setWindowTitle("更新")
    box.setMinimumDuration(0)
    box.setAutoClose(False)
    box.setValue(0)

    def _on_progress(done: int, total: int):
        if box.wasCanceled():
            return False
        if total > 0:
            box.setMaximum(total)
            box.setValue(min(done, total))
            box.setLabelText(f"正在下载 {remote}    {done // 1024} / {total // 1024} KB")
        else:
            box.setMaximum(0)
            box.setLabelText(f"正在下载 {remote}    {done // 1024} KB")
        QApplication.processEvents()
        return not box.wasCanceled()

    try:
        _download(url, zip_path, _on_progress)
        if box.wasCanceled():
            raise RuntimeError("已取消下载")
        box.setLabelText("正在准备替换，程序会退出后自动换上新版本")
        box.setMaximum(0)
        QApplication.processEvents()
        source = _stage_zip(zip_path)
        target = package_root or install_dir()
        script = _write_apply_script(source, target)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(
            ["cmd", "/c", script, str(os.getpid()), source, target],
            creationflags=flags,
        )
    except Exception as exc:
        box.close()
        if os.path.isfile(zip_path) and "取消" in str(exc):
            try:
                os.remove(zip_path)
            except Exception:
                pass
        if "取消" in str(exc):
            return False
        QMessageBox.warning(None, "更新", f"没有换成新版本：{exc}")
        return False
    box.close()
    return True
