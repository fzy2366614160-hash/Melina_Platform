"""项目路径：仓库根 / local 桌面前端 / 资源目录。

本地业务数据在 ``<repo>/local/data``。
"""

from __future__ import annotations

import os


def repo_root() -> str:
    """定位含 local/frontend 与 local/service 的仓库根目录。"""
    if bool(getattr(__import__("sys"), "frozen", False)):
        from app.common.runtime_mode import find_repo_root

        found = find_repo_root()
        if found:
            return found
    here = os.path.abspath(os.path.dirname(__file__))
    cur = here
    for _ in range(10):
        if os.path.isdir(os.path.join(cur, "local", "frontend")) and os.path.isdir(
            os.path.join(cur, "local", "service", "app")
        ):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return os.path.abspath(os.path.join(here, "..", "..", "..", ".."))


def pyside_root() -> str:
    """local 桌面前端根目录（含 app/、assets/）。"""
    if bool(getattr(__import__("sys"), "frozen", False)):
        from app.common.runtime_mode import bundle_dir

        bundled = bundle_dir()
        if os.path.isdir(os.path.join(bundled, "assets")):
            return bundled
    package_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    if os.path.isdir(os.path.join(package_root, "assets")) and os.path.isdir(
        os.path.join(package_root, "app")
    ):
        return package_root
    root = repo_root()
    nested = os.path.join(root, "local", "frontend")
    if os.path.isdir(os.path.join(nested, "assets")):
        return nested
    return package_root


def frontend_root() -> str:
    return pyside_root()


def assets_dir() -> str:
    return os.path.join(pyside_root(), "assets")


def app_icons_dir() -> str:
    return os.path.join(assets_dir(), "app_icons")
