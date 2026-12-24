"""Melina 公网进程的监听和隧道口令。口令只从环境变量读。"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

LISTEN_HOST = os.getenv("MELINA_HOST", "0.0.0.0")
LISTEN_PORT = int(os.getenv("MELINA_PORT", "80"))
HTTP_TUNNEL_TIMEOUT_SEC = float(os.getenv("MELINA_TUNNEL_TIMEOUT", "120"))
DEBUG_TUNNEL_CONNECT = True
DEBUG_HTTP_FORWARD = False

# 登录签发的使用权。到期必须重新输入密码，客户端不能一直离线使用。
SESSION_DAYS = 7
SESSION_TTL_SEC = SESSION_DAYS * 24 * 3600


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """页面和打包进去的模块。exe 运行时在临时解压目录。"""
    if frozen() and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


def program_dir() -> Path:
    """exe 或 melina 源码所在目录。替换 exe 时不要动旁边的 data。"""
    if frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def data_dir() -> Path:
    """账号和安装包放在与 melina 同级的 data，覆盖程序时不会被换掉。"""
    env = os.getenv("MELINA_DATA_DIR", "").strip()
    if env:
        path = Path(env)
    elif frozen():
        path = program_dir() / "data"
    else:
        code = Path(__file__).resolve().parent
        path = code.parent / "data"
        legacy = code / "data"
        if path.exists() and not (path / "melina.db").is_file() and any(path.iterdir()):
            raise SystemExit(
                f"账号库要放在 {path}，这个文件夹里已经有别的内容。请把里面清空，或先把原来的 melina\\data 挪走。"
            )
        if not path.exists() and (legacy / "melina.db").is_file():
            shutil.move(str(legacy), str(path))
    path.mkdir(parents=True, exist_ok=True)
    (path / "releases").mkdir(exist_ok=True)
    (path / "sync").mkdir(exist_ok=True)
    return path


def pid_path() -> Path:
    return data_dir() / "melina.pid"


CORS_ALLOW_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://melina.com.cn",
]
