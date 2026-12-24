# -*- coding: utf-8 -*-
"""盲题口语模考：LLM 随机出题 → TTS → 思考 → 录音 → ASR → 可选评分。"""
from __future__ import annotations

import os
import random
import threading
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import QThread, QTimer, Signal
from PySide2.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning.widgets.speaking_practice import think_seconds_for_question
from app.common.data_paths import normalize_media_ref, resolve_data_directory, resolve_media_path
from app.common.recorder import Recorder
from app.common.time_utils import now_iso
from app.common.tts import Speaker
from app.common.typography import FONT_BODY, FONT_EMPH, FONT_XS, label_css

_BTN = (
    "QPushButton { background:#7c3aed; color:#fff; border:none; "
    "border-radius:8px; padding:8px 16px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
    "QPushButton:disabled { background:#475569; color:#94a3b8; }"
)
_BTN_GHOST = (
    "QPushButton { background:#1e293b; color:#e2e8f0; border:1px solid #475569; "
    "border-radius:8px; padding:8px 16px; font-size:" + str(FONT_XS) + "px; }"
    "QPushButton:disabled { background:#334155; color:#64748b; }"
)


def iter_speaking_scene_contexts(ws: Dict[str, Any]) -> List[Dict[str, str]]:
    contexts: List[Dict[str, str]] = []
    speaking = ws.get("speaking") if isinstance(ws.get("speaking"), dict) else {}
    for l1 in speaking.get("collections") or []:
        if not isinstance(l1, dict):
            continue
        l1_title = str(l1.get("title", "") or "Scene").strip()
        l1_body = str(l1.get("body", "") or "").strip()[:300]
        children = l1.get("children") or []
        if children:
            for l2 in children:
                if not isinstance(l2, dict):
                    continue
                contexts.append({
                    "l1": l1_title,
                    "l2": str(l2.get("title", "") or l1_title).strip(),
                    "hint": (str(l2.get("body", "") or "") + " " + l1_body).strip()[:500],
                })
        else:
            contexts.append({"l1": l1_title, "l2": l1_title, "hint": l1_body})
    if not contexts:
        contexts.append({"l1": "General", "l2": "Daily life", "hint": ""})
    return contexts


