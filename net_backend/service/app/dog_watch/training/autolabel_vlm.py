"""大模型预标注：把片段的 6 帧网格 + 全画面上下文图发给视觉大模型，给出行为建议标签。

结果写入 labels/behavior_auto.jsonl，label_clips 会显示建议，回车即可采纳。
大模型标签只当“建议”，不直接进训练集（避免把它的错误学进去）。

在 backend/ 目录：
    ..\\.venv-dogwatch\\Scripts\\python.exe -m app.dog_watch.training.autolabel_vlm --limit 100
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from typing import List

import cv2

from app.dog_watch import paths
from app.dog_watch.training.common import read_clip
from app.dog_watch.training.labels import (
    BEHAVIORS,
    BEHAVIOR_IDS,
    append_jsonl,
    latest_by_clip,
    read_jsonl,
)
from app.dog_watch.vlm import ask_vision, frame_grid, make_gateway


def build_prompt() -> str:
    lines = [f"- {bid}：{zh}。{desc}" for bid, zh, _key, _crime, desc in BEHAVIORS]
    return (
        "你在帮忙标注家庭监控里狗的行为。第一张图是同一只狗连续约 2 秒的 6 帧裁剪画面"
        "（按编号 1→6 的时间顺序），第二张图是当时的全屏画面（绿框是狗）。\n"
        "请判断这只狗在这 2 秒里的主要行为，从下列类别中选一个：\n"
        + "\n".join(lines)
        + "\n- unclear：看不清、狗被遮挡、或无法判断。\n"
        "判断要点：啃咬需要看到嘴部接触物体并反复动作；只是低头闻、舔、吃碗里的食物都算 normal；"
        "要分清嘴里的是狗玩具（毛绒、橡胶球、绳结、磨牙棒）还是家里的物品。\n"
        '只输出 JSON：{"label": "<类别>", "object": "<嘴/爪接触的物体，没有填空>", '
        '"confidence": <0到1>, "reason": "<一句话>"}'
    )


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="大模型预标注行为片段")
    ap.add_argument("--limit", type=int, default=100, help="本次最多标注多少个")
    ap.add_argument("--min-motion", type=float, default=0.0, help="只标注运动量 ≥ 此值的片段")
    ap.add_argument("--model", default=None, help="视觉模型名，默认 qwen-vl-max")
    ap.add_argument("--sleep", type=float, default=0.3)
    ap.add_argument("--redo", action="store_true", help="已有预标注的也重新标")
    args = ap.parse_args(argv)

    clips = read_jsonl(paths.clips_index())
    human = latest_by_clip(read_jsonl(paths.behavior_labels()))
    auto = latest_by_clip(read_jsonl(paths.behavior_auto_labels()))
    todo = [
        c for c in clips
        if c["clip_id"] not in human
        and (args.redo or c["clip_id"] not in auto)
        and c.get("motion", 0) >= args.min_motion
    ]
    todo.sort(key=lambda c: -float(c.get("motion", 0)))
    todo = todo[: args.limit]
    if not todo:
        print("[autolabel] 没有待预标注的片段")
        return 0

    gateway = make_gateway(args.model)
    prompt = build_prompt()
    print(f"[autolabel] {len(todo)} 个片段，模型 {gateway.model}")
    ok = 0
    for i, c in enumerate(todo, 1):
        cid = c["clip_id"]
        frames = read_clip(os.path.join(paths.clips_dir(), cid + ".mp4"))
        ctx = cv2.imread(os.path.join(paths.clips_dir(), cid + ".jpg"))
        if not frames:
            continue
        images = [frame_grid(frames)] + ([ctx] if ctx is not None else [])
        try:
            out = ask_vision(gateway, prompt, images)
        except Exception as exc:
            print(f"[autolabel] {i}/{len(todo)} {cid} 失败：{exc!r}")
            time.sleep(2.0)
            continue
        label = out.get("label")
        append_jsonl(paths.behavior_auto_labels(), {
            "clip_id": cid,
            "label": label if label in BEHAVIOR_IDS else None,
            "object": out.get("object", ""),
            "confidence": out.get("confidence"),
            "reason": out.get("reason", ""),
            "model": gateway.model,
            "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        })
        ok += 1
        print(f"[autolabel] {i}/{len(todo)} {cid} → {label}  {out.get('object', '')}  {out.get('reason', '')}")
        time.sleep(args.sleep)
    print(f"[autolabel] 完成 {ok} 个")
    return 0


if __name__ == "__main__":
    sys.exit(main())
