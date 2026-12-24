"""冻结成 exe 之后，分清本机使用和发给别人的安装目录。"""

from __future__ import annotations

import os
import sys
from typing import Optional


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def executable_dir() -> str:
    if is_frozen():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.abspath(os.getcwd())


def local_package_root() -> str:
    """本地安装包的根目录。普通客户端和开发仓库返回空字符串。"""
    here = executable_dir()
    for folder in (here, os.path.dirname(here)):
        backend = os.path.join(folder, "backend", "MelinaBackend.exe")
        launcher = os.path.join(folder, "MelinaLocal.exe")
        if os.path.isfile(backend) or os.path.isfile(launcher):
            return folder
    return ""


def bundle_dir() -> str:
    """PyInstaller 解开资源的目录。开发时用不到。"""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", "")
        if meipass:
            return os.path.abspath(meipass)
        return executable_dir()
    return ""


def find_repo_root(start: Optional[str] = None) -> str:
    """从 exe 所在目录向上找仓库。安装到别的电脑上时找不到，这是预期的。"""
    cur = os.path.abspath(start or executable_dir())
    for _ in range(8):
        if os.path.isdir(os.path.join(cur, "local", "frontend")) and os.path.isdir(
            os.path.join(cur, "local", "service", "app")
        ):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return ""


def prepare_runtime() -> None:
    """在读任何业务数据之前决定目录。

    exe 还放在本仓库的 dist 里时，继续用原来的 backend/data。
    别人解压到自己的电脑时，本地只放空缓存，账号和业务走网站。
    """
    if not is_frozen():
        return
    # 打包后的前端每次启动都要能向 Melina 重新验证。业务数据是否走本机，由登录结果决定。
    os.environ.setdefault("MELINA_LOGIN", "1")
    if os.getenv("LLM_BACKEND_DATA_DIR", "").strip():
        return
    from app.common.shared_modules import load

    os.environ["LLM_BACKEND_DATA_DIR"] = load("local_data_pref").resolve_user_data_dir(executable_dir())
