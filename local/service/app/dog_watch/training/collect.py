"""实时素材采集：读摄像机流，画面里有狗才录像（带前后缓冲），存到 raw_videos/。

摄像机调通后先挂着跑 1~2 周，积累狗的日常 + 犯罪素材，再交给 extract_clips。

在 backend/ 目录：
    ..\\.venv-dogwatch\\Scripts\\python.exe -m app.dog_watch.training.collect --source sub
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections import deque
from typing import Deque, List, Optional

import cv2
import numpy as np

from app.dog_watch import paths
from app.dog_watch.config import mask_url, resolve_source
from app.dog_watch.stream import LiveStream
from app.dog_watch.detector import dog_class_for
from app.dog_watch.training.common import pick_device, resolve_weights


class _Segment:
    def __init__(self, first_frames: List[np.ndarray], fps: float) -> None:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        day_dir = os.path.join(paths.raw_videos_dir(), time.strftime("%Y-%m-%d"))
        os.makedirs(day_dir, exist_ok=True)
        self.path = os.path.join(day_dir, f"collect_{stamp}.mp4")
        h, w = first_frames[0].shape[:2]
        self.writer = cv2.VideoWriter(self.path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
        self.started = time.time()
        self.frames = 0
        for f in first_frames:
            self.write(f)

    def write(self, img: np.ndarray) -> None:
        self.writer.write(img)
        self.frames += 1

    def close(self) -> None:
        self.writer.release()


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="有狗才录的素材采集")
    ap.add_argument("--source", default="sub", help="main / sub / rtsp 地址 / 文件")
    ap.add_argument("--model", default="yolo11n.pt")
    ap.add_argument("--device", default=None)
    ap.add_argument("--conf", type=float, default=0.35)
    ap.add_argument("--detect-fps", type=float, default=3.0)
    ap.add_argument("--pre-sec", type=float, default=3.0)
    ap.add_argument("--post-sec", type=float, default=8.0, help="狗离开画面多久后停止")
    ap.add_argument("--max-sec", type=float, default=600.0, help="单段最长时长")
    ap.add_argument("--fps", type=float, default=0.0, help="写入帧率，0 = 用流的标称帧率")
    args = ap.parse_args(argv)

    from ultralytics import YOLO

    source = resolve_source(args.source)
    device = pick_device(args.device)
    weights = resolve_weights(args.model)
    model = YOLO(weights)
    dog_class = dog_class_for(weights)
    stream = LiveStream(source)
    stream.start()
    print(f"[collect] {mask_url(source)}  设备 {device}  输出 {paths.raw_videos_dir()}")

    first = stream.wait_next(timeout=20.0)
    if first is None:
        print(f"[collect] 拿不到画面：{stream.stats.last_error}")
        stream.stop()
        return 1
    nominal = stream.stats.fps_nominal
    fps = args.fps or (nominal if 1 <= nominal <= 60 else 15.0)
    pre: Deque[np.ndarray] = deque(maxlen=max(1, int(args.pre_sec * fps)))
    seg: Optional[_Segment] = None
    last_dog = 0.0
    last_detect = 0.0
    last_seq = first.seq - 1
    n_segments = 0

    try:
        while True:
            f = stream.wait_next(last_seq, timeout=10.0)
            if f is None:
                if stream.stats.eof:
                    break
                print(f"[collect] 等待画面…（{stream.stats.last_error or '无错误'}）")
                continue
            last_seq = f.seq
            now = time.time()
            if now - last_detect >= 1.0 / args.detect_fps:
                last_detect = now
                res = model.predict(
                    f.image, classes=[dog_class], conf=args.conf, device=device, verbose=False
                )[0]
                if res.boxes is not None and len(res.boxes):
                    last_dog = now

            dog_recent = now - last_dog <= args.post_sec
            if seg is None:
                pre.append(f.image)
                if last_dog and dog_recent:
                    seg = _Segment(list(pre), fps)
                    pre.clear()
                    n_segments += 1
                    print(f"[collect] 发现狗，开始录制 {seg.path}")
            else:
                seg.write(f.image)
                if not dog_recent or now - seg.started >= args.max_sec:
                    seg.close()
                    print(f"[collect] 结束录制（{seg.frames / fps:.0f}s）")
                    seg = None
                    last_dog = 0.0 if not dog_recent else last_dog
    except KeyboardInterrupt:
        pass
    finally:
        if seg is not None:
            seg.close()
        stream.stop()
    print(f"[collect] 共录制 {n_segments} 段")
    return 0


if __name__ == "__main__":
    sys.exit(main())
