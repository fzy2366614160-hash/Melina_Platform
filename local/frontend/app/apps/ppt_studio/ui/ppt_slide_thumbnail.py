"""幻灯片缩略图（复用画布绘制逻辑）。"""

from __future__ import annotations

from typing import Optional

from PySide2.QtWidgets import QFrame, QVBoxLayout

from app.apps.ppt_studio.model.slide_model import SlideStructure
from app.apps.ppt_studio.ui.ppt_canvas_widget import PptCanvasWidget


class PptSlideThumbnail(QFrame):
    """左侧胶片条缩略图。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setStyleSheet("background:transparent;border:none;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._canvas = PptCanvasWidget(self)
        self._canvas.setMinimumHeight(56)
        self._canvas.setMaximumHeight(56)
        lay.addWidget(self._canvas)

    def set_slide(self, slide: Optional[SlideStructure]) -> None:
        if slide is None:
            self._canvas.show_blank()
        else:
            self._canvas.show_slide(slide)

    def set_selected(self, selected: bool) -> None:
        border = "#3B82F6" if selected else "#2A3446"
        self.setStyleSheet(f"background:transparent;border:2px solid {border};border-radius:6px;")
