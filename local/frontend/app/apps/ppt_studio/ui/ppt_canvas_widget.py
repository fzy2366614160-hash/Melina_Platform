"""基于 Slide Structure Model 的画布渲染（背景 / 矢量 / 图片 / 文本）。"""

from __future__ import annotations

import os
from typing import Dict, List, Optional, Tuple

from PySide2.QtCore import Qt, QTimer, QRect, QRectF
from PySide2.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap
from PySide2.QtWidgets import QFrame, QLabel

from app.apps.ppt_studio.model.slide_model import ElementKind, SlideElement, SlideStructure


class PptCanvasWidget(QFrame):
    """中间编辑画布：背景 + 矢量形状 + 图片 + 文本分层渲染。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("pptCanvas")
        self.setMinimumHeight(320)
        self.setStyleSheet("QFrame#pptCanvas{border:1px solid #cbd5e1;border-radius:4px;}")
        self._slide: Optional[SlideStructure] = None
        self._is_blank = True
        self._use_fallback = False
        self._fallback_applied = False
        self._paint_elements: List[SlideElement] = []
        self._text_labels: List[Tuple[SlideElement, QLabel]] = []
        self._placeholder = QLabel(self)
        self._placeholder.setAlignment(Qt.AlignCenter)
        self._placeholder.setStyleSheet("color:#94a3b8;font-size:14px;background:transparent;")
        self._placeholder.setText("空白画布\n在底部输入「这一页要讲什么」，AI 将自动生成页面结构")

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._relayout_text()

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        QTimer.singleShot(0, self._relayout_text)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        super().paintEvent(event)
        if self._is_blank or self._slide is None:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

        cw, ch = max(self.width(), 1), max(self.height(), 1)
        self._paint_background(painter, cw, ch)

        if self._use_fallback:
            painter.end()
            return

        for el in self._paint_elements:
            rect = self._el_rect(el, cw, ch)
            if el.kind == ElementKind.IMAGE:
                self._paint_image(painter, el, rect)
            elif el.kind == ElementKind.SHAPE:
                self._paint_shape(painter, el, rect)
        painter.end()

    def show_blank(self) -> None:
        self._slide = None
        self._is_blank = True
        self._use_fallback = False
        self._paint_elements.clear()
        self._clear_text_labels()
        self._placeholder.setText("空白画布\n在底部输入「这一页要讲什么」，AI 将自动生成页面结构")
        self._placeholder.show()
        self.update()

    def show_slide(self, slide: Optional[SlideStructure]) -> None:
        self._clear_text_labels()
        self._paint_elements.clear()

        if slide is None:
            self.show_blank()
            return

        self._slide = slide
        self._is_blank = False
        self._fallback_applied = False
        self._placeholder.hide()

        paint_els, text_els = self._partition_elements(slide)
        if paint_els or text_els:
            self._use_fallback = False
            self._paint_elements = paint_els
            for el in text_els:
                lbl = self._create_text_label(el)
                self._text_labels.append((el, lbl))
        else:
            self._use_fallback = True
            self._build_fallback_labels(slide)

        self._relayout_text()
        self.update()
        QTimer.singleShot(0, self._relayout_text)

    def _partition_elements(
        self, slide: SlideStructure
    ) -> Tuple[List[SlideElement], List[SlideElement]]:
        paint_els: List[SlideElement] = []
        text_els: List[SlideElement] = []
        for el in slide.elements:
            if el.text.strip():
                text_els.append(el)
            elif el.kind == ElementKind.IMAGE and el.image_path and os.path.isfile(el.image_path):
                paint_els.append(el)
            elif el.kind == ElementKind.SHAPE and self._shape_visible(el):
                paint_els.append(el)
        paint_els.sort(key=lambda e: int((e.meta or {}).get("z", 0)))
        text_els.sort(key=lambda e: int((e.meta or {}).get("z", 0)))
        return paint_els, text_els

    def _shape_visible(self, el: SlideElement) -> bool:
        fill = (el.meta or {}).get("fill") or {}
        line = (el.meta or {}).get("line") or {}
        if fill.get("type") in ("solid", "gradient", "picture") and (
            fill.get("color") or fill.get("stops") or fill.get("image_path")
        ):
            return True
        if line.get("color") and int(line.get("width") or 0) > 0:
            return True
        return False

    def _build_fallback_labels(self, slide: SlideStructure) -> None:
        title = QLabel(slide.title or slide.primary_title(), self)
        title.setWordWrap(True)
        title.setStyleSheet("color:#0f172a;font-weight:700;background:transparent;")
        title.setFont(QFont("", 22, QFont.Bold))
        title.setProperty("ppt_role", "title")
        self._text_labels.append((None, title))  # type: ignore[arg-type]

        if slide.body.strip():
            body = QLabel(slide.body, self)
            body.setWordWrap(True)
            body.setStyleSheet("color:#334155;background:transparent;")
            body.setFont(QFont("", 13))
            body.setProperty("ppt_role", "body")
            self._text_labels.append((None, body))  # type: ignore[arg-type]

    def _create_text_label(self, el: SlideElement) -> QLabel:
        lbl = QLabel(el.text, self)
        lbl.setWordWrap(True)
        align = Qt.AlignLeft | Qt.AlignTop
        if el.align == "center":
            align = Qt.AlignHCenter | Qt.AlignTop
        lbl.setAlignment(align)

        style = (el.meta or {}).get("text_style") or {}
        font_size = int(style.get("font_size_pt") or 0)
        if el.kind == ElementKind.TITLE:
            font_size = font_size or 22
        elif el.kind == ElementKind.SUBTITLE:
            font_size = font_size or 16
        else:
            font_size = font_size or 12

        font = QFont(str(style.get("font_name") or ""), font_size)
        font.setBold(bool(style.get("bold")) or el.kind == ElementKind.TITLE)
        lbl.setFont(font)

        color = style.get("color") or "#0f172a"
        if el.kind == ElementKind.SUBTITLE:
            color = style.get("color") or "#475569"
        lbl.setStyleSheet(f"color:{color};background:transparent;")
        return lbl

    def _clear_text_labels(self) -> None:
        for _, w in self._text_labels:
            w.deleteLater()
        self._text_labels.clear()

    def _el_rect(self, el: SlideElement, cw: int, ch: int) -> QRect:
        left = int(cw * el.x / 100.0)
        top = int(ch * el.y / 100.0)
        width = max(2, int(cw * el.width / 100.0))
        height = max(2, int(ch * el.height / 100.0))
        return QRect(left, top, width, height)

    def _paint_background(self, painter: QPainter, cw: int, ch: int) -> None:
        bg = (self._slide.background if self._slide else {}) or {}
        btype = bg.get("type", "solid")

        if btype == "picture" and bg.get("image_path") and os.path.isfile(bg["image_path"]):
            pix = QPixmap(bg["image_path"])
            if not pix.isNull():
                painter.drawPixmap(QRect(0, 0, cw, ch), pix.scaled(cw, ch, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
                return

        if btype == "gradient" and bg.get("stops"):
            grad = QLinearGradient(0, 0, cw, ch)
            stops = bg["stops"]
            for i, stop in enumerate(stops):
                pos = i / max(len(stops) - 1, 1)
                grad.setColorAt(pos, QColor(stop.get("color") or "#FFFFFF"))
            painter.fillRect(0, 0, cw, ch, QBrush(grad))
            return

        color = bg.get("color") or "#FFFFFF"
        painter.fillRect(0, 0, cw, ch, QColor(color))

    def _paint_image(self, painter: QPainter, el: SlideElement, rect: QRect) -> None:
        if not el.image_path or not os.path.isfile(el.image_path):
            return
        pix = QPixmap(el.image_path)
        if pix.isNull():
            return
        painter.drawPixmap(rect, pix.scaled(rect.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _paint_shape(self, painter: QPainter, el: SlideElement, rect: QRectF | QRect) -> None:
        meta = el.meta or {}
        fill = meta.get("fill") or {}
        line = meta.get("line") or {}
        rectf = QRectF(rect)

        if fill.get("type") == "picture" and fill.get("image_path") and os.path.isfile(fill["image_path"]):
            pix = QPixmap(fill["image_path"])
            if not pix.isNull():
                painter.drawPixmap(rect, pix.scaled(rect.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
                return

        if fill.get("type") == "gradient" and fill.get("stops"):
            grad = QLinearGradient(rectf.topLeft(), rectf.bottomRight())
            for i, stop in enumerate(fill["stops"]):
                grad.setColorAt(i / max(len(fill["stops"]) - 1, 1), QColor(stop.get("color") or "#CCCCCC"))
            painter.setBrush(QBrush(grad))
        elif fill.get("type") == "solid" and fill.get("color"):
            painter.setBrush(QBrush(QColor(fill["color"])))
        else:
            painter.setBrush(Qt.NoBrush)

        pen_color = line.get("color")
        raw_w = int(line.get("width") or 0)
        pen_width = max(1, raw_w // 12700) if raw_w else 0
        if pen_color and int(line.get("width") or 0) > 0:
            painter.setPen(QPen(QColor(pen_color), pen_width))
        else:
            painter.setPen(Qt.NoPen)

        auto = str(meta.get("auto_shape") or "rect")
        if auto == "line" or str(meta.get("shape_type", "")).endswith("LINE"):
            painter.setPen(QPen(QColor(pen_color or "#999999"), max(1, pen_width)))
            painter.drawLine(rectf.topLeft(), rectf.bottomRight())
        elif "OVAL" in auto.upper() or "ELLIPSE" in auto.upper():
            painter.drawEllipse(rectf)
        else:
            painter.drawRoundedRect(rectf, 4, 4)

    def _relayout_text(self) -> None:
        if self._is_blank:
            self._placeholder.setGeometry(0, 0, max(self.width(), 1), max(self.height(), 1))
            return

        cw = max(self.width(), 200)
        ch = max(self.height(), 200)

        if self._use_fallback:
            y = 40
            content_w = cw - 80
            for _, widget in self._text_labels:
                role = widget.property("ppt_role")
                if role == "title":
                    widget.setGeometry(40, y, content_w, 60)
                    y += 70
                elif role == "body":
                    widget.setGeometry(40, y, content_w, max(80, ch - y - 50))
                widget.show()
                widget.raise_()
            return

        for el, widget in self._text_labels:
            if el is None:
                continue
            rect = self._el_rect(el, cw, ch)
            widget.setGeometry(rect)
            widget.show()
            widget.raise_()

        if (
            not self._use_fallback
            and not self._fallback_applied
            and self._slide
            and not self._text_labels
            and not self._paint_elements
        ):
            self._fallback_applied = True
            self._use_fallback = True
            self._build_fallback_labels(self._slide)
            self._relayout_text()
