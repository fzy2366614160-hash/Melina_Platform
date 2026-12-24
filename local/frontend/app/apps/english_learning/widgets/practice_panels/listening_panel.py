"""听力练习面板。

播放单词/例句音频 → 用户拼写 → 判定对错 → 更新复习数据。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide2.QtCore import Qt, QUrl, Signal
from PySide2.QtGui import QDesktopServices
from PySide2.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QProgressBar,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..learning_events import record, LISTENING_DONE

from app.apps.english_learning import theme as el_theme
from app.common.typography import FONT_BODY, FONT_FAMILY


class ListeningPanel(QWidget):
    """听力练习：听音频 → 拼写。"""

    practice_done = Signal(str, float)  # (type, score)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._items: List[Dict[str, Any]] = []
        self._cursor = 0
        self._correct = 0
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        title = QLabel("听力练习")
        title.setStyleSheet(el_theme.section_title_css())
        root.addWidget(title, 0)

        self._progress = QProgressBar()
        self._progress.setFixedHeight(10)
        self._progress.setTextVisible(False)
        self._progress.setStyleSheet(
            f"QProgressBar {{ background:{el_theme.BG_INPUT}; border:none; border-radius:4px; }}"
            f"QProgressBar::chunk {{ background:{el_theme.PRIMARY}; border-radius:4px; }}"
        )
        root.addWidget(self._progress, 0)

        self._info = QLabel("点击「开始」载入今日听力材料")
        self._info.setStyleSheet(el_theme.body_label_css(muted=True))
        root.addWidget(self._info, 0)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self._btn_start = QPushButton("开始")
        self._btn_play = QPushButton("播放音频")
        self._btn_play.setEnabled(False)
        self._btn_start.setStyleSheet(
            f"QPushButton {{ font-family:'{FONT_FAMILY}'; font-size:{FONT_BODY}px; font-weight:700; "
            f"background:{el_theme.OK}; color:white; border:none; border-radius:8px; padding:10px 16px; }}"
            f"QPushButton:hover {{ background:#15803d; }}"
        )
        self._btn_play.setStyleSheet(el_theme.btn_primary_qss())
        self._btn_start.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._btn_play.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        btn_row.addWidget(self._btn_start, 1)
        btn_row.addWidget(self._btn_play, 1)
        root.addLayout(btn_row)

        self._input = QLineEdit()
        self._input.setPlaceholderText("输入你听到的单词/句子…")
        self._input.setStyleSheet(el_theme.dialog_input_qss())
        self._input.returnPressed.connect(self._check_answer)
        root.addWidget(self._input, 0)

        self._btn_submit = QPushButton("提交")
        self._btn_submit.setStyleSheet(el_theme.btn_primary_qss())
        self._btn_submit.clicked.connect(self._check_answer)
        root.addWidget(self._btn_submit, 0)

        self._feedback = QTextBrowser()
        self._feedback.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._feedback.setStyleSheet(
            f"QTextBrowser {{ background:{el_theme.BG_INPUT}; color:{el_theme.TEXT}; "
            f"border:none; border-radius:8px; padding:10px; "
            f"font-family:'{FONT_FAMILY}'; font-size:{FONT_BODY}px; }}"
        )
        root.addWidget(self._feedback, 1)

        self._btn_start.clicked.connect(self._start)
        from app.common.tts import Speaker

        Speaker.instance().info.connect(self._on_tts_info)

    def load_items(self, items: List[Dict[str, Any]]) -> None:
        self._items = items or []

    def _start(self) -> None:
        if not self._items:
            self._info.setText("今日无听力材料")
            return
        self._cursor = 0
        self._correct = 0
        self._progress.setMaximum(len(self._items))
        self._feedback.clear()
        self._btn_play.setEnabled(True)
        self._next()

    def _next(self) -> None:
        if self._cursor >= len(self._items):
            score = (self._correct / max(1, len(self._items))) * 100
            self._feedback.append(f"<b style='color:{el_theme.OK}'>完成！得分: {score:.0f}%</b>")
            self.practice_done.emit("listening", score)
            return
        self._progress.setValue(self._cursor + 1)
        self._info.setText(f"第 {self._cursor + 1} / {len(self._items)} 题")
        self._input.clear()
        self._input.setFocus()
        self._play_audio()

    def _play_audio(self) -> None:
        if self._cursor >= len(self._items):
            return
        item = self._items[self._cursor]
        audio = str(item.get("audio", "") or "").strip()
        if audio:
            from app.common.data_paths import resolve_data_directory
            import os

            data_dir = resolve_data_directory()
            full = audio if os.path.isabs(audio) else os.path.join(data_dir, audio)
            QDesktopServices.openUrl(QUrl.fromLocalFile(full))
        else:
            from app.common.tts import Speaker

            Speaker.instance().play(str(item.get("text") or ""))

    def _on_tts_info(self, msg: str) -> None:
        if msg:
            self._feedback.append(msg)

    def _check_answer(self) -> None:
        if self._cursor >= len(self._items):
            return
        item = self._items[self._cursor]
        answer = str(item.get("text", "")).strip()
        user = self._input.text().strip()
        if user.lower() == answer.lower():
            self._correct += 1
            self._feedback.append(f"<span style='color:{el_theme.OK}'>✓ 正确: {answer}</span>")
        else:
            self._feedback.append(
                f"<span style='color:{el_theme.DANGER}'>✗ 正确答案: {answer}</span>  你的: {user}"
            )
        self._cursor += 1
        # 埋点：完成一道听力题
        record(LISTENING_DONE)
        self._next()
