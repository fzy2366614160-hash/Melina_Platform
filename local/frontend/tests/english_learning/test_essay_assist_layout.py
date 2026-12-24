"""文章卡片右侧助手：有回答时，按钮必须排在正文下面，不能叠在文字上。"""

from PySide2.QtWidgets import QApplication

from app.apps.english_learning.widgets.essay_assist import EssayAssistPanel


def _top(widget, root) -> int:
    return widget.mapTo(root, widget.rect().topLeft()).y()


def test_answer_buttons_sit_under_the_reply():
    app = QApplication.instance() or QApplication([])
    card = {
        "turns": [
            {
                "id": "qa1",
                "question": "减少怎么说",
                "answer": "reduce 通用表达\ncut down 口语常用\nlessen 正式或书面\ncurtail 正式或书面",
            }
        ]
    }
    panel = EssayAssistPanel(card, "假期")
    panel.resize(320, 560)
    panel.show()
    app.processEvents()
    panel.reflow()
    app.processEvents()
    page = panel._pages.currentWidget()
    chat_bottom = _top(panel._chat, page) + panel._chat.height()
    file_top = _top(panel._file_btn, page)
    input_top = _top(panel._input, page)
    assert panel._file_btn.isVisible()
    assert file_top >= chat_bottom - 2
    assert input_top >= file_top
    panel.close()
