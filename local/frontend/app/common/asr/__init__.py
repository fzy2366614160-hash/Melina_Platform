# -*- coding: utf-8 -*-
"""前端 ASR。

本地识别跑在桌面程序拉起的 faster-whisper 子进程里（和 PySide 分开，避免原生库冲突），
不依赖已缺失的 English_Component。远端识别走多模态目录里的 OpenAI 兼容接口。
当前用哪一种，由 agent/multimodal.json 的 asr.provider 决定。
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from PySide2.QtCore import QObject, Signal

from app.common.asr.service import probe_status, transcribe_wav, warm_local

__all__ = ["Recognizer", "probe_status", "transcribe_wav", "warm_local"]


class Recognizer(QObject):
    """进程内识别器。转写本身在调用方的后台线程里执行。"""

    state_changed = Signal(str)
    info = Signal(str)

    _instance: Optional["Recognizer"] = None

    @classmethod
    def instance(cls) -> "Recognizer":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @property
    def available(self) -> bool:
        return bool(probe_status().get("ok"))

    def hint(self) -> str:
        status = probe_status()
        if status.get("ok"):
            return ""
        return str(status.get("detail") or "ASR 不可用")

    def ensure_ready(self, timeout: float = 300) -> bool:
        del timeout
        try:
            warm_local()
            return True
        except Exception:
            return False

    def transcribe(self, wav_path: str) -> Dict[str, Any]:
        self.state_changed.emit("transcribing")
        try:
            result = transcribe_wav(wav_path)
            if not result.get("ok"):
                raise RuntimeError(str(result.get("error") or self.hint() or "转写失败"))
            return result
        finally:
            self.state_changed.emit("idle")
