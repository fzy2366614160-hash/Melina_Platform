"""截图翻译模块。

截屏选区 → OCR + 翻译（多模态大模型）→ 结果展示 + 一键加词。
"""

from __future__ import annotations

import base64
import os
from typing import Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtGui import QColor, QGuiApplication, QMouseEvent, QPainter, QPen, QPixmap
from PySide2.QtWidgets import (
    QApplication,
    QLabel,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)


class ScreenshotOverlay(QWidget):
    """全屏半透明遮罩 + 选区橡皮筋。"""

    region_captured = Signal(object)  # QPixmap

    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setCursor(Qt.CrossCursor)

        screen = QGuiApplication.primaryScreen()
        self._geo = screen.geometry()
        self.setGeometry(self._geo)

        self._origin = None
        self._end = None
        self._dragging = False

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._origin = event.pos()
            self._end = event.pos()
            self._dragging = True
        elif event.button() == Qt.RightButton:
            self.close()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            self._end = event.pos()
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and self._dragging:
            self._dragging = False
            self._end = event.pos()
            self.update()
            self._capture()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        # PySide2 无 Qt.rgba，使用 QColor(r,g,b,a)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 120))
        if self._origin and self._end:
            rect = self._rect_from_points()
            painter.setCompositionMode(QPainter.CompositionMode_Clear)
            painter.fillRect(rect, QColor(0, 0, 0, 0))
            painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
            pen = QPen(QColor(37, 99, 235), 2)
            painter.setPen(pen)
            painter.drawRect(rect)

    def _rect_from_points(self):
        from PySide2.QtCore import QRect

        x = min(self._origin.x(), self._end.x())
        y = min(self._origin.y(), self._end.y())
        w = abs(self._end.x() - self._origin.x())
        h = abs(self._end.y() - self._origin.y())
        return QRect(x, y, w, h)

    def _capture(self) -> None:
        if not self._origin or not self._end:
            self.close()
            return
        rect = self._rect_from_points()
        if rect.width() < 10 or rect.height() < 10:
            self.close()
            return
        screen = QGuiApplication.primaryScreen()
        full = screen.grabWindow(0)
        # 截取选区
        global_pos = self.mapToGlobal(rect.topLeft())
        cropped = full.copy(global_pos.x() - self._geo.x(), global_pos.y() - self._geo.y(), rect.width(), rect.height())
        self.region_captured.emit(cropped)
        self.close()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self.close()


class ScreenshotTranslator(QWidget):
    """截图翻译器：截屏 → OCR → 翻译。"""

    translate_done = Signal(dict)
    add_word_requested = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("截图翻译")
        self.resize(400, 300)
        self.setStyleSheet("background:#0b1220; color:#e2e8f0;")

        layout = QVBoxLayout(self)

        btn = QPushButton("截图翻译（框选区域）")
        btn.setStyleSheet("QPushButton { background:#2563eb; color:white; border:none; border-radius:6px; padding:8px; }")
        btn.clicked.connect(self._start_capture)
        layout.addWidget(btn)

        self._result = QTextBrowser()
        self._result.setStyleSheet("QTextBrowser { background:#0f172a; color:#e2e8f0; border:1px solid #334155; border-radius:6px; }")
        layout.addWidget(self._result, 1)

        self._overlay: Optional[ScreenshotOverlay] = None

    def _start_capture(self) -> None:
        self._overlay = ScreenshotOverlay()
        self._overlay.region_captured.connect(self._on_captured)
        self._overlay.showFullScreen()

    def _on_captured(self, pixmap: QPixmap) -> None:
        """截图完成 → OCR + 翻译。"""
        self.show()
        self.raise_()
        self._result.setPlainText("正在识别和翻译…")

        # 转换为 base64
        from PySide2.QtCore import QBuffer, QByteArray

        buf = QBuffer()
        buf.open(QBuffer.ReadWrite)
        pixmap.save(buf, "PNG")
        image_b64 = base64.b64encode(buf.data()).decode("ascii")

        try:
            from app.apps.english_learning.ai_analyzer import ocr_translate

            result = ocr_translate(image_b64)
            self.translate_done.emit(result)
            recognized = result.get("recognized_text", "")
            translated = result.get("translated_text", "")
            words = result.get("detected_words", [])
            html = f"<h3>识别文本</h3><p>{recognized}</p>"
            html += f"<h3>翻译</h3><p>{translated}</p>"
            if words:
                html += "<h3>生词</h3><ul>"
                for w in words:
                    html += f"<li><a href='word:{w}'>{w}</a></li>"
                html += "</ul>"
            self._result.setHtml(html)
        except ValueError as e:
            self._result.setHtml(f"<p style='color:#f59e0b'>{e}</p>")
        except Exception as e:
            self._result.setHtml(f"<p style='color:#ef4444'>翻译失败: {e}</p>")

    def _on_link(self, url) -> None:
        """点击生词链接 → 加入词库。"""
        if url.toString().startswith("word:"):
            word = url.toString().replace("word:", "")
            self.add_word_requested.emit(word)
