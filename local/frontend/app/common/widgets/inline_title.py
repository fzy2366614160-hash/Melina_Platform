"""双击标题后就地改名。回车或点到外面提交，Esc 取消。"""

from __future__ import annotations

from typing import Callable, Optional

from PySide2.QtCore import QEvent, QObject, Qt
from PySide2.QtWidgets import QLabel, QLineEdit, QWidget

from app.common.typography import font, input_css


class _DoubleClickFilter(QObject):
    def __init__(self, callback: Callable[[], None]) -> None:
        super().__init__()
        self._callback = callback

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # type: ignore[override]
        if event.type() == QEvent.MouseButtonDblClick and getattr(event, "button", lambda: None)() == Qt.LeftButton:
            self._callback()
            return True
        return False


class _TitleEdit(QLineEdit):
    def __init__(self, on_done: Callable[[bool, str], None]) -> None:
        super().__init__()
        self._on_done = on_done
        self._closed = False

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        if event.key() == Qt.Key_Escape:
            event.accept()
            self._finish(False)
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            event.accept()
            self._finish(True)
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:  # type: ignore[override]
        super().focusOutEvent(event)
        self._finish(True)

    def _finish(self, commit: bool) -> None:
        if self._closed:
            return
        self._closed = True
        self._on_done(commit, self.text())


def attach_title_double_click(label: QLabel, callback: Callable[[], None]) -> None:
    filt = _DoubleClickFilter(callback)
    label.installEventFilter(filt)
    label._title_dbl_filter = filt  # type: ignore[attr-defined]
    label.setToolTip("双击修改标题")
    label.setCursor(Qt.PointingHandCursor)


def begin_inline_title_edit(
    label: QLabel,
    on_commit: Callable[[str], None],
    *,
    font_px: int,
    max_len: int = 80,
) -> None:
    if bool(label.property("_title_editing")):
        return
    parent = label.parentWidget()
    layout = parent.layout() if isinstance(parent, QWidget) else None
    if layout is None:
        return
    index = -1
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item is not None and item.widget() is label:
            index = i
            break
    if index < 0:
        return
    label.setProperty("_title_editing", True)
    holder: dict = {}

    def close(commit: bool, text: str) -> None:
        edit: Optional[_TitleEdit] = holder.get("edit")
        if edit is not None:
            layout.removeWidget(edit)
            edit.hide()
            edit.deleteLater()
        label.setProperty("_title_editing", False)
        label.show()
        cleaned = str(text or "").strip()[:max_len]
        if commit and cleaned and cleaned != label.text().strip():
            on_commit(cleaned)

    edit = _TitleEdit(close)
    holder["edit"] = edit
    edit.setFont(font(font_px, bold=True))
    edit.setMaxLength(max_len)
    edit.setText(label.text())
    edit.setMinimumWidth(max(160, label.width()))
    edit.setMinimumHeight(int(font_px * 1.6 + 8))
    edit.setStyleSheet(input_css(font_px, "#F8FAFC", "#1E2633", "#334155", radius=6, padding="2px 8px"))
    layout.insertWidget(index, edit)
    label.hide()
    edit.setFocus()
    edit.selectAll()
