# -*- coding: utf-8 -*-
"""
听用训练（听写 + 造句）会话。

流程（对照需求「四、单词复习策略 · 听用训练」）：
- 逐个单词听写：界面中心仅一个单词输入框，系统依次自动播放单词音频（TTS）。
- 播放结束 → 逗留一定时间（<10 字母 2s，其他 3s）→ 在停留结束的一瞬间自动校验拼写
  （无需用户手动提交）。准确计算音频「开始 / 结束」时间节点：依赖 Speaker.state_changed
  信号（playing→idle）感知本次播放结束，再启动停留计时。
- 拼写正确：标记该词听用完成，下方出现造句输入框，用户输入句子提交（或回车）→ 下一词。
  句子存入本地记录，可在今日计划提交 AI 批改。
- 拼写错误：播放错误提示音，显示正确拼写 + 红色错号，等待用户手动确认（或回车）→
  该词重新推入随机队列（后续还会遇到），停留 1s 后立刻播放下一个单词。
- 支持中途退出：已正确完成的词实时落盘（mark_listenuse_done + add_sentence_log）。

TTS 不可用时不启动（给出提示），避免无音频的无效听写。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
import random
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, QTimer, Signal
from PySide2.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning import theme as el_theme
from app.common.tts import Speaker


class DictationSessionPanel(QWidget):
    """听写 + 造句会话面板（嵌入对话框使用）。"""

    finished = Signal()

    def __init__(
        self,
        ws: Dict[str, Any],
        pool: List[str],
        on_save: Callable[[], None],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._ws = ws
        self._pool = [str(x).strip().lower() for x in (pool or []) if str(x).strip()]
        self._on_save = on_save

        self._queue: List[str] = []
        self._current = ""
        self._phase = "start"  # start / audio / dwell / wrong / sentence / done
        self._await_audio_end = False
        self._done_set: set = set()
        self._sent_count = 0

        spk = Speaker.instance()
        spk.state_changed.connect(self._on_speaker_state)

        self._dwell = QTimer(self)
        self._dwell.setSingleShot(True)
        self._dwell.timeout.connect(self._validate)

        # 音频超时看门狗：若 TTS 引擎异常未回调 idle，强制进入停留计时，避免卡死
        self._watchdog = QTimer(self)
        self._watchdog.setSingleShot(True)
        self._watchdog.timeout.connect(self._audio_timed_out)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)

        self._build_start()
        self._build_card()
        self._build_done()

    # ── 构建三页 ──

    def _build_start(self) -> None:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(28, 24, 28, 24)
        v.setSpacing(14)

        title = QLabel("听用训练")
        title.setStyleSheet(label_css(FONT_PAGE, "#e2e8f0", weight=800))
        v.addWidget(title, 0)

        cap = QLabel(
            "听音写词 + 造句。系统依次朗读单词，听完在下方输入拼写（无需手动提交，"
            "停留结束自动判分）；拼写正确后用该词造句提交。错误词会重新进入队列。"
        )
        cap.setWordWrap(True)
        cap.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
        v.addWidget(cap, 0)

        self._start_note = QLabel("")
        self._start_note.setWordWrap(True)
        self._start_note.setStyleSheet(label_css(FONT_XS, "#fbbf24"))
        v.addWidget(self._start_note, 0)

        v.addStretch(1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        start_btn = QPushButton("开始听写")
        start_btn.setMinimumHeight(42)
        start_btn.setCursor(Qt.PointingHandCursor)
        start_btn.setStyleSheet(el_theme.btn_primary_qss())
        start_btn.clicked.connect(self._on_start)
        btn_row.addWidget(start_btn, 0)
        cancel_btn = QPushButton("取消")
        cancel_btn.setMinimumHeight(42)
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.setStyleSheet(el_theme.btn_ghost_qss())
        cancel_btn.clicked.connect(lambda: self.finished.emit())
        btn_row.addWidget(cancel_btn, 0)
        btn_row.addStretch(1)
        v.addLayout(btn_row, 0)

        self._stack.addWidget(page)

    def _build_card(self) -> None:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(28, 20, 28, 20)
        v.setSpacing(14)

        self._prog = QLabel("")
        self._prog.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        v.addWidget(self._prog, 0)

        hint = QLabel("听音写词：系统朗读单词后，在下方输入拼写（时间到自动判分）。")
        hint.setWordWrap(True)
        hint.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        v.addWidget(hint, 0)

        self._input = QLineEdit()
        self._input.setAlignment(Qt.AlignCenter)
        self._input.setMinimumHeight(50)
        self._input.setStyleSheet(
            "QLineEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:10px; padding:8px 12px; font-size:" + str(FONT_H2) + "px; letter-spacing:1px; }"
        )
        self._input.returnPressed.connect(self._on_enter)
        v.addWidget(self._input, 0)

        self._fb = QLabel("")
        self._fb.setWordWrap(True)
        self._fb.setVisible(False)
        v.addWidget(self._fb, 0)

        self._continue_btn = QPushButton("继续 (Enter)")
        self._continue_btn.setMinimumHeight(40)
        self._continue_btn.setCursor(Qt.PointingHandCursor)
        self._continue_btn.setStyleSheet(el_theme.btn_ghost_qss())
        self._continue_btn.setVisible(False)
        self._continue_btn.clicked.connect(self._on_wrong_continue)
        v.addWidget(self._continue_btn, 0)

        # 造句区（默认隐藏）
        self._sent_frame = QFrame()
        sf = QVBoxLayout(self._sent_frame)
        sf.setContentsMargins(0, 0, 0, 0)
        sf.setSpacing(8)
        self._sent_hint = QLabel("")
        self._sent_hint.setStyleSheet(label_css(FONT_BODY, "#22c55e", weight=700))
        sf.addWidget(self._sent_hint, 0)
        self._sent_input = QLineEdit()
        self._sent_input.setMinimumHeight(40)
        self._sent_input.setStyleSheet(
            "QLineEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:8px; padding:8px 10px; font-size:" + str(FONT_BODY) + "px; }"
        )
        self._sent_input.returnPressed.connect(self._on_sentence_submit)
        sf.addWidget(self._sent_input, 0)
        sent_btn_row = QHBoxLayout()
        sent_btn_row.setSpacing(10)
        submit = QPushButton("提交造句 ➜ 下一个")
        submit.setMinimumHeight(40)
        submit.setCursor(Qt.PointingHandCursor)
        submit.setStyleSheet(el_theme.btn_primary_qss())
        submit.clicked.connect(self._on_sentence_submit)
        skip = QPushButton("跳过")
        skip.setMinimumHeight(40)
        skip.setCursor(Qt.PointingHandCursor)
        skip.setStyleSheet(el_theme.btn_ghost_qss())
        skip.clicked.connect(self._on_sentence_skip)
        sent_btn_row.addWidget(submit, 0)
        sent_btn_row.addWidget(skip, 0)
        sent_btn_row.addStretch(1)
        sf.addLayout(sent_btn_row, 0)
        self._sent_frame.setVisible(False)
        v.addWidget(self._sent_frame, 0)

        v.addStretch(1)
        self._stack.addWidget(page)

    def _build_done(self) -> None:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(28, 24, 28, 24)
        v.setSpacing(16)
        v.addStretch(1)
        done_title = QLabel("听用训练完成")
        done_title.setAlignment(Qt.AlignCenter)
        done_title.setStyleSheet(label_css(FONT_PAGE, "#e2e8f0", weight=800))
        v.addWidget(done_title, 0)
        self._done_lab = QLabel("")
        self._done_lab.setAlignment(Qt.AlignCenter)
        self._done_lab.setWordWrap(True)
        self._done_lab.setStyleSheet(label_css(FONT_XS, "#cbd5e1"))
        v.addWidget(self._done_lab, 0)
        v.addStretch(1)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        finish_btn = QPushButton("完成并退出")
        finish_btn.setMinimumHeight(42)
        finish_btn.setMinimumWidth(160)
        finish_btn.setCursor(Qt.PointingHandCursor)
        finish_btn.setStyleSheet(el_theme.btn_primary_qss())
        finish_btn.clicked.connect(lambda: self.finished.emit())
        btn_row.addWidget(finish_btn, 0)
        btn_row.addStretch(1)
        v.addLayout(btn_row, 0)
        v.addStretch(1)
        self._stack.addWidget(page)

    # ── 开始 ──

    def _on_start(self) -> None:
        spk = Speaker.instance()
        if not spk.available:
            self._start_note.setText("听用训练需要 TTS 语音，当前不可用。请先确保 TTS 模型已就绪。")
            return
        if not self._pool:
            self._start_note.setText("没有可听写的单词（今日计划为空或已全部完成）。")
            return
        self._queue = random.sample(self._pool, len(self._pool))
        self._done_set = set()
        self._sent_count = 0
        self._stack.setCurrentIndex(1)
        self._start_word()

    # ── 单词流转 ──

    def _start_word(self) -> None:
        if not self._queue:
            self._finish()
            return
        self._current = self._queue.pop(0)
        self._input.setText("")
        self._input.setEnabled(True)
        self._input.setFocus()
        self._fb.setVisible(False)
        self._continue_btn.setVisible(False)
        self._sent_frame.setVisible(False)
        self._set_phase("audio")
        self._update_prog()
        self._play_audio(self._current)

    def _play_audio(self, lem: str) -> None:
        self._await_audio_end = True
        self._watchdog.start(12000)  # 兜底：12s 内无 idle 回调也继续
        Speaker.instance().play(lem)

    def _on_speaker_state(self, state: str) -> None:
        if state != "idle":
            return
        if not self._await_audio_end:
            return
        self._await_audio_end = False
        self._watchdog.stop()
        self._set_phase("dwell")
        dur = 2000 if len(self._current) < 10 else 3000
        self._dwell.setInterval(dur)
        self._dwell.start()

    def _audio_timed_out(self) -> None:
        if not self._await_audio_end:
            return
        self._await_audio_end = False
        self._set_phase("dwell")
        dur = 2000 if len(self._current) < 10 else 3000
        self._dwell.setInterval(dur)
        self._dwell.start()

    def _validate(self) -> None:
        self._dwell.stop()
        if self._phase not in ("audio", "dwell"):
            return
        text = self._input.text().strip().lower()
        correct = (text == str(self._current).strip().lower())
        if correct:
            elm.mark_listenuse_done(self._ws, self._current)
            self._done_set.add(self._current)
            self._set_phase("sentence")
            self._show_sentence()
        else:
            self._play_error()
            self._set_phase("wrong")
            self._show_wrong(self._current)

    def _show_wrong(self, lem: str) -> None:
        self._fb.setText(f"✗ 拼写错误，正确拼写：{lem}")
        self._fb.setStyleSheet(label_css(FONT_H3, "#ef4444", weight=800))
        self._fb.setVisible(True)
        self._input.setEnabled(True)
        self._continue_btn.setVisible(True)
        self._continue_btn.setFocus()

    def _on_wrong_continue(self) -> None:
        self._continue_btn.setVisible(False)
        self._queue.append(self._current)  # 重新推入随机队列
        self._set_phase("gap")
        QTimer.singleShot(1000, self._start_word)  # 停留 1s 后立刻播放下一个

    def _show_sentence(self) -> None:
        self._fb.setText("✓ 拼写正确！")
        self._fb.setStyleSheet(label_css(FONT_H3, "#22c55e", weight=800))
        self._fb.setVisible(True)
        self._sent_hint.setText(f"请用「{self._current}」造句：")
        self._sent_input.setText("")
        self._sent_frame.setVisible(True)
        self._sent_input.setFocus()

    def _on_sentence_submit(self) -> None:
        s = self._sent_input.text().strip()
        if s:
            elm.add_sentence_log(self._ws, self._current, s)
            self._sent_count += 1
            if callable(self._on_save):
                self._on_save()
        self._sent_frame.setVisible(False)
        self._start_word()

    def _on_sentence_skip(self) -> None:
        self._sent_frame.setVisible(False)
        self._start_word()

    def _on_enter(self) -> None:
        if self._phase == "wrong":
            self._on_wrong_continue()
        elif self._phase in ("audio", "dwell"):
            self._dwell.stop()
            self._validate()
        elif self._phase == "sentence":
            self._on_sentence_submit()

    # ── 结束 ──

    def _finish(self) -> None:
        self._set_phase("done")
        summary = (
            f"听用训练结束。\n本场完成 {len(self._done_set)} 个单词的听写，"
            f"记录造句 {self._sent_count} 条（可在「今日计划 → 造句记录」提交 AI 批改）。"
        )
        self._done_lab.setText(summary)
        self._stack.setCurrentIndex(2)

    def _set_phase(self, p: str) -> None:
        self._phase = p

    def _update_prog(self) -> None:
        rem = len(self._queue) + (1 if self._phase in ("audio", "dwell") else 0)
        self._prog.setText(f"听写中 · 剩余 {rem} 个")

    def _play_error(self) -> None:
        """错误提示音：优先生成短促低频蜂鸣，失败则退化为系统 beep。"""
        try:
            import numpy as np
            import sounddevice as sd

            sr = 44100
            t = np.linspace(0, 0.28, int(sr * 0.28), endpoint=False)
            tone = 0.35 * np.sin(2 * np.pi * 196 * t) * np.exp(-t * 6)
            sd.play(tone, sr)
            sd.wait()
            return
        except Exception:
            pass
        try:
            from PySide2.QtWidgets import QApplication

            QApplication.beep()
        except Exception:
            pass

    def disconnect_speaker(self) -> None:
        try:
            Speaker.instance().state_changed.disconnect(self._on_speaker_state)
        except Exception:
            pass


class DictationSessionDialog(QDialog):
    """听用训练对话框。"""

    def __init__(
        self,
        ws: Dict[str, Any],
        pool: List[str],
        on_save: Callable[[], None],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("听用训练 · 听写 + 造句")
        self.setMinimumSize(720, 560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._panel = DictationSessionPanel(ws, pool, on_save, self)
        self._panel.finished.connect(self.accept)
        lay.addWidget(self._panel, 1)

    def closeEvent(self, event) -> None:
        self._panel.disconnect_speaker()
        super().closeEvent(event)
