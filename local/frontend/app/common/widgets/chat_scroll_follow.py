"""Chat view sticky-bottom: follow stream until the user scrolls up once."""

from __future__ import annotations

from typing import Optional

from PySide2.QtCore import QObject
from PySide2.QtWidgets import QTextEdit


class ChatScrollFollow(QObject):
    """Auto-scroll to bottom while following; user scroll-up disables until re-enabled."""

    def __init__(self, view: QTextEdit, parent: Optional[QObject] = None) -> None:
        super().__init__(parent or view)
        self._view = view
        self._follow = True
        self._programmatic = False
        self._threshold = 48
        sb = view.verticalScrollBar()
        sb.valueChanged.connect(self._on_value_changed)
        sb.sliderPressed.connect(self._on_slider_pressed)
        # range grows during streaming; if still following, stay pinned
        sb.rangeChanged.connect(self._on_range_changed)

    @property
    def following(self) -> bool:
        return self._follow

    def enable(self) -> None:
        """Re-attach to bottom (e.g. after user sends a message)."""
        self._follow = True
        self.scroll_to_bottom()

    def disable(self) -> None:
        self._follow = False

    def scroll_to_bottom(self) -> None:
        if not self._follow:
            return
        sb = self._view.verticalScrollBar()
        self.set_scroll_value(sb.maximum())

    def set_scroll_value(self, value: int) -> None:
        sb = self._view.verticalScrollBar()
        self._programmatic = True
        try:
            sb.setValue(int(value))
        finally:
            self._programmatic = False

    def preserve_or_follow(self, previous_value: Optional[int] = None) -> None:
        """After content mutation: pin bottom if following, else keep prior scroll."""
        sb = self._view.verticalScrollBar()
        if self._follow:
            self.scroll_to_bottom()
            return
        if previous_value is not None:
            self.set_scroll_value(min(int(previous_value), sb.maximum()))

    def snapshot(self) -> int:
        return int(self._view.verticalScrollBar().value())

    def _on_slider_pressed(self) -> None:
        # Explicit drag away from bottom counts as user intent immediately.
        sb = self._view.verticalScrollBar()
        if sb.value() < sb.maximum() - self._threshold:
            self._follow = False

    def _on_value_changed(self, value: int) -> None:
        if self._programmatic:
            return
        sb = self._view.verticalScrollBar()
        if value >= sb.maximum() - self._threshold:
            self._follow = True
        else:
            self._follow = False

    def _on_range_changed(self, _mini: int, _maxi: int) -> None:
        if self._follow:
            self.scroll_to_bottom()
