"""训练流水线共用的小工具：设备选择、权重路径、视频列表、片段读写。"""

from __future__ import annotations

import hashlib
import os
import re
from typing import List, Optional, Sequence

import cv2
import numpy as np

VIDEO_EXTS = (".mp4", ".mkv", ".avi", ".mov", ".flv", ".ts", ".m4v", ".webm")


def pick_device(device: Optional[str] = None) -> str:
    if device:
        return device
    try:
        import torch

        return "0" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


def torch_device(device: Optional[str] = None):
    import torch

    d = pick_device(device)
    return torch.device("cpu" if d == "cpu" else f"cuda:{d}" if d.isdigit() else d)


def resolve_weights(name: str) -> str:
    """裸文件名（如 yolo11s.pt）放到 dog_watch/models/ 下，ultralytics 会自动下载到该路径。"""
    if os.path.isfile(name) or os.path.dirname(name):
        return name
    from app.dog_watch import paths

    return os.path.join(paths.models_dir(), name)


def list_videos(inputs: Sequence[str]) -> List[str]:
    out: List[str] = []
    for p in inputs:
        if os.path.isdir(p):
            for root, _dirs, files in os.walk(p):
                for name in sorted(files):
                    if name.lower().endswith(VIDEO_EXTS):
                        out.append(os.path.join(root, name))
        elif os.path.isfile(p):
            out.append(p)
    return sorted(dict.fromkeys(os.path.abspath(x) for x in out))


def source_key(path: str) -> str:
    stem = os.path.splitext(os.path.basename(path))[0]
    stem = re.sub(r"[^0-9A-Za-z_\-]+", "_", stem).strip("_")[:40] or "video"
    h = hashlib.md5(os.path.abspath(path).lower().encode("utf-8")).hexdigest()[:6]
    return f"{stem}_{h}"


def write_clip(path: str, frames: Sequence[np.ndarray], fps: float) -> None:
    h, w = frames[0].shape[:2]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), max(1.0, fps), (w, h))
    try:
        for f in frames:
            vw.write(f)
    finally:
        vw.release()


def read_clip(path: str) -> List[np.ndarray]:
    cap = cv2.VideoCapture(path)
    frames: List[np.ndarray] = []
    try:
        while True:
            ok, img = cap.read()
            if not ok or img is None:
                break
            frames.append(img)
    finally:
        cap.release()
    return frames
