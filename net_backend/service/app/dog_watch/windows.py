"""把逐帧跟踪结果切成“每只狗 2 秒一段”的固定裁剪窗口（训练抽取、离线评估、实时识别共用）。

裁剪框取窗口内狗框并集再扩成正方形，整段固定不动，画面里的运动全来自狗自身
（啃、甩头、刨），不会被裁剪框抖动干扰。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

Box = Tuple[float, float, float, float]


@dataclass
class TrackWindow:
    track_id: int
    crops: List[np.ndarray]
    t_start: float
    t_end: float
    crop: Tuple[int, int, int]
    union_box: Box
    mid_box: Box
    mid_frame: np.ndarray
    frame_size: Tuple[int, int]
    motion: float
    displacement: float

    @property
    def dog_area(self) -> float:
        x1, y1, x2, y2 = self.union_box
        w, h = self.frame_size
        return (x2 - x1) * (y2 - y1) / float(w * h)

    def context_image(self) -> np.ndarray:
        img = self.mid_frame.copy()
        cx, cy, side = self.crop
        half = side // 2
        cv2.rectangle(img, (cx - half, cy - half), (cx + half, cy + half), (0, 200, 255), 2)
        b = self.mid_box
        cv2.rectangle(img, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), (0, 255, 0), 2)
        return img


def square_box(box: Sequence[float], scale: float = 1.4, min_side: int = 64) -> Tuple[int, int, int]:
    x1, y1, x2, y2 = box
    side = int(round(max(max(x2 - x1, y2 - y1) * scale, min_side)))
    return int(round((x1 + x2) / 2)), int(round((y1 + y2) / 2)), side


def crop_square(img: np.ndarray, cx: int, cy: int, side: int, out_size: int) -> np.ndarray:
    """以 (cx, cy) 为中心裁 side×side，超出画面部分补黑边，再缩放到 out_size。"""
    h, w = img.shape[:2]
    half = side // 2
    x1, y1 = cx - half, cy - half
    x2, y2 = x1 + side, y1 + side
    ix1, iy1, ix2, iy2 = max(0, x1), max(0, y1), min(w, x2), min(h, y2)
    patch = img[iy1:iy2, ix1:ix2]
    if patch.size == 0:
        return np.zeros((out_size, out_size, 3), dtype=img.dtype)
    patch = cv2.copyMakeBorder(patch, iy1 - y1, y2 - iy2, ix1 - x1, x2 - ix2, cv2.BORDER_CONSTANT, value=(0, 0, 0))
    return cv2.resize(patch, (out_size, out_size), interpolation=cv2.INTER_AREA)


def motion_stats(crops: Sequence[np.ndarray], centers: Sequence[Tuple[float, float]], side: int) -> Tuple[float, float]:
    """(motion, displacement)：裁剪内平均帧差、狗中心首尾位移（相对边长）。

    啃咬的典型特征是 motion 高而 displacement 低：身体基本不动，头和嘴反复动。
    """
    if len(crops) < 2:
        return 0.0, 0.0
    grays = [cv2.cvtColor(c, cv2.COLOR_BGR2GRAY).astype(np.float32) for c in crops]
    motion = float(np.mean([np.mean(np.abs(grays[i] - grays[i - 1])) for i in range(1, len(grays))]))
    pts = np.asarray(centers, dtype=np.float32)
    disp = float(np.linalg.norm(pts[-1] - pts[0]) / max(1, side)) if len(pts) >= 2 else 0.0
    return motion, disp


class TrackWindower:
    def __init__(
        self,
        *,
        clip_frames: int = 16,
        stride_frames: int = 16,
        crop_scale: float = 1.4,
        crop_size: int = 160,
        min_presence: float = 0.6,
    ) -> None:
        self.T = clip_frames
        self.stride = max(1, stride_frames)
        self.crop_scale = crop_scale
        self.crop_size = crop_size
        self.min_presence = min_presence
        self._buf: Deque[Tuple[np.ndarray, float, Dict[int, Box]]] = deque(maxlen=clip_frames)
        self._since = self.stride

    def reset(self) -> None:
        self._buf.clear()
        self._since = self.stride

    def push(self, image: np.ndarray, pos_sec: float, tracked: Dict[int, Box]) -> List[TrackWindow]:
        self._buf.append((image, pos_sec, dict(tracked)))
        self._since += 1
        if len(self._buf) < self.T or self._since < self.stride:
            return []
        self._since = 0
        return self._cut()

    def _cut(self) -> List[TrackWindow]:
        buf = list(self._buf)
        frames = [b[0] for b in buf]
        h, w = frames[0].shape[:2]
        mid = len(buf) // 2
        out: List[TrackWindow] = []
        for tid in sorted({t for _i, _p, tr in buf for t in tr}):
            seq: List[Optional[Box]] = [tr.get(tid) for _i, _p, tr in buf]
            present = [b for b in seq if b is not None]
            if len(present) < self.min_presence * self.T:
                continue
            arr = np.asarray(present, dtype=np.float32)
            ub: Box = (float(arr[:, 0].min()), float(arr[:, 1].min()), float(arr[:, 2].max()), float(arr[:, 3].max()))
            cx, cy, side = square_box(ub, self.crop_scale)
            crops = [crop_square(f, cx, cy, side, self.crop_size) for f in frames]
            centers = [((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in present]
            motion, disp = motion_stats(crops, centers, side)
            out.append(TrackWindow(
                track_id=tid, crops=crops, t_start=buf[0][1], t_end=buf[-1][1], crop=(cx, cy, side),
                union_box=ub, mid_box=seq[mid] or present[len(present) // 2], mid_frame=frames[mid],
                frame_size=(w, h), motion=motion, displacement=disp,
            ))
        return out
