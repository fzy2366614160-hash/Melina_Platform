"""TTS 语音合成服务。

使用 edge-tts（免费微软 Edge 在线 TTS），为单词/例句生成发音音频。
生成的音频保存到 english_learning/media/tts/ 目录，可关联到 audio_clips。
"""

from __future__ import annotations

import asyncio
import os
from typing import Optional

_tts_player = None
_last_speak_error = ""


def last_speak_error() -> str:
    return _last_speak_error


def _tts_dir() -> str:
    from app.common.data_paths import app_data_path, resolve_data_directory

    data_dir = resolve_data_directory()
    tts_dir = app_data_path(data_dir, "english_learning", "media", "tts")
    os.makedirs(tts_dir, exist_ok=True)
    return tts_dir


def _safe_filename(text: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in text)[:60]


async def _generate_async(text: str, voice: str, output_path: str) -> bool:
    try:
        import edge_tts

        communicate = edge_tts.Communicate(text, voice)
        await communicate.save(output_path)
        return os.path.isfile(output_path)
    except ImportError:
        return False
    except Exception:
        return False


def generate_tts(
    text: str,
    *,
    voice: Optional[str] = None,
    accent: str = "us",
) -> Optional[str]:
    """生成 TTS 音频。

    Args:
        text: 要朗读的文本（单词或句子）
        voice: 指定声音；为空则按 accent 自动选择
        accent: 'us' 或 'uk'

    Returns:
        生成成功返回相对 data 目录的路径，失败返回 None
    """
    from app.common.data_paths import resolve_data_directory

    from app.apps.english_learning.config import get_tts_config

    cfg = get_tts_config()
    if cfg.get("engine") != "edge-tts":
        return None

    if not voice:
        if accent == "uk":
            voice = cfg.get("voice_en_uk", "en-GB-SoniaNeural")
        else:
            voice = cfg.get("voice_en_us", "en-US-AriaNeural")

    text = text.strip()
    if not text:
        return None

    tts_dir = _tts_dir()
    filename = f"{_safe_filename(text)}_{accent}.mp3"
    output = os.path.join(tts_dir, filename)

    # 已存在则直接复用
    if os.path.isfile(output):
        data_dir = resolve_data_directory()
        return os.path.relpath(output, data_dir).replace("\\", "/")

    try:
        loop = asyncio.new_event_loop()
        try:
            ok = loop.run_until_complete(_generate_async(text, voice, output))
        finally:
            loop.close()
    except Exception:
        ok = False

    if not ok:
        return None

    data_dir = resolve_data_directory()
    return os.path.relpath(output, data_dir).replace("\\", "/")


def generate_word_audio(word: str, accent: str = "us") -> Optional[str]:
    """为单词生成发音。"""
    return generate_tts(word, accent=accent)


def generate_sentence_audio(sentence: str, accent: str = "us") -> Optional[str]:
    """为例句生成发音。"""
    return generate_tts(sentence, accent=accent)


def speak(text: str, *, blocking: bool = False, accent: str = "us") -> bool:
    """生成并播放 TTS（edge-tts MP3）。失败返回 False（见 last_speak_error）。"""
    global _tts_player, _last_speak_error
    _last_speak_error = ""
    rel = generate_tts(text, accent=accent)
    if not rel:
        _last_speak_error = (
            "edge-tts 未安装或引擎未配置为 edge-tts；"
            "请在设置中确认 TTS 引擎，或 pip install edge-tts"
        )
        return False
    from app.common.data_paths import resolve_media_path

    path = resolve_media_path(rel)
    if not os.path.isfile(path):
        _last_speak_error = f"TTS 文件不存在：{path}"
        return False
    try:
        from PySide2.QtCore import QUrl
        from PySide2.QtMultimedia import QMediaContent, QMediaPlayer

        if _tts_player is None:
            _tts_player = QMediaPlayer()
        _tts_player.setMedia(QMediaContent(QUrl.fromLocalFile(path)))
        _tts_player.play()
        if blocking:
            from PySide2.QtCore import QEventLoop, QTimer

            loop = QEventLoop()
            done = {"ok": False}

            def _maybe_done(status) -> None:
                if status == QMediaPlayer.EndOfMedia:
                    done["ok"] = True
                    loop.quit()

            _tts_player.mediaStatusChanged.connect(_maybe_done)
            QTimer.singleShot(120_000, loop.quit)
            loop.exec_()
        return True
    except Exception as e:  # noqa: BLE001
        _last_speak_error = f"播放失败：{e}"
        return False
