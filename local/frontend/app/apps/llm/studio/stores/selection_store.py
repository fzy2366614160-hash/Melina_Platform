"""全局选中对象 — 驱动 Inspector。"""

from __future__ import annotations

from typing import Any, Dict, Optional

from PySide2.QtCore import QObject, Signal


class SelectionStore(QObject):
    changed = Signal(dict)

    def __init__(self) -> None:
        super().__init__()
        self._selection: Dict[str, Any] = {"type": "", "id": "", "payload": {}}

    @property
    def current(self) -> Dict[str, Any]:
        return dict(self._selection)

    def select(self, obj_type: str, obj_id: str = "", payload: Optional[Dict[str, Any]] = None) -> None:
        self._selection = {
            "type": str(obj_type or ""),
            "id": str(obj_id or ""),
            "payload": dict(payload or {}),
        }
        self.changed.emit(dict(self._selection))

    def clear(self) -> None:
        self.select("", "")
