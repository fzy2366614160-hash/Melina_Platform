"""代码框：Tab 两个空格，回车延续缩进，括号成对。"""

from __future__ import annotations

from PySide2.QtCore import QPoint, Qt, QTimer
from PySide2.QtGui import QFont, QTextCursor
from PySide2.QtWidgets import QPlainTextEdit, QScrollArea, QSizePolicy

from app.common.typography import FONT_BODY

_PAIRS = {"{": "}", "(": ")", "[": "]"}
_CLOSES = {v: k for k, v in _PAIRS.items()}


class CodeEdit(QPlainTextEdit):
    def __init__(self, text: str = "", parent=None) -> None:
        super().__init__(text, parent)
        mono = QFont("Consolas")
        mono.setPixelSize(FONT_BODY)
        if not mono.exactMatch():
            mono = QFont("Courier New")
            mono.setPixelSize(FONT_BODY)
        self.setFont(mono)
        self.setTabChangesFocus(False)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        metrics = self.fontMetrics()
        advance = metrics.horizontalAdvance("  ") if hasattr(metrics, "horizontalAdvance") else metrics.width("  ")
        if hasattr(self, "setTabStopDistance"):
            self.setTabStopDistance(max(8, int(advance)))
        else:
            self.setTabStopWidth(max(8, int(advance)))
        self._fit_min = 72
        self._fit_max = 320
        self._fit_by_lines = False
        self._expanding = False
        self._min_lines = 1
        self._max_lines = 30
        self.document().contentsChanged.connect(self.fit_to_document)
        self.fit_to_document()

    def use_expanding(self) -> None:
        """高度交给外层布局，避免写死高度后盖住下面的按钮。"""
        self._expanding = True
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        line_h = max(1, self.fontMetrics().lineSpacing())
        self.setMinimumHeight(line_h * 6 + 16)
        self.setMaximumHeight(16777215)

    def set_fit_bounds(self, min_px: int, max_px: int) -> None:
        self._fit_by_lines = False
        self._fit_min = min_px
        self._fit_max = max_px
        self.fit_to_document()

    def set_fit_lines(self, min_lines: int, max_lines: int) -> None:
        self._fit_by_lines = True
        self._min_lines = max(1, int(min_lines))
        self._max_lines = max(self._min_lines, int(max_lines))
        self.fit_to_document()

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        key = event.key()
        shift = bool(event.modifiers() & Qt.ShiftModifier)
        text = event.text()
        if key == Qt.Key_Tab and not shift:
            self.insertPlainText("  ")
            return
        if key == Qt.Key_Backtab or (key == Qt.Key_Tab and shift):
            self._unindent()
            return
        if key in (Qt.Key_Return, Qt.Key_Enter) and not shift:
            self._break_line()
            return
        if key == Qt.Key_Backspace and self._eat_blank_indent():
            return
        if text in _PAIRS and not self.textCursor().hasSelection():
            self._insert_pair(text)
            return
        if text in _CLOSES and self._skip_closer(text):
            return
        super().keyPressEvent(event)

    def _break_line(self) -> None:
        cursor = self.textCursor()
        block = cursor.block().text()
        col = cursor.positionInBlock()
        before, after = block[:col], block[col:]
        indent = _leading(block)
        level = _one_level(indent)
        cursor.beginEditBlock()
        if before.rstrip().endswith("{") and after.lstrip().startswith("}"):
            cursor.insertText("\n" + indent + level + "\n" + indent)
            cursor.movePosition(QTextCursor.Up)
            cursor.movePosition(QTextCursor.EndOfLine)
        else:
            extra = level if before.rstrip().endswith((":", "{", "(", "[")) else ""
            cursor.insertText("\n" + indent + extra)
        cursor.endEditBlock()
        self.setTextCursor(cursor)

    def _eat_blank_indent(self) -> bool:
        cursor = self.textCursor()
        if cursor.hasSelection():
            return False
        block = cursor.block()
        text = block.text()
        if text.strip() or block.blockNumber() == 0:
            return False
        if cursor.positionInBlock() > len(text):
            return False
        start = block.position()
        end = start + len(text)
        cursor.beginEditBlock()
        cursor.setPosition(start - 1)
        cursor.setPosition(end, QTextCursor.KeepAnchor)
        cursor.removeSelectedText()
        cursor.endEditBlock()
        self.setTextCursor(cursor)
        return True

    def _insert_pair(self, opener: str) -> None:
        cursor = self.textCursor()
        cursor.insertText(opener + _PAIRS[opener])
        cursor.movePosition(QTextCursor.Left)
        self.setTextCursor(cursor)

    def _skip_closer(self, closer: str) -> bool:
        cursor = self.textCursor()
        if cursor.hasSelection():
            return False
        text = cursor.block().text()
        col = cursor.positionInBlock()
        if col >= len(text) or text[col] != closer:
            return False
        cursor.movePosition(QTextCursor.Right)
        self.setTextCursor(cursor)
        return True

    def _unindent(self) -> None:
        cursor = self.textCursor()
        cursor.beginEditBlock()
        start = cursor.selectionStart()
        end = cursor.selectionEnd()
        cursor.setPosition(start)
        first = cursor.blockNumber()
        cursor.setPosition(max(start, end))
        last = cursor.blockNumber()
        for number in range(first, last + 1):
            block = self.document().findBlockByNumber(number)
            text = block.text()
            take = 2 if text.startswith("  ") else (1 if text.startswith(" ") or text.startswith("\t") else 0)
            if not take:
                continue
            cursor.setPosition(block.position())
            cursor.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, take)
            cursor.removeSelectedText()
        cursor.endEditBlock()

    def fit_to_document(self) -> None:
        if self._expanding:
            return
        line_h = max(1, self.fontMetrics().lineSpacing())
        lines = max(1, self.document().blockCount())
        pad = 20
        if self._fit_by_lines:
            min_h = self._min_lines * line_h + pad
            max_h = self._max_lines * line_h + pad
        else:
            min_h = self._fit_min
            max_h = self._fit_max
        height = max(min_h, min(max_h, lines * line_h + pad))
        grew = height > self.height()
        self.setFixedHeight(height)
        if grew and self._fit_by_lines and self.hasFocus():
            QTimer.singleShot(0, self._reveal_bottom)

    def _reveal_bottom(self) -> None:
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is None or area.widget() is None:
            return
        host = area.widget()
        bottom = self.mapTo(host, QPoint(0, self.height()))
        bar = area.verticalScrollBar()
        target = bottom.y() + 24 - area.viewport().height()
        if target > bar.value():
            bar.setValue(min(target, bar.maximum()))


def _leading(line: str) -> str:
    index = 0
    while index < len(line) and line[index] in " \t":
        index += 1
    return line[:index]


def _one_level(indent: str) -> str:
    if indent and set(indent) <= {"\t"}:
        return "\t"
    return "  "
