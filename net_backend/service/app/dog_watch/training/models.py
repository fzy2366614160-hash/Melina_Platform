"""行为分类网络：torchvision 视频模型（Kinetics-400 预训练）换分类头。"""

from __future__ import annotations

from typing import Dict, Optional

import torch
import torch.nn as nn

ARCHS: Dict[str, dict] = {
    "r3d_18": {"size": 112, "frames": 16},
    "r2plus1d_18": {"size": 112, "frames": 16},
    "mc3_18": {"size": 112, "frames": 16},
    "s3d": {"size": 160, "frames": 16},
}


def build_model(arch: str, num_classes: int, pretrained: bool = True) -> nn.Module:
    from torchvision.models import video as tvv

    if arch not in ARCHS:
        raise ValueError(f"不支持的模型 {arch}，可选：{list(ARCHS)}")
    weights = "DEFAULT" if pretrained else None
    model = getattr(tvv, arch)(weights=weights)
    if arch == "s3d":
        in_ch = model.classifier[1].in_channels
        model.classifier[1] = nn.Conv3d(in_ch, num_classes, kernel_size=1, stride=1, bias=True)
    else:
        model.fc = nn.Linear(model.fc.in_features, num_classes)
    return model


def head_parameters(model: nn.Module, arch: str):
    return (model.classifier if arch == "s3d" else model.fc).parameters()


def set_backbone_trainable(model: nn.Module, arch: str, trainable: bool) -> None:
    head = set(id(p) for p in head_parameters(model, arch))
    for p in model.parameters():
        if id(p) not in head:
            p.requires_grad = trainable


def load_checkpoint(path: str, device: Optional[torch.device] = None):
    ckpt = torch.load(path, map_location=device or "cpu", weights_only=False)
    model = build_model(ckpt["arch"], len(ckpt["classes"]), pretrained=False)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()
    if device is not None:
        model.to(device)
    return model, ckpt
