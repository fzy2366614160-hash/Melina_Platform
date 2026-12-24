# -*- coding: utf-8 -*-
"""口语「练习 / 录音」面板。

挂在用法详情页右侧区域的下半部分（占 30%，可拖动记忆）。
题目和录音都只取当前选中的二级场景，不带上其他二级场景。

Tab · 单题录音
    - 必须先单击中间题目卡片里的某道题目；否则提示「请先选择一道题目」。
    - 左侧为该题全部录音（双击播放、进度条可拖动）；
      右侧：开始试题测试 / 停止录音 / 重新录音 / 放弃录音 + 进度条。

Tab · 整体测试
    - 顺序 / 乱序 / 随机，只抽当前二级场景的题目。
    - 播放题目（TTS）后等待（part2 留 60s 思考，其余 1s），自动进入录音；
      手动「停止录音」保存为回答，记在该题目上。

Tab · 全部录音
    - 按保存时间倒序展示当前二级场景全部题目的录音。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, font, label_css
import os
import random
import threading
from typing import Any, Callable, Dict, List, Optional

from app.common.time_utils import now_iso

from PySide2.QtCore import QTimer, QTime, QUrl, Qt, Signal
from PySide2.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from PySide2.QtMultimedia import QMediaContent, QMediaPlayer

from app.apps.english_learning import model as elm
# 本地 TTS：复用阅读模块同款的 Kokoro 离线语音（无需联网）。
from app.common.tts import Speaker
from app.common.data_paths import normalize_media_ref, resolve_data_directory, resolve_media_path
from app.common.recorder import Recorder


# ── 样式（沿用 speaking_app 的深蓝精致风）──────────────────────────────────────
_BTN = (
    "QPushButton { background:#2563eb; color:#ffffff; border:none; border-radius:8px; "
    "padding:8px 16px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
    "QPushButton:hover { background:#1d4ed8; }"
    "QPushButton:disabled { background:#334155; color:#94a3b8; }"
)
_BTN_GHOST = (
    "QPushButton { background:#1e293b; color:#e2e8f0; border:1px solid #475569; "
    "border-radius:8px; padding:8px 16px; font-size:" + str(FONT_XS) + "px; }"
    "QPushButton:hover { border-color:#3b82f6; }"
    "QPushButton:disabled { background:#1e293b; color:#64748b; border-color:#334155; }"
)
_SECTION = "QLabel { color:#f1f5f9; font-size:" + str(FONT_EMPH) + "px; font-weight:800; }"
_SLIDER = (
    "QSlider::groove:horizontal { background:#1e293b; height:6px; border-radius:3px; }"
    "QSlider::handle:horizontal { background:#3b82f6; width:13px; border-radius:6px; "
    "margin:-4px 0; }"
    "QSlider::sub-page:horizontal { background:#2563eb; border-radius:3px; }"
)


def _fmt_time(sec: int) -> str:
    sec = int(sec or 0)
    m, s = divmod(sec, 60)
    return f"{m}:{s:02d}"


def think_seconds_for_question(q: Dict[str, Any]) -> int:
    """Part1/Part2 与 long 题型留 60s 思考，其余 1s（ENG-17）。"""
    part = str(q.get("part", "") or "").strip().lower()
    if part in ("part1", "part2"):
        return 60
    q_type = str(q.get("q_type", "") or "").strip().lower()
    if q_type == "long":
        return 60
    return 1


# ─────────────────────────────────────────────────────────────────────────────
# 单条录音行（带可拖动的进度条 + 播放/暂停）
# ─────────────────────────────────────────────────────────────────────────────
class AudioClipRow(QFrame):
    progressChanged = Signal(int, int)   # pos_ms, total_ms
    playStateChanged = Signal(bool)       # playing?

    def __init__(self, title: str, subtitle: str, abs_path: str,
                 duration_sec: int = 0, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._abs = abs_path
        self._player: Optional[QMediaPlayer] = None
        self._content: Optional[QMediaContent] = None
        self._dragging = False

        # 内部子块一律无边框：父 QFrame 的 border-radius 会把子控件（按钮文字）裁掉。
        self.setStyleSheet(
            "QFrame { background:#0f172a; border:none; }")

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(10)

        self._play = QPushButton("▶")
        self._play.setFixedSize(36, 36)
        self._play.setStyleSheet(_BTN)
        self._play.clicked.connect(self._toggle)
        lay.addWidget(self._play)

        col = QVBoxLayout()
        col.setSpacing(3)
        t = QLabel(title)
        t.setStyleSheet(label_css(FONT_XS, "#e2e8f0", weight=700))
        t.setWordWrap(True)
        col.addWidget(t)
        if subtitle:
            s = QLabel(subtitle)
            s.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
            col.addWidget(s)
        self._bar = QSlider()
        self._bar.setOrientation(Qt.Horizontal)
        self._bar.setRange(0, max(1, int(duration_sec * 1000)))
        self._bar.setStyleSheet(_SLIDER)
        self._bar.sliderPressed.connect(self._on_press)
        self._bar.sliderReleased.connect(self._on_release)
        self._bar.sliderMoved.connect(self._on_move)
        col.addWidget(self._bar)
        lay.addLayout(col, 1)

        self._dur = QLabel(_fmt_time(duration_sec))
        self._dur.setStyleSheet(label_css(FONT_XS, "#94a3b8", extra="min-width:48px"))
        lay.addWidget(self._dur)

    # ── 播放控制 ────────────────────────────────────────────────────────────
    def _ensure_player(self) -> QMediaPlayer:
        if self._player is None:
            self._player = QMediaPlayer(self)
            self._content = QMediaContent(QUrl.fromLocalFile(self._abs))
            self._player.setMedia(self._content)
            self._player.durationChanged.connect(self._on_dur)
            self._player.positionChanged.connect(self._on_pos)
            self._player.mediaStatusChanged.connect(self._on_status)
            self._player.stateChanged.connect(self._on_state)
        return self._player

    def _toggle(self) -> None:
        p = self._ensure_player()
        if p.state() == QMediaPlayer.PlayingState:
            p.pause()
        else:
            if p.mediaStatus() == QMediaPlayer.EndOfMedia:
                p.setPosition(0)
            p.play()

    def play_now(self) -> None:
        p = self._ensure_player()
        p.setPosition(0)
        p.play()

    def mouseDoubleClickEvent(self, ev) -> None:  # noqa: N802
        # 双击整行即可播放（单题录音列表要求）
        self.play_now()
        super().mouseDoubleClickEvent(ev)

    def _on_dur(self, ms: int) -> None:
        if ms > 0:
            self._bar.setRange(0, ms)
            self._dur.setText(_fmt_time(ms // 1000))

    def _on_pos(self, ms: int) -> None:
        if not self._dragging:
            self._bar.setValue(ms)
        self.progressChanged.emit(ms, self._bar.maximum())

    def _on_state(self, st: QMediaPlayer.State) -> None:
        playing = (st == QMediaPlayer.PlayingState)
        self._play.setText("⏸" if playing else "▶")
        self.playStateChanged.emit(playing)

    def _on_status(self, st: QMediaPlayer.MediaStatus) -> None:
        if st == QMediaPlayer.EndOfMedia:
            self._bar.setValue(0)
            self._play.setText("▶")
            self.playStateChanged.emit(False)

    def _on_press(self) -> None:
        self._dragging = True
        if self._player and self._player.state() == QMediaPlayer.PlayingState:
            self._player.pause()

    def _on_move(self, ms: int) -> None:
        if self._player:
            self._player.setPosition(ms)

    def _on_release(self) -> None:
        self._dragging = False
        if self._player:
            self._player.setPosition(self._bar.value())
            self._player.play()


# ─────────────────────────────────────────────────────────────────────────────
# 口语练习面板（三个 Tab）
# ─────────────────────────────────────────────────────────────────────────────
class SpeakingPracticePanel(QWidget):
    _asr_done = Signal(object, str)

    def __init__(self, workspace: Dict[str, Any],
                 on_save: Optional[Callable[[], None]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._on_save = on_save
        self._data_dir = resolve_data_directory()

        # 录音会话状态（Recorder 是单例，全局仅一次录音）
        self._rec_active = False
        self._rec_paused = False
        self._rec_elapsed = 0
        self._think_paused = False
        self._rec_q: Optional[Dict[str, Any]] = None
        self._rec_mode = ""
        self._rec_out = ""
        self._rec_start = QTime.currentTime()
        self._rec_auto_next = False
        self._rec_on_saved: Optional[Callable[[], None]] = None

        self._selected_q: Optional[Dict[str, Any]] = None
        self._scene: Optional[Dict[str, Any]] = None

        # 练习会话（整体测试）
        self._session_mode: Optional[str] = None
        self._queue: List[Dict[str, Any]] = []
        self._q_index = 0

        self._think_left = 0
        self._think_cb: Optional[Callable[[], None]] = None

        self._build_ui()

        # 计时器
        self._think_timer = QTimer(self)
        self._think_timer.setInterval(1000)
        self._think_timer.timeout.connect(self._think_tick)
        self._rec_timer = QTimer(self)
        self._rec_timer.setInterval(200)
        self._rec_timer.timeout.connect(self._rec_tick)

        # 本地 TTS（题目口播，复用阅读模块 Speaker，离线 Kokoro）
        self._tts_on_finished: Optional[Callable[[], None]] = None
        Speaker.instance().state_changed.connect(self._on_speaker_state)
        self._asr_done.connect(self._apply_asr_transcript)

    # ── UI 构建 ──────────────────────────────────────────────────────────────
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._tabs = QTabWidget()
        self._tabs.setElideMode(Qt.ElideNone)
        self._tabs.setStyleSheet(
            "QTabWidget::pane { background:#0b1220; border:none; }"
            "QTabBar::tab { background:#111827; color:#94a3b8; padding:8px 20px; "
            "font-size:" + str(FONT_XS) + "px; font-weight:700; border:none; border-bottom:2px solid transparent; "
            "border-top-left-radius:8px; border-top-right-radius:8px; }"
            "QTabBar::tab:selected { background:#0f172a; color:#fff; "
            "border-bottom:2px solid #3b82f6; }"
        )
        self._tabs.currentChanged.connect(self._on_tab_switch)

        self._tab1 = self._build_tab1()
        self._tab2 = self._build_tab2()
        self._tab3 = self._build_tab3()
        self._tabs.addTab(self._tab3, "单题录音")
        self._tabs.addTab(self._tab1, "整体测试")
        self._tabs.addTab(self._tab2, "全部录音")
        root.addWidget(self._tabs, 1)

    # ── Tab1：测试练习 ───────────────────────────────────────────────────────
    def _build_tab1(self) -> QWidget:
        w = QWidget()
        w.setStyleSheet("background:#0b1220;")
        root = QHBoxLayout(w)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)

        # 左：模式按钮（像播放列表）
        left = QVBoxLayout()
        left.setSpacing(10)
        title = QLabel("出题")
        title.setStyleSheet(_SECTION)
        left.addWidget(title)

        self._btn_order = QPushButton("顺序")
        self._btn_shuffle = QPushButton("乱序")
        self._btn_random = QPushButton("随机")
        for b, m in ((self._btn_order, "order"),
                     (self._btn_shuffle, "shuffle"),
                     (self._btn_random, "random")):
            b.setStyleSheet(_BTN)
            b.clicked.connect(lambda _=False, mode=m: self._tab1_start(mode))
            left.addWidget(b)

        self._btn_stop_session = QPushButton("结束整题")
        self._btn_stop_session.setStyleSheet(_BTN_GHOST)
        self._btn_stop_session.clicked.connect(self._tab1_end_all)
        left.addWidget(self._btn_stop_session)
        left.addStretch(1)
        root.addLayout(left, 0)

        # 右：播放器风格面板
        right = QFrame()
        right.setStyleSheet(
            "QFrame { background:#0f172a; border:none; }")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(18, 16, 18, 16)
        rl.setSpacing(12)

        self._tab1_status = QLabel("选择顺序、乱序或随机，开始当前二级场景的测试")
        self._tab1_status.setStyleSheet(
            "color:#93c5fd; font-size:" + str(FONT_XS) + "px; font-weight:700;")
        rl.addWidget(self._tab1_status)

        self._tab1_reveal = QPushButton("显示题目")
        self._tab1_reveal.setCheckable(True)
        self._tab1_reveal.setStyleSheet(_BTN_GHOST)
        self._tab1_reveal.toggled.connect(self._on_tab1_reveal)
        rl.addWidget(self._tab1_reveal, 0, Qt.AlignLeft)
        self._tab1_q = QLabel("")
        self._tab1_q.setWordWrap(True)
        self._tab1_q.setFont(font(FONT_EMPH))
        self._tab1_q.setStyleSheet(label_css(FONT_EMPH, "#e2e8f0", weight=700))
        self._tab1_q.hide()
        rl.addWidget(self._tab1_q)

        self._tab1_timer = QLabel("00:00")
        self._tab1_timer.setStyleSheet(
            "color:#f8fafc; font-size:" + str(FONT_XS) + "px; font-weight:800; font-family:'Segoe UI';")
        rl.addWidget(self._tab1_timer, 0, Qt.AlignLeft)  # align left

        self._tab1_bar = QSlider()
        self._tab1_bar.setOrientation(Qt.Horizontal)
        self._tab1_bar.setRange(0, 1000)
        self._tab1_bar.setEnabled(False)
        self._tab1_bar.setStyleSheet(_SLIDER)
        rl.addWidget(self._tab1_bar)

        ctrl = QHBoxLayout()
        ctrl.setSpacing(10)
        self._tab1_pause = QPushButton("暂停")
        self._tab1_pause.setStyleSheet(_BTN)
        self._tab1_pause.clicked.connect(self._toggle_pause)
        self._tab1_done = QPushButton("结束本题")
        self._tab1_done.setStyleSheet(_BTN_GHOST)
        self._tab1_done.clicked.connect(self._finish_current_take)
        self._tab1_end = QPushButton("结束整题")
        self._tab1_end.setStyleSheet(_BTN_GHOST)
        self._tab1_end.clicked.connect(self._tab1_end_all)
        self._tab1_redo_btn = QPushButton("再来一遍")
        self._tab1_redo_btn.setStyleSheet(_BTN_GHOST)
        self._tab1_redo_btn.clicked.connect(self._tab1_redo)
        ctrl.addWidget(self._tab1_pause)
        ctrl.addWidget(self._tab1_done)
        ctrl.addWidget(self._tab1_end)
        ctrl.addWidget(self._tab1_redo_btn)
        ctrl.addStretch(1)
        rl.addLayout(ctrl)
        rl.addStretch(1)

        root.addWidget(right, 1)
        self._update_tab1_controls()
        return w

    # ── Tab2：全部录音 ───────────────────────────────────────────────────────
    def _build_tab2(self) -> QWidget:
        w = QWidget()
        w.setStyleSheet("background:#0b1220;")
        root = QVBoxLayout(w)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        head = QHBoxLayout()
        self._tab2_title = QLabel("全部录音")
        self._tab2_title.setStyleSheet(_SECTION)
        head.addWidget(self._tab2_title)
        head.addStretch(1)
        root.addLayout(head)

        self._tab2_scroll = QScrollArea()
        self._tab2_scroll.setWidgetResizable(True)
        self._tab2_scroll.setFrameShape(QFrame.NoFrame)
        self._tab2_scroll.setStyleSheet(
            "QScrollArea { background:transparent; border:none; }")
        self._tab2_host = QWidget()
        self._tab2_host.setStyleSheet("background:transparent;")
        self._tab2_list = QVBoxLayout(self._tab2_host)
        self._tab2_list.setContentsMargins(0, 0, 0, 0)
        self._tab2_list.setSpacing(8)
        self._tab2_scroll.setWidget(self._tab2_host)
        root.addWidget(self._tab2_scroll, 1)
        return w

    # ── Tab3：单题录音 ───────────────────────────────────────────────────────
    def _build_tab3(self) -> QWidget:
        w = QWidget()
        w.setStyleSheet("background:#0b1220;")
        root = QHBoxLayout(w)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)

        # 左：该题目的全部录音
        left = QVBoxLayout()
        left.setSpacing(6)
        lt = QLabel("本题录音")
        lt.setStyleSheet(_SECTION)
        left.addWidget(lt)
        self._tab3_scroll = QScrollArea()
        self._tab3_scroll.setWidgetResizable(True)
        self._tab3_scroll.setFrameShape(QFrame.NoFrame)
        self._tab3_scroll.setStyleSheet(
            "QScrollArea { background:transparent; border:none; }")
        self._tab3_host = QWidget()
        self._tab3_host.setStyleSheet("background:transparent;")
        self._tab3_list = QVBoxLayout(self._tab3_host)
        self._tab3_list.setContentsMargins(0, 0, 0, 0)
        self._tab3_list.setSpacing(8)
        self._tab3_scroll.setWidget(self._tab3_host)
        left.addWidget(self._tab3_scroll, 1)
        root.addLayout(left, 1)

        # 右：控制区（播放器风格）
        right = QFrame()
        right.setStyleSheet(
            "QFrame { background:#0f172a; border:none; }")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(18, 16, 18, 16)
        rl.setSpacing(12)

        self._tab3_status = QLabel("请先选择一道题目")
        self._tab3_status.setStyleSheet(
            "color:#94a3b8; font-size:" + str(FONT_XS) + "px; font-weight:700;")
        rl.addWidget(self._tab3_status)

        self._tab3_reveal = QPushButton("显示题目")
        self._tab3_reveal.setCheckable(True)
        self._tab3_reveal.setStyleSheet(_BTN_GHOST)
        self._tab3_reveal.toggled.connect(self._on_tab3_reveal)
        rl.addWidget(self._tab3_reveal, 0, Qt.AlignLeft)
        self._tab3_q = QLabel("")
        self._tab3_q.setWordWrap(True)
        self._tab3_q.setFont(font(FONT_BODY))
        self._tab3_q.setStyleSheet(label_css(FONT_BODY, "#e2e8f0", weight=700))
        self._tab3_q.hide()
        rl.addWidget(self._tab3_q)

        self._tab3_timer = QLabel("00:00")
        self._tab3_timer.setStyleSheet(
            "color:#f8fafc; font-size:" + str(FONT_XS) + "px; font-weight:800; font-family:'Segoe UI';")
        rl.addWidget(self._tab3_timer, 0, Qt.AlignLeft)

        self._tab3_bar = QSlider()
        self._tab3_bar.setOrientation(Qt.Horizontal)
        self._tab3_bar.setRange(0, 1000)
        self._tab3_bar.setEnabled(False)
        self._tab3_bar.setStyleSheet(_SLIDER)
        rl.addWidget(self._tab3_bar)

        ctrl = QGridLayout()
        ctrl.setSpacing(10)
        ctrl.setColumnStretch(0, 1)
        ctrl.setColumnStretch(1, 1)
        self._tab3_start = QPushButton("开始试题测试")
        self._tab3_pause = QPushButton("暂停")
        self._tab3_done = QPushButton("结束录音")
        self._tab3_redo_btn = QPushButton("重新录音")
        self._tab3_discard = QPushButton("放弃录音")
        for b in (self._tab3_start, self._tab3_pause, self._tab3_done,
                  self._tab3_redo_btn, self._tab3_discard):
            b.setStyleSheet(_BTN)
        self._tab3_pause.setStyleSheet(_BTN_GHOST)
        self._tab3_done.setStyleSheet(_BTN_GHOST)
        self._tab3_discard.setStyleSheet(_BTN_GHOST)
        self._tab3_start.clicked.connect(self._tab3_start_test)
        self._tab3_pause.clicked.connect(self._toggle_pause)
        self._tab3_done.clicked.connect(self._finish_current_take)
        self._tab3_redo_btn.clicked.connect(self._tab3_redo)
        self._tab3_discard.clicked.connect(lambda: self._stop_recording(False))
        ctrl.addWidget(self._tab3_start, 0, 0)
        ctrl.addWidget(self._tab3_pause, 0, 1)
        ctrl.addWidget(self._tab3_done, 1, 0)
        ctrl.addWidget(self._tab3_discard, 1, 1)
        ctrl.addWidget(self._tab3_redo_btn, 2, 0)
        rl.addLayout(ctrl)
        rl.addStretch(1)

        root.addWidget(right, 1)
        return w

    # ── 数据访问 ──────────────────────────────────────────────────────────────
    def set_scene(self, node: Optional[Dict[str, Any]]) -> None:
        """当前左侧选中的节点。只有二级场景才有题目和全部录音。"""
        self._scene = node if isinstance(node, dict) else None
        if self._tabs.currentWidget() is self._tab2:
            self._tab2_refresh()

    @staticmethod
    def _question_text(q: Dict[str, Any]) -> str:
        return str(q.get("text") or q.get("prompt") or q.get("title") or "（无题干）")

    def _is_child_scene(self) -> bool:
        node = self._scene
        return isinstance(node, dict) and node.get("children") is None

    def _scene_questions(self) -> List[Dict[str, Any]]:
        """当前二级场景自己的题目，不收录其他二级场景。"""
        if not self._is_child_scene():
            return []
        node = self._scene or {}
        out: List[Dict[str, Any]] = []
        seen = set()

        def add(card: Any) -> None:
            if not isinstance(card, dict):
                return
            key = str(card.get("id") or id(card))
            if key in seen:
                return
            seen.add(key)
            out.append(card)

        for question in (node.get("questions") or []):
            add(question)
        for block in (node.get("blocks") or []):
            if isinstance(block, dict) and block.get("type") == "speak_question":
                add(block)
        return out

    def _all_questions(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for x in elm.collect_all_speaking_questions(self._ws):
            card = x.get("card")
            if isinstance(card, dict):
                out.append(card)
        return out

    def _iter_recordings(self):
        """当前二级场景的录音，按保存时间倒序。"""
        items = []
        for q in self._scene_questions():
            for rec in (q.get("recordings") or []):
                if isinstance(rec, dict) and rec.get("path"):
                    items.append((q, rec))
        items.sort(key=lambda x: str(x[1].get("created_at", "")), reverse=True)
        return items

    def _rec_abs(self, rec: Dict[str, Any]) -> str:
        return resolve_media_path(str(rec.get("path", "")))

    # ── 选中题目（来自题库点击）────────────────────────────────────────────────
    def set_selected_question(self, q: Optional[Dict[str, Any]]) -> None:
        self._selected_q = q
        self._tab3_build_selected()

    # ── TTS 播放 ──────────────────────────────────────────────────────────────
    def _play_question_tts(self, q: Dict[str, Any],
                           on_finished: Callable[[], None]) -> None:
        text = str(q.get("text", "") or "")
        hints = q.get("hints") or []
        full = text
        if hints:
            full = text + "\n" + "\n".join(str(h) for h in hints)
        self._tts_on_finished = on_finished
        sp = Speaker.instance()
        if not sp.available:
            # 无本地语音模型：直接推进流程，不阻塞练习。
            QTimer.singleShot(50, self._fire_tts_done)
            return
        sp.play(full)

    def _on_speaker_state(self, state: str) -> None:
        # 本地语音播放结束（idle）且正在等待口播回调时，推进流程。
        if state == "idle":
            self._fire_tts_done()

    def _fire_tts_done(self) -> None:
        cb = self._tts_on_finished
        self._tts_on_finished = None
        if cb:
            cb()

    # ── 思考倒计时 ────────────────────────────────────────────────────────────
    def _start_think(self, secs: int, cb: Callable[[], None]) -> None:
        self._think_left = secs
        self._think_cb = cb
        self._think_timer.start()

    def _think_tick(self) -> None:
        self._think_left -= 1
        if self._think_left <= 0:
            self._think_timer.stop()
            cb = self._think_cb
            self._think_cb = None
            if cb:
                cb()
            return
        self._set_time(self._think_left)

    # ── 录音控制 ──────────────────────────────────────────────────────────────
    def _begin_recording(self, q: Dict[str, Any], mode: str,
                         auto_next: bool = False,
                         on_saved: Optional[Callable[[], None]] = None) -> None:
        if self._rec_active or not isinstance(q, dict):
            return
        rec = Recorder.instance()
        if not rec.available:
            from PySide2.QtWidgets import QMessageBox
            QMessageBox.warning(
                self, "录音",
                "当前环境未安装 sounddevice，无法录音。\n"
                "可在「全部录音」中试听已有录音。")
            return
        self._rec_out = self._rec_persistent_path(q)
        if not rec.start():
            from PySide2.QtWidgets import QMessageBox
            QMessageBox.warning(self, "录音", "无法启动麦克风，请检查设备。")
            return
        self._rec_active = True
        self._rec_paused = False
        self._rec_elapsed = 0
        self._think_paused = False
        self._rec_q = q
        self._rec_mode = mode
        self._rec_auto_next = auto_next
        self._rec_on_saved = on_saved
        self._rec_start = QTime.currentTime()
        self._rec_timer.start()
        self._update_rec_ui()

    def _toggle_pause(self) -> None:
        if self._rec_paused or self._think_paused:
            self._resume_pause()
            return
        if self._rec_active:
            self._pause_recording()
            return
        if self._think_timer.isActive():
            self._think_timer.stop()
            self._think_paused = True
            self._tab1_status.setText("已暂停")
            self._tab3_status.setText("已暂停")
            self._update_rec_ui()

    def _pause_recording(self) -> None:
        if not self._rec_active or self._rec_paused:
            return
        if not Recorder.instance().pause():
            return
        self._rec_elapsed += max(0, self._rec_start.msecsTo(QTime.currentTime()) // 1000)
        self._rec_paused = True
        self._rec_timer.stop()
        self._tab1_status.setText("录音已暂停，点「继续」接着说")
        self._tab3_status.setText("录音已暂停，点「继续」接着说")
        self._update_rec_ui()

    def _resume_pause(self) -> None:
        if self._think_paused:
            self._think_paused = False
            self._think_timer.start()
            self._tab1_status.setText("思考中…")
            self._tab3_status.setText("思考中…")
            self._update_rec_ui()
            return
        if not self._rec_paused:
            return
        if not Recorder.instance().resume():
            from PySide2.QtWidgets import QMessageBox
            QMessageBox.warning(self, "录音", "无法继续录音，请检查麦克风。")
            return
        self._rec_paused = False
        self._rec_start = QTime.currentTime()
        self._rec_timer.start()
        self._tab1_status.setText("录音中")
        self._tab3_status.setText("录音中")
        self._update_rec_ui()

    def _finish_current_take(self) -> None:
        """保存这一题的录音。整体测试会进入下一题，单题则留在原题。"""
        if not (self._rec_active or self._rec_paused):
            return
        self._stop_recording(True)

    def _stop_recording(self, save: bool) -> None:
        if not self._rec_active and not self._rec_paused:
            return
        rec = Recorder.instance()
        was_paused = self._rec_paused
        out = rec.stop(self._rec_out) if save else None
        if not save:
            rec.abort()
        extra = 0 if was_paused else self._rec_start.msecsTo(QTime.currentTime()) // 1000
        dur = int(self._rec_elapsed) + max(0, extra)
        self._rec_active = False
        self._rec_paused = False
        self._rec_elapsed = 0
        self._rec_timer.stop()

        if save and out and os.path.isfile(out) and isinstance(self._rec_q, dict):
            rel = normalize_media_ref(out, self._data_dir)
            rec_obj = {
                "id": elm.new_id("rec"),
                "path": rel,
                "duration": int(dur),
                "created_at": now_iso(),
                "mode": self._rec_mode,
            }
            self._rec_q.setdefault("recordings", []).append(rec_obj)
            if callable(self._on_save):
                self._on_save()
            self._refresh_recordings_lists()
            self._queue_asr(rec_obj)
            cb = self._rec_on_saved
            self._rec_on_saved = None
            if callable(cb):
                cb()

        self._rec_q = None
        self._rec_on_saved = None
        self._set_time(0)
        self._update_rec_ui()

    def _queue_asr(self, rec_obj: Dict[str, Any]) -> None:
        def _job() -> None:
            from app.common.asr import transcribe_wav

            wav = resolve_media_path(str(rec_obj.get("path", "")))
            if not wav or not os.path.isfile(wav):
                rec_obj["asr_error"] = "录音文件不存在"
                self._asr_done.emit(rec_obj, "")
                return
            result = transcribe_wav(wav)
            text = str(result.get("text", "") or "").strip() if result.get("ok") else ""
            rec_obj["asr_error"] = "" if text else str(result.get("error") or "转写失败")
            self._asr_done.emit(rec_obj, text)

        threading.Thread(target=_job, daemon=True).start()

    def _apply_asr_transcript(self, rec_obj: Dict[str, Any], text: str) -> None:
        if not isinstance(rec_obj, dict):
            return
        if not text:
            err = str(rec_obj.get("asr_error") or "转写失败")
            self._tab1_status.setText(err)
            self._tab3_status.setText(err)
            return
        rec_obj["transcript"] = text
        if callable(self._on_save):
            self._on_save()
        self._refresh_recordings_lists()

    def _rec_persistent_path(self, q: Dict[str, Any]) -> str:
        qid = str(q.get("id", "na"))
        d = os.path.join(self._data_dir, "english_learning",
                         "media", "speaking_rec", qid)
        os.makedirs(d, exist_ok=True)
        from datetime import datetime

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        return os.path.join(d, f"rec_{stamp}.wav")

    def _rec_tick(self) -> None:
        if not self._rec_active:
            return
        sec = int(self._rec_elapsed)
        if not self._rec_paused:
            sec += max(0, self._rec_start.msecsTo(QTime.currentTime()) // 1000)
        self._set_time(sec)

    def _set_time(self, sec: int) -> None:
        t = _fmt_time(sec)
        current = self._tabs.currentWidget()
        if current is self._tab1:
            self._tab1_timer.setText(t)
        elif current is self._tab3:
            self._tab3_timer.setText(t)

    def _update_rec_ui(self) -> None:
        current = self._tabs.currentWidget()
        if current is self._tab1:
            self._update_tab1_controls()
        elif current is self._tab3:
            self._update_tab3_controls()

    # ── Tab1 逻辑 ─────────────────────────────────────────────────────────────
    def start_collected_session(self, count: int) -> bool:
        """收录题目练习：按数量抽取已收录题并开始 Tab1 顺序练习。"""
        from PySide2.QtWidgets import QMessageBox

        qs = self._all_questions()
        if not qs:
            QMessageBox.information(
                self, "收录题目练习",
                "当前还没有收录口语题。请先在二级场景的题目卡片里新增。",
            )
            return False
        n = max(1, min(int(count or 1), len(qs)))
        self._tabs.setCurrentWidget(self._tab1)
        self._session_mode = "order"
        self._queue = list(qs)[:n]
        self._q_index = 0
        self._run_tab1_current()
        return True

    def _tab1_start(self, mode: str) -> None:
        from PySide2.QtWidgets import QMessageBox

        if not self._is_child_scene():
            QMessageBox.information(self, "整体测试", "请先在左侧选择一个二级场景。")
            return
        qs = self._scene_questions()
        if not qs:
            QMessageBox.information(
                self, "整体测试",
                "这个二级场景还没有题目。可在中间的题目卡片里新增。")
            return
        self._session_mode = mode
        if mode == "order":
            self._queue = list(qs)
        elif mode == "shuffle":
            self._queue = list(qs)
            random.shuffle(self._queue)
        else:  # random
            self._queue = list(qs)
        self._q_index = 0
        self._run_tab1_current()

    def _on_tab1_reveal(self, checked: bool) -> None:
        self._tab1_reveal.setText("隐藏题目" if checked else "显示题目")
        self._tab1_q.setVisible(checked)

    def _on_tab3_reveal(self, checked: bool) -> None:
        self._tab3_reveal.setText("隐藏题目" if checked else "显示题目")
        self._tab3_q.setVisible(checked)

    def _run_tab1_current(self) -> None:
        if self._q_index >= len(self._queue):
            self._tab1_finish("练习完成！共完成 %d 题。" % len(self._queue))
            return
        q = self._queue[self._q_index]
        self._tab1_status.setText(
            f"第 {self._q_index + 1} / {len(self._queue)} 题 · "
            f"{self._mode_label(self._session_mode)}")
        self._tab1_q.setText(self._question_text(q))
        self._set_time(0)
        self._play_question_tts(q, lambda: self._tab1_after_ask(q))

    def _tab1_after_ask(self, q: Dict[str, Any]) -> None:
        secs = think_seconds_for_question(q)
        self._tab1_status.setText("思考中…")
        self._start_think(secs, lambda: self._begin_recording(
            q, mode=self._session_mode or "order", auto_next=True,
            on_saved=self._tab1_advance))

    def _tab1_advance(self) -> None:
        self._q_index += 1
        QTimer.singleShot(600, self._run_tab1_current)

    def _tab1_redo(self) -> None:
        if self._session_mode is None:
            return
        if self._rec_active or self._rec_paused:
            self._stop_recording(False)
        self._run_tab1_current()

    def _tab1_end_all(self) -> None:
        """保存当前这一段，并结束整组练习，不跳到下一题。"""
        self._think_timer.stop()
        self._think_paused = False
        self._think_cb = None
        self._rec_on_saved = None
        if self._rec_active or self._rec_paused:
            self._stop_recording(True)
        self._session_mode = None
        self._queue = []
        self._tab1_status.setText("整题录音已结束")
        self._set_time(0)
        self._update_tab1_controls()

    def _tab1_finish(self, msg: str) -> None:
        self._session_mode = None
        self._queue = []
        self._tab1_status.setText(msg)
        self._tab1_q.setText("")
        self._set_time(0)
        self._update_tab1_controls()

    @staticmethod
    def _mode_label(m: str) -> str:
        return {"order": "顺序", "ielts": "雅思",
                "shuffle": "乱序", "random": "随机"}.get(m, "")

    def _update_tab1_controls(self) -> None:
        active = self._session_mode is not None
        think_timer = getattr(self, "_think_timer", None)
        thinking = bool(think_timer is not None and think_timer.isActive())
        paused = self._rec_paused or self._think_paused
        self._btn_stop_session.setEnabled(active)
        self._tab1_end.setEnabled(active)
        self._tab1_pause.setEnabled(self._rec_active or self._rec_paused or thinking or self._think_paused)
        self._tab1_pause.setText("继续" if paused else "暂停")
        self._tab1_done.setEnabled(self._rec_active or self._rec_paused)
        self._tab1_redo_btn.setEnabled(self._rec_active or self._rec_paused)

    # ── Tab3 逻辑 ─────────────────────────────────────────────────────────────
    def _tab3_build_selected(self) -> None:
        q = self._selected_q
        has = isinstance(q, dict)
        self._tab3_q.setText(self._question_text(q) if has else "")
        if has:
            self._tab3_status.setText("已选择题目，可开始测试录音")
        else:
            self._tab3_status.setText("请先选择一道题目")
        self._tab3_refresh_list()
        self._update_tab3_controls()

    def _tab3_start_test(self) -> None:
        q = self._selected_q
        if not isinstance(q, dict):
            return
        self._set_time(0)
        self._play_question_tts(q, lambda: self._tab3_after_ask(q))

    def _tab3_after_ask(self, q: Dict[str, Any]) -> None:
        secs = think_seconds_for_question(q)
        self._tab3_status.setText("思考中…")
        self._start_think(secs, lambda: self._begin_recording(
            q, mode="single", auto_next=False))

    def _tab3_redo(self) -> None:
        q = self._selected_q
        if not isinstance(q, dict):
            return
        if self._rec_active or self._rec_paused:
            self._stop_recording(False)
        self._begin_recording(q, mode="single", auto_next=False)

    def _tab3_refresh_list(self) -> None:
        q = self._selected_q
        while self._tab3_list.count():
            it = self._tab3_list.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        if not isinstance(q, dict):
            tip = QLabel("请先选择左侧题库中的一道题目，"
                         "这里会展示该题的全部录音。")
            tip.setStyleSheet(label_css(FONT_XS, "#64748b", extra="padding:8px"))
            tip.setWordWrap(True)
            self._tab3_list.addWidget(tip)
            self._tab3_list.addStretch(1)
            return
        recs = q.get("recordings") or []
        if not recs:
            tip = QLabel("（该题暂无录音，点击「开始试题测试」录一段吧）")
            tip.setStyleSheet(label_css(FONT_XS, "#64748b", extra="padding:8px"))
            tip.setWordWrap(True)
            self._tab3_list.addWidget(tip)
            self._tab3_list.addStretch(1)
            return
        for rec in sorted(recs, key=lambda r: str(r.get("created_at", "")),
                          reverse=True):
            row = self._make_clip_row(q, rec, "本题录音")
            self._tab3_list.addWidget(row)
        self._tab3_list.addStretch(1)

    def _update_tab3_controls(self) -> None:
        has = isinstance(self._selected_q, dict)
        think_timer = getattr(self, "_think_timer", None)
        thinking = bool(think_timer is not None and think_timer.isActive())
        paused = self._rec_paused or self._think_paused
        busy = self._rec_active or self._rec_paused or thinking or self._think_paused
        self._tab3_start.setEnabled(has and not busy)
        self._tab3_pause.setEnabled(self._rec_active or self._rec_paused or thinking or self._think_paused)
        self._tab3_pause.setText("继续" if paused else "暂停")
        self._tab3_done.setEnabled(self._rec_active or self._rec_paused)
        self._tab3_redo_btn.setEnabled(self._rec_active or self._rec_paused)
        self._tab3_discard.setEnabled(self._rec_active or self._rec_paused)

    # ── Tab2 逻辑 ─────────────────────────────────────────────────────────────
    def _tab2_refresh(self) -> None:
        while self._tab2_list.count():
            it = self._tab2_list.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        items = self._iter_recordings()
        self._tab2_title.setText(f"全部录音（{len(items)}）")
        if not items:
            tip = QLabel("（这个二级场景还没有录音。可在「单题录音」或「整体测试」里录）" if self._is_child_scene()
                         else "（请先在左侧选择一个二级场景）")
            tip.setStyleSheet(label_css(FONT_XS, "#64748b", extra="padding:8px"))
            tip.setWordWrap(True)
            self._tab2_list.addWidget(tip)
            self._tab2_list.addStretch(1)
            return
        for q, rec in items:
            row = self._make_clip_row(q, rec, self._rec_subtitle(rec))
            self._tab2_list.addWidget(row)
        self._tab2_list.addStretch(1)

    @staticmethod
    def _rec_subtitle(rec: Dict[str, Any]) -> str:
        created = str(rec.get("created_at", ""))
        mode = str(rec.get("mode", ""))
        label = {"order": "顺序", "shuffle": "乱序", "random": "随机",
                 "single": "单题"}.get(mode, mode)
        return (created + (" · " + label if label else ""))

    def _make_clip_row(self, q: Dict[str, Any], rec: Dict[str, Any],
                       subtitle: str) -> AudioClipRow:
        title = self._question_text(q)
        if len(title) > 50:
            title = title[:50] + "…"
        row = AudioClipRow(
            title=title, subtitle=subtitle,
            abs_path=self._rec_abs(rec),
            duration_sec=int(rec.get("duration", 0) or 0))
        row.progressChanged.connect(self._on_row_progress)
        return row

    def _on_row_progress(self, ms: int, total: int) -> None:
        # Tab3 右侧进度条跟随正在播放的本题录音
        if self._tabs.currentWidget() is self._tab3:
            self._tab3_bar.setRange(0, max(1, total))
            if not self._tab3_bar.isSliderDown():
                self._tab3_bar.setValue(ms)
            self._tab3_timer.setText(_fmt_time(ms // 1000))

    # ── 统一刷新 ──────────────────────────────────────────────────────────────
    def _refresh_recordings_lists(self) -> None:
        if self._tabs.currentWidget() is self._tab2:
            self._tab2_refresh()
        if self._tabs.currentWidget() is self._tab3:
            self._tab3_refresh_list()

    def _on_tab_switch(self, _idx: int) -> None:
        current = self._tabs.currentWidget()
        if current is self._tab2:
            self._tab2_refresh()
        elif current is self._tab3:
            self._tab3_refresh_list()
        self._update_rec_ui()

    # ── 外部刷新（题库/题目变化后调用）────────────────────────────────────────────
    def refresh(self) -> None:
        if self._tabs.currentWidget() is self._tab2:
            self._tab2_refresh()
