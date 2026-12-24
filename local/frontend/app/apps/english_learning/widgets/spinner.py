# -*- coding: utf-8 -*-
"""轻量级 CSS-free 旋转加载动画（纯 QPainter 绘制，无外部资源依赖）。"""

from __future__ import annotations

from PySide2.QtCore import Property, QPropertyAnimation, Qt
from PySide2.QtGui import QColor, QPainter, QPen
from PySide2.QtWidgets import QWidget


class Spinner(QWidget):
    """圆环旋转加载动画。"""

    def __init__(self, color: str = "#3b82f6", size: int = 26, thickness: int = 3, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._size = size
        self._color = QColor(color)
        self._thickness = thickness
        self._angle = 0
        self.setFixedSize(size, size)

        self._anim = QPropertyAnimation(self, b"angle")
        self._anim.setStartValue(0)
        self._anim.setEndValue(360)
        self._anim.setDuration(900)
        self._anim.setLoopCount(-1)
        self._anim.start()

    def get_angle(self) -> int:
        return self._angle

    def set_angle(self, value: int) -> None:
        self._angle = value
        self.update()

    angle = Property(int, get_angle, set_angle)

    def paintEvent(self, _event) -> None:
        from PySide2.QtCore import QRectF

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(self.width() / 2, self.height() / 2)
        painter.rotate(self._angle)
        r = self._size / 2 - self._thickness
        pen = QPen(self._color, self._thickness)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.drawArc(QRectF(-r, -r, r * 2, r * 2), 0, 300 * 16)
        painter.end()
