# -*- coding: utf-8 -*-
"""
系统级 TTS 工具（公共方法，跨模块复用）。

底层复用本项目自带的离线 Kokoro 引擎（app.common.tts_engine_for_speaking），
模型根目录按「环境变量 KOKORO_MODEL_ROOT > 项目内 tts_model/ > 开发态兄弟目录
English_Component」自动解析，故可随本项目独立部署，不依赖外部目录查找。

对外提供：
- Speaker.instance()        ：共享的语音播放器（单例 QObject）
    - play(text)            ：朗读单段英文文本
    - play_group(texts)     ：依次朗读一组例句
    - stop()                ：停止
    - available / hint()    ：可用性与缺失提示
    - ensure_ready(timeout) ：确保模型已加载
- TTSSpeakerButton          ：单句的小喇叭按钮（点击朗读该句）
- TTSExampleGroup           ：「例句」标题同行右侧的小喇叭 + 「播放全部」

注意：Kokoro 为纯英文 G2P，会自动剥除中文（见 tts_engine.strip_cjk），
因此传入中文文本也安全，只会朗读其中的英文部分。
"""

from __future__ import annotations

import threading
from typing import List, Optional

from PySide2.QtCore import Qt, QObject, Signal
from PySide2.QtWidgets import QPushButton, QWidget, QLabel, QHBoxLayout

from app.common.tts_engine_for_speaking import (  # 本项目自带、可部署
    KokoroTTS,
    strip_cjk,
    VOICES,
    is_available as _tts_is_available,
    missing_hint as _tts_missing_hint,
)

_TTS_OK = True
_TTS_ERR = ""


# ── 共享语音播放器 ────────────────────────────────────────────────────────────

class Speaker(QObject):
    """进程内唯一的语音播放器（避免多处并发朗读互相干扰）。"""

    state_changed = Signal(str)  # "playing" / "idle"
    info = Signal(str)

    _instance: Optional["Speaker"] = None

    def __init__(self) -> None:
        super().__init__()
        from app.common.tts_engine_for_speaking import ensure_torch

        ensure_torch()
        self._engine = KokoroTTS.instance() if _TTS_OK else None
        self._job = 0
        self._job_lock = threading.Lock()

    @classmethod
    def instance(cls) -> "Speaker":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @property
    def available(self) -> bool:
        return self._engine is not None and _tts_is_available()

    def hint(self) -> str:
        if self._engine is None:
            return "TTS 不可用：" + _TTS_ERR
        return _tts_missing_hint()

    def ensure_ready(self, timeout: float = 120) -> bool:
        if self._engine is None:
            return False
        if self._engine.is_ready():
            return True
        self._engine.ensure_loaded()
        return self._engine.wait_ready(timeout)

    def _when_ready(self, job) -> None:
        """界面线程先加载 torch，再在后台等模型，避免子线程首次 import 触发 1114。"""
        from app.common.tts_engine_for_speaking import ensure_torch

        if not ensure_torch():
            self.info.emit(self.hint() or "语音模型不可用")
            self.state_changed.emit("failed")
            self.state_changed.emit("idle")
            return
        if self._engine is None or not self.available:
            self.info.emit(self.hint() or "语音模型不可用")
            self.state_changed.emit("failed")
            self.state_changed.emit("idle")
            return
        eng = self._engine
        with self._job_lock:
            self._job += 1
            token = self._job

        def _wait() -> None:
            if token != self._job:
                return
            if not eng.is_ready():
                self.info.emit("正在加载语音模型…")
                eng.ensure_loaded()
                if token != self._job:
                    return
                if not eng.wait_ready(120) or not eng.is_ready():
                    if token != self._job:
                        return
                    self.info.emit(eng.init_error or "语音模型没有加载成功")
                    self.state_changed.emit("failed")
                    self.state_changed.emit("idle")
                    return
            if token != self._job:
                return
            self.state_changed.emit("playing")
            try:
                job(eng, token)
            finally:
                if token == self._job:
                    self.state_changed.emit("idle")

        threading.Thread(target=_wait, daemon=True).start()

    def play(self, text: str) -> None:
        """朗读单段文本（英文为主，自动剥除中文）。"""
        self.play_sequence([text] if str(text or "").strip() else [],
                           empty_hint="这段没有读出声音")

    def play_group(self, texts: List[str]) -> None:
        """依次朗读一组例句，句与句之间连续播出。"""
        self.play_sequence(texts, empty_hint="这组例句没有读出声音")

    def play_sequence(self, texts: List[str], on_index=None, on_done=None,
                      empty_hint: str = "这段没有读出声音") -> None:
        """按顺序连续朗读多段文本。后面的段在前面还在读时先合成。"""
        items = [str(t).strip() for t in (texts or []) if str(t).strip()]
        if not items:
            return

        def _job(eng, token: int) -> None:
            engine_token = eng.stop()
            if token != self._job:
                return

            def _idx(i: int) -> None:
                if token != self._job or on_index is None:
                    return
                try:
                    on_index(i)
                except Exception:
                    pass

            result = eng.stream_texts(items, on_index=_idx, token=engine_token)
            if token != self._job:
                return
            if result in ("empty", "error"):
                self.info.emit(empty_hint)
            if on_done is not None:
                try:
                    on_done()
                except Exception:
                    pass

        self._when_ready(_job)

    def stop(self) -> None:
        with self._job_lock:
            self._job += 1
        if self._engine is not None:
            self._engine.stop()
        self.state_changed.emit("idle")


