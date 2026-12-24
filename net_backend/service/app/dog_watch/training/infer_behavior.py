"""离线检验行为模型：对整段视频跑“跟踪 → 2 秒窗口 → 行为分类”，打印时间线，可输出标注视频。

在 backend/ 目录：
    ..\\.venv-dogwatch\\Scripts\\python.exe -m app.dog_watch.training.infer_behavior D:\\test.mp4
    ..\\.venv-dogwatch\\Scripts\\python.exe -m app.dog_watch.training.infer_behavior D:\\test.mp4 --out-video
    ..\\.venv-dogwatch\\Scripts\\python.exe -m app.dog_watch.training.infer_behavior --export-onnx
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import Dict, List, Tuple

import cv2

from app.dog_watch.behavior import BehaviorClassifier
from app.dog_watch.detector import DogTracker, dog_class_for
from app.dog_watch.stream import iter_video
from app.dog_watch.training.common import pick_device, resolve_weights
from app.dog_watch.training.labels import BEHAVIOR_ZH, CRIME_BEHAVIORS
from app.dog_watch.windows import TrackWindower


def _fmt(sec: float) -> str:
    return f"{int(sec // 60):02d}:{sec % 60:04.1f}"


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="行为模型离线检验 / 导出")
    ap.add_argument("video", nargs="?", help="测试视频")
    ap.add_argument("--checkpoint", default=None, help="默认用最新一次训练的 best.pt")
    ap.add_argument("--det-model", default="yolo11s.pt")
    ap.add_argument("--device", default=None)
    ap.add_argument("--sample-fps", type=float, default=8.0)
    ap.add_argument("--stride-sec", type=float, default=1.0)
    ap.add_argument("--crime-threshold", type=float, default=0.6)
    ap.add_argument("--out-video", action="store_true", help="输出带框和行为标签的视频")
    ap.add_argument("--export-onnx", action="store_true")
    args = ap.parse_args(argv)

    device = pick_device(args.device)
    clf = BehaviorClassifier(args.checkpoint, device)
    print(f"[infer] 行为模型 {clf.path}（{clf.arch}）")
    if args.export_onnx:
        out = os.path.splitext(clf.path)[0] + ".onnx"
        print(f"[infer] 导出 ONNX：{clf.export_onnx(out)}")
        if not args.video:
            return 0
    if not args.video:
        ap.error("需要测试视频路径")

    weights = resolve_weights(args.det_model)
    tracker = DogTracker(weights, device=device, dog_class=dog_class_for(weights))
    windower = TrackWindower(stride_frames=int(round(args.stride_sec * args.sample_fps)))
    writer = None
    labels_now: Dict[int, Tuple[str, float]] = {}
    crime_sec = 0.0

    for fr in iter_video(args.video, sample_fps=args.sample_fps, max_width=1280):
        tracked, _ = tracker.update(fr.image)
        wins = windower.push(fr.image, fr.pos_sec, tracked)
        if wins:
            for win, probs in zip(wins, clf.predict_batch([w.crops for w in wins])):
                top = max(probs, key=probs.get)
                labels_now[win.track_id] = (top, probs[top])
                crime_p = sum(v for k, v in probs.items() if k in CRIME_BEHAVIORS)
                flag = "  ← 犯罪" if crime_p >= args.crime_threshold else ""
                if flag:
                    crime_sec += args.stride_sec
                detail = " ".join(f"{BEHAVIOR_ZH[k]}{v:.2f}" for k, v in probs.items())
                print(f"[infer] {_fmt(win.t_start)}-{_fmt(win.t_end)} 狗#{win.track_id} {BEHAVIOR_ZH[top]}  ({detail}){flag}")

        if args.out_video:
            img = fr.image.copy()
            for tid, b in tracked.items():
                lab, p = labels_now.get(tid, ("normal", 0.0))
                color = (0, 0, 255) if lab in CRIME_BEHAVIORS else (0, 200, 0)
                cv2.rectangle(img, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), color, 2)
                cv2.putText(img, f"#{tid} {lab} {p:.2f}", (int(b[0]), max(20, int(b[1]) - 8)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
            if writer is None:
                out_path = os.path.splitext(args.video)[0] + "_behavior.mp4"
                writer = cv2.VideoWriter(out_path, cv2.VideoWriter_fourcc(*"mp4v"), args.sample_fps,
                                         (img.shape[1], img.shape[0]))
                print(f"[infer] 输出视频：{out_path}")
            writer.write(img)

    if writer is not None:
        writer.release()
    print(f"[infer] 判定为犯罪的时长约 {crime_sec:.0f} 秒")
    return 0


if __name__ == "__main__":
    sys.exit(main())
