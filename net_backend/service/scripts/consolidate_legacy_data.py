"""
将项目根 ``data/`` 合并进 ``backend/data/``，然后删除遗留目录。

规则：同名文件保留体积更大或 mtime 更新的一方；仅存在于 legacy 的 JSON 复制到 backend。
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any, Dict, Optional, Tuple


def _load_json(path: Path) -> Optional[Any]:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _score(path: Path) -> Tuple[int, float]:
    if not path.is_file():
        return 0, 0.0
    st = path.stat()
    return st.st_size, st.st_mtime


def _pick_winner(legacy: Path, backend: Path) -> str:
    """返回 'legacy' | 'backend' | 'legacy_only' | 'backend_only'."""
    if legacy.is_file() and not backend.is_file():
        return "legacy_only"
    if backend.is_file() and not legacy.is_file():
        return "backend_only"
    if not legacy.is_file() and not backend.is_file():
        return "backend_only"
    ls, lm = _score(legacy)
    bs, bm = _score(backend)
    if ls > bs * 1.05:
        return "legacy"
    if bs > ls * 1.05:
        return "backend"
    if lm > bm:
        return "legacy"
    if bm > lm:
        return "backend"
    return "backend"


def main() -> None:
    project_root = Path(__file__).resolve().parents[3]
    legacy_dir = project_root / "data"
    backend_dir = project_root / "local" / "data"
    if not legacy_dir.is_dir():
        print("[consolidate] 无遗留 data/，跳过")
        return

    backend_dir.mkdir(parents=True, exist_ok=True)
    actions: list[str] = []

    for src in sorted(legacy_dir.glob("*.json")):
        name = src.name
        dst = backend_dir / name
        pick = _pick_winner(src, dst)
        if pick == "legacy_only":
            shutil.copy2(src, dst)
            actions.append(f"copy {name} (仅 legacy)")
        elif pick == "legacy":
            shutil.copy2(src, dst)
            actions.append(f"overwrite {name} (legacy 更优)")
        elif pick == "backend_only":
            actions.append(f"keep backend {name}")
        else:
            actions.append(f"keep backend {name} (与 legacy 相当)")

    # 无意义空文件清理
    for path in backend_dir.glob("*.json"):
        try:
            raw = path.read_text(encoding="utf-8").strip()
            if raw in ("", "{}", "[]", "null"):
                path.unlink()
                actions.append(f"delete empty {path.name}")
        except Exception:
            pass

    print("[consolidate] 操作：")
    for line in actions:
        print(" ", line)

    shutil.rmtree(legacy_dir)
    print(f"[consolidate] 已删除遗留目录: {legacy_dir}")


if __name__ == "__main__":
    main()
