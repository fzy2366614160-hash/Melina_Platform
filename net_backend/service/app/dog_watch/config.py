"""dog_watch 配置：环境变量优先，其次 backend/data/dog_watch/config.json。

config.json 示例::

    {
      "camera": {
        "main": "rtsp://admin:密码@192.168.1.64:554/stream1",
        "sub":  "rtsp://admin:密码@192.168.1.64:554/stream2"
      }
    }

环境变量：DOGWATCH_RTSP_MAIN / DOGWATCH_RTSP_SUB。
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Dict

from app.dog_watch import paths


@dataclass(frozen=True)
class CameraConfig:
    main: str = ""
    sub: str = ""


def _load_json() -> Dict[str, Any]:
    p = os.path.join(paths.data_root(), "config.json")
    if not os.path.isfile(p):
        return {}
    with open(p, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def camera_config() -> CameraConfig:
    cam = _load_json().get("camera") or {}
    return CameraConfig(
        main=os.getenv("DOGWATCH_RTSP_MAIN", "").strip() or str(cam.get("main") or ""),
        sub=os.getenv("DOGWATCH_RTSP_SUB", "").strip() or str(cam.get("sub") or ""),
    )


def resolve_source(source: str) -> str:
    """'main' / 'sub' 映射到配置的 RTSP 地址；其他值（URL、文件路径、摄像头序号）原样返回。"""
    s = (source or "").strip()
    if s in ("main", "sub"):
        url = getattr(camera_config(), s)
        if not url:
            raise ValueError(f"未配置 {s} 码流：设置 DOGWATCH_RTSP_{s.upper()} 或 config.json camera.{s}")
        return url
    return s


_CRED_RE = re.compile(r"(?P<scheme>[a-z]+://)(?P<user>[^:/@]+):(?P<pwd>[^@]+)@", re.I)


def mask_url(url: str) -> str:
    return _CRED_RE.sub(lambda m: f"{m.group('scheme')}{m.group('user')}:***@", url or "")
