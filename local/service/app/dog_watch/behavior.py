"""行为分类推理：加载 train_behavior 产出的 best.pt，对 2 秒狗裁剪窗口给出各类概率。"""

from __future__ import annotations

import glob
import os
from typing import Dict, List, Optional, Sequence

import numpy as np

from app.dog_watch import paths


def latest_checkpoint() -> Optional[str]:
    runs = sorted(glob.glob(os.path.join(paths.models_dir(), "behavior", "*", "best.pt")))
    return runs[-1] if runs else None


class BehaviorClassifier:
    def __init__(self, checkpoint: Optional[str] = None, device: Optional[str] = None) -> None:
        import torch

        from app.dog_watch.training.common import torch_device
        from app.dog_watch.training.models import load_checkpoint

        path = checkpoint or latest_checkpoint()
        if not path:
            raise FileNotFoundError("还没有训练好的行为模型（models/behavior/*/best.pt）")
        self.path = path
        self.device = torch_device(device)
        self.model, ckpt = load_checkpoint(path, self.device)
        self.classes: List[str] = list(ckpt["classes"])
        self.num_frames = int(ckpt["num_frames"])
        self.size = int(ckpt["size"])
        self.mean = ckpt["mean"]
        self.std = ckpt["std"]
        self.arch = ckpt["arch"]
        self._torch = torch

    def predict(self, crops: Sequence[np.ndarray]) -> Dict[str, float]:
        return self.predict_batch([crops])[0]

    def predict_batch(self, batch: Sequence[Sequence[np.ndarray]]) -> List[Dict[str, float]]:
        from app.dog_watch.training.dataset import preprocess_frames

        torch = self._torch
        x = torch.cat([preprocess_frames(c, self.num_frames, self.size, self.mean, self.std) for c in batch])
        with torch.no_grad():
            probs = torch.softmax(self.model(x.to(self.device)).float(), dim=1).cpu().numpy()
        return [{c: float(p[i]) for i, c in enumerate(self.classes)} for p in probs]

    def export_onnx(self, out_path: str) -> str:
        torch = self._torch
        dummy = torch.zeros(1, 3, self.num_frames, self.size, self.size, device=self.device)
        torch.onnx.export(
            self.model, dummy, out_path, input_names=["clip"], output_names=["logits"],
            dynamic_axes={"clip": {0: "batch"}, "logits": {0: "batch"}}, opset_version=18,
        )
        return out_path
