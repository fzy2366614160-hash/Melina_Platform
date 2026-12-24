"""段间空白属于上一段；划词去掉大写。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide2.QtCore import QPoint
from PySide2.QtWidgets import QApplication

from app.apps.english_learning.unified_lookup import normalize_lookup_text
from app.apps.english_learning.widgets.reader_widget import ReadRow, SegmentedReader


def test_lookup_drops_capitals_on_words_and_keeps_sentences():
    assert normalize_lookup_text("Bishop") == "bishop"
    assert normalize_lookup_text("  In ") == "in"
    assert normalize_lookup_text("New York") == "new york"
    sentence = "In 1815, M. Charles-Francois-Bienvenu Myriel was Bishop of D."
    assert normalize_lookup_text(sentence) == sentence


def test_gap_between_paragraphs_belongs_to_the_upper_one():
    app = QApplication.instance() or QApplication([])
    reader = SegmentedReader()
    reader.resize(720, 480)
    reader.show()
    first = "In 1815, M. Charles-Francois-Bienvenu Myriel was Bishop of D. He was a man of about seventy-five."
    second = "Although this detail has no connection whatever with the real substance of this book."
    reader.set_rows([ReadRow(text=first), ReadRow(text=second)], title="Les Miserables")
    app.processEvents()
    doc = reader.text_view.document()
    layout = doc.documentLayout()
    tops = []
    block = doc.begin()
    while block.isValid():
        from app.apps.english_learning.widgets.reader_widget import _block_para

        para = _block_para(block)
        if para >= 0:
            rect = layout.blockBoundingRect(block)
            bl = block.layout()
            text_top = float(rect.top()) + float(bl.lineAt(0).y())
            tops.append((para, text_top))
        block = block.next()
    assert len(tops) >= 2
    gap_y = (tops[0][1] + tops[1][1]) / 2
    assert tops[0][1] < gap_y < tops[1][1]
    hit = reader._para_at_pos(QPoint(80, int(gap_y)))
    assert hit == tops[0][0]
    on_second = reader._para_at_pos(QPoint(80, int(tops[1][1] + 4)))
    assert on_second == tops[1][0]
    heights = [
        reader._sub_combo.height(),
        reader._play_all.height(),
        reader._stop.height(),
        reader._toggle_orig.height(),
        reader._fill_btn.height(),
    ]
    assert len(set(heights)) == 1
    reader._fill_btn.setChecked(True)
    app.processEvents()
    assert reader._fill_btn.isVisible()
    assert not reader._play_all.isVisible()
    assert not reader._sub_combo.isVisible()
    assert not reader._toggle_orig.isVisible()
    assert not reader._stop.isVisible()
    reader._fill_btn.setChecked(False)
    app.processEvents()
    assert reader._play_all.isVisible()
    assert reader._sub_combo.isVisible()
    reader.deleteLater()
    app.processEvents()
