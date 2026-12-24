# -*- coding: utf-8 -*-
"""前端 ASR 子进程。

faster-whisper 的原生库和 PySide 放在同一进程里会访问冲突并退出。
这个脚本由桌面程序拉起，本身不导入 Qt。协议是一行一个 JSON。
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys


def _load_runtime():
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.abspath(os.path.join(here, "..", "..", "..", ".."))
    if root not in sys.path:
        sys.path.insert(0, root)
    path = os.path.join(here, "local_runtime.py")
    spec = importlib.util.spec_from_file_location("asr_local_runtime", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("找不到本地 ASR runtime")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.local_runtime()


def main() -> None:
    os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    runtime = _load_runtime()
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError:
            _emit({"ok": False, "error": "无法解析请求"})
            continue
        cmd = str(req.get("cmd") or "")
        if cmd == "quit":
            _emit({"ok": True, "detail": "bye"})
            return
        if cmd == "warm":
            try:
                _emit({"ok": True, "detail": runtime.ensure_loaded()})
            except Exception as exc:  # noqa: BLE001
                _emit({"ok": False, "error": str(exc)})
            continue
        if cmd == "transcribe":
            try:
                _emit(runtime.transcribe(str(req.get("path") or ""), str(req.get("language") or "en")))
            except Exception as exc:  # noqa: BLE001
                _emit({"ok": False, "text": "", "error": str(exc), "provider": "local"})
            continue
        _emit({"ok": False, "error": f"未知命令：{cmd}"})


def _emit(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
