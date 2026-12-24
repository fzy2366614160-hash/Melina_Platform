"""桌面端读取 shared/product_access.py。开发仓库和测试包都能找到 shared/。"""

from __future__ import annotations

import importlib
import os
import sys
from types import ModuleType

from app.common.project_paths import repo_root


def shared_module(name: str) -> ModuleType:
    if bool(getattr(sys, "frozen", False)):
        return importlib.import_module(name)
    folder = os.path.join(repo_root(), "shared")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    return importlib.import_module(name)


def product_access() -> ModuleType:
    return shared_module("product_access")


def client_version() -> str:
    """安装包里的 version.json 优先。开发仓库仍用 shared 里的版本。"""
    packaged = bool(getattr(sys, "frozen", False)) or os.getenv("MELINA_PACKAGED", "").strip().lower() in (
        "1", "true", "yes", "on",
    )
    if packaged:
        import json

        from app.common.runtime_mode import local_package_root

        folders = []
        package = local_package_root()
        if package:
            folders.append(package)
        folders.append(
            os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) else os.getcwd()
        )
        for folder in folders:
            path = os.path.join(folder, "version.json")
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    data = json.load(handle)
                found = str((data or {}).get("version") or "").strip()
                if found:
                    return found
            except Exception:
                continue
    try:
        return str(product_access().APP_VERSION)
    except Exception:
        return "0.1.1"