# ── 控件 ──────────────────────────────────────────────────────────────────────

_SPEAKER_QSS = (
    "QPushButton { background:transparent; border:none; color:#93c5fd; font-size:15px; }"
    "QPushButton:hover { color:#fbbf24; }"
    "QPushButton:disabled { color:#475569; }"
)

_GROUP_BTN_QSS = (
    "QPushButton { background:#0f172a; color:#cbd5e1; border:1px solid #334155;"
    " border-radius:6px; font-size:13px; padding:4px 10px; }"
    "QPushButton:hover { border-color:#3b82f6; color:#e2e8f0; }"
)


class TTSSpeakerButton(QPushButton):
    """单句的小喇叭按钮：点击朗读该句英文。"""

    def __init__(self, text: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__("🔊", parent)
        self._speak_text = text or ""
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(30, 30)
        self.setStyleSheet(_SPEAKER_QSS)
        self._refresh_availability()
        self.clicked.connect(self._on_click)
        spk = Speaker.instance()
        spk.info.connect(self._on_speaker_info)

    def set_speak_text(self, text: str) -> None:
        self._speak_text = text or ""

    def _refresh_availability(self) -> None:
        spk = Speaker.instance()
        if spk.available:
            self.setEnabled(True)
            self.setToolTip("朗读")
        else:
            self.setEnabled(False)
            self.setToolTip(spk.hint() or "TTS 不可用")

    def _on_speaker_info(self, msg: str) -> None:
        if msg:
            self.setToolTip(msg)

    def _on_click(self) -> None:
        spk = Speaker.instance()
        if not spk.available:
            self.setToolTip(spk.hint() or "TTS 不可用")
            return
        spk.play(self._speak_text)


class TTSExampleGroup(QWidget):
    """「例句」标题同行右侧：小喇叭 + 「播放全部」。"""

    def __init__(self, title: str = "例句", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._texts: List[str] = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        self._title = QLabel(title)
        self._title.setStyleSheet("font-size:18px; font-weight:700; color:#93C5FD;")
        lay.addWidget(self._title, 0)

        lay.addStretch(1)

        self._grp_btn = QPushButton("🔊")
        self._grp_btn.setFixedSize(30, 30)
        self._grp_btn.setCursor(Qt.PointingHandCursor)
        self._grp_btn.setStyleSheet(_SPEAKER_QSS)
        self._grp_btn.setToolTip("朗读本组例句")
        self._grp_btn.clicked.connect(lambda: Speaker.instance().play_group(self._texts))
        lay.addWidget(self._grp_btn, 0)

        self._all_btn = QPushButton("播放全部")
        self._all_btn.setCursor(Qt.PointingHandCursor)
        self._all_btn.setStyleSheet(_GROUP_BTN_QSS)
        self._all_btn.clicked.connect(lambda: Speaker.instance().play_group(self._texts))
        lay.addWidget(self._all_btn, 0)

    def set_title(self, title: str) -> None:
        self._title.setText(title)

    def set_texts(self, texts: List[str]) -> None:
        self._texts = [str(t).strip() for t in (texts or []) if str(t).strip()]


__all__ = [
    "Speaker",
    "TTSSpeakerButton",
    "TTSExampleGroup",
    "VOICES",
    "strip_cjk",
]
