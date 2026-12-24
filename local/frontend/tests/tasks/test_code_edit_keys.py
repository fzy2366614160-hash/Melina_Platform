"""代码框：回车延续缩进，空缩进退回上一行，括号成对。"""

from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(_ROOT, "local", "frontend"))

from PySide2.QtCore import QEvent, Qt  # noqa: E402
from PySide2.QtGui import QKeyEvent, QTextCursor  # noqa: E402
from PySide2.QtWidgets import QApplication  # noqa: E402

from app.apps.code_camp.code_edit import CodeEdit  # noqa: E402


def _press(edit: CodeEdit, key: int, text: str = "") -> None:
    event = QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, text)
    edit.keyPressEvent(event)


class CodeEditKeyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_enter_keeps_indent_and_adds_one_after_colon(self) -> None:
        edit = CodeEdit("    for i in items:")
        cursor = edit.textCursor()
        cursor.movePosition(QTextCursor.End)
        edit.setTextCursor(cursor)
        _press(edit, Qt.Key_Return)
        self.assertEqual(edit.toPlainText(), "    for i in items:\n      ")

    def test_backspace_on_indent_returns_to_previous_line(self) -> None:
        edit = CodeEdit("    for i in items:\n    ")
        cursor = edit.textCursor()
        cursor.movePosition(QTextCursor.End)
        edit.setTextCursor(cursor)
        _press(edit, Qt.Key_Backspace)
        self.assertEqual(edit.toPlainText(), "    for i in items:")
        self.assertEqual(edit.textCursor().position(), len("    for i in items:"))

    def test_brace_enter_splits_with_extra_indent(self) -> None:
        edit = CodeEdit("    {}")
        cursor = edit.textCursor()
        cursor.setPosition(len("    {"))
        edit.setTextCursor(cursor)
        _press(edit, Qt.Key_Return)
        self.assertEqual(edit.toPlainText(), "    {\n      \n    }")
        self.assertIn("\n      ", edit.toPlainText())
        line = edit.textCursor().block().text()
        self.assertEqual(line, "      ")

    def test_open_brace_inserts_the_pair(self) -> None:
        edit = CodeEdit("")
        _press(edit, Qt.Key_BraceLeft, "{")
        self.assertEqual(edit.toPlainText(), "{}")
        self.assertEqual(edit.textCursor().position(), 1)


if __name__ == "__main__":
    unittest.main()
