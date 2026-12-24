"""与「洞察天下」一致的顶部加载提示：旋转字符 + 不确定进度条 + 可选等待光标。"""

from __future__ import annotations

from typing import Callable, Optional

from PySide2.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide2.QtWidgets import QApplication, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QProgressBar, QWidget


class InsightStyleLoadingRow(QWidget):
    """水平条：◐◓… + 文案 + 细进度条（range 0,0 为跑马不确定）。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._spin_frames = ["◐", "◓", "◑", "◒"]
        self._spin_idx = 0
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(120)
        self._spin_timer.timeout.connect(self._tick_spinner)
        self._wait_cursor = False
        self._message = "加载中…"

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self._label = QLabel("")
        self._label.setStyleSheet("font-size:12px; color:#93c5fd; padding-left:4px;")
        self._bar = QProgressBar(self)
        self._bar.setRange(0, 0)
        self._bar.setTextVisible(False)
        self._bar.setFixedHeight(6)
        self._bar.setFixedWidth(120)
        lay.addWidget(self._label, 0)
        lay.addWidget(self._bar, 0)
        lay.addStretch(1)
        self.setVisible(False)

    def start(self, message: str = "加载中…", *, wait_cursor: bool = False) -> None:
        self._message = message or "加载中…"
        self._wait_cursor = bool(wait_cursor)
        self._spin_idx = 0
        self._label.setText(f"{self._spin_frames[self._spin_idx]} {self._message}")
        self._label.setVisible(True)
        self._bar.setVisible(True)
        self.setVisible(True)
        self._spin_timer.start()
        if self._wait_cursor:
            QApplication.setOverrideCursor(Qt.WaitCursor)

    def stop(self) -> None:
        self._spin_timer.stop()
        self._label.clear()
        self._label.setVisible(False)
        self._bar.setVisible(False)
        self.setVisible(False)
        if self._wait_cursor:
            QApplication.restoreOverrideCursor()
            self._wait_cursor = False

    def _tick_spinner(self) -> None:
        if not self.isVisible():
            return
        self._spin_idx = (self._spin_idx + 1) % len(self._spin_frames)
        self._label.setText(f"{self._spin_frames[self._spin_idx]} {self._message}")


class InsightStyleLoadingCenter(QWidget):
    """大块居中「加载中…」文案（与洞察天下信息流占位一致）。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._label = QLabel("加载中…")
        self._label.setAlignment(Qt.AlignCenter)
        self._label.setStyleSheet("font-size:16px; color:#93c5fd; font-weight:700;")
        lay = QHBoxLayout(self)
        lay.addStretch(1)
        lay.addWidget(self._label, 0)
        lay.addStretch(1)

    def set_text(self, text: str) -> None:
        self._label.setText(text or "加载中…")


class NavLoadingFadeController:
    """导航过渡页渐显/渐隐。"""

    def __init__(self, page: QWidget) -> None:
        self._page = page
        self._effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(self._effect)
        self._effect.setOpacity(0.0)
        self._anim: Optional[QPropertyAnimation] = None

    def set_opacity(self, value: float) -> None:
        self._effect.setOpacity(max(0.0, min(1.0, float(value))))

    def fade_in(self, duration: int = 300, on_finished: Optional[Callable[[], None]] = None) -> None:
        self._run(0.0, 1.0, duration, on_finished)

    def fade_out(self, duration: int = 280, on_finished: Optional[Callable[[], None]] = None) -> None:
        self._run(1.0, 0.0, duration, on_finished)

    def _run(
        self,
        start: float,
        end: float,
        duration: int,
        on_finished: Optional[Callable[[], None]],
    ) -> None:
        if self._anim is not None:
            self._anim.stop()
        self._effect.setOpacity(start)
        anim = QPropertyAnimation(self._effect, b"opacity", self._page)
        anim.setDuration(max(80, int(duration)))
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        if on_finished is not None:
            anim.finished.connect(on_finished)
        anim.start()
        self._anim = anim
