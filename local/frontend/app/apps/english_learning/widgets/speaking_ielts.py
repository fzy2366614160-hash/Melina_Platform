# -*- coding: utf-8 -*-
"""雅思标准流程口语模考对话框。

挂在「题库」页右侧练习面板的 Tab1（模式二：雅思标准流程）下。点击「雅思标准流程」
即弹出全屏模考：窗口上半部为数字人占位区（待接入 DH_live），下半部为考官流程与录音控制。

流程（严格按雅思口语考试）：
  0) 考官固定读出开场白，结束后「开始考试」按钮亮起。
  1) 点击「开始考试」→ 依次播放题目（TTS）。
  2) 每道题前考官说 "OK"（切换 part 时追加 "let's go to part X"），停顿 0.5s 再念题。
  3) Part1 / Part3：念完题等待 1s 自动进入录音；Part2：仅显示题干（不念），
     计时 1 分钟思考，时间到自动进入录音。
  4) 录音中「结束录音」可点击，点击即保存本题回答并触发下一道题。
  5) 全部题目录音结束后，「开始考试」按钮变为「结束考试」并可点击关闭。
"""
from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
import os
import re
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, QTimer, Signal
from PySide2.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning.widgets.learning_events import (
    record,
    SPEAKING_DONE,
    RECORDING_DONE,
)
# 本地 TTS：复用阅读模块同款的 Kokoro 离线语音（无需联网）。
from app.common.tts import Speaker
from app.common.data_paths import resolve_data_directory
from app.common.recorder import Recorder

_OPENING = (
    "Good morning. My name is your examiner and I will be your speaker today. "
    "Could you please show me your identification? Thank you. "
    "Now, let's begin with some general questions about yourself."
)