class _GenQuestionThread(QThread):
    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(
        self,
        q_type: str,
        l1: str,
        l2: str,
        hint: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._q_type = q_type
        self._l1 = l1
        self._l2 = l2
        self._hint = hint

    def run(self) -> None:
        from app.apps.english_learning.ai_analyzer import safe_generate_blind_speaking_question

        res = safe_generate_blind_speaking_question(
            self._q_type, self._l1, self._l2, self._hint,
        )
        if res.get("error"):
            self.failed.emit(str(res["error"]))
        else:
            self.finished_ok.emit(res)


class _GradeThread(QThread):
    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(self, transcript: str, topic: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._transcript = transcript
        self._topic = topic

    def run(self) -> None:
        from app.apps.english_learning.ai_analyzer import safe_evaluate_speaking

        res = safe_evaluate_speaking(self._transcript, self._topic)
        if res.get("error"):
            self.failed.emit(str(res["error"]))
        else:
            self.finished_ok.emit(res)


class BlindTestDialog(QDialog):
    _asr_done = Signal(object, str)

    def __init__(
        self,
        ws: Dict[str, Any],
        on_save: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._ws = ws
        self._on_save = on_save
        self.setWindowTitle("盲题口语模考")
        self.resize(760, 560)

        self._contexts = iter_speaking_scene_contexts(ws)
        self._total = 1
        self._idx = 0
        self._rounds: List[Dict[str, Any]] = []
        self._current_q: Optional[Dict[str, Any]] = None
        self._phase = "setup"  # setup / generating / asking / thinking / answering / done
        self._rec_start = 0.0
        self._rec_path = ""
        self._gen_thread: Optional[_GenQuestionThread] = None
        self._grade_thread: Optional[_GradeThread] = None
        self._tts_on_finished: Optional[Callable[[], None]] = None
        self._think_left = 0
        self._data_dir = resolve_data_directory()

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        title = QLabel("盲题测试 · 口语教官随机出题")
        title.setStyleSheet(label_css(FONT_EMPH, "#f8fafc", weight=800))
        root.addWidget(title)

        setup = QHBoxLayout()
        setup.addWidget(QLabel("本次题数："))
        self._count_spin = QSpinBox()
        self._count_spin.setMinimum(1)
        self._count_spin.setMaximum(5)
        self._count_spin.setValue(3)
        setup.addWidget(self._count_spin)
        setup.addStretch(1)
        root.addLayout(setup)

        self._status = QLabel("设置题数后点击「开始模考」。")
        self._status.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        self._status.setWordWrap(True)
        root.addWidget(self._status)

        self._question = QTextEdit()
        self._question.setReadOnly(True)
        self._question.setPlaceholderText("（题目将显示在这里）")
        self._question.setStyleSheet(
            "QTextEdit { background:#0f172a; color:#e2e8f0; border:none; "
            "padding:10px; font-size:" + str(FONT_BODY) + "px; }"
        )
        root.addWidget(self._question, 1)

        self._grade = QTextEdit()
        self._grade.setReadOnly(True)
        self._grade.setPlaceholderText("（录音转写与 AI 评分将显示在这里）")
        self._grade.setMaximumHeight(120)
        self._grade.setStyleSheet(
            "QTextEdit { background:#0b1220; color:#cbd5e1; border:none; "
            "padding:8px; font-size:" + str(FONT_XS) + "px; }"
        )
        root.addWidget(self._grade)

        row = QHBoxLayout()
        self._start_btn = QPushButton("开始模考")
        self._start_btn.setStyleSheet(_BTN)
        self._start_btn.clicked.connect(self._on_start)
        row.addWidget(self._start_btn)

        self._end_rec_btn = QPushButton("结束录音")
        self._end_rec_btn.setStyleSheet(_BTN_GHOST)
        self._end_rec_btn.setEnabled(False)
        self._end_rec_btn.clicked.connect(self._on_end_rec)
        row.addWidget(self._end_rec_btn)
        row.addStretch(1)

        self._timer = QLabel("00:00")
        self._timer.setStyleSheet(label_css(FONT_XS, "#f8fafc", weight=800))
        row.addWidget(self._timer)
        root.addLayout(row)

        Speaker.instance().state_changed.connect(self._on_speaker_state)
        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._on_tick)
        self._think_timer = QTimer(self)
        self._think_timer.setInterval(1000)
        self._think_timer.timeout.connect(self._think_tick)
        self._asr_done.connect(self._apply_asr)

    def _on_start(self) -> None:
        if self._phase == "done":
            self.accept()
            return
        self._total = int(self._count_spin.value())
        self._idx = 0
        self._rounds = []
        self._count_spin.setEnabled(False)
        self._start_btn.setEnabled(False)
        self._next_round()

    def _next_round(self) -> None:
        if self._idx >= self._total:
            self._finish_exam()
            return
        ctx = random.choice(self._contexts)
        q_type = random.choice(list(elm.SPOKEN_QUESTION_TYPES))
        self._phase = "generating"
        self._status.setText(
            f"第 {self._idx + 1}/{self._total} 题 · 正在生成题目（{elm.SPOKEN_QUESTION_TYPES[q_type]}）…"
        )
        self._question.clear()
        self._grade.clear()
        self._gen_thread = _GenQuestionThread(
            q_type, ctx["l1"], ctx["l2"], ctx.get("hint", ""), self,
        )
        self._gen_thread.finished_ok.connect(self._on_question_ready)
        self._gen_thread.failed.connect(self._on_question_failed)
        self._gen_thread.start()

    def _on_question_failed(self, msg: str) -> None:
        self._phase = "setup"
        self._count_spin.setEnabled(True)
        self._start_btn.setEnabled(True)
        QMessageBox.warning(self, "盲题生成失败", msg)

    def _on_question_ready(self, q: Dict[str, Any]) -> None:
        self._current_q = dict(q)
        self._phase = "asking"
        text = str(q.get("question", "") or "")
        follow = str(q.get("follow_up", "") or "").strip()
        display = text
        if follow:
            display = f"{follow}\n\n{text}"
        hints = q.get("hints") or []
        if hints:
            display += "\n\n" + "\n".join(str(h) for h in hints)
        self._question.setPlainText(display)
        self._status.setText(
            f"第 {self._idx + 1}/{self._total} 题 · "
            f"{q.get('scene_l1', '')} / {q.get('scene_l2', '')} · 考官念题…"
        )
        tts_text = text
        if follow:
            tts_text = follow + ". " + text
        self._say(tts_text, self._after_ask)

    def _after_ask(self) -> None:
        q = self._current_q or {}
        secs = think_seconds_for_question(q)
        self._phase = "thinking"
        self._think_left = secs
        self._status.setText(f"思考中（{secs}s）…")
        self._set_time(secs)
        self._think_timer.start()

    def _think_tick(self) -> None:
        self._think_left -= 1
        self._set_time(max(0, self._think_left))
        if self._think_left <= 0:
            self._think_timer.stop()
            self._begin_recording()

    def _begin_recording(self) -> None:
        rec = Recorder.instance()
        if not rec.available:
            QMessageBox.warning(
                self, "录音",
                "当前环境未安装 sounddevice，无法录音。",
            )
            self._skip_round("录音不可用")
            return
        self._rec_path = self._blind_rec_path()
        if not rec.start():
            QMessageBox.warning(self, "录音", "无法启动麦克风。")
            self._skip_round("麦克风不可用")
            return
        self._phase = "answering"
        self._rec_start = datetime.now().timestamp()
        self._end_rec_btn.setEnabled(True)
        self._status.setText("请开始回答（完成后点击「结束录音」）")
        self._set_time(0)
        self._tick.start()

    def _on_end_rec(self) -> None:
        if self._phase != "answering":
            return
        self._end_rec_btn.setEnabled(False)
        self._tick.stop()
        out = Recorder.instance().stop(self._rec_path)
        elapsed = int(datetime.now().timestamp() - self._rec_start)
        rel = ""
        if out and os.path.isfile(out):
            rel = normalize_media_ref(out, self._data_dir)
        round_rec: Dict[str, Any] = {
            "q_type": str((self._current_q or {}).get("q_type", "")),
            "scene_l1": str((self._current_q or {}).get("scene_l1", "")),
            "scene_l2": str((self._current_q or {}).get("scene_l2", "")),
            "question": str((self._current_q or {}).get("question", "")),
            "recording_path": rel,
            "duration": elapsed,
            "transcript": "",
            "grade": None,
        }
        self._rounds.append(round_rec)
        self._idx += 1
        if rel:
            self._queue_asr(round_rec)
        else:
            self._grade.setPlainText("（未保存录音）")
        QTimer.singleShot(400, self._next_round)

    def _skip_round(self, reason: str) -> None:
        self._rounds.append({
            "q_type": str((self._current_q or {}).get("q_type", "")),
            "scene_l1": str((self._current_q or {}).get("scene_l1", "")),
            "scene_l2": str((self._current_q or {}).get("scene_l2", "")),
            "question": str((self._current_q or {}).get("question", "")),
            "recording_path": "",
            "duration": 0,
            "transcript": "",
            "grade": None,
            "skip_reason": reason,
        })
        self._idx += 1
        self._next_round()

    def _queue_asr(self, round_rec: Dict[str, Any]) -> None:
        def _job() -> None:
            from app.common.asr import transcribe_wav

            wav = resolve_media_path(str(round_rec.get("recording_path", "")))
            if not wav or not os.path.isfile(wav):
                round_rec["asr_error"] = "录音文件不存在"
                self._asr_done.emit(round_rec, "")
                return
            result = transcribe_wav(wav)
            text = str(result.get("text", "") or "").strip() if result.get("ok") else ""
            round_rec["asr_error"] = "" if text else str(result.get("error") or "转写失败")
            self._asr_done.emit(round_rec, text)

        threading.Thread(target=_job, daemon=True).start()

    def _apply_asr(self, round_rec: Dict[str, Any], text: str) -> None:
        if not isinstance(round_rec, dict):
            return
        if not text:
            self._grade.setPlainText(str(round_rec.get("asr_error") or "转写失败"))
            return
        round_rec["transcript"] = text
        self._grade.setPlainText(f"转写：{text}\n\n评分中…")
        topic = str(round_rec.get("question", "") or "Speaking")
        self._grade_thread = _GradeThread(text, topic, self)
        self._grade_thread.finished_ok.connect(
            lambda g, rr=round_rec: self._on_grade_ready(rr, g),
        )
        self._grade_thread.failed.connect(
            lambda msg, rr=round_rec, t=text: self._on_grade_failed(rr, t, msg),
        )
        self._grade_thread.start()

    def _on_grade_ready(self, round_rec: Dict[str, Any], grade: Dict[str, Any]) -> None:
        round_rec["grade"] = grade
        from app.apps.english_learning.ai_analyzer import format_speaking_grade_plain

        transcript = str(round_rec.get("transcript", "") or "")
        fb = format_speaking_grade_plain(grade)
        self._grade.setPlainText(f"转写：{transcript}\n\n{fb}")

    def _on_grade_failed(self, round_rec: Dict[str, Any], transcript: str, msg: str) -> None:
        self._grade.setPlainText(f"转写：{transcript}\n\n（评分跳过：{msg}）")

    def _finish_exam(self) -> None:
        self._phase = "done"
        self._status.setText(f"模考结束，共完成 {len(self._rounds)} 题。")
        self._start_btn.setText("关闭")
        self._start_btn.setEnabled(True)
        speaking = elm._ensure_speaking(self._ws)
        speaking.setdefault("exams", []).append({
            "id": elm.new_id("sex"),
            "mode": "blind",
            "rounds": list(self._rounds),
            "at": now_iso(),
        })
        if callable(self._on_save):
            self._on_save()

    def _blind_rec_path(self) -> str:
        d = os.path.join(self._data_dir, "english_learning", "media", "speaking_rec", "blind")
        os.makedirs(d, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        return os.path.join(d, f"rec_{stamp}.wav")

    def _on_tick(self) -> None:
        if self._phase == "answering":
            elapsed = int(datetime.now().timestamp() - self._rec_start)
            self._set_time(elapsed)

    def _set_time(self, secs: int) -> None:
        m, s = divmod(max(0, int(secs)), 60)
        self._timer.setText(f"{m:02d}:{s:02d}")

    def _say(self, text: str, on_finished: Callable[[], None]) -> None:
        self._tts_on_finished = on_finished
        sp = Speaker.instance()
        if not sp.available:
            QTimer.singleShot(50, self._fire_tts_done)
            return
        sp.play(text)

    def _on_speaker_state(self, state: str) -> None:
        if state == "idle":
            self._fire_tts_done()

    def _fire_tts_done(self) -> None:
        cb = self._tts_on_finished
        self._tts_on_finished = None
        if cb:
            cb()

    def closeEvent(self, ev) -> None:  # noqa: N802
        if self._rec_active():
            Recorder.instance().stop("")
        self._tick.stop()
        self._think_timer.stop()
        super().closeEvent(ev)

    def _rec_active(self) -> bool:
        return self._phase == "answering"
