"""右侧栏数字人：当前管家形象的肖像、音色、情绪与工具动作。加载放在平台显示之后。

形象数据来自个人系统（personal.json 的 personas），这里只读和改当前形象。
"""

from __future__ import annotations

import json
import math
import os
from typing import Any, Dict, List, Optional

from PySide2.QtCore import QPointF, QRectF, Qt, QThread, QTimer, Signal
from PySide2.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide2.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.apps.budget.workers import run_worker
from app.apps.personal.workers import PersonalLoadThread, PersonalMutateThread
from app.common.data_paths import app_data_path
from app.common.personal_client import personal_store, save_personal
from app.common.typography import FONT_BODY, FONT_XS, button_css, font, label_css

_EMOTION_TEXT = {
    "calm": "端庄注视",
    "warm": "温和地看着你",
    "serious": "严肃专注",
    "lively": "神采奕奕",
}
_EMOTION_RING = {
    "calm": "#334155",
    "warm": "#F59E0B",
    "serious": "#64748B",
    "lively": "#22C55E",
    "pleased": "#F472B6",
    "thinking": "#60A5FA",
    "tool": "#A78BFA",
    "speaking": "#38BDF8",
}
_PLEASED_HINTS = ("已完成", "完成了", "好的", "搞定", "已记下", "已建好", "已更新")


def portrait_path_for(data_dir: str, persona_id: str) -> str:
    return app_data_path(data_dir, "personal", "portraits", f"{persona_id}.png")


