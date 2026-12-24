# -*- coding: utf-8 -*-
"""faster-whisper 加载与转写。

只给独立子进程用。桌面界面进程里直接构造 WhisperModel 会和 PySide 冲突并退出。
权重放在 backend/data/models/faster-whisper。
"""

from __future__ import annotations

import os
import threading
from typing import Any, Dict, Optional

from app.common.multimodal_store import asr_download_root, asr_settings

_LOCAL_MODELS = (
    "tiny.en",
    "base.en",
    "small.en",
    "tiny",
    "base",
    "small",
    "medium",
    "large-v3",
)


class LocalAsrRuntime:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model: Any = None
        self._loaded_key = ""
        self._last_error = ""

    def package_error(self) -> str:
        try:
            import faster_whisper  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            return f"{type(exc).__name__}: {exc}"
        return ""

    def is_loaded(self, model_id: str) -> bool:
        return self._model is not None and self._loaded_key.startswith(model_id + "|")

    def weights_present(self, model_id: str) -> bool:
        if self.package_error():
            return False
        try:
            from faster_whisper.utils import download_model

            download_model(
                model_id,
                local_files_only=True,
                cache_dir=asr_download_root(),
            )
            return True
        except Exception:
            return False

    def ensure_loaded(self) -> str:
        err = self.package_error()
        if err:
            raise RuntimeError("未安装 faster-whisper，无法在前端加载本地 ASR。" + err)
        local = asr_settings()["local"]
        model_id = str(local.get("model") or "base.en")
        device = str(local.get("device") or "cpu")
        if device not in ("cpu", "cuda"):
            device = "cpu"
        compute = str(local.get("compute_type") or "int8")
        if compute not in ("int8", "float32", "float16"):
            compute = "int8"
        if device == "cpu" and compute == "float16":
            compute = "int8"
        key = f"{model_id}|{device}|{compute}"
        with self._lock:
            if self._model is not None and self._loaded_key == key:
                return f"已加载 {model_id}（{device}/{compute}）"
            os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
            os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                model_id,
                device=device,
                compute_type=compute,
                download_root=asr_download_root(),
            )
            self._loaded_key = key
            self._last_error = ""
            return f"已加载本地模型 {model_id}（{device}/{compute}）"

    def transcribe(self, wav_path: str, language: str = "en") -> Dict[str, Any]:
        self.ensure_loaded()
        lang = str(language or "").strip() or None
        with self._lock:
            segments_iter, info = self._model.transcribe(wav_path, language=lang)
            segments = []
            parts = []
            for seg in segments_iter:
                piece = str(getattr(seg, "text", "") or "")
                parts.append(piece)
                segments.append(
                    {
                        "start": float(getattr(seg, "start", 0.0) or 0.0),
                        "end": float(getattr(seg, "end", 0.0) or 0.0),
                        "text": piece.strip(),
                    }
                )
        text = "".join(parts).strip()
        return {
            "ok": True,
            "text": text,
            "language": str(getattr(info, "language", "") or lang or ""),
            "segments": segments,
            "error": "",
            "provider": "local",
        }


_RUNTIME: Optional[LocalAsrRuntime] = None
_RUNTIME_LOCK = threading.Lock()


def local_runtime() -> LocalAsrRuntime:
    global _RUNTIME
    with _RUNTIME_LOCK:
        if _RUNTIME is None:
            _RUNTIME = LocalAsrRuntime()
        return _RUNTIME


def supported_local_models() -> tuple:
    return _LOCAL_MODELS
