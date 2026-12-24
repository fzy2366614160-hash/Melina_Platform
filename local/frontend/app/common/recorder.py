# -*- coding: utf-8 -*-
"""系统级麦克风录音 + 本地音频播放（公共方法，跨模块复用）。

底层：sounddevice + soundfile（16kHz / 单声道 / PCM16，与口语评测规范一致）。
录音产物为 WAV 文件，路径由 make_recording_path() 生成（系统临时目录，
跨会话持久，直到手动清理）。播放用 sounddevice 直接回放 Float32 数组。

注意：若运行环境无麦克风/未安装 sounddevice，available 为 False，
调用 start()/play_wav() 将温和失败（返回 None / 不抛异常），不影响 UI 加载。
"""

from __future__ import annotations

import os
import tempfile
from typing import Optional

AUDIO_DIR = os.path.join(tempfile.gettempdir(), "english_learning_audio")

try:
    import numpy as np
    import sounddevice as sd
    import soundfile as sf
    _AUDIO_OK = True
    _AUDIO_ERR = ""
except Exception as _e:  # noqa: BLE001
    np = None  # type: ignore
    sd = None  # type: ignore
    sf = None  # type: ignore
    _AUDIO_OK = False
    _AUDIO_ERR = f"{type(_e).__name__}: {_e}"


def make_recording_path() -> str:
    """生成一个新的录音 WAV 绝对路径（含目录创建）。"""
    os.makedirs(AUDIO_DIR, exist_ok=True)
    from datetime import datetime
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    return os.path.join(AUDIO_DIR, f"rec_{stamp}.wav")


class Recorder:
    """进程内唯一的麦克风录音器（避免多处并发录音互相干扰）。"""

    _instance: Optional["Recorder"] = None

    SAMPLE_RATE = 16000
    CHANNELS = 1
    DTYPE = "int16"

    def __init__(self) -> None:
        self._stream = None
        self._frames = []
        self._recording = False
        self._paused = False

    @classmethod
    def instance(cls) -> "Recorder":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @property
    def available(self) -> bool:
        return _AUDIO_OK

    def hint(self) -> str:
        if _AUDIO_OK:
            return ""
        return "录音不可用：" + _AUDIO_ERR

    def list_input_devices(self):
        if not _AUDIO_OK:
            return []
        try:
            return [
                (i, d.get("name", f"#{i}"))
                for i, d in enumerate(sd.query_devices())
                if d.get("max_input_channels", 0) > 0
            ]
        except Exception:
            return []

    def start(self, device_index: Optional[int] = None) -> bool:
        """启动录音。成功返回 True。"""
        if not _AUDIO_OK or self._recording:
            return False
        self._frames = []
        self._recording = True
        self._paused = False
        try:
            self._stream = sd.InputStream(
                samplerate=self.SAMPLE_RATE, channels=self.CHANNELS,
                dtype=self.DTYPE, device=device_index, callback=self._on_input)
            self._stream.start()
        except Exception:
            self._recording = False
            self._paused = False
            self._stream = None
            return False
        return True

    @property
    def is_recording(self) -> bool:
        return self._recording

    @property
    def is_paused(self) -> bool:
        return self._paused

    def pause(self) -> bool:
        """停掉麦克风，但留下已经录到的内容，方便继续。"""
        if not self._recording or self._paused:
            return False
        self._paused = True
        try:
            if self._stream is not None:
                self._stream.stop()
                self._stream.close()
        finally:
            self._stream = None
        return True

    def resume(self) -> bool:
        """从暂停接着录，新的声音接在原来的内容后面。"""
        if not _AUDIO_OK or not self._recording or not self._paused:
            return False
        try:
            self._stream = sd.InputStream(
                samplerate=self.SAMPLE_RATE, channels=self.CHANNELS,
                dtype=self.DTYPE, callback=self._on_input)
            self._stream.start()
        except Exception:
            self._stream = None
            return False
        self._paused = False
        return True

    def _on_input(self, indata, frames, time_info, status):  # noqa: ANN001
        if self._recording and not self._paused:
            self._frames.append(indata.copy())

    def stop(self, out_path: str) -> Optional[str]:
        """停止录音并写出 WAV，返回路径；未录到内容返回 None。"""
        if not self._recording:
            return None
        self._recording = False
        self._paused = False
        try:
            if self._stream is not None:
                self._stream.stop()
                self._stream.close()
        finally:
            self._stream = None
        frames = self._frames
        self._frames = []
        if not frames:
            return None
        audio = np.concatenate(frames, axis=0)
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        sf.write(out_path, audio, self.SAMPLE_RATE, subtype="PCM_16")
        return out_path

    def abort(self) -> None:
        self._recording = False
        self._paused = False
        try:
            if self._stream is not None:
                self._stream.stop()
                self._stream.close()
        finally:
            self._stream = None
        self._frames = []


def play_stored_wav(stored_path: str) -> tuple[bool, str]:
    """解析 workspace 路径并播放；返回 (成功, 失败原因)。"""
    from app.common.data_paths import resolve_media_path

    abs_path = resolve_media_path(stored_path)
    if not abs_path:
        return False, "未设置音频路径"
    if not os.path.isfile(abs_path):
        return False, f"音频文件不存在：{abs_path}"
    if not play_wav(abs_path):
        return False, ("播放不可用：" + _AUDIO_ERR) if not _AUDIO_OK else "播放失败"
    return True, ""


def play_wav(path: str) -> bool:
    """回放本地 WAV 文件（自动取首声道）。成功返回 True。"""
    if not _AUDIO_OK or not path or not os.path.exists(path):
        return False
    try:
        data, sr = sf.read(path, dtype="float32", always_2d=False)
        if getattr(data, "ndim", 0) > 1:
            data = data[:, 0]
        sd.play(data, sr)
        sd.wait()
        return True
    except Exception:
        return False


__all__ = ["Recorder", "play_wav", "play_stored_wav", "make_recording_path", "AUDIO_DIR"]
