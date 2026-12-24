"""Runtime Trace 记录。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List
from uuid import uuid4

from PySide2.QtCore import QObject, Signal


class TraceStore(QObject):
    changed = Signal()

    def __init__(self, max_items: int = 100) -> None:
        super().__init__()
        self._max = max(10, int(max_items))
        self._items: List[Dict[str, Any]] = []

    @property
    def items(self) -> List[Dict[str, Any]]:
        return list(self._items)

    def add(self, *, mode: str, title: str, status: str, detail: str = "", meta: Dict[str, Any] = None) -> str:
        trace_id = f"tr_{uuid4().hex[:10]}"
        entry = {
            "id": trace_id,
            "mode": str(mode or ""),
            "title": str(title or ""),
            "status": str(status or "ok"),
            "detail": str(detail or ""),
            "time": datetime.now().strftime("%H:%M:%S"),
            "meta": dict(meta or {}),
            "spans": self._spans_from_meta(meta or {}),
        }
        self._items.insert(0, entry)
        self._items = self._items[: self._max]
        self.changed.emit()
        return trace_id

    @staticmethod
    def _spans_from_meta(meta: Dict[str, Any]) -> List[Dict[str, str]]:
        trace_text = str(meta.get("execution_trace", "") or "").strip()
        if not trace_text:
            return [{"type": "output", "label": "Final Output"}]
        spans: List[Dict[str, str]] = [{"type": "user", "label": "User Request"}]
        for line in trace_text.splitlines():
            line = line.strip()
            if not line:
                continue
            if "工具" in line or "tool" in line.lower():
                spans.append({"type": "tool", "label": line[:80]})
            elif "轮次" in line:
                spans.append({"type": "planner", "label": line[:80]})
            elif "收尾" in line or "回复" in line:
                spans.append({"type": "output", "label": line[:80]})
            else:
                spans.append({"type": "info", "label": line[:80]})
        spans.append({"type": "output", "label": "Final Output"})
        return spans

    def get(self, trace_id: str) -> Dict[str, Any]:
        tid = str(trace_id or "")
        for item in self._items:
            if str(item.get("id", "")) == tid:
                return dict(item)
        return {}
