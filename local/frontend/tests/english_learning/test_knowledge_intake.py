"""知识收录：卡片和组写在顶层，不挂到文章节点。"""

from PySide2.QtWidgets import QApplication, QLabel

from app.apps.english_learning.widgets.knowledge_intake import KnowledgeIntakePage, _CardDetail
from app.apps.english_learning.word_links import upsert_group
from app.common.shared_modules import load


def _ws():
    return {
        "writing": {
            "collections": [
                {"id": "article", "title": "一篇文章", "blocks": [], "children": []},
            ]
        }
    }


def test_cards_are_stored_without_an_article_node():
    app = QApplication.instance() or QApplication([])
    ws = _ws()
    page = KnowledgeIntakePage(ws, lambda: None)
    page.create_card("word")
    page.create_card("phrase")
    page.create_card("knowledge")
    assert [card["title"] for card in ws["word_cards"]] == ["新单词卡"]
    assert [card["title"] for card in ws["sentence_cards"]] == ["新短语卡"]
    assert [card["title"] for card in ws["knowledge_items"]] == ["新知识卡"]
    assert ws["writing"]["collections"][0]["blocks"] == []
    assert ws["writing"]["collections"][0]["children"] == []
    page.create_card("group")
    assert ws.get("word_link_groups") in (None, [])
    page.show()
    app.processEvents()
    page.close()


def test_existing_cards_and_groups_can_be_browsed():
    app = QApplication.instance() or QApplication([])
    ws = _ws()
    upsert_group(
        ws,
        summary="都能表示部门",
        members=[{"lemma": "section", "note": ""}, {"lemma": "division", "note": ""}],
    )
    page = KnowledgeIntakePage(ws, lambda: None)
    page.create_card("word")
    detail = page._stack.currentWidget()
    assert isinstance(detail, _CardDetail)
    detail._term.setText("specific")
    detail._meaning.setText("明确的")
    detail._add_entry()
    detail._term.setText("in spite of")
    detail._add_entry()
    assert detail._error.text() == "单词卡只放单词。"
    page._leave_detail()
    page.show()
    app.processEvents()
    texts = [lab.text() for lab in page.findChildren(QLabel)]
    assert "新单词卡" in texts
    assert "specific" in texts
    assert "都能表示部门" in texts
    page.close()


def test_mini_tab_order_puts_intake_before_lookup():
    tabs = load("product_access").tab_catalog("english_mini")
    assert tabs.index("intake") < tabs.index("lookup")
