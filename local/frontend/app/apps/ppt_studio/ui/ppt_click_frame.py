"""可点击 Frame。"""

from __future__ import annotations

from typing import Callable, Optional

from PySide2.QtCore import Qt
from PySide2.QtWidgets import QFrame


class PptClickFrame(QFrame):
    def __init__(self, on_click: Optional[Callable[[], None]] = None, parent=None) -> None:
        super().__init__(parent)
        self._on_click = on_click
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton and self._on_click:
            self._on_click()
            event.accept()
            return
        super().mousePressEvent(event)