class IELTSExamDialog(QDialog):
    def __init__(self, ws: Dict[str, Any], on_save: Optional[Callable[[], None]],
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ws = ws
        self._on_save = on_save
        self.setWindowTitle("雅思口语模考")
        self.resize(900, 640)

        # 题库（按题意：所有二级场景里部署的口语题卡都是题库）
        self._queue: List[Dict[str, Any]] = self._build_queue()
        self._idx = 0
        self._phase = "idle"  # idle/asking/thinking/answering/done
        self._rec_start: float = 0.0
        self._rec_path: Optional[str] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 上半：数字人占位区
        self._stage = QLabel("（数字人占位区 · DH_live 待接入）")
        self._stage.setAlignment(Qt.AlignCenter)
        self._stage.setStyleSheet(
            "QLabel { background:#0b1220; color:#475569; font-size:" + str(FONT_BODY) + "px; }")
        self._stage.setMinimumHeight(360)
        root.addWidget(self._stage, 1)

        # 下半：流程控制
        bottom = QVBoxLayout()
        bottom.setContentsMargins(16, 12, 16, 12)
        bottom.setSpacing(8)

        self._status = QLabel("准备中…")
        self._status.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        bottom.addWidget(self._status)

        row = QHBoxLayout()
        row.setSpacing(10)
        self._start_btn = QPushButton("开始考试")
        self._start_btn.setStyleSheet(
            "QPushButton { background:#7c3aed; color:#fff; border:none; "
            "border-radius:8px; padding:8px 18px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
            "QPushButton:disabled { background:#475569; }")
        self._start_btn.setEnabled(False)
        self._start_btn.clicked.connect(self._on_start_or_finish)
        row.addWidget(self._start_btn)

        self._end_rec_btn = QPushButton("结束录音")
        self._end_rec_btn.setStyleSheet(
            "QPushButton { background:#1e293b; color:#cbd5e1; border:none; "
            "border-radius:8px; padding:8px 18px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
            "QPushButton:disabled { background:#334155; color:#64748b; }")
        self._end_rec_btn.setEnabled(False)
        self._end_rec_btn.clicked.connect(self._on_end_rec)
        row.addWidget(self._end_rec_btn)
        row.addStretch(1)

        self._timer = QLabel("00:00")
        self._timer.setStyleSheet(
            "QLabel { color:#f8fafc; font-size:" + str(FONT_XS) + "px; font-weight:800; }")
        row.addWidget(self._timer)
        bottom.addLayout(row)
        root.addLayout(bottom)

        # 本地 TTS（Kokoro）与计时器
        self._tts_on_finished: Optional[Callable[[], None]] = None
        Speaker.instance().state_changed.connect(self._on_speaker_state)
        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._on_tick)
        self._think_timer: Optional[QTimer] = None

    # ── 题目抽取（雅思标准流程）──
    def _build_queue(self) -> List[Dict[str, Any]]:
        qs = elm.collect_all_speaking_questions(self._ws)
        if not qs:
            return []
        # 按二级场景分组
        groups: Dict[str, List[Dict[str, Any]]] = {}
        for x in qs:
            card = x.get("card")
            if not isinstance(card, dict):
                continue
            key = f"{x.get('scene', '')} / {x.get('node', '')}"
            groups.setdefault(key, []).append(card)

        def take(scene_cards: List[Dict[str, Any]], n: int = 3) -> List[Dict[str, Any]]:
            return scene_cards[:n]

        part1: List[Dict[str, Any]] = []
        # 必考场景优先
        required = [k for k, v in groups.items()
                    if any(c.get("required") for c in v)]
        part2_scenes = [k for k, v in groups.items()
                        if any(str(c.get("part", "")).lower() == "lightweight"
                               or "part2" in str(c.get("part", "")).lower()
                               or "part2" in k.lower() for c in v)]
        chosen = list(required) + part2_scenes
        # 补全到 3 个场景（共 9 题）
        for k in groups:
            if k not in chosen:
                chosen.append(k)
            if len(chosen) >= 3:
                break
        for k in chosen[:3]:
            for c in take(groups[k], 3):
                part1.append({"card": c, "part": "part1",
                              "text": str(c.get("text", "") or c.get("prompt", ""))})
        # 目标 9 题，不足则补
        if len(part1) < 9:
            for k in groups:
                if k in chosen[:3]:
                    continue
                for c in take(groups[k], 3):
                    if len(part1) >= 9:
                        break
                    part1.append({"card": c, "part": "part1",
                                  "text": str(c.get("text", "") or c.get("prompt", ""))})
                if len(part1) >= 9:
                    break

        # Part2 / Part3：人物类 / 事物类 集合里挑一个二级场景，全部题目列入
        part23: List[Dict[str, Any]] = []
        target_scene: Optional[str] = None
        for k in groups:
            if any(tag in k for tag in ("人物", "事物")):
                target_scene = k
                break
        if target_scene is None and groups:
            # 退回：题目数最多的场景
            target_scene = max(groups, key=lambda k: len(groups[k]))
        if target_scene is not None:
            cards = groups[target_scene]
            for c in cards:
                is_p2 = str(c.get("part", "")).lower() == "part2" or c.get("long_answer")
                part23.append({
                    "card": c,
                    "part": "part2" if is_p2 else "part3",
                    "text": str(c.get("text", "") or c.get("prompt", "")),
                })
            # 保证 part2 在前
            part23.sort(key=lambda it: 0 if it["part"] == "part2" else 1)

        return part1 + part23

    # ── 生命周期 ──
    def showEvent(self, ev) -> None:  # noqa: N802
        super().showEvent(ev)
        self._stage.setText("（数字人占位区 · DH_live 待接入）")
        self._status.setText("考官正在做开场白…")
        self._say(_OPENING, lambda: self._start_btn.setEnabled(True))
        self._status.setText("开场白结束，可点击「开始考试」。")

    # ── 流程控制 ──
    def _on_start_or_finish(self) -> None:
        if self._phase == "done":
            self.accept()
            return
        if self._phase == "idle":
            self._start_btn.setEnabled(False)
            self._idx = 0
            self._ask_next()

    def _ask_next(self) -> None:
        if self._idx >= len(self._queue):
            return
        item = self._queue[self._idx]
        if self._idx > 0:
            prev = self._queue[self._idx - 1]
            txt = "OK"
            if prev["part"] != item["part"]:
                num = item["part"].replace("part", "")
                txt += f", let's go to part {num}"
            self._status.setText(f"考官：{txt}")
            self._say(txt, lambda: self._delay(500, self._read_current))
        else:
            self._read_current()

    def _read_current(self) -> None:
        item = self._queue[self._idx]
        part = item["part"]
        text = item["text"]
        if part == "part2":
            # 仅展示题干，不口述；计时 1 分钟思考
            self._phase = "thinking"
            self._stage.setText("【Part 2 题目】\n\n" + text)
            self._status.setText("Part 2：请准备 1 分钟…")
            self._start_think(60)
        else:
            self._phase = "asking"
            self._stage.setText(text)
            self._status.setText(f"考官正在念第 {self._idx + 1} 题…")
            self._say(text, lambda: self._delay(1000, self._begin_answering))

    def _begin_answering(self) -> None:
        self._phase = "answering"
        self._status.setText("请开始回答（可点击「结束录音」）")
        self._end_rec_btn.setEnabled(True)
        self._rec_start = datetime.now().timestamp()
        Recorder.instance().start()
        self._set_time(0)
        self._tick.start()

    def _on_end_rec(self) -> None:
        if self._phase != "answering":
            return
        self._end_rec_btn.setEnabled(False)
        self._tick.stop()
        path = Recorder.instance().stop("")
        elapsed = int(datetime.now().timestamp() - self._rec_start)
        rec_part = self._queue[self._idx].get("part")
        if path:
            self._save_recording(self._queue[self._idx]["card"], path, elapsed)
        self._idx += 1
        # 埋点：单题录音结束（携带 part，供每日计划按 Part1 / Part2&3 分别计数）
        record(RECORDING_DONE, meta={"part": rec_part})
        if self._idx >= len(self._queue):
            self._phase = "done"
            self._stage.setText("考试结束，感谢参加。")
            self._status.setText("全部题目已完成。")
            self._start_btn.setText("结束考试")
            self._start_btn.setEnabled(True)
            # 埋点：口语考试完成
            record(SPEAKING_DONE)
        else:
            self._ask_next()

    def _save_recording(self, card: Dict[str, Any], path: str, elapsed: int) -> None:
        cid = str(card.get("id") or re.sub(r"\W+", "_",
                                           str(card.get("text", "")))[:40])
        rec_dir = os.path.join(resolve_data_directory(), "media",
                               "speaking_rec", cid)
        os.makedirs(rec_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        dst = os.path.join(rec_dir, f"rec_{ts}.wav")
        try:
            import shutil
            shutil.move(path, dst)
        except Exception:  # noqa: BLE001
            dst = path
        from app.common.data_paths import normalize_media_ref

        rel = normalize_media_ref(dst)
        recs = card.setdefault("recordings", [])
        recs.append({"path": rel, "ts": ts, "time": elapsed,
                     "mode": "ielts"})
        if callable(self._on_save):
            self._on_save()

    # ── 计时 ──
    def _start_think(self, secs: int) -> None:
        self._think_left = secs
        self._set_time(secs)
        self._tick.start()
        self._think_timer = QTimer(self)
        self._think_timer.setSingleShot(True)
        self._think_timer.timeout.connect(self._begin_answering)
        self._think_timer.start(secs * 1000)

    def _on_tick(self) -> None:
        if self._phase == "thinking":
            self._think_left = max(0, self._think_left - 1)
            self._set_time(self._think_left)
            if self._think_left <= 0:
                self._tick.stop()
        else:
            elapsed = int(datetime.now().timestamp() - self._rec_start)
            self._set_time(elapsed)

    def _set_time(self, secs: int) -> None:
        m, s = divmod(max(0, secs), 60)
        self._timer.setText(f"{m:02d}:{s:02d}")

    def _delay(self, ms: int, cb: Callable[[], None]) -> None:
        QTimer.singleShot(ms, cb)

    # ── TTS（本地 Kokoro，离线）──
    def _say(self, text: str, on_finished: Callable[[], None]) -> None:
        self._tts_on_finished = on_finished
        sp = Speaker.instance()
        if not sp.available:
            # 无本地语音模型：直接推进流程（不阻塞考试）
            QTimer.singleShot(50, self._fire_tts_done)
            return
        sp.play(text)

    def _on_speaker_state(self, state: str) -> None:
        # 仅在本地语音播放结束（idle）且本对话框等待回调时，推进流程。
        if state == "idle":
            self._fire_tts_done()

    def _fire_tts_done(self) -> None:
        cb = self._tts_on_finished
        self._tts_on_finished = None
        if cb:
            cb()


if __name__ == "__main__":
    import sys
    app = QApplication(sys.argv)
    dlg = IELTSExamDialog({}, None)
    dlg.exec_()
