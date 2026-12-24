"""狗检测 + 跟踪（ultralytics YOLO + ByteTrack）。"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import numpy as np

Box = Tuple[float, float, float, float]

COCO_DOG_ID = 16


class DogTracker:
    """每次 ``update`` 处理一帧，返回 (按 track_id 的狗框, 当前帧所有狗框)。

    ``dog_class`` 默认 COCO 的 dog；换成自训练检测模型时传 0（DETECT_CLASSES[0] == "dog"）。
    """

    def __init__(
        self,
        weights: str,
        *,
        device: str = "cpu",
        conf: float = 0.35,
        imgsz: int = 640,
        dog_class: int = COCO_DOG_ID,
        tracker: str = "bytetrack.yaml",
    ) -> None:
        from ultralytics import YOLO

        self.weights = weights
        self.model = YOLO(weights)
        self.device = device
        self.conf = conf
        self.imgsz = imgsz
        self.dog_class = dog_class
        self.tracker = tracker

    def reset(self) -> None:
        """换视频 / 断流重连后调用，清掉旧的跟踪状态。"""
        from ultralytics import YOLO

        self.model = YOLO(self.weights)

    def update(self, image: np.ndarray) -> Tuple[Dict[int, Box], List[Box]]:
        res = self.model.track(
            image, persist=True, classes=[self.dog_class], conf=self.conf, imgsz=self.imgsz,
            device=self.device, tracker=self.tracker, verbose=False,
        )[0]
        tracked: Dict[int, Box] = {}
        boxes: List[Box] = []
        if res.boxes is not None and len(res.boxes):
            xyxy = res.boxes.xyxy.cpu().numpy().tolist()
            boxes = [tuple(b) for b in xyxy]
            if res.boxes.id is not None:
                for b, tid in zip(xyxy, res.boxes.id.int().cpu().tolist()):
                    tracked[int(tid)] = tuple(b)
        return tracked, boxes


def dog_class_for(weights: str, explicit: Optional[int] = None) -> int:
    """官方 COCO 权重用 16，自训练权重（类别表首位是 dog）用 0。"""
    if explicit is not None:
        return explicit
    from ultralytics import YOLO

    names = YOLO(weights).names
    for k, v in (names.items() if isinstance(names, dict) else enumerate(names)):
        if str(v).lower() == "dog":
            return int(k)
    return COCO_DOG_ID
