"""视频 → 狗跟踪 → 2 秒狗裁剪片段（行为分类样本）+ 检测数据集预标注帧。

每个片段：同一只狗连续 clip_frames 帧（默认 16 帧 @ 8fps = 2 秒），裁剪规则见 windows.py。

在 backend/ 目录：
    ..\\.venv-dogwatch\\Scripts\\python.exe -m app.dog_watch.training.extract_clips
    ..\\.venv-dogwatch\\Scripts\\python.exe -m app.dog_watch.training.extract_clips D:\\dog_videos --stride-sec 1
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import time
from typing import List

import cv2
import numpy as np

from app.dog_watch import paths
from app.dog_watch.detector import Box, DogTracker, dog_class_for
from app.dog_watch.stream import iter_video, video_meta
from app.dog_watch.training.common import list_videos, pick_device, resolve_weights, source_key, write_clip
from app.dog_watch.training.labels import append_jsonl, read_jsonl
from app.dog_watch.windows import TrackWindow, TrackWindower


def _save_detect_frame(img: np.ndarray, boxes: List[Box], name: str) -> None:
    img_dir = os.path.join(paths.detect_dir(), "images", "all")
    lab_dir = os.path.join(paths.detect_dir(), "labels", "all")
    os.makedirs(img_dir, exist_ok=True)
    os.makedirs(lab_dir, exist_ok=True)
    h, w = img.shape[:2]
    cv2.imwrite(os.path.join(img_dir, name + ".jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
    lines = []
    for x1, y1, x2, y2 in boxes:
        cx, cy = (x1 + x2) / 2 / w, (y1 + y2) / 2 / h
        bw, bh = (x2 - x1) / w, (y2 - y1) / h
        lines.append(f"0 {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}")
    with open(os.path.join(lab_dir, name + ".txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def _save_window(win: TrackWindow, key: str, path: str, fps: float) -> None:
    clip_id = f"{key}_{win.t_start:08.2f}_t{win.track_id}"
    write_clip(os.path.join(paths.clips_dir(), clip_id + ".mp4"), win.crops, fps)
    cv2.imwrite(os.path.join(paths.clips_dir(), clip_id + ".jpg"), win.context_image(), [cv2.IMWRITE_JPEG_QUALITY, 85])
    append_jsonl(paths.clips_index(), {
        "clip_id": clip_id,
        "source": os.path.abspath(path),
        "source_key": key,
        "track_id": win.track_id,
        "t_start": round(win.t_start, 2),
        "t_end": round(win.t_end, 2),
        "fps": fps,
        "frames": len(win.crops),
        "frame_size": list(win.frame_size),
        "crop": list(win.crop),
        "dog_area": round(win.dog_area, 4),
        "motion": round(win.motion, 3),
        "displacement": round(win.displacement, 3),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })


def process_video(path: str, args: argparse.Namespace, weights: str, dog_class: int, device: str) -> int:
    tracker = DogTracker(weights, device=device, conf=args.conf, imgsz=args.imgsz, dog_class=dog_class)
    windower = TrackWindower(
        clip_frames=args.clip_frames,
        stride_frames=int(round(args.stride_sec * args.sample_fps)),
        crop_scale=args.crop_scale,
        crop_size=args.crop_size,
        min_presence=args.min_presence,
    )
    key = source_key(path)
    meta = video_meta(path)
    last_det_save = -1e9
    n_clips = 0
    t0 = time.time()
    print(f"[extract] {os.path.basename(path)}  {meta['width']}x{meta['height']}  {meta['duration_sec']:.0f}s")

    for fr in iter_video(path, sample_fps=args.sample_fps, max_width=args.max_width):
        tracked, all_boxes = tracker.update(fr.image)
        if args.frames_every > 0 and fr.pos_sec - last_det_save >= args.frames_every:
            if all_boxes or random.random() < args.negative_ratio:
                last_det_save = fr.pos_sec
                _save_detect_frame(fr.image, all_boxes, f"{key}_{fr.pos_sec:08.2f}")
        for win in windower.push(fr.image, fr.pos_sec, tracked):
            if win.motion < args.static_motion and random.random() > args.static_keep:
                continue
            _save_window(win, key, path, args.sample_fps)
            n_clips += 1

    print(f"[extract] {os.path.basename(path)} → {n_clips} 个片段，用时 {time.time() - t0:.0f}s")
    return n_clips


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="视频 → 狗行为片段")
    ap.add_argument("inputs", nargs="*", help="视频文件或目录，默认 backend/data/dog_watch/raw_videos")
    ap.add_argument("--model", default="yolo11s.pt", help="检测模型（首次自动下载）")
    ap.add_argument("--dog-class", type=int, default=None, help="狗的类别号，默认自动识别")
    ap.add_argument("--device", default=None)
    ap.add_argument("--conf", type=float, default=0.35)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--sample-fps", type=float, default=8.0)
    ap.add_argument("--clip-frames", type=int, default=16)
    ap.add_argument("--stride-sec", type=float, default=2.0, help="相邻片段起点间隔；<2 秒会重叠")
    ap.add_argument("--crop-size", type=int, default=160)
    ap.add_argument("--crop-scale", type=float, default=1.4, help="狗框扩大倍数，留出周围被啃的物体")
    ap.add_argument("--max-width", type=int, default=1280)
    ap.add_argument("--min-presence", type=float, default=0.6, help="片段内狗出现比例下限")
    ap.add_argument("--static-motion", type=float, default=1.5, help="低于此帧差视为静止（睡觉）")
    ap.add_argument("--static-keep", type=float, default=0.15, help="静止片段保留比例")
    ap.add_argument("--frames-every", type=float, default=3.0, help="每隔几秒存一帧给检测数据集，0 关闭")
    ap.add_argument("--negative-ratio", type=float, default=0.15, help="无狗帧的保留概率")
    ap.add_argument("--redo", action="store_true", help="已处理过的视频也重新抽取")
    args = ap.parse_args(argv)

    videos = list_videos(args.inputs or [paths.raw_videos_dir()])
    if not videos:
        print(f"[extract] 没有找到视频。把视频放到 {paths.raw_videos_dir()} 或在命令行指定。")
        return 1
    done = {r.get("source_key") for r in read_jsonl(paths.clips_index())}
    device = pick_device(args.device)
    weights = resolve_weights(args.model)
    dog_class = dog_class_for(weights, args.dog_class)
    print(f"[extract] {len(videos)} 个视频，设备 {device}，狗类别 {dog_class}，输出 {paths.clips_dir()}")
    total = 0
    for v in videos:
        if not args.redo and source_key(v) in done:
            print(f"[extract] 跳过已处理：{os.path.basename(v)}")
            continue
        try:
            total += process_video(v, args, weights, dog_class, device)
        except Exception as exc:
            print(f"[extract] 失败 {v}: {exc!r}")
    print(f"[extract] 完成，新增 {total} 个片段")
    return 0


if __name__ == "__main__":
    sys.exit(main())
