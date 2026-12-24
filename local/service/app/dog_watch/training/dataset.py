"""行为分类数据集：读取 clips/*.mp4 + 人工标签，产出 (C, T, H, W) 张量。

验证集按“来源视频”划分（视频少时按 60 秒时间块划分），避免相邻/重叠片段
同时出现在训练集和验证集里导致指标虚高。
"""

from __future__ import annotations

import hashlib
import os
import random
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

import cv2
import numpy as np
import torch
from torch.utils.data import Dataset

from app.dog_watch import paths
from app.dog_watch.training.common import read_clip
from app.dog_watch.training.labels import BEHAVIOR_IDS, latest_by_clip, read_jsonl, usable_label

KINETICS_MEAN = (0.43216, 0.394666, 0.37645)
KINETICS_STD = (0.22803, 0.22145, 0.216989)


@dataclass
class Sample:
    clip_id: str
    path: str
    label: int
    group: str


def _bucket(text: str) -> int:
    return int(hashlib.md5(text.encode("utf-8")).hexdigest()[:8], 16) % 100


def load_samples(classes: Sequence[str] = BEHAVIOR_IDS) -> List[Sample]:
    clips = {c["clip_id"]: c for c in read_jsonl(paths.clips_index())}
    labels = latest_by_clip(read_jsonl(paths.behavior_labels()))
    n_sources = len({c.get("source_key") for c in clips.values()})
    out: List[Sample] = []
    for cid, row in labels.items():
        lab = usable_label(row)
        c = clips.get(cid)
        if lab is None or c is None or lab not in classes:
            continue
        p = os.path.join(paths.clips_dir(), cid + ".mp4")
        if not os.path.isfile(p):
            continue
        group = str(c.get("source_key", ""))
        if n_sources < 6:
            group += f"#{int(float(c.get('t_start', 0)) // 60)}"
        out.append(Sample(cid, p, classes.index(lab), group))
    return out


def split_samples(samples: List[Sample], val_pct: int = 20, seed: int = 0) -> Tuple[List[Sample], List[Sample]]:
    train = [s for s in samples if _bucket(f"{seed}:{s.group}") >= val_pct]
    val = [s for s in samples if _bucket(f"{seed}:{s.group}") < val_pct]
    if not val and len(train) > 4:
        random.Random(seed).shuffle(train)
        k = max(1, len(train) * val_pct // 100)
        val, train = train[:k], train[k:]
    return train, val


def class_counts(samples: Sequence[Sample], n_classes: int) -> List[int]:
    c = Counter(s.label for s in samples)
    return [c.get(i, 0) for i in range(n_classes)]


class ClipDataset(Dataset):
    def __init__(
        self,
        samples: Sequence[Sample],
        *,
        num_frames: int = 16,
        size: int = 112,
        train: bool = False,
        mean: Sequence[float] = KINETICS_MEAN,
        std: Sequence[float] = KINETICS_STD,
    ) -> None:
        self.samples = list(samples)
        self.num_frames = num_frames
        self.size = size
        self.train = train
        self.mean = np.asarray(mean, np.float32).reshape(1, 1, 1, 3)
        self.std = np.asarray(std, np.float32).reshape(1, 1, 1, 3)

    def __len__(self) -> int:
        return len(self.samples)

    def _temporal(self, frames: List[np.ndarray]) -> List[np.ndarray]:
        n = len(frames)
        T = self.num_frames
        if n >= T:
            start = random.randint(0, n - T) if self.train else (n - T) // 2
            return frames[start:start + T]
        idx = np.linspace(0, n - 1, T).round().astype(int)
        return [frames[i] for i in idx]

    def _spatial(self, arr: np.ndarray) -> np.ndarray:
        """arr: (T, H, W, 3) uint8 BGR → (T, size, size, 3) float RGB，同一片段所有帧同一变换。"""
        T, H, W, _ = arr.shape
        s = self.size
        if self.train:
            scale = random.uniform(0.7, 1.0)
            ch = cw = int(min(H, W) * scale)
            y0 = random.randint(0, H - ch)
            x0 = random.randint(0, W - cw)
        else:
            ch = cw = int(min(H, W) * 0.9)
            y0, x0 = (H - ch) // 2, (W - cw) // 2
        out = np.stack([
            cv2.resize(f[y0:y0 + ch, x0:x0 + cw], (s, s), interpolation=cv2.INTER_AREA) for f in arr
        ]).astype(np.float32) / 255.0
        out = out[..., ::-1]
        if self.train:
            if random.random() < 0.5:
                out = out[:, :, ::-1]
            if random.random() < 0.25:
                g = out @ np.asarray([0.299, 0.587, 0.114], np.float32)
                out = np.repeat(g[..., None], 3, axis=-1)
            alpha = random.uniform(0.75, 1.25)
            beta = random.uniform(-0.1, 0.1)
            out = np.clip(out * alpha + beta, 0.0, 1.0)
            if random.random() < 0.3:
                out = np.clip(out + np.random.normal(0, 0.02, out.shape).astype(np.float32), 0.0, 1.0)
        return out

    def __getitem__(self, i: int):
        s = self.samples[i]
        frames = read_clip(s.path)
        if not frames:
            frames = [np.zeros((self.size, self.size, 3), np.uint8)]
        arr = np.stack(self._temporal(frames))
        x = (self._spatial(arr) - self.mean) / self.std
        x = torch.from_numpy(np.ascontiguousarray(x.transpose(3, 0, 1, 2)))
        return x, s.label


def preprocess_frames(
    frames: Sequence[np.ndarray], num_frames: int, size: int,
    mean: Sequence[float] = KINETICS_MEAN, std: Sequence[float] = KINETICS_STD,
) -> torch.Tensor:
    """推理用：BGR 帧序列 → (1, C, T, H, W)，与验证集预处理一致。"""
    ds = ClipDataset([], num_frames=num_frames, size=size, train=False, mean=mean, std=std)
    arr = np.stack(ds._temporal(list(frames)))
    x = (ds._spatial(arr) - ds.mean) / ds.std
    return torch.from_numpy(np.ascontiguousarray(x.transpose(3, 0, 1, 2)))[None]


def summarize(samples: Sequence[Sample], classes: Sequence[str]) -> Dict[str, int]:
    counts = class_counts(samples, len(classes))
    return {classes[i]: counts[i] for i in range(len(classes))}