def _migrate_legacy(data_dir: str, data: Dict[str, Any]) -> None:
    """第一版数字人只有 digital_human/profile.json；没有形象时据此建第一个管家。"""
    store = personal_store()
    if data.get("personas"):
        return
    legacy: Dict[str, Any] = {}
    profile_path = app_data_path(data_dir, "digital_human", "profile.json")
    try:
        if os.path.isfile(profile_path):
            with open(profile_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            legacy = raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        legacy = {}
    portrait = str(legacy.get("portrait") or "")
    if not portrait:
        candidate = app_data_path(data_dir, "digital_human", "portrait.png")
        portrait = candidate if os.path.isfile(candidate) else ""
    store.upsert_persona(
        data,
        {
            "name": "管家",
            "role_id": store.DEFAULT_ROLE_ID,
            "voice": str(legacy.get("voice") or store.VOICES[0][0]),
            "portrait": portrait,
            "duties": "日常事务、任务与计划",
        },
    )
    save_personal(data_dir, data)


def _read_active(data_dir: str, data: Dict[str, Any]) -> Dict[str, Any]:
    _migrate_legacy(data_dir, data)
    persona = personal_store().active_persona(data) or {}
    blob = b""
    path = str(persona.get("portrait") or "")
    if path and os.path.isfile(path):
        try:
            with open(path, "rb") as f:
                blob = f.read()
        except OSError:
            blob = b""
    return {"persona": dict(persona), "blob": blob}


class _VoiceSynthThread(QThread):
    ready = Signal(str)
    failed = Signal(str)

    def __init__(self, text: str, voice: str, out_path: str) -> None:
        super().__init__()
        self._text = text
        self._voice = voice
        self._out = out_path

    def run(self) -> None:
        try:
            import asyncio
            import edge_tts
        except ImportError:
            self.failed.emit("未安装 edge-tts，人物可以看，这句话暂不能出声。")
            return
        try:
            async def _save() -> None:
                comm = edge_tts.Communicate(self._text[:400], self._voice or "zh-CN-XiaoxiaoNeural")
                await comm.save(self._out)

            asyncio.run(_save())
            self.ready.emit(self._out)
        except Exception as exc:  # noqa: BLE001 — 语音引擎失败要回到界面
            self.failed.emit(str(exc) or "语音合成失败")


def _mouth_frames(pix: Optional[QPixmap], steps: int = 8) -> List[QPixmap]:
    """把照片下半张脸纵向拉开，做成由闭到张的口型帧。"""
    if pix is None or pix.isNull():
        return []
    image = pix.toImage().convertToFormat(QImage.Format_ARGB32)
    if image.width() > 420:
        image = image.scaledToWidth(420, Qt.SmoothTransformation)
    width, height = image.width(), image.height()
    if width < 16 or height < 16:
        return []
    y0 = int(height * 0.56)
    y1 = min(height - 1, int(height * 0.78))
    x0 = int(width * 0.36)
    x1 = int(width * 0.64)
    band = max(8, y1 - y0)
    frames: List[QPixmap] = []
    for level in range(steps):
        out = image.copy()
        shift = int(level * band / 10)
        if shift:
            span = max(1, y1 + shift - y0)
            for y in range(y0, min(height, y0 + span)):
                src_y = y0 + int((y - y0) / span * (y1 - y0))
                src_y = min(y1, max(y0, src_y))
                for x in range(x0, x1):
                    out.setPixel(x, y, image.pixel(x, src_y))
        frames.append(QPixmap.fromImage(out))
    return frames


class PortraitStage(QWidget):
    """端庄注视的动态肖像。有照片就用照片，否则画一张默认的脸。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("PortraitStage")
        self.setMinimumHeight(220)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._pix: Optional[QPixmap] = None
        self._dh_frames: List[QPixmap] = []
        self._video_frames: List[QPixmap] = []
        self._level = 0
        self._curve: List[int] = []
        self._curve_i = 0
        self._phase = 0.0
        self._blink = 0
        self._mouth = 0.0
        self._book = 0.0
        self._speaking = False
        self._sequence = False
        self._seq_tick = 0
        self._base_emotion = "calm"
        self._emotion = "calm"
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(50)

    def set_image_bytes(self, blob: bytes) -> None:
        pix = QPixmap()
        self._pix = pix if blob and pix.loadFromData(blob) else None
        self._video_frames = []
        self._dh_frames = _mouth_frames(self._pix)
        self._level = 0
        self._curve = []
        self.update()

    def set_video_frames(self, frames: List[QPixmap]) -> None:
        self._video_frames = [f for f in frames if f is not None and not f.isNull()]
        self._level = 0
        self._curve = []
        self.update()

    def frame_count(self) -> int:
        frames = self._active_frames()
        return len(frames) if len(frames) >= 2 else 8

    def play_curve(self, levels: List[int]) -> None:
        self._sequence = False
        self._curve = [int(n) for n in levels]
        self._curve_i = 0
        if self._curve:
            self._level = self._curve[0]
        self.update()

    def play_sequence(self, frames: List[QPixmap]) -> None:
        self.set_video_frames(frames)
        self._sequence = len(self._video_frames) >= 2
        self._level = 0
        self._seq_tick = 0
        self.update()

    def clear_sequence(self) -> None:
        self._sequence = False
        self._video_frames = []
        self._level = 0
        self.update()

    def _active_frames(self) -> List[QPixmap]:
        return self._video_frames or self._dh_frames

    def set_base_emotion(self, name: str) -> None:
        self._base_emotion = name if name in _EMOTION_TEXT else "calm"
        self._emotion = self._base_emotion
        self.update()

    def set_emotion(self, name: str) -> None:
        self._emotion = name or self._base_emotion
        self.update()

    def restore(self) -> None:
        self.set_emotion(self._base_emotion)

    def is_speaking(self) -> bool:
        return self._speaking

    def set_speaking(self, speaking: bool) -> None:
        self._speaking = bool(speaking)
        if speaking:
            self._emotion = "speaking"
        elif self._emotion == "speaking":
            self._emotion = self._base_emotion
        self.update()

    def play_book(self) -> None:
        self._book = 1.0
        self._emotion = "tool"
        self.update()

    def _tick(self) -> None:
        self._phase += 0.12
        self._blink = (self._blink + 1) % 92
        if self._sequence and self._speaking and self._video_frames:
            self._seq_tick += 1
            if self._seq_tick >= 3 and self._level < len(self._video_frames) - 1:
                self._seq_tick = 0
                self._level += 1
        elif self._curve and self._speaking:
            self._level = self._curve[min(self._curve_i, len(self._curve) - 1)]
            self._curve_i += 1
            self._mouth = self._level / 7
        elif self._speaking:
            self._mouth = abs(math.sin(self._phase * 3.2))
        else:
            self._mouth = 0.08
            self._level = 0
        if self._book > 0:
            self._book = max(0.0, self._book - 0.035)
            if self._book <= 0 and self._emotion == "tool":
                self._emotion = "speaking" if self._speaking else self._base_emotion
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(8, 8, -8, -8)
        path = QPainterPath()
        path.addRoundedRect(rect, 16, 16)
        painter.fillPath(path, QColor("#0F172A"))
        breath = 1.0 + math.sin(self._phase) * 0.012
        side = min(rect.width(), rect.height()) * 0.72 * breath
        cx = rect.center().x()
        cy = rect.center().y() - 6
        face = QRectF(cx - side / 2, cy - side / 2, side, side)
        clip = QPainterPath()
        clip.addEllipse(face)
        painter.setClipPath(clip)
        shown = self._frame_for_level()
        if shown is None and self._pix is not None and not self._pix.isNull():
            shown = self._pix
        if shown is not None and not shown.isNull():
            scaled = shown.scaled(
                int(face.width()),
                int(face.height()),
                Qt.KeepAspectRatioByExpanding,
                Qt.SmoothTransformation,
            )
            painter.drawPixmap(int(face.left()), int(face.top()), scaled)
        else:
            painter.fillPath(clip, QColor("#1E293B"))
            painter.setClipping(False)
            self._paint_default_face(painter, face)
            painter.setClipPath(clip)
        blink_on = 4 <= (self._blink % 92) <= 8
        if blink_on:
            painter.fillRect(QRectF(face.left(), face.top(), face.width(), face.height() * 0.46), QColor(15, 23, 42, 90))
        painter.setClipping(False)
        ring = QColor(_EMOTION_RING.get(self._emotion, "#334155"))
        ring.setAlpha(150 + int(60 * abs(math.sin(self._phase * 0.5))))
        painter.setPen(QPen(ring, 3))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(face.adjusted(-4, -4, 4, 4))
        if not self._active_frames():
            self._paint_mouth(painter, face)
        if self._book > 0:
            self._paint_book(painter, rect)
        painter.end()

    def _paint_default_face(self, painter: QPainter, face: QRectF) -> None:
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#F3D5C4"))
        painter.drawEllipse(face)
        eye_y = face.top() + face.height() * 0.42
        eye_r = max(4.0, face.width() * 0.035)
        for dx in (-0.16, 0.16):
            painter.setBrush(QColor("#1F2937"))
            painter.drawEllipse(QPointF(face.center().x() + face.width() * dx, eye_y), eye_r, eye_r)
        if self._emotion in ("warm", "pleased", "lively"):
            painter.setBrush(QColor(244, 114, 182, 70))
            for dx in (-0.24, 0.24):
                painter.drawEllipse(
                    QPointF(face.center().x() + face.width() * dx, face.top() + face.height() * 0.58),
                    face.width() * 0.06,
                    face.width() * 0.035,
                )

    def _paint_mouth(self, painter: QPainter, face: QRectF) -> None:
        open_h = 4 + self._mouth * face.height() * 0.08
        mouth = QRectF(
            face.center().x() - face.width() * 0.08,
            face.top() + face.height() * 0.68,
            face.width() * 0.16,
            open_h,
        )
        color = "#9F1239" if self._emotion in ("pleased", "warm", "lively") else "#7F1D1D"
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(mouth, 4, 4)

    def _frame_for_level(self) -> Optional[QPixmap]:
        frames = self._active_frames()
        if not frames:
            return None
        index = max(0, min(len(frames) - 1, int(self._level)))
        return frames[index]

    def _paint_book(self, painter: QPainter, rect: QRectF) -> None:
        turn = self._book
        origin = QPointF(rect.right() - 36, rect.bottom() - 28)
        painter.setPen(Qt.NoPen)
        for i, shade in enumerate(("#E2E8F0", "#CBD5E1", "#94A3B8")):
            page = QRectF(origin.x() - 28 + i * 4, origin.y() - 36 - turn * 18 * (i + 1), 26, 34)
            painter.setBrush(QColor(shade))
            painter.drawRoundedRect(page, 2, 2)


class DigitalHumanStage(QWidget):
    personaChanged = Signal(object)

    def __init__(self, data_dir: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("DigitalHumanRoot")
        self.setStyleSheet("#DigitalHumanRoot { background: transparent; }")
        self._data_dir = data_dir
        self._workers: list = []
        self._player = None
        self._persona: Dict[str, Any] = {}
        self._avatar_ready = False
        self._avatar_polling = False
        self._dh_client = None
        self._avatar_poll = QTimer(self)
        self._avatar_poll.setInterval(2000)
        self._avatar_poll.timeout.connect(self._poll_avatar)
        self._speech_path = app_data_path(data_dir, "digital_human", "speech.mp3")
        self._build()

    def persona(self) -> Dict[str, Any]:
        return dict(self._persona)

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)
        self._stage = PortraitStage()
        root.addWidget(self._stage, 1)
        self._emotion = QLabel("端庄注视")
        self._emotion.setFont(font(FONT_BODY))
        self._emotion.setStyleSheet(label_css(FONT_BODY, "#E2E8F0"))
        root.addWidget(self._emotion)
        self._status = QLabel("人物尚未加载")
        self._status.setWordWrap(True)
        self._status.setFont(font(FONT_XS))
        self._status.setStyleSheet(label_css(FONT_XS, "#94A3B8"))
        root.addWidget(self._status)
        row = QHBoxLayout()
        row.setSpacing(8)
        self._voice = QComboBox()
        self._voice.setFont(font(FONT_BODY))
        self._voice.setFixedHeight(36)
        for voice_id, label in personal_store().VOICES:
            self._voice.addItem(label, voice_id)
        self._voice.currentIndexChanged.connect(self._save_voice)
        row.addWidget(self._voice, 1)
        pic = QPushButton("放入照片")
        pic.setFont(font(FONT_BODY))
        pic.setFixedHeight(36)
        pic.setStyleSheet(button_css(FONT_BODY, "#E2E8F0", bg="#1E293B", border="1px solid #334155"))
        pic.clicked.connect(self._pick_image)
        row.addWidget(pic)
        audio = QPushButton("按音频动")
        audio.setFont(font(FONT_BODY))
        audio.setFixedHeight(36)
        audio.setStyleSheet(button_css(FONT_BODY, "#E2E8F0", bg="#1E293B", border="1px solid #334155"))
        audio.clicked.connect(self._pick_audio)
        row.addWidget(audio)
        root.addLayout(row)
        video = QPushButton("上传视频生成形象")
        video.setFont(font(FONT_BODY))
        video.setFixedHeight(36)
        video.setStyleSheet(button_css(FONT_BODY, "#E2E8F0", bg="#1E293B", border="1px solid #334155"))
        video.clicked.connect(self._pick_video)
        root.addWidget(video)

    def start_async_load(self) -> None:
        if not self._persona:
            self._status.setText("人物加载中。平台可以先用，加载完再看这张脸。")
        data_dir = self._data_dir
        worker = PersonalLoadThread(data_dir, lambda data: _read_active(data_dir, data))
        worker.loaded.connect(self._on_loaded)
        worker.failed.connect(self._status.setText)
        run_worker(self._workers, worker)

    reload_persona = start_async_load

    def _on_loaded(self, _data: object, extra: object) -> None:
        payload = extra if isinstance(extra, dict) else {}
        persona = payload.get("persona") if isinstance(payload.get("persona"), dict) else {}
        blob = payload.get("blob") or b""
        self._persona = dict(persona)
        idx = self._voice.findData(str(persona.get("voice") or ""))
        if idx >= 0:
            self._voice.blockSignals(True)
            self._voice.setCurrentIndex(idx)
            self._voice.blockSignals(False)
        self._stage.set_image_bytes(bytes(blob) if isinstance(blob, (bytes, bytearray)) else b"")
        emotion = str(persona.get("emotion") or "calm")
        self._stage.set_base_emotion(emotion)
        self._emotion.setText(f"{persona.get('name') or '管家'} · {_EMOTION_TEXT.get(emotion, '端庄注视')}")
        if blob:
            self._status.setText(self._engine_status("已按这张照片准备口型。说话时嘴跟着声音开合。"))
        else:
            self._status.setText("还没有形象。上传一段正脸视频，生成后显示在这里。")
        self.personaChanged.emit(dict(self._persona))
        self._refresh_avatar()

    def notify_tool(self, line: str) -> None:
        text = str(line or "")
        if "mcp_" not in text and "工具" not in text:
            if "分析" in text or "思考" in text:
                self._stage.set_emotion("thinking")
                self._emotion.setText("在想")
            return
        self._stage.play_book()
        self._emotion.setText("在翻资料")
        QTimer.singleShot(1600, self._restore_calm)

    def speak(self, text: str) -> None:
        raw = " ".join(str(text or "").split())
        if not raw:
            return
        if any(h in raw for h in _PLEASED_HINTS):
            self._stage.set_emotion("pleased")
        self._stage.set_speaking(True)
        self._emotion.setText("在说")
        os.makedirs(os.path.dirname(self._speech_path), exist_ok=True)
        voice = str(self._voice.currentData() or "zh-CN-XiaoxiaoNeural")
        worker = _VoiceSynthThread(raw, voice, self._speech_path)
        worker.ready.connect(self._after_voice)
        worker.failed.connect(self._on_voice_failed)
        run_worker(self._workers, worker)

    def _after_voice(self, path: str) -> None:
        if not self._avatar_ready:
            self._play_file(path)
            return
        self._status.setText("正在用数字人形象合成口型。")
        pid = str(self._persona.get("id") or "")
        from app.apps.personal.workers import CallThread

        client = self._client()

        def work() -> List[bytes]:
            result = client.render_speech(pid, path)
            count = int(result.get("frame_count") or 0)
            return [client.frame(pid, index) for index in range(count)]

        worker = CallThread(work)

        def done(blobs: object) -> None:
            frames: List[QPixmap] = []
            for blob in blobs if isinstance(blobs, list) else []:
                pix = QPixmap()
                if isinstance(blob, (bytes, bytearray)) and pix.loadFromData(bytes(blob)):
                    frames.append(pix)
            if len(frames) >= 2:
                self._stage.play_sequence(frames)
                self._play_file(path, keep_sequence=True)
                self._status.setText("正在说。")
                return
            self._status.setText("口型画面不够，先按声音动。")
            self._play_file(path)

        worker.done.connect(done)
        worker.failed.connect(lambda message: (self._status.setText(str(message)), self._play_file(path)))
        run_worker(self._workers, worker)

    def _base_label(self) -> str:
        emotion = str(self._persona.get("emotion") or "calm")
        return f"{self._persona.get('name') or '管家'} · {_EMOTION_TEXT.get(emotion, '端庄注视')}"

    def _restore_calm(self) -> None:
        if self._stage.is_speaking():
            return
        self._stage.restore()
        self._emotion.setText(self._base_label())

    def _on_voice_failed(self, message: str) -> None:
        self._stage.set_speaking(False)
        self._stage.restore()
        self._emotion.setText(self._base_label())
        self._status.setText(message)

    def _play_file(self, path: str, keep_sequence: bool = False) -> None:
        try:
            from PySide2.QtCore import QUrl
            from PySide2.QtMultimedia import QMediaContent, QMediaPlayer
        except ImportError:
            self._stage.set_speaking(False)
            self._status.setText("当前环境没有播放器，嘴型已动过，声音没放出来。")
            return
        if self._player is None:
            self._player = QMediaPlayer(self)
            self._player.stateChanged.connect(self._on_player_state)
        if not keep_sequence:
            self._drive_mouth(path)
        self._player.setMedia(QMediaContent(QUrl.fromLocalFile(path)))
        self._player.play()
        self._stage.set_speaking(True)

    def _on_player_state(self, state: int) -> None:
        try:
            from PySide2.QtMultimedia import QMediaPlayer
        except ImportError:
            return
        if state == QMediaPlayer.StoppedState:
            self._stage.clear_sequence()
            self._stage.set_speaking(False)
            self._stage.restore()
            self._emotion.setText(self._base_label())

    def _engine_status(self, text: str) -> str:
        from app.common import shared_modules

        dh = shared_modules.load("dh_live")
        linked = dh.attach_checkpoint()
        if dh.official_ready():
            if dh.sample_assets():
                return text + " 已接上 DH_live，可以用参考视频合成。"
            return text + " 已接上 DH_live 和权重。形象包还没生成，选一段正脸视频后再合成。"
        if linked.get("error"):
            return text + " " + str(linked["error"])
        return text

    def _drive_mouth(self, path: str) -> None:
        from app.common import shared_modules

        dh = shared_modules.load("dh_live")
        levels = dh.to_levels(dh.envelope(path), self._stage.frame_count())
        if not levels and self._stage.frame_count() > 1:
            count = self._stage.frame_count()
            levels = [int(abs(math.sin(i / 3.0)) * (count - 1)) for i in range(48)]
        self._stage.play_curve(levels)

    def _client(self):
        if self._dh_client is None:
            from app.common.digital_human_client import DigitalHumanClient

            self._dh_client = DigitalHumanClient()
        return self._dh_client

    def _refresh_avatar(self) -> None:
        pid = str(self._persona.get("id") or "")
        if not pid:
            return
        from app.apps.personal.workers import CallThread

        worker = CallThread(lambda: self._client().status(pid))
        worker.done.connect(self._apply_avatar_status)
        worker.failed.connect(lambda message: self._status.setText(str(message)))
        run_worker(self._workers, worker)

    def _poll_avatar(self) -> None:
        if not self._avatar_polling:
            self._avatar_poll.stop()
            return
        self._refresh_avatar()

    def _apply_avatar_status(self, payload: object) -> None:
        data = payload if isinstance(payload, dict) else {}
        state = str(data.get("status") or "idle")
        step = str(data.get("step") or "")
        error = str(data.get("error") or "")
        self._avatar_ready = bool(data.get("ready"))
        if state in ("queued", "extracting", "packing"):
            self._avatar_polling = True
            if not self._avatar_poll.isActive():
                self._avatar_poll.start()
            self._status.setText(step or "正在生成数字人形象。")
            return
        self._avatar_polling = False
        self._avatar_poll.stop()
        if state == "failed":
            self._status.setText(error or "形象没有生成。")
            return
        if self._avatar_ready and data.get("has_preview"):
            self._load_preview()
            return
        if step:
            self._status.setText(step)

    def _load_preview(self) -> None:
        pid = str(self._persona.get("id") or "")
        if not pid:
            return
        from app.apps.personal.workers import CallThread

        worker = CallThread(lambda: self._client().preview(pid))

        def done(blob: object) -> None:
            if isinstance(blob, (bytes, bytearray)) and blob:
                self._stage.set_image_bytes(bytes(blob))
            self._status.setText("数字人形象已显示在这里。说话时会按这段形象合成口型。")

        worker.done.connect(done)
        worker.failed.connect(lambda message: self._status.setText(str(message)))
        run_worker(self._workers, worker)

    def _pick_video(self) -> None:
        pid = str(self._persona.get("id") or "")
        if not pid:
            self._status.setText("人物还没加载好，稍后再上传视频。")
            return
        path, _ = QFileDialog.getOpenFileName(self, "选择正脸视频", "", "视频 (*.mp4 *.mov *.avi *.mkv)")
        if not path:
            return
        from app.apps.personal.workers import CallThread

        self._status.setText("正在上传视频。")
        self._avatar_polling = True
        worker = CallThread(lambda: self._client().start_avatar(pid, path))
        worker.done.connect(self._apply_avatar_status)
        worker.failed.connect(self._upload_failed)
        run_worker(self._workers, worker)

    def _upload_failed(self, message: str) -> None:
        self._avatar_polling = False
        self._avatar_poll.stop()
        self._status.setText(str(message) or "视频没有传上去")

    def _update_persona(self, fields: Dict[str, Any], message: str) -> None:
        pid = str(self._persona.get("id") or "")
        if not pid:
            self._status.setText("人物还没加载好，稍后再改。")
            return

        def mutate(data: Dict[str, Any]) -> str:
            personal_store().upsert_persona(data, {"id": pid, **fields})
            return message

        worker = PersonalMutateThread(self._data_dir, mutate)
        worker.done.connect(lambda _data, msg: (self._status.setText(msg), self.start_async_load()))
        worker.failed.connect(self._status.setText)
        run_worker(self._workers, worker)

    def _save_voice(self) -> None:
        self._update_persona({"voice": str(self._voice.currentData() or "")}, "音色已换。")

    def _pick_image(self) -> None:
        pid = str(self._persona.get("id") or "")
        if not pid:
            self._status.setText("人物还没加载好，稍后再放照片。")
            return
        path, _ = QFileDialog.getOpenFileName(self, "选择人物照片", "", "图片 (*.png *.jpg *.jpeg *.webp)")
        if not path:
            return
        target = portrait_path_for(self._data_dir, pid)
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(path, "rb") as src:
                blob = src.read()
            with open(target, "wb") as dst:
                dst.write(blob)
        except OSError as exc:
            self._status.setText(f"照片没放进去：{exc}")
            return
        self._stage.set_image_bytes(blob)
        self._update_persona({"portrait": target}, "已按这张照片生成人物。")

    def _pick_audio(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择一段音频", "", "音频 (*.mp3 *.wav)")
        if not path:
            return
        self._status.setText("按这段音频动。")
        self._play_file(path)
