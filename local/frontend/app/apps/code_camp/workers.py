"""Code Camp 后台请求。窗口和练习页共用，避免各自再写一个 QThread。"""

from __future__ import annotations

from typing import Any, Callable

from PySide2.QtCore import QThread, Signal


class ApiWorker(QThread):
    finished = Signal(object)
    error = Signal(str)

    def __init__(self, fn: Callable[[], Any]) -> None:
        super().__init__()
        self._fn = fn

    def run(self) -> None:
        try:
            self.finished.emit(self._fn())
        except Exception as e:
            self.error.emit(str(e))
