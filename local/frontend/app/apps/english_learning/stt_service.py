"""语音识别入口。实际走多模态目录里的前端本地 runtime 或远端 API。"""

from __future__ import annotations

from typing import Any, Dict

from app.common.asr.service import transcribe_wav


def transcribe_audio(path: str, *, language: str = "en") -> Dict[str, Any]:
    """将本地音频文件转写为文本。返回 {"ok", "text", "error"}。"""
    return transcribe_wav(path, language=language)
