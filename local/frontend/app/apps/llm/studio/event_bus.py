"""Runtime Event Bus — 跨页面事件。"""

from __future__ import annotations

from typing import Any, Dict, List

from PySide2.QtCore import QObject, Signal


class RuntimeEventBus(QObject):
    trace = Signal(dict)
    scene_run = Signal(dict)
    chat_run = Signal(dict)
    refresh_apps = Signal(list)
    error = Signal(str)
    catalog_reloaded = Signal()

    def emit_trace(self, payload: Dict[str, Any]) -> None:
        self.trace.emit(dict(payload or {}))

    def emit_scene_run(self, payload: Dict[str, Any]) -> None:
        self.scene_run.emit(dict(payload or {}))

    def emit_chat_run(self, payload: Dict[str, Any]) -> None:
        self.chat_run.emit(dict(payload or {}))

    def emit_refresh_apps(self, apps: List[str]) -> None:
        self.refresh_apps.emit(list(apps or []))

    def emit_error(self, message: str) -> None:
        self.error.emit(str(message or ""))
