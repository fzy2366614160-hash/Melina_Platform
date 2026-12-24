"""摄像机连接配置：读写 backend/data/dog_watch/config.json 的 camera 段。

与 backend/app/dog_watch/config.py 共用同一文件：这里保存 host/端口/账号/路径，
同时生成 main / sub 两条完整 RTSP 地址供后端采集与训练脚本使用。
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from typing import Any, Dict

from app.common.data_paths import resolve_data_directory

_UNRESERVED = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def _encode_userinfo(text: str) -> str:
    """RTSP 地址里的用户名 / 密码百分号编码（@ : / 等字符不能裸放）。"""
    return "".join(ch if ch in _UNRESERVED else "".join(f"%{b:02X}" for b in ch.encode("utf-8")) for ch in text)


@dataclass
class CameraSettings:
    host: str = ""
    port: int = 554
    user: str = "admin"
    password: str = ""
    main_path: str = "/stream1"
    sub_path: str = "/stream2"

    def url(self, stream: str = "sub") -> str:
        path = self.main_path if stream == "main" else self.sub_path
        path = path if path.startswith("/") else "/" + path
        cred = ""
        if self.user:
            cred = _encode_userinfo(self.user)
            if self.password:
                cred += ":" + _encode_userinfo(self.password)
            cred += "@"
        return f"rtsp://{cred}{self.host}:{int(self.port)}{path}"

    @property
    def configured(self) -> bool:
        return bool(self.host.strip())


def config_path() -> str:
    d = os.path.join(resolve_data_directory(), "dog_watch")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "config.json")


def _read_all() -> Dict[str, Any]:
    p = config_path()
    if not os.path.isfile(p):
        return {}
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def load_camera() -> CameraSettings:
    cam = _read_all().get("camera") or {}
    defaults = CameraSettings()
    return CameraSettings(
        host=str(cam.get("host") or ""),
        port=int(cam.get("port") or defaults.port),
        user=str(cam.get("user") if cam.get("user") is not None else defaults.user),
        password=str(cam.get("password") or ""),
        main_path=str(cam.get("main_path") or defaults.main_path),
        sub_path=str(cam.get("sub_path") or defaults.sub_path),
    )


def save_camera(s: CameraSettings) -> None:
    data = _read_all()
    data["camera"] = {**asdict(s), "main": s.url("main"), "sub": s.url("sub")}
    p = config_path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


def snapshots_dir() -> str:
    d = os.path.join(resolve_data_directory(), "dog_watch", "snapshots")
    os.makedirs(d, exist_ok=True)
    return d
