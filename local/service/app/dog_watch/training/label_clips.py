"""键盘快速标注行为片段：左边循环播放 2 秒狗裁剪，右边是全画面上下文。

按键：
    1~4     打标签（见窗口底部）       Enter   采纳大模型建议
    0 / s   看不清，排除                b       回到上一个
    空格    暂停 / 继续                 q / Esc 退出（随时退出，进度已保存）

在 backend/ 目录：
    ..\\.venv-dogwatch\\Scripts\\python.exe -m app.dog_watch.training.label_clips
    ..\\.venv-dogwatch\\Scripts\\python.exe -m app.dog_watch.training.label_clips --review destroy
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections import Counter
from typing import List, Optional

import cv2
import numpy as np

from app.dog_watch import paths
from app.dog_watch.training.common import read_clip
from app.dog_watch.training.labels import (
    BEHAVIOR_KEYS,
    BEHAVIOR_ZH,
    BEHAVIORS,
    CRIME_BEHAVIORS,
    append_jsonl,
    latest_by_clip,
    read_jsonl,
    usable_label,
)

_VIEW = 420
_WIN = "dog_watch label"
_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
)


def _font(size: int):
    from PIL import ImageFont

    for p in _FONT_CANDIDATES:
        if os.path.isfile(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _text_panel(lines: List[tuple], width: int, line_h: int = 30) -> np.ndarray:
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, line_h * len(lines) + 16), (24, 28, 36))
    draw = ImageDraw.Draw(img)
    font = _font(20)
    for i, (text, color) in enumerate(lines):
        draw.text((12, 8 + i * line_h), text, font=font, fill=color)
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)


def _fit_h(img: np.ndarray, h: int) -> np.ndarray:
    w = int(round(img.shape[1] * h / img.shape[0]))
    return cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)


def _info_lines(clip: dict, idx: int, total: int, human: Optional[dict], auto: Optional[dict], stats: Counter) -> List[tuple]:
    white, gray, green, amber = (230, 235, 240), (150, 160, 175), (120, 220, 140), (250, 200, 90)
    keys = "   ".join(f"{k}={zh}" for _bid, zh, k, _c, _d in BEHAVIORS) + "   0=看不清   Enter=采纳建议   b=上一个   q=退出"
    lines = [
        (f"[{idx + 1}/{total}]  {clip['clip_id']}   运动量 {clip.get('motion', 0):.1f}  位移 {clip.get('displacement', 0):.2f}", white),
        (keys, gray),
    ]
    if human:
        lab = human.get("label")
        lines.append((f"当前标注：{BEHAVIOR_ZH.get(lab, '看不清/排除')}", green))
    if auto:
        lab = auto.get("label")
        conf = auto.get("confidence")
        conf_s = f"{float(conf):.2f}" if isinstance(conf, (int, float)) else "?"
        lines.append((f"大模型建议：{BEHAVIOR_ZH.get(lab, '无法判断')}（{conf_s}）{auto.get('object', '')}  {auto.get('reason', '')}"[:90], amber))
    done = "  ".join(f"{BEHAVIOR_ZH[b]} {stats.get(b, 0)}" for b in BEHAVIOR_ZH)
    lines.append((f"已标注：{done}   排除 {stats.get(None, 0)}", gray))
    return lines


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="行为片段标注")
    ap.add_argument("--order", choices=["motion", "time", "auto_crime"], default="auto_crime",
                    help="motion=运动量大的先；time=按时间；auto_crime=大模型认为犯罪的先，再按运动量")
    ap.add_argument("--review", default=None, help="只复核已标为该类别的片段，如 destroy")
    ap.add_argument("--all", action="store_true", help="包含已标注的片段")
    ap.add_argument("--annotator", default=os.getenv("USERNAME", "me"))
    args = ap.parse_args(argv)

    clips = read_jsonl(paths.clips_index())
    human = latest_by_clip(read_jsonl(paths.behavior_labels()))
    auto = latest_by_clip(read_jsonl(paths.behavior_auto_labels()))
    if args.review:
        todo = [c for c in clips if usable_label(human.get(c["clip_id"])) == args.review]
    elif args.all:
        todo = list(clips)
    else:
        todo = [c for c in clips if c["clip_id"] not in human]

    crime = CRIME_BEHAVIORS
    if args.order == "motion":
        todo.sort(key=lambda c: -float(c.get("motion", 0)))
    elif args.order == "time":
        todo.sort(key=lambda c: (c.get("source_key", ""), c.get("t_start", 0)))
    else:
        todo.sort(key=lambda c: (
            0 if (auto.get(c["clip_id"]) or {}).get("label") in crime else 1,
            -float(c.get("motion", 0)),
        ))
    if not todo:
        print("[label] 没有需要标注的片段")
        return 0

    stats = Counter(r.get("label") if usable_label(r) else None for r in human.values())
    cv2.namedWindow(_WIN, cv2.WINDOW_AUTOSIZE)
    i = 0
    while 0 <= i < len(todo):
        clip = todo[i]
        cid = clip["clip_id"]
        frames = read_clip(os.path.join(paths.clips_dir(), cid + ".mp4"))
        if not frames:
            i += 1
            continue
        frames = [cv2.resize(f, (_VIEW, _VIEW), interpolation=cv2.INTER_NEAREST) for f in frames]
        ctx = cv2.imread(os.path.join(paths.clips_dir(), cid + ".jpg"))
        ctx = _fit_h(ctx, _VIEW) if ctx is not None else np.zeros((_VIEW, _VIEW, 3), np.uint8)
        width = _VIEW + ctx.shape[1]
        panel = _text_panel(_info_lines(clip, i, len(todo), human.get(cid), auto.get(cid), stats), width)
        delay = max(30, int(1000 / float(clip.get("fps") or 8)))

        decision: Optional[str] = None
        action = None
        k = 0
        paused = False
        while action is None:
            view = np.vstack([np.hstack([frames[k % len(frames)], ctx]), panel])
            cv2.imshow(_WIN, view)
            key = cv2.waitKey(delay) & 0xFF
            if not paused:
                k += 1
            if key == 255:
                if cv2.getWindowProperty(_WIN, cv2.WND_PROP_VISIBLE) < 1:
                    action = "quit"
                continue
            ch = chr(key) if key < 128 else ""
            if ch in BEHAVIOR_KEYS:
                decision, action = BEHAVIOR_KEYS[ch], "label"
            elif ch in ("0", "s"):
                decision, action = None, "label"
            elif key == 13:
                sug = (auto.get(cid) or {}).get("label")
                if sug in BEHAVIOR_ZH:
                    decision, action = sug, "label"
            elif ch == "b" or key == 8:
                action = "back"
            elif ch == " ":
                paused = not paused
            elif ch == "q" or key == 27:
                action = "quit"

        if action == "quit":
            break
        if action == "back":
            i = max(0, i - 1)
            continue
        prev = human.get(cid)
        if prev is not None:
            stats[usable_label(prev)] -= 1
        row = {"clip_id": cid, "label": decision, "annotator": args.annotator,
               "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        append_jsonl(paths.behavior_labels(), row)
        human[cid] = row
        stats[decision] += 1
        i += 1

    cv2.destroyAllWindows()
    print("[label] " + "  ".join(f"{BEHAVIOR_ZH[b]}:{stats.get(b, 0)}" for b in BEHAVIOR_ZH) + f"  排除:{stats.get(None, 0)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
