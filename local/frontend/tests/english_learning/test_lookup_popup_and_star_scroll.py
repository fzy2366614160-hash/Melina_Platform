"""划词未命中不自动收起；短语和句子出译文；选区本身不发请求。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide2.QtCore import QPoint, Qt
from PySide2.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

from app.apps.english_learning.widgets.mini_dict_popup import MiniDictPopup
from app.apps.english_learning.widgets.wordbook_panel import _ColumnScroll, _build_example_card


def test_phrase_and_sentence_lookup_returns_translation(monkeypatch):
    from app.apps.english_learning import vocab_crawler as crawler

    def gloss(text):
        return {"lemma": text, "meanings": [{"pos": "", "definition": "词义"}], "error": ""}

    monkeypatch.setattr(crawler, "direct_youdao_gloss", gloss)
    monkeypatch.setattr(crawler, "direct_youdao_translation", lambda text: f"译:{text}")
    phrase = crawler.lookup_reader_selection("give up")
    sentence = crawler.lookup_reader_selection("He was an old man of about seventy.")
    word = crawler.lookup_reader_selection("bishop")
    assert phrase["translation"] == "译:give up"
    assert sentence["translation"].startswith("译:")
    assert word["meanings"]
    assert not word.get("translation")


def test_selecting_text_does_not_start_a_lookup():
    from PySide2.QtGui import QTextCursor

    from app.apps.english_learning.widgets.reader_widget import ReadRow, SegmentedReader

    app = QApplication.instance() or QApplication([])
    reader = SegmentedReader()
    reader.resize(720, 480)
    reader.show()
    reader.set_rows(
        [ReadRow(text="He was an old man of about seventy-five years of age.")],
        title="Les Miserables",
    )
    app.processEvents()
    cursor = reader.text_view.textCursor()
    cursor.setPosition(0)
    cursor.movePosition(QTextCursor.NextWord, QTextCursor.KeepAnchor, 6)
    reader.text_view.setTextCursor(cursor)
    app.processEvents()
    selected = reader._selection_text
    assert reader._lookup_workers == []
    assert len(selected.split()) > 1
    assert reader._speaker_icon.isVisible()
    reader.close()


def test_word_and_phonetic_stay_fully_visible_in_the_popup():
    from app.apps.english_learning.widgets.mini_dict_popup import MiniDictPopup, _phonetic_lines

    word = {
        "lemma": "incapacitate",
        "phonetic_uk": "/ˌɪn.kəˈpæs.ɪ.teɪt/",
        "phonetic_us": "/ˌɪn.kəˈpæs.ə.teɪt/",
        "meanings": [{"pos": "v.", "definition": "使不能"}],
    }
    assert _phonetic_lines(word) == "英 /ˌɪn.kəˈpæs.ɪ.teɪt/\n美 /ˌɪn.kəˈpæs.ə.teɪt/"
    app = QApplication.instance() or QApplication([])
    popup = MiniDictPopup()
    popup.show_word(word, QPoint(20, 20))
    app.processEvents()
    assert popup._lemma.text() == "incapacitate"
    assert "英 /ˌɪn.kəˈpæs.ɪ.teɪt/" in popup._phonetic.text()
    assert "美 /ˌɪn.kəˈpæs.ə.teɪt/" in popup._phonetic.text()
    assert not popup._phonetic.wordWrap()
    assert not hasattr(popup, "_speak")
    fm = popup._lemma.fontMetrics()
    assert popup._lemma.width() >= fm.horizontalAdvance("incapacitate")
    text_right = popup._lemma.x() + fm.horizontalAdvance(popup._lemma.text())
    star = popup._star_yellow
    assert star.x() >= text_right - 2 or star.y() >= popup._lemma.geometry().bottom() - 2
    assert popup._content.height() < 120
    short = {
        "lemma": "cat",
        "phonetic_uk": "/kæt/",
        "phonetic_us": "/kæt/",
        "meanings": [{"pos": "n.", "definition": "猫"}],
    }
    popup.show_word(short, QPoint(20, 20))
    app.processEvents()
    assert popup._phonetic.x() > popup._lemma.x()
    assert abs(popup._star_yellow.y() - popup._lemma.y()) < popup._lemma.height()
    popup.hide()


def test_new_word_shows_gloss_and_collapse_gives_the_width_to_examples(monkeypatch):
    from app.apps.english_learning.widgets import wordbook_panel as panel

    class _Sig:
        def connect(self, *_args, **_kwargs) -> None:
            return None

    class _QuietThread:
        def __init__(self, *_args, **_kwargs) -> None:
            self.result_ready = _Sig()
            self.finished = _Sig()

        def isRunning(self) -> bool:
            return False

        def start(self) -> None:
            return None

    monkeypatch.setattr(panel, "WordBookCrawlerThread", _QuietThread)
    WordbookSessionPage = panel.WordbookSessionPage
    app = QApplication.instance() or QApplication([])
    page = WordbookSessionPage(
        {},
        {"id": "book", "name": "测试", "words": ["particle", "elementary"]},
        "filter",
        on_favorite_toggle=lambda *_args: None,
        on_save=lambda: None,
    )
    page.resize(520, 640)
    page.show()
    page._last_youdao = {
        "meanings": [{"pos": "n.", "definition": "微粒"}],
        "examples": [{"en": "A proton is an elementary particle of matter.", "zh": "质子是基本粒子。"}],
    }
    page._revealed = True
    page._current = "particle"
    page._gloss_open = True
    page._render_revealed(page._last_youdao)
    app.processEvents()
    rail = page.findChild(QPushButton, "GlossRail")
    assert rail is not None and rail.text() == "‹"
    assert "今日已过滤" in page._prog.text()
    assert page._word_lab.wordWrap()
    assert not page._ph_lab.wordWrap()
    assert "\n" in page._ph_lab.text() or page._ph_lab.text() == ""
    lay = rail.parentWidget().layout()
    assert all(lay.itemAt(i).widget() is not rail for i in range(lay.count()))
    page._toggle_gloss()
    app.processEvents()
    rails = page.findChildren(QPushButton, "GlossRail")
    assert page._gloss_open is False
    assert any(item.text() == "›" for item in rails)
    page._prefetch_kick = lambda: None
    page._goto(1)
    assert page._gloss_open is True
    assert page.hasHeightForWidth() is False
    assert page.sizeHint().height() <= 480
    page.resize(480, 320)
    app.processEvents()
    assert page.height() == 320
    page.close()


def test_lookup_popup_stays_open_while_loading_and_when_missing():
    app = QApplication.instance() or QApplication([])
    popup = MiniDictPopup()
    popup.show_loading("manual", QPoint(40, 40))
    app.processEvents()
    assert popup.isVisible()
    assert not popup._hide_timer.isActive()
    popup.show_not_found("manual", "")
    app.processEvents()
    assert popup.isVisible()
    assert not popup._hide_timer.isActive()
    popup.hide()


def test_star_button_keeps_example_scroll_position():
    app = QApplication.instance() or QApplication([])
    host = QWidget()
    host.resize(280, 220)
    scroll = _ColumnScroll(host)
    scroll.setGeometry(0, 0, 280, 220)
    body = QWidget()
    lay = QVBoxLayout(body)
    spacer = QWidget()
    spacer.setFixedHeight(800)
    lay.addWidget(spacer)

    def on_star(_en, _zh, btn):
        btn.setText("已精选 ✓")
        btn.setEnabled(False)

    card = _build_example_card(
        "The manual is on the desk and the pages are worn.",
        "手册在桌上，纸页已经旧了。",
        on_star=on_star,
        on_select=lambda *_args: None,
        en_px=18,
        zh_px=16,
    )
    lay.addWidget(card)
    scroll.setWidget(body)
    host.show()
    app.processEvents()
    bar = scroll.verticalScrollBar()
    bar.setValue(180)
    app.processEvents()
    before = bar.value()
    button = card.findChild(QPushButton)
    assert button is not None
    assert button.focusPolicy() == Qt.NoFocus
    assert button.width() == 120
    button.click()
    app.processEvents()
    assert before > 0
    assert bar.value() == before
    host.close()
