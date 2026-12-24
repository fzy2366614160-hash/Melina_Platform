"""微调 YOLO 检测模型（dog / dog_toy …，类别见 labels.DETECT_CLASSES）。

数据来源：extract_clips 存下的 detect/images/all/*.jpg + detect/labels/all/*.txt（YOLO 格式）。
这些标签最初是官方模型自动画的狗框——**必须先用 X-AnyLabeling 打开 detect/images/all
修正漏框/错框并补画 dog_toy**，否则等于拿模型自己的输出训练自己，没有提升。

在 backend/ 目录：
    ..\\.venv-dogwatch\\Scripts\\python.exe -m app.dog_watch.training.train_detector --epochs 100
    ..\\.venv-dogwatch\\Scripts\\python.exe -m app.dog_watch.training.train_detector --export onnx
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
import time
from typing import List

from app.dog_watch import paths
from app.dog_watch.training.common import pick_device, resolve_weights
from app.dog_watch.training.labels import DETECT_CLASSES


def _group(stem: str) -> str:
    """文件名形如 <source_key>_<秒数>：同一来源视频的 60 秒时间块归为一组。"""
    m = re.match(r"^(.*)_(\d+(?:\.\d+)?)$", stem)
    if not m:
        return stem
    return f"{m.group(1)}#{int(float(m.group(2)) // 60)}"


def build_split(val_pct: int, only_modified: bool) -> str:
    root = paths.detect_dir()
    img_dir = os.path.join(root, "images", "all")
    lab_dir = os.path.join(root, "labels", "all")
    if not os.path.isdir(img_dir):
        raise FileNotFoundError(f"没有检测数据：{img_dir}（先运行 extract_clips）")
    train, val = [], []
    for name in sorted(os.listdir(img_dir)):
        if not name.lower().endswith((".jpg", ".jpeg", ".png")):
            continue
        stem = os.path.splitext(name)[0]
        img = os.path.join(img_dir, name)
        lab = os.path.join(lab_dir, stem + ".txt")
        if only_modified and not (os.path.isfile(lab) and os.path.getmtime(lab) > os.path.getmtime(img) + 2):
            continue
        bucket = int(hashlib.md5(_group(stem).encode("utf-8")).hexdigest()[:8], 16) % 100
        (val if bucket < val_pct else train).append(img)
    if not train or not val:
        raise RuntimeError(f"图片太少：训练 {len(train)} / 验证 {len(val)}")
    with open(os.path.join(root, "train.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(train))
    with open(os.path.join(root, "val.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(val))
    yaml_path = os.path.join(root, "data.yaml")
    names = "\n".join(f"  {i}: {n}" for i, n in enumerate(DETECT_CLASSES))
    with open(yaml_path, "w", encoding="utf-8") as f:
        f.write(f"path: {root}\ntrain: train.txt\nval: val.txt\nnames:\n{names}\n")
    print(f"[detector] 训练 {len(train)} 张 / 验证 {len(val)} 张 → {yaml_path}")
    return yaml_path


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="微调 YOLO 狗检测模型")
    ap.add_argument("--base", default="yolo11s.pt")
    ap.add_argument("--epochs", type=int, default=100)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--val-pct", type=int, default=15)
    ap.add_argument("--device", default=None)
    ap.add_argument("--only-modified", action="store_true", help="只用人工改过的标签（按文件修改时间判断）")
    ap.add_argument("--export", choices=["", "onnx", "engine"], default="", help="训练后导出格式")
    args = ap.parse_args(argv)

    from ultralytics import YOLO

    data = build_split(args.val_pct, args.only_modified)
    model = YOLO(resolve_weights(args.base))
    project = os.path.join(paths.models_dir(), "detect")
    run_name = time.strftime("%Y%m%d_%H%M%S")
    model.train(
        data=data, epochs=args.epochs, imgsz=args.imgsz, batch=args.batch,
        device=pick_device(args.device), project=project, name=run_name,
        patience=30, workers=4, cos_lr=True, close_mosaic=10,
    )
    best = os.path.join(project, run_name, "weights", "best.pt")
    print(f"[detector] 模型：{best}")
    if args.export:
        out = YOLO(best).export(format=args.export, half=True, imgsz=args.imgsz)
        print(f"[detector] 导出：{out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
