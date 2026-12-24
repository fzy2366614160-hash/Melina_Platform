"""训练行为分类模型（正常 / 啃玩具 / 拆家 / 刨挠）。

在 backend/ 目录：
    ..\\.venv-dogwatch\\Scripts\\python.exe -m app.dog_watch.training.train_behavior
    ..\\.venv-dogwatch\\Scripts\\python.exe -m app.dog_watch.training.train_behavior --arch r2plus1d_18 --epochs 40

产物：backend/data/dog_watch/models/behavior/<时间戳>/best.pt + metrics.json
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from typing import Dict, List

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, WeightedRandomSampler

from app.dog_watch import paths
from app.dog_watch.training.common import torch_device
from app.dog_watch.training.dataset import (
    KINETICS_MEAN,
    KINETICS_STD,
    ClipDataset,
    class_counts,
    load_samples,
    split_samples,
    summarize,
)
from app.dog_watch.training.labels import BEHAVIOR_IDS, BEHAVIOR_ZH, CRIME_BEHAVIORS
from app.dog_watch.training.models import ARCHS, build_model, set_backbone_trainable


def evaluate(model: nn.Module, loader: DataLoader, device: torch.device, classes: List[str], amp: bool) -> Dict:
    model.eval()
    n = len(classes)
    cm = np.zeros((n, n), dtype=np.int64)
    with torch.no_grad():
        for x, y in loader:
            x = x.to(device, non_blocking=True)
            with torch.autocast(device_type=device.type, dtype=torch.bfloat16, enabled=amp):
                logits = model(x)
            pred = logits.float().argmax(1).cpu().numpy()
            for t, p in zip(y.numpy(), pred):
                cm[t, p] += 1
    return metrics_from_cm(cm, classes)


def metrics_from_cm(cm: np.ndarray, classes: List[str]) -> Dict:
    total = cm.sum()
    per = {}
    f1s = []
    for i, c in enumerate(classes):
        tp = cm[i, i]
        support = cm[i].sum()
        predicted = cm[:, i].sum()
        rec = tp / support if support else float("nan")
        prec = tp / predicted if predicted else float("nan")
        f1 = 2 * prec * rec / (prec + rec) if support and predicted and (prec + rec) > 0 else 0.0
        per[c] = {"recall": rec, "precision": prec, "f1": f1, "support": int(support)}
        if support:
            f1s.append(f1)
    crime_idx = [i for i, c in enumerate(classes) if c in CRIME_BEHAVIORS]
    other_idx = [i for i in range(len(classes)) if i not in crime_idx]
    tp = cm[np.ix_(crime_idx, crime_idx)].sum()
    fn = cm[np.ix_(crime_idx, other_idx)].sum()
    fp = cm[np.ix_(other_idx, crime_idx)].sum()
    crime_rec = tp / (tp + fn) if (tp + fn) else float("nan")
    crime_prec = tp / (tp + fp) if (tp + fp) else float("nan")
    return {
        "accuracy": float(np.trace(cm) / total) if total else 0.0,
        "macro_f1": float(np.mean(f1s)) if f1s else 0.0,
        "crime_recall": float(crime_rec),
        "crime_precision": float(crime_prec),
        "per_class": per,
        "confusion": cm.tolist(),
    }


def print_report(m: Dict, classes: List[str]) -> None:
    zh = [BEHAVIOR_ZH.get(c, c) for c in classes]
    print(f"    准确率 {m['accuracy']:.3f}  macro-F1 {m['macro_f1']:.3f}  "
          f"犯罪召回 {m['crime_recall']:.3f}  犯罪精确 {m['crime_precision']:.3f}")
    print("    混淆矩阵（行=真实，列=预测）：" + " / ".join(zh))
    for name, row in zip(zh, m["confusion"]):
        print(f"      {name:<6}" + " ".join(f"{v:>5d}" for v in row))


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="训练狗行为分类模型")
    ap.add_argument("--arch", default="r3d_18", choices=list(ARCHS))
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--weight-decay", type=float, default=0.05)
    ap.add_argument("--freeze-epochs", type=int, default=2, help="前几轮只训练分类头")
    ap.add_argument("--val-pct", type=int, default=20)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--patience", type=int, default=8, help="验证集指标多少轮不涨就停")
    ap.add_argument("--device", default=None)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--no-amp", action="store_true")
    args = ap.parse_args(argv)

    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    classes = list(BEHAVIOR_IDS)
    samples = load_samples(classes)
    train_s, val_s = split_samples(samples, args.val_pct, args.seed)
    print(f"[train] 样本 {len(samples)}：训练 {len(train_s)} / 验证 {len(val_s)}")
    print(f"[train] 训练集分布 {summarize(train_s, classes)}")
    print(f"[train] 验证集分布 {summarize(val_s, classes)}")
    counts = class_counts(train_s, len(classes))
    if sum(1 for c in counts if c >= 5) < 2 or not val_s:
        print("[train] 数据太少：至少需要 2 个类别各 ≥5 个训练样本，且验证集非空。先去标注。")
        return 1

    spec = ARCHS[args.arch]
    device = torch_device(args.device)
    amp = (not args.no_amp) and device.type == "cuda"
    ds_kw = dict(num_frames=spec["frames"], size=spec["size"])
    train_ds = ClipDataset(train_s, train=True, **ds_kw)
    val_ds = ClipDataset(val_s, train=False, **ds_kw)

    # 按类别频次的 -0.5 次方采样：缓解“正常”样本远多于犯罪样本
    cls_w = [(c ** -0.5) if c else 0.0 for c in counts]
    sampler = WeightedRandomSampler([cls_w[s.label] for s in train_s], num_samples=len(train_s), replacement=True)
    loader_kw = dict(num_workers=args.workers, pin_memory=device.type == "cuda",
                     persistent_workers=args.workers > 0)
    train_dl = DataLoader(train_ds, batch_size=args.batch, sampler=sampler, drop_last=len(train_s) > args.batch, **loader_kw)
    val_dl = DataLoader(val_ds, batch_size=args.batch, shuffle=False, **loader_kw)

    model = build_model(args.arch, len(classes), pretrained=True).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    steps_per_epoch = max(1, len(train_dl))
    total_steps = steps_per_epoch * args.epochs
    warmup = steps_per_epoch

    def lr_at(step: int) -> float:
        if step < warmup:
            return (step + 1) / warmup
        p = (step - warmup) / max(1, total_steps - warmup)
        return 0.5 * (1 + math.cos(math.pi * p))

    sched = torch.optim.lr_scheduler.LambdaLR(opt, lr_at)
    loss_fn = nn.CrossEntropyLoss(label_smoothing=0.05)

    run_dir = os.path.join(paths.models_dir(), "behavior", time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(run_dir, exist_ok=True)
    meta = {
        "arch": args.arch, "classes": classes, "num_frames": spec["frames"], "size": spec["size"],
        "mean": list(KINETICS_MEAN), "std": list(KINETICS_STD),
    }
    best_score, best_epoch, history = -1.0, -1, []
    print(f"[train] {args.arch} 设备 {device} AMP {amp} → {run_dir}")

    for epoch in range(1, args.epochs + 1):
        set_backbone_trainable(model, args.arch, epoch > args.freeze_epochs)
        model.train()
        t0 = time.time()
        loss_sum, n_seen = 0.0, 0
        for x, y in train_dl:
            x = x.to(device, non_blocking=True)
            y = y.to(device, non_blocking=True)
            with torch.autocast(device_type=device.type, dtype=torch.bfloat16, enabled=amp):
                loss = loss_fn(model(x).float(), y)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            opt.step()
            sched.step()
            loss_sum += loss.item() * len(y)
            n_seen += len(y)

        m = evaluate(model, val_dl, device, classes, amp)
        score = m["macro_f1"]
        history.append({"epoch": epoch, "loss": loss_sum / max(1, n_seen), **{k: m[k] for k in ("accuracy", "macro_f1", "crime_recall", "crime_precision")}})
        print(f"[train] 第 {epoch}/{args.epochs} 轮  loss {loss_sum / max(1, n_seen):.4f}  "
              f"val macro-F1 {score:.3f}  犯罪召回 {m['crime_recall']:.3f}  {time.time() - t0:.0f}s")
        ckpt = {**meta, "state_dict": model.state_dict(), "epoch": epoch, "metrics": m}
        torch.save(ckpt, os.path.join(run_dir, "last.pt"))
        if score > best_score:
            best_score, best_epoch = score, epoch
            torch.save(ckpt, os.path.join(run_dir, "best.pt"))
            best_metrics = m
        elif epoch - best_epoch >= args.patience:
            print(f"[train] {args.patience} 轮无提升，提前停止")
            break

    print(f"[train] 最佳：第 {best_epoch} 轮")
    print_report(best_metrics, classes)
    with open(os.path.join(run_dir, "metrics.json"), "w", encoding="utf-8") as f:
        json.dump({**meta, "best_epoch": best_epoch, "best": best_metrics, "history": history,
                   "train_counts": summarize(train_s, classes), "val_counts": summarize(val_s, classes),
                   "args": vars(args)}, f, ensure_ascii=False, indent=2, default=float)
    print(f"[train] 模型：{os.path.join(run_dir, 'best.pt')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
