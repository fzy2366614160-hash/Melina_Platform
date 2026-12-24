"""业务 JSON 数据目录：与 local/service/app/data_layout.py 对齐。

数据只允许落在仓库根下的 ``local/data``。
"""

from __future__ import annotations

import os


def resolve_data_directory(project_root: str | None = None) -> str:
    """
    返回业务数据目录。

    优先级：环境变量、用户在「数据」里选的位置、仓库 ``local/data``、本机用户目录。
    """
    from app.common.shared_modules import load

    path = load("local_data_pref").resolve_user_data_dir(project_root or os.getcwd())
    os.makedirs(path, exist_ok=True)
    return path


def agent_path(data_dir: str, *parts: str) -> str:
    return os.path.join(data_dir, "agent", *parts)


def app_data_path(data_dir: str, app_id: str, *parts: str) -> str:
    return os.path.join(data_dir, app_id, *parts)


def meta_path(data_dir: str, filename: str) -> str:
    return os.path.join(data_dir, "_meta", filename)


def resolve_media_path(stored: str, data_dir: str | None = None) -> str:
    """将 workspace 中存的 audio_path / 录音 path 解析为绝对路径。"""
    raw = str(stored or "").strip()
    if not raw:
        return ""
    if os.path.isabs(raw):
        return os.path.normpath(raw)
    base = os.path.normpath(data_dir or resolve_data_directory())
    return os.path.normpath(os.path.join(base, raw.replace("/", os.sep)))


def normalize_media_ref(abs_path: str, data_dir: str | None = None) -> str:
    """落盘时优先存相对 data 目录的路径；临时目录录音保留绝对路径。"""
    raw = str(abs_path or "").strip()
    if not raw:
        return ""
    norm = os.path.normpath(raw)
    base = os.path.normpath(data_dir or resolve_data_directory())
    try:
        if os.path.commonpath([norm, base]) == base:
            return os.path.relpath(norm, base).replace("\\", "/")
    except ValueError:
        pass
    return norm
