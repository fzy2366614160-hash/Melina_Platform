"""例句复习（例句学习）界面。

与短语复习不同，例句不按依赖词分组，而是「一个例句一个例句」轮播：
  - 展示例句原文（可朗读）；
  - 下方文本框，用户需与原文「一模一样」地打出（字符串比对，归一化后比较）；
  - 两个按钮『暂未记住』『已记住』始终可点，但输入与原文不符时点击会提示「例句输入错误」；
  - 输入正确后才允许进入下一句；
  - 已记住 → 该例句更新遗忘曲线（SM-2）。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
import re
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .learning_events import record, SENTENCE_STUDIED

from app.apps.english_learning import model as elm
from app.apps.english_learning import review_scheduler as rs
from app.apps.english_learning import tts_service as tts


def _normalize(text: str) -> str:
    """归一化用于比对：去首尾空白、折叠空白、去标点、小写。"""
    s = (text or "").strip().lower()
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"[^\w\s]", "", s)
    return s


class SentenceStudyWidget(QWidget):
    finished = Signal()

    def __init__(
        self,
        ws: Dict[str, Any],
        on_save: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._ws = ws
        self._on_save = on_save
        self._queue: List[Dict[str, Any]] = [
            s for s in (ws.get("sentences_v2") or []) if elm.sentence_display_text(s)
        ]
        self._current: Optional[Dict[str, Any]] = None
        self._build_ui()
        self._next()

    # ── UI ──
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        top = QWidget()
        top.setStyleSheet("background:#0f172a; border-bottom:1px solid #334155;")
        th = QHBoxLayout(top)
        th.setContentsMargins(12, 8, 12, 8)
        back = QPushButton("← 返回")
        back.setCursor(Qt.PointingHandCursor)
        back.setStyleSheet(
            "QPushButton { background:#1e293b; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:8px; padding:4px 14px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
            "QPushButton:hover { border-color:#3b82f6; }"
        )
        back.clicked.connect(self.finished.emit)
        self._progress = QLabel("")
        self._progress.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        th.addWidget(back)
        th.addStretch(1)
        th.addWidget(self._progress)
        root.addWidget(top, 0)

        body = QWidget()
        body.setStyleSheet("background:#0b1220;")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(24, 20, 24, 20)
        bl.setSpacing(16)

        self._sentence = QLabel("")
        self._sentence.setWordWrap(True)
        self._sentence.setStyleSheet(
            "font-size:" + str(FONT_H3) + "px; font-weight:800; color:#f8fafc; line-height:1.5; padding:8px;"
        )
        bl.addWidget(self._sentence)

        speak = QPushButton("🔊 朗读例句")
        speak.setCursor(Qt.PointingHandCursor)
        speak.setStyleSheet(
            "QPushButton { background:#1e293b; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:8px; padding:6px 14px; font-size:" + str(FONT_XS) + "px; }"
            "QPushButton:hover { border-color:#3b82f6; }"
        )
        speak.clicked.connect(self._on_speak)
        bl.addWidget(speak, 0, Qt.AlignLeft)

        self._edit = QLineEdit()
        self._edit.setPlaceholderText("请在此一模一样地打出上面的例句…")
        self._edit.setStyleSheet(
            "QLineEdit { background:#111c33; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:10px; padding:10px 12px; font-size:" + str(FONT_BODY) + "px; }"
        )
        self._edit.returnPressed.connect(self._try_advance)
        bl.addWidget(self._edit, 0)

        self._hint = QLabel("")
        self._hint.setStyleSheet(label_css(FONT_XS, "#ef4444", extra="min-height:18px"))
        bl.addWidget(self._hint, 0)

        bl.addStretch(1)
        root.addWidget(body, 1)

        bottom = QWidget()
        bottom.setStyleSheet("background:#0f172a; border-top:1px solid #334155;")
        bh = QHBoxLayout(bottom)
        bh.setContentsMargins(16, 12, 16, 12)
        bh.setSpacing(16)
        self._btn_not = QPushButton("暂未记住")
        self._btn_ok = QPushButton("已记住")
        for b, color in ((self._btn_not, "#f59e0b"), (self._btn_ok, "#22c55e")):
            b.setMinimumHeight(54)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton {{ background:{color}; color:#0b1220; border:none;"
                f" border-radius:12px; font-size:" + str(FONT_BODY) + "px; font-weight:800; }}"
                f"QPushButton:hover {{ background:{color}; }}"
            )
        self._btn_not.clicked.connect(self._on_not_remembered)
        self._btn_ok.clicked.connect(self._on_remembered)
        bh.addStretch(1)
        bh.addWidget(self._btn_not)
        bh.addWidget(self._btn_ok)
        bh.addStretch(1)
        root.addWidget(bottom, 0)

    # ── 流程 ──
    def _next(self) -> None:
        if not self._queue:
            self._show_done()
            return
        self._current = self._queue.pop(0)
        total = len(self._queue) + 1
        self._progress.setText(f"第 {total - len(self._queue)} / {total} 句")
        self._sentence.setText(elm.sentence_display_text(self._current))
        self._edit.setText("")
        self._hint.setText("")

    def _on_speak(self) -> None:
        if not self._current:
            return
        if not tts.speak(elm.sentence_display_text(self._current), blocking=False):
            err = tts.last_speak_error() or "TTS 播放失败"
            self._hint.setText(err)

    def _matched(self) -> bool:
        if not self._current:
            return False
        target = _normalize(elm.sentence_display_text(self._current))
        typed = _normalize(self._edit.text())
        return bool(target) and target == typed

    def _try_advance(self) -> None:
        # 回车直接尝试推进：正确则进入下一句，错误则提示
        if self._matched():
            self._on_remembered()
        else:
            self._hint.setText("例句输入错误：请与原文逐字一致（忽略大小写与标点）。")

    def _on_not_remembered(self) -> None:
        if not self._matched():
            self._hint.setText("例句输入错误：请先一模一样打出例句，再选择记忆状态。")
            return
        if self._current:
            self._queue.append(self._current)  # 重新打入队尾
        self._next()

    def _on_remembered(self) -> None:
        if not self._matched():
            self._hint.setText("例句输入错误：请先一模一样打出例句，再选择记忆状态。")
            return
        if self._current:
            rs.ensure_review(self._current)
            rs.update_review(self._current, 5)
            if self._on_save:
                self._on_save()
            # 埋点：例句学习完成
            record(SENTENCE_STUDIED, ref_id=self._current.get("ref_id"))
        self._next()

    def _show_done(self) -> None:
        self._progress.setText("")
        self._sentence.setText("🎉 本次例句复习完成")
        self._edit.hide()
        self._hint.setText("点击左上角「← 返回」回到例句表。")
        self._btn_not.setEnabled(False)
        self._btn_ok.setEnabled(False)
