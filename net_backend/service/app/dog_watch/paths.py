"""dog_watch 数据目录布局（全部位于 backend/data/dog_watch/，可用 DOGWATCH_DATA_DIR 覆盖）。

    dog_watch/
    ├── config.json            摄像机 / 阈值配置
    ├── raw_videos/            采集或手机拍摄的原始视频
    ├── clips/                 extract_clips 产出的狗裁剪片段（行为分类训练样本）
    │   ├── <clip_id>.mp4
    │   ├── <clip_id>.jpg      全画面上下文图（框出狗）
    │   └── clips.jsonl        片段元数据
    ├── labels/
    │   ├── behavior.jsonl     人工标注（同一 clip 以最后一条为准）
    │   └── behavior_auto.jsonl 大模型预标注
    ├── detect/                检测数据集（YOLO 格式，images/ + labels/）
    └── models/                训练产物
"""

from __future__ import annotations

import os


def _default_backend_data_root() -> str:
    here = os.path.abspath(os.path.dirname(__file__))
    repo = os.path.abspath(os.path.join(here, "..", "..", "..", ".."))
    return os.path.join(repo, "local", "data")


def data_root() -> str:
    explicit = os.getenv("DOGWATCH_DATA_DIR", "").strip()
    if explicit:
        root = explicit
    else:
        backend_root = os.getenv("LLM_BACKEND_DATA_DIR", "").strip() or _default_backend_data_root()
        root = os.path.join(backend_root, "dog_watch")
    root = os.path.abspath(root)
    os.makedirs(root, exist_ok=True)
    return root


def sub(*parts: str, make: bool = True) -> str:
    p = os.path.join(data_root(), *parts)
    if make:
        os.makedirs(p, exist_ok=True)
    return p


def file(*parts: str) -> str:
    p = os.path.join(data_root(), *parts)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p


def raw_videos_dir() -> str:
    return sub("raw_videos")


def clips_dir() -> str:
    return sub("clips")


def clips_index() -> str:
    return file("clips", "clips.jsonl")


def behavior_labels() -> str:
    return file("labels", "behavior.jsonl")


def behavior_auto_labels() -> str:
    return file("labels", "behavior_auto.jsonl")


def detect_dir() -> str:
    return sub("detect")


def models_dir() -> str:
    return sub("models")
