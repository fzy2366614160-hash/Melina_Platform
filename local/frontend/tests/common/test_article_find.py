"""主文档和小窗口：Ctrl+F 只搜当前文章，并能跳到下一处。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide2.QtCore import QPoint, QRect, Qt
from PySide2.QtGui import QKeyEvent
from PySide2.QtWidgets import QApplication

from app.apps.notebook import model as nbm
from app.apps.notebook.notebook_app_window import NotebookAppWindow
from app.apps.scratchpad import scratchpad_window as sp
from app.common.widgets.article_find_bar import attach_article_find
from app.common.widgets.knowledge_content_edit import KnowledgeContentEdit


def _app():
    return QApplication.instance() or QApplication([])


class _FakeStorage:
    def __init__(self) -> None:
        self.scratch = {
            "version": 1,
            "tabs": [
                {
                    "id": "tab_scratch",
                    "title": "草稿纸",
                    "content": "",
                    "notebook_file_id": "",
                    "link_key": "",
                },
                {
                    "id": "tab_b",
                    "title": "文章B",
                    "content": "alpha one alpha two alpha",
                    "notebook_file_id": "file_b",
                    "link_key": "nb:file_b",
                },
            ],
            "active_tab": "tab_b",
        }
        self.workspace = {
            "version": 1,
            "current_folder_id": nbm.NB_WENGao,
            "selected_node_id": "file_a",
            "roots": nbm.default_notebook_roots(),
        }
        folder = nbm.find_node(self.workspace["roots"], nbm.NB_WENGao)
        folder["children"] = [
            {
                "id": "file_a",
                "title": "文章A",
                "node_type": "file",
                "content": "alpha first alpha second",
                "children": [],
            },
            {
                "id": "file_b",
                "title": "文章B",
                "node_type": "file",
                "content": "beta only",
                "children": [],
            },
        ]

    def load_scratchpad(self):
        return dict(self.scratch)

    def save_scratchpad(self, data):
        self.scratch = data

    def load_notebook_workspace(self):
        return self.workspace

    def save_notebook_workspace(self, data, sync_remote=True):
        self.workspace = data

    def __getattr__(self, name):
        if name.startswith("load_"):
            return lambda *a, **k: {}
        if name.startswith("save_") or name.startswith("flush_"):
            return lambda *a, **k: None
        raise AttributeError(name)


def _wait_scratchpad_ready(win, app) -> None:
    saw_loading = False
    for _ in range(200):
        app.processEvents()
        if win._loading:
            saw_loading = True
        if saw_loading and not win._loading and win._tabs.count() >= 2:
            return
    raise AssertionError("scratchpad did not finish loading")


def _rect_in(bar, widget) -> QRect:
    top_left = widget.mapTo(bar, QPoint(0, 0))
    return QRect(top_left, widget.size())


def _assert_nav_beside_input(bar) -> None:
    bar._place()
    inp = _rect_in(bar, bar._input)
    status = _rect_in(bar, bar._status)
    prev = _rect_in(bar, bar._btn_prev)
    nxt = _rect_in(bar, bar._btn_next)
    nav = _rect_in(bar, bar._nav)
    assert prev.width() > 0 and prev.height() > 0
    assert nxt.width() > 0 and nxt.height() > 0
    assert prev.left() >= inp.right()
    assert nxt.left() >= inp.right()
    assert abs(prev.left() - nxt.left()) <= 1
    assert abs(prev.right() - nxt.right()) <= 1
    assert prev.bottom() <= nxt.top() + 1
    assert prev.top() < nxt.top()
    assert nav.left() - inp.right() <= status.width() + 12
    for rect in (prev, nxt, nav):
        assert rect.left() >= 0
        assert rect.top() >= 0
        assert rect.right() < bar.width()
        assert rect.bottom() < bar.height()
        assert rect.width() <= bar.width()
        assert rect.height() <= bar.height()
    assert bar._btn_prev.height() >= int(bar._btn_prev.font().pixelSize() * 1.6)
    assert bar._btn_next.height() >= int(bar._btn_next.font().pixelSize() * 1.6)
    assert bar._btn_prev.text() == "∧"
    assert bar._btn_next.text() == "∨"


def _reset_pad() -> None:
    pad = sp._pad_instance
    sp._pad_instance = None
    if pad is None:
        return
    pad._allow_real_close = True
    pad.close()
    pad.deleteLater()


def test_editor_find_highlights_and_jumps():
    app = _app()
    ed = KnowledgeContentEdit()
    try:
        ed.setPlainText("alpha first alpha second")
        ed.resize(640, 400)
        ed.show()
        app.processEvents()
        bar = attach_article_find(ed)
        bar.open_find()
        bar._input.setText("alpha")
        app.processEvents()
        assert bar.match_count() == 2
        assert bar.current_index() == 0
        assert bar.status_text() == "1/2"
        _assert_nav_beside_input(bar)
        assert ed.textCursor().selectedText() == "alpha"
        first = ed.textCursor().selectionStart()
        bar._btn_next.click()
        assert bar.current_index() == 1
        assert bar.status_text() == "2/2"
        assert ed.textCursor().selectionStart() > first
        bar._btn_prev.click()
        assert bar.current_index() == 0
        assert bar.status_text() == "1/2"
        enter = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Return, Qt.NoModifier)
        bar.eventFilter(bar._input, enter)
        assert bar.current_index() == 1
        shift_enter = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Return, Qt.ShiftModifier)
        bar.eventFilter(bar._input, shift_enter)
        assert bar.current_index() == 0
        esc = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier)
        bar.eventFilter(bar._input, esc)
        assert bar.is_open() is False
        bar.open_find()
        app.processEvents()
        bar.toggle_find()
        assert bar.is_open() is False
    finally:
        ed.deleteLater()
        app.processEvents()


def test_notebook_find_searches_current_article_only():
    app = _app()
    storage = _FakeStorage()
    _reset_pad()
    win = NotebookAppWindow(storage.workspace, storage, embedded=True)
    try:
        node_a = nbm.find_node(win._roots, "file_a")
        win._open_file_node(node_a)
        win.show()
        app.processEvents()
        body_px = win._file_editor.font().pixelSize()
        win._open_article_find()
        bar = attach_article_find(win._file_editor)
        bar._input.setText("alpha")
        app.processEvents()
        assert bar.is_open() is True
        assert bar.isVisible() is True
        assert bar.x() + bar.width() >= win._file_editor.width() - 16
        assert bar.y() <= 12
        assert bar.match_count() == 2
        assert bar.status_text() == "1/2"
        _assert_nav_beside_input(bar)
        assert win._file_editor.font().pixelSize() == body_px
        bar._btn_next.click()
        assert bar.current_index() == 1
        app.processEvents()
        win._open_article_find()
        assert bar.is_open() is False
        bar._input.setText("beta")
        app.processEvents()
        assert bar.match_count() == 0
    finally:
        win.close()
        win.deleteLater()
        _reset_pad()
        app.processEvents()


def test_scratchpad_find_searches_current_tab_only():
    app = _app()
    storage = _FakeStorage()
    _reset_pad()
    win = sp.ScratchpadWindow(storage)
    try:
        _wait_scratchpad_ready(win, app)
        win.show()
        win._select_doc_tab(1)
        app.processEvents()
        ed = win._current_editor()
        assert isinstance(ed, KnowledgeContentEdit)
        win._open_article_find()
        bar = attach_article_find(ed)
        bar._input.setText("alpha")
        app.processEvents()
        assert bar.is_open() is True
        assert bar.isVisible() is True
        assert bar.x() + bar.width() >= ed.width() - 16
        assert bar.y() <= 12
        assert bar.match_count() == 3
        assert bar.status_text() == "1/3"
        _assert_nav_beside_input(bar)
        assert bar._input.font().pixelSize() < 18
        start = ed.textCursor().selectionStart()
        bar._btn_next.click()
        assert ed.textCursor().selectionStart() != start or bar.current_index() == 1
        bar._btn_next.click()
        assert bar.current_index() == 2
        assert bar.status_text() == "3/3"
        app.processEvents()
        win._open_article_find()
        assert bar.is_open() is False
        bar._input.setText("beta")
        app.processEvents()
        assert bar.match_count() == 0
    finally:
        win._allow_real_close = True
        win.close()
        win.deleteLater()
        app.processEvents()
