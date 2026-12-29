"""单词书统计要同时显示黄星和红星数量；说明性举例文字不再出现。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide2.QtCore import Qt
from PySide2.QtWidgets import QApplication, QLabel, QLineEdit, QListWidgetItem, QPushButton

from app.apps.english_learning import model as elm
from app.apps.english_learning.widgets.compact_widgets import WordBookMiniWidget
from app.apps.english_learning.widgets.knowledge_intake import KnowledgeIntakePage
from app.apps.english_learning.widgets.word_link_panel import WordLinkEditorPage, WordLinkJoinPage
from app.apps.english_learning.widgets.wordbook_panel import WordBookLauncher, WordBookView, load_word_books


_GONE = (
    "点击词书查看单词",
    "逐词筛选/收藏",
    "学习模式（会/不会）",
    "这些卡片和组都单独放着",
    "例如 section",
    "例如：这些词有什么区别",
    "例如：都能表示部门",
    "progress|The project progressed well",
    "give up|give|放弃",
    "悬浮段落可看翻译",
    "点击「开启麦克风」开始录音",
    "提示：输入「标题：」",
    "在左侧选择单词查看详情",
    "释义和例句显示在这里",
)


def _app():
    return QApplication.instance() or QApplication([])


def _texts(widget) -> list[str]:
    out = []
    for lab in widget.findChildren(QLabel):
        out.append(lab.text() or "")
    for btn in widget.findChildren(QPushButton):
        out.append(btn.text() or "")
    for edit in widget.findChildren(QLineEdit):
        out.append(edit.placeholderText() or "")
    return out


def test_mini_wordbook_shows_yellow_and_red_star_counts():
    app = _app()
    books = load_word_books()
    assert books, "需要至少一本单词书"
    book = books[0]
    words = [str(x).strip() for x in (book.get("words") or []) if str(x).strip()]
    assert len(words) >= 3
    yellow, red, other = words[0], words[1], words[2]
    ws: dict = {}
    elm.ensure_workspace_shape(ws)
    ws["words"] = [
        {"lemma": yellow, "favorited": True, "fav_type": "yellow", "fav_source": "wordbook"},
        {"lemma": red, "favorited": True, "fav_type": "red", "fav_source": "filter"},
        {"lemma": other, "favorited": True, "fav_type": "yellow", "fav_source": "search"},
    ]
    widget = WordBookMiniWidget(ws, lambda: None, lambda _lem: None)
    item = QListWidgetItem(str(book.get("name") or ""))
    item.setData(Qt.UserRole, book.get("id"))
    widget._on_book_clicked(item)
    app.processEvents()
    info = widget._book_info.text()
    assert "黄星收藏 1" in info
    assert "红星收藏 1" in info
    assert "可复习" in info
    assert widget._btn_filter.text() == "过滤模式"
    assert widget._btn_study.text() == "学习模式"
    blob = "\n".join(_texts(widget) + [info])
    for gone in _GONE:
        assert gone not in blob
    widget.close()


def test_main_wordbook_and_assistant_copy_drops_examples():
    app = _app()
    ws: dict = {}
    elm.ensure_workspace_shape(ws)
    launcher = WordBookLauncher(ws, lambda _l, _f: True)
    view = WordBookView(ws, lambda: None, lambda _l, _f: True)
    intake = KnowledgeIntakePage(ws, lambda: None)
    join = WordLinkJoinPage(ws, "section", lambda: None, lambda: None, lambda *_a: None)
    edit = WordLinkEditorPage(ws, "section", "", lambda: None, lambda: None)
    blobs = []
    pages = (launcher, view, intake, join, edit)
    for page in pages:
        page.show()
        app.processEvents()
        blobs.extend(_texts(page))
    text = "\n".join(blobs)
    for gone in _GONE:
        assert gone not in text
    assert "未选择单词" in _texts(view)
    for page in pages:
        page.close()
