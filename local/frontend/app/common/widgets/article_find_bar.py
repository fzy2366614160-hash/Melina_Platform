"""当前文章正文搜索：Ctrl+F 打开或隐藏，只搜这一篇。"""

from __future__ import annotations

from typing import List, Optional, Tuple

from PySide2.QtCore import QEvent, QObject, Qt, QTimer
from PySide2.QtGui import QColor, QKeyEvent, QTextCharFormat, QTextCursor, QTextDocument
from PySide2.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.common.typography import FONT_BODY, FONT_XS, font, input_css, label_css

_BAR_BG = "#1E293B"
_BAR_BORDER = "#475569"
_TEXT = "#E2E8F0"
_MUTED = "#94A3B8"
_HIT = QColor("#854D0E")
_HIT_CURRENT = QColor("#CA8A04")


def _ctrl_height(font_px: int) -> int:
    return int(font_px * 1.6) + 8


def _nav_btn_height(font_px: int) -> int:
    # Each stacked chevron still needs a full text row so 16px glyphs are not clipped.
    return int(font_px * 1.6) + 4


def _nav_btn_width() -> int:
    return 24


class ArticleFindBar(QWidget):
    def __init__(self, editor: QTextEdit) -> None:
        super().__init__(editor)
        self.setObjectName("ArticleFindBar")
        self._editor = editor
        self._matches: List[Tuple[int, int]] = []
        self._index = -1
        self._base_selections: list = []
        self._open = False
        self._font_px = FONT_BODY
        self._toggle_pending = False

        self.setStyleSheet(
            "#ArticleFindBar { background:%s; border:1px solid %s; border-radius:6px; }"
            % (_BAR_BG, _BAR_BORDER)
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 4, 4, 4)
        lay.setSpacing(4)

        self._input = QLineEdit(self)
        self._input.setObjectName("ArticleFindInput")
        self._input.setPlaceholderText("搜索")
        self._input.textChanged.connect(self._on_query_changed)
        self._input.installEventFilter(self)

        self._status = QLabel("")
        self._status.setObjectName("ArticleFindStatus")
        self._status.setAlignment(Qt.AlignCenter)

        self._btn_prev = QToolButton(self)
        self._btn_prev.setObjectName("ArticleFindPrev")
        self._btn_prev.setText("∧")
        self._btn_prev.setToolTip("上一处")
        self._btn_prev.setCursor(Qt.PointingHandCursor)
        self._btn_prev.clicked.connect(self.find_prev)

        self._btn_next = QToolButton(self)
        self._btn_next.setObjectName("ArticleFindNext")
        self._btn_next.setText("∨")
        self._btn_next.setToolTip("下一处")
        self._btn_next.setCursor(Qt.PointingHandCursor)
        self._btn_next.clicked.connect(self.find_next)

        self._nav = QWidget(self)
        self._nav.setObjectName("ArticleFindNav")
        nav_lay = QVBoxLayout(self._nav)
        nav_lay.setContentsMargins(0, 0, 0, 0)
        nav_lay.setSpacing(0)
        nav_lay.addWidget(self._btn_prev, 0)
        nav_lay.addWidget(self._btn_next, 0)

        self._input.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._status.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        self._nav.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        lay.addWidget(self._input, 1)
        lay.addWidget(self._status, 0, Qt.AlignVCenter)
        lay.addWidget(self._nav, 0, Qt.AlignVCenter)
        self.hide()
        self._apply_density()

        editor.installEventFilter(self)
        editor.document().contentsChanged.connect(self._on_document_changed)

    def is_open(self) -> bool:
        return self._open

    def match_count(self) -> int:
        return len(self._matches)

    def current_index(self) -> int:
        return self._index

    def query(self) -> str:
        return self._input.text()

    def status_text(self) -> str:
        return self._status.text()

    def toggle_find(self) -> None:
        if self._toggle_pending:
            return
        self._toggle_pending = True
        QTimer.singleShot(0, self._clear_toggle_pending)
        if self._open:
            self.close_find()
        else:
            self.open_find()

    def _clear_toggle_pending(self) -> None:
        self._toggle_pending = False

    def open_find(self) -> None:
        self._apply_density()
        if not self._open:
            self._base_selections = list(self._editor.extraSelections())
        self._open = True
        self.show()
        self.raise_()
        self._place()
        selected = self._editor.textCursor().selectedText().replace("\u2029", " ").strip()
        if selected and not self._input.text():
            self._input.setText(selected)
        self._input.setFocus(Qt.ShortcutFocusReason)
        self._input.selectAll()
        self._rebuild_matches(jump=True)

    def close_find(self) -> None:
        if not self._open:
            return
        self._open = False
        self.hide()
        self._matches = []
        self._index = -1
        self._editor.setExtraSelections(self._base_selections)
        self._base_selections = []
        self._editor.setFocus(Qt.OtherFocusReason)

    def find_next(self) -> None:
        if not self._matches:
            self._rebuild_matches(jump=False)
        if not self._matches:
            return
        self._index = (self._index + 1) % len(self._matches)
        self._jump_to_current()

    def find_prev(self) -> None:
        if not self._matches:
            self._rebuild_matches(jump=False)
        if not self._matches:
            return
        self._index = (self._index - 1) % len(self._matches)
        self._jump_to_current()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # type: ignore[override]
        if obj is self._editor and event.type() == QEvent.Resize and self._open:
            self._place()
        if event.type() == QEvent.KeyPress and isinstance(event, QKeyEvent):
            if event.key() == Qt.Key_F and event.modifiers() & Qt.ControlModifier:
                self.toggle_find()
                return True
            if obj is self._input and event.key() in (Qt.Key_Return, Qt.Key_Enter):
                if event.modifiers() & Qt.ShiftModifier:
                    self.find_prev()
                else:
                    self.find_next()
                return True
            if event.key() == Qt.Key_Escape and self._open:
                self.close_find()
                return True
        return super().eventFilter(obj, event)

    def _in_mini_window(self) -> bool:
        widget: Optional[QWidget] = self._editor
        while widget is not None:
            if widget.__class__.__name__ == "ScratchpadWindow":
                return True
            widget = widget.parentWidget()
        return False

    def _apply_density(self) -> None:
        mini = self._in_mini_window()
        self._font_px = FONT_XS if mini else FONT_BODY
        btn_h = _nav_btn_height(self._font_px)
        btn_w = _nav_btn_width()
        stack_h = btn_h * 2
        input_h = max(_ctrl_height(self._font_px), stack_h)
        self._input.setFont(font(self._font_px))
        self._input.setMinimumHeight(input_h)
        self._input.setMinimumWidth(96 if mini else 112)
        self._input.setStyleSheet(
            input_css(self._font_px, _TEXT, "#111827", _BAR_BORDER, radius=4, padding="2px 8px")
        )
        status_px = FONT_XS if mini else FONT_BODY
        self._status.setFont(font(status_px))
        self._status.setStyleSheet(label_css(status_px, _MUTED))
        self._status.setMinimumWidth(36 if mini else 40)
        self._status.setMaximumWidth(52 if mini else 56)
        chevron_css = (
            "QToolButton { background:transparent; color:%s; border:none; padding:0px; "
            "min-width:%dpx; max-width:%dpx; min-height:%dpx; max-height:%dpx; }"
            "QToolButton:hover { color:#F8FAFC; }"
        ) % (_TEXT, btn_w, btn_w, btn_h, btn_h)
        for btn in (self._btn_next, self._btn_prev):
            btn.setFont(font(self._font_px))
            btn.setFixedSize(btn_w, btn_h)
            btn.setStyleSheet(chevron_css)
        self._nav.setFixedSize(btn_w, stack_h)

    def _place(self) -> None:
        self._apply_density()
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)
        self.adjustSize()
        needed_w = max(self.minimumSizeHint().width(), self._input.minimumWidth() + 88)
        needed_h = max(self.sizeHint().height(), self.minimumSizeHint().height())
        preferred_w = 228 if self._in_mini_window() else 252
        width = max(needed_w, preferred_w)
        editor_w = self._editor.width()
        if editor_w > 16:
            avail = max(needed_w, editor_w - 16)
            width = min(width, avail)
            if width < needed_w:
                width = min(needed_w, max(editor_w - 8, _nav_btn_width() + 88))
        self.setFixedSize(width, needed_h)
        x = max(8, editor_w - self.width() - 8)
        self.move(x, 8)
        self.raise_()

    def _on_query_changed(self, _text: str) -> None:
        if self._open:
            self._rebuild_matches(jump=True)

    def _on_document_changed(self) -> None:
        if self._open:
            self._rebuild_matches(jump=False)

    def _rebuild_matches(self, *, jump: bool) -> None:
        query = self._input.text()
        self._matches = []
        self._index = -1
        if query:
            cursor = QTextCursor(self._editor.document())
            flags = QTextDocument.FindFlags()
            while True:
                cursor = self._editor.document().find(query, cursor, flags)
                if cursor.isNull():
                    break
                self._matches.append((cursor.selectionStart(), cursor.selectionEnd()))
        if self._matches:
            self._index = self._nearest_match_index()
        self._apply_highlights()
        self._refresh_status()
        if jump and self._index >= 0:
            self._jump_to_current()

    def _nearest_match_index(self) -> int:
        pos = self._editor.textCursor().selectionStart()
        for i, (start, _end) in enumerate(self._matches):
            if start >= pos:
                return i
        return 0

    def _apply_highlights(self) -> None:
        extra = list(self._base_selections)
        for i, (start, end) in enumerate(self._matches):
            sel = QTextEdit.ExtraSelection()
            fmt = QTextCharFormat()
            fmt.setBackground(_HIT_CURRENT if i == self._index else _HIT)
            fmt.setForeground(QColor("#F8FAFC"))
            sel.format = fmt
            cur = QTextCursor(self._editor.document())
            cur.setPosition(start)
            cur.setPosition(end, QTextCursor.KeepAnchor)
            sel.cursor = cur
            extra.append(sel)
        self._editor.setExtraSelections(extra)

    def _jump_to_current(self) -> None:
        if self._index < 0 or self._index >= len(self._matches):
            return
        start, end = self._matches[self._index]
        cur = self._editor.textCursor()
        cur.setPosition(start)
        cur.setPosition(end, QTextCursor.KeepAnchor)
        self._editor.setTextCursor(cur)
        self._editor.ensureCursorVisible()
        self._apply_highlights()
        self._refresh_status()

    def _refresh_status(self) -> None:
        if not self._input.text():
            self._status.setText("")
            return
        if not self._matches:
            self._status.setText("0/0")
            return
        self._status.setText(f"{self._index + 1}/{len(self._matches)}")


def attach_article_find(editor: QTextEdit) -> ArticleFindBar:
    existing = getattr(editor, "_article_find_bar", None)
    if isinstance(existing, ArticleFindBar):
        return existing
    bar = ArticleFindBar(editor)
    editor._article_find_bar = bar  # type: ignore[attr-defined]
    return bar


def open_article_find(editor: Optional[QTextEdit]) -> bool:
    if editor is None:
        return False
    attach_article_find(editor).toggle_find()
    return True
