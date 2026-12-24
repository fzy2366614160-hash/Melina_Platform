"""行为 / 检测类别定义（训练、标注、推理共用的唯一来源）。

“上沙发 / 进禁区”由区域规则判断，不进行为分类；行为模型只回答
“狗在干什么”，并把“啃玩具”和“啃别的东西”分开，玩具不算犯罪。
"""

from __future__ import annotations

import json
import os
from typing import Dict, List, Optional

# (id, 中文, 标注快捷键, 是否犯罪, 标注说明)
BEHAVIORS: List[tuple] = [
    ("normal", "正常", "1", False, "趴着/睡觉/走动/吃饭喝水/舔自己/挠自己/空嘴玩耍"),
    ("chew_toy", "啃玩具", "2", False, "啃、叼、甩自己的玩具或磨牙棒"),
    ("destroy", "拆家", "3", True, "啃咬/撕扯/叼甩非玩具物品：鞋、沙发、靠垫、电线、纸箱、家具腿"),
    ("dig_scratch", "刨挠家具", "4", True, "用爪子刨沙发、扒门、挖垃圾桶、刨地毯"),
]

BEHAVIOR_IDS: List[str] = [b[0] for b in BEHAVIORS]
BEHAVIOR_ZH: Dict[str, str] = {b[0]: b[1] for b in BEHAVIORS}
BEHAVIOR_KEYS: Dict[str, str] = {b[2]: b[0] for b in BEHAVIORS}
CRIME_BEHAVIORS = frozenset(b[0] for b in BEHAVIORS if b[3])

# 检测模型类别（YOLO 微调用）；0 必须是 dog
DETECT_CLASSES: List[str] = ["dog", "dog_toy"]


def read_jsonl(path: str) -> List[dict]:
    if not os.path.isfile(path):
        return []
    out: List[dict] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def append_jsonl(path: str, row: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def latest_by_clip(rows: List[dict]) -> Dict[str, dict]:
    """同一 clip 多次标注时以最后一条为准；label 为 None/"skip" 表示看不清、排除。"""
    out: Dict[str, dict] = {}
    for r in rows:
        cid = r.get("clip_id")
        if cid:
            out[str(cid)] = r
    return out


def usable_label(row: Optional[dict]) -> Optional[str]:
    if not row:
        return None
    lab = row.get("label")
    return lab if lab in BEHAVIOR_IDS else None
