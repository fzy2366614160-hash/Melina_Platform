"""单词联系：组表和词条表，查任何一个词都能看到整组。"""

from PySide2.QtWidgets import QApplication, QLabel

from app.apps.english_learning.word_links import add_lemmas, apply_tool, delete_group, groups_for_lemma, upsert_group


def test_group_is_visible_from_every_member_and_is_not_a_star():
    ws = {
        "words": [{"lemma": "section", "favorited": True, "fav_type": "yellow"}],
        "word_link_groups": [],
        "word_link_members": [],
    }
    gid = upsert_group(
        ws,
        summary="都能表示部门",
        members=[
            {"lemma": "section", "note": "强调小部门"},
            {"lemma": "Department", "note": "强调总的行业部门"},
            {"lemma": "division", "note": "强调划分出来的一块"},
        ],
    )
    assert ws["words"] == [{"lemma": "section", "favorited": True, "fav_type": "yellow"}]
    for lemma in ("section", "department", "DIVISION"):
        groups = groups_for_lemma(ws, lemma)
        assert len(groups) == 1
        assert groups[0]["id"] == gid
        assert groups[0]["summary"] == "都能表示部门"
        notes = {item["lemma"].lower(): item["note"] for item in groups[0]["members"]}
        assert notes["section"] == "强调小部门"
        assert notes["department"] == "强调总的行业部门"
    second = upsert_group(
        ws,
        summary="另一组",
        members=[
            {"lemma": "department", "note": "行业"},
            {"lemma": "bureau", "note": "局"},
        ],
    )
    assert second != gid
    assert len(groups_for_lemma(ws, "department")) == 2
    try:
        upsert_group(ws, summary="不够", members=[{"lemma": "section", "note": ""}])
    except ValueError:
        pass
    else:
        raise AssertionError("一个词不能单独成组")
    delete_group(ws, gid)
    left = groups_for_lemma(ws, "section")
    assert left == []
    assert groups_for_lemma(ws, "department")[0]["summary"] == "另一组"


def test_missing_word_is_added_to_the_existing_group():
    ws = {
        "words": [{"lemma": "section", "favorited": True}],
        "word_link_groups": [],
        "word_link_members": [],
    }
    created = add_lemmas(
        ws,
        ["section", "department"],
        summary="部门",
        notes=[{"lemma": "section", "note": "小部门"}],
    )
    gid = created["group"]["id"]
    added = add_lemmas(
        ws,
        ["section", "department", "division"],
        summary="部门怎么分",
        notes=[{"lemma": "division", "note": "划分出来的一块"}],
    )
    assert added["changed"] is True
    assert added["added"] == ["division"]
    assert added["group"]["id"] == gid
    notes = {item["lemma"].lower(): item["note"] for item in added["group"]["members"]}
    assert notes["section"] == "小部门"
    assert notes["division"] == "划分出来的一块"
    assert len(ws["word_link_groups"]) == 1
    assert ws["words"][0]["favorited"] is True
    again = apply_tool(ws, "english_word_groups_add", {"lemmas": ["division", "section"]})
    assert again["ok"] is True and again["changed"] is False
    fresh: dict = {"word_link_groups": [], "word_link_members": []}
    synonyms = apply_tool(
        fresh, "english_word_groups_add", {"lemmas": ["big", "large"], "summary": "都是大"},
    )
    assert synonyms["action"] == "created"
    assert len(fresh["word_link_groups"]) == 1
    lone = apply_tool(
        {"word_link_groups": [], "word_link_members": []},
        "english_word_groups_add",
        {"lemmas": ["only"]},
    )
    assert lone["ok"] is False


def test_filter_page_shows_the_group_for_the_current_word(monkeypatch):
    from app.apps.english_learning.widgets import wordbook_panel as panel
    from PySide2.QtWidgets import QPushButton

    from app.apps.english_learning.widgets.word_link_panel import WordLinkButtons

    class _Sig:
        def connect(self, *_args, **_kwargs):
            return None

    class _QuietThread:
        def __init__(self, *_args, **_kwargs):
            self.result_ready = _Sig()
            self.finished = _Sig()

        def isRunning(self):
            return False

        def start(self):
            return None

    monkeypatch.setattr(panel, "WordBookCrawlerThread", _QuietThread)
    ws = {"words": []}
    upsert_group(
        ws,
        summary="都能表示部门",
        members=[
            {"lemma": "section", "note": "小部门"},
            {"lemma": "division", "note": "一块"},
        ],
    )
    app = QApplication.instance() or QApplication([])
    page = panel.WordbookSessionPage(
        ws,
        {"id": "book", "name": "测试", "words": ["division", "section"]},
        "filter",
        on_favorite_toggle=lambda *_args: None,
        on_save=lambda: None,
    )
    page.resize(520, 640)
    page.show()
    app.processEvents()
    assert isinstance(page._links, WordLinkButtons)
    assert page._links.isVisible()
    join = page.findChild(QPushButton, "WordLinkJoin")
    view = page.findChild(QPushButton, "WordLinkView")
    assert join is not None and view is not None and view.isVisible()

    def _box(widget):
        origin = widget.mapTo(page._word_zone, widget.rect().topLeft())
        return origin.x(), origin.y(), widget.width(), widget.height()

    word_x, _word_y, word_w, word_h = _box(page._word_lab)
    join_x, join_y, join_w, join_h = _box(join)
    assert word_w >= page._word_lab.fontMetrics().horizontalAdvance(page._word_lab.text())
    assert word_x + word_w <= join_x
    assert join_y + join_h > _word_y and join_y < _word_y + word_h
    page._word_lab.setText("dock")
    page._ph_lab.setText("英 /dɒk/\n美 /dɑːk/")
    page.resize(860, 640)
    app.processEvents()
    page._word_zone.reflow()
    word_x, word_y, word_w, _word_h = _box(page._word_lab)
    join_x, join_y, _join_w, _join_h = _box(join)
    phon_x, phon_y, phon_w, _phon_h = _box(page._ph_lab)
    assert word_x + word_w <= join_x < phon_x
    assert abs(word_y - phon_y) < 24
    assert phon_x + phon_w >= page._word_zone.width() - 24
    assert abs(page._act_ignore_btn.y() - page._act_fav_red_btn.y()) < 8
    page._word_lab.setText("argument")
    page._ph_lab.setText("英 /ˈɑːɡjumənt; ˈɑːɡjʊmənt/\n美 /ˈɑːrɡjumənt; ˈɑːrɡjəmənt/")
    page.resize(360, 640)
    app.processEvents()
    page._word_zone.reflow()
    advance = page._word_lab.fontMetrics().horizontalAdvance("argument")
    word_x, word_y, word_w, word_h = _box(page._word_lab)
    link_x, link_y, link_w, link_h = _box(page._links)
    phon_x, phon_y, _phon_w, _phon_h = _box(page._ph_lab)
    assert word_w >= advance
    assert phon_y >= word_y + word_h - 2
    assert word_x + word_w <= link_x or link_y >= word_y + word_h - 2
    assert abs(page._act_ignore_btn.y() - page._act_fav_red_btn.y()) < 8
    page.close()


def test_lookup_tab_puts_join_between_the_word_and_the_phonetic(monkeypatch):
    from PySide2.QtWidgets import QPushButton, QVBoxLayout, QWidget

    from app.apps.english_learning.widgets.compact_widgets import DictMiniWidget

    def _query(text, _ws):
        if text == "specific":
            return {
                "found": True,
                "word": {
                    "lemma": "specific",
                    "phonetic_uk": "spəˈsɪfɪk",
                    "phonetic_us": "spəˈsɪfɪk",
                    "meanings": [{"pos": "adj.", "definition": "明确的"}],
                },
                "translation": "",
                "error": "",
                "source": "youdao",
            }
        return {
            "found": False,
            "word": None,
            "translation": "",
            "error": f"未找到「{text}」",
            "source": "youdao",
        }

    monkeypatch.setattr("app.apps.english_learning.dict_lookup.lookup_dict_query", _query)
    app = QApplication.instance() or QApplication([])

    class _Host(QWidget):
        def __init__(self, child):
            super().__init__()
            self.opened = None
            lay = QVBoxLayout(self)
            lay.addWidget(child)

        def open_word_link_page(self, kind, lemma="", group_id=""):
            self.opened = (kind, lemma, group_id)

    lookup = DictMiniWidget({}, lambda: None, lambda _text: None, lambda: None, lambda: False)
    host = _Host(lookup)
    host.resize(360, 640)
    host.show()
    app.processEvents()
    lookup._input.setText("specific")
    lookup._do_lookup()
    assert lookup._lookup_status.isVisible()
    assert lookup._lookup_status.text() == "正在查询…"
    assert lookup._btn_search.text() == "查询中"
    assert "正在查询" in lookup._content.toPlainText()
    assert lookup._btn_search.isEnabled() is False
    lookup._lookup_threads[-1].wait(3000)
    app.processEvents()
    join = lookup.findChild(QPushButton, "WordLinkJoin")
    view = lookup.findChild(QPushButton, "WordLinkView")
    assert join is not None and join.isVisible()
    assert view is not None and not view.isVisible()
    assert "spə" not in lookup._content.toPlainText()
    assert "明确的" in lookup._content.toPlainText()
    lookup._ph_lab.setText("英 /ˌɑːɡjʊˈmentɪʃən; ˈɑːɡjʊmənt/\n美 /ˌɑːrɡjəmenˈteɪʃən/")
    lookup.resize(360, 640)
    host.resize(360, 640)
    app.processEvents()
    lookup._head.reflow()
    advance = lookup._word_lab.fontMetrics().horizontalAdvance("specific")
    assert lookup._word_lab.width() >= advance
    assert lookup._ph_lab.y() >= lookup._word_lab.y() + lookup._word_lab.height() - 2
    join.click()
    assert host.opened == ("join", "specific", "")
    lookup._input.setText("zzzznotaword")
    lookup._do_lookup()
    lookup._lookup_threads[-1].wait(3000)
    app.processEvents()
    assert not lookup._head.isVisible()
    assert "未找到" in lookup._content.toPlainText()
    host.close()


def test_dict_query_asks_the_dictionary_instead_of_the_backend(monkeypatch):
    from app.apps.english_learning.dict_lookup import lookup_dict_query

    def boom(*_args, **_kwargs):
        raise AssertionError("查词不应再等后台爬虫")

    monkeypatch.setattr(
        "app.apps.english_learning.vocab_crawler.CrawlerClient.crawl_word",
        boom,
    )
    monkeypatch.setattr(
        "app.apps.english_learning.vocab_crawler.direct_youdao_lookup",
        lambda lemma: {
            "lemma": lemma,
            "phonetic_uk": "/spəˈsɪfɪk/",
            "phonetic_us": "",
            "meanings": [{"pos": "adj.", "definition": "明确的"}],
            "examples": [],
            "error": "",
        },
    )
    local = lookup_dict_query(
        "specific",
        {"words": [{"lemma": "specific", "meanings": [{"definition": "已有"}], "phonetic_uk": "x"}]},
    )
    assert local["source"] == "local"
    assert local["word"]["meanings"][0]["definition"] == "已有"
    found = lookup_dict_query("specific", {"words": [{"lemma": "specific"}]})
    assert found["found"] is True
    assert found["source"] == "youdao"
    assert found["word"]["meanings"][0]["definition"] == "明确的"


def test_link_draft_keeps_written_notes_and_skips_phrases():
    from app.apps.english_learning.word_ai_service import merge_link_draft

    merged = merge_link_draft(
        "我写的综述",
        [
            {"lemma": "constitute", "note": "组成一个整体"},
            {"lemma": "compose", "note": ""},
            {"lemma": "", "note": ""},
        ],
        {
            "summary": "模型想改综述",
            "members": [
                {"lemma": "constitute", "note": "不要盖掉"},
                {"lemma": "compose", "note": "把部分写成整体"},
                {"lemma": "consist of", "note": "短语"},
                {"lemma": "consist", "note": "由部分组成"},
            ],
        },
    )
    notes = {item["lemma"].lower(): item["note"] for item in merged["members"]}
    assert notes["constitute"] == "组成一个整体"
    assert notes["compose"] == "把部分写成整体"
    assert notes["consist"] == "由部分组成"
    assert "consist of" not in notes
    assert merged["summary"] == "我写的综述"


def test_editor_ai_fills_the_open_draft_without_saving():
    from PySide2.QtWidgets import QApplication, QPushButton

    from app.apps.english_learning.widgets.word_link_panel import WordLinkEditorPage

    QApplication.instance() or QApplication([])
    saved = {"n": 0}
    ws = {"words": [], "word_link_groups": [], "word_link_members": []}
    page = WordLinkEditorPage(ws, "dissatisfied", "", lambda: saved.__setitem__("n", saved["n"] + 1), lambda: None)
    assert page.findChild(QPushButton, "WordLinkAiFill").text() == "让 AI 补充"
    page._apply_suggestion({
        "summary": "不满的近义词",
        "members": [
            {"lemma": "dissatisfied", "note": "对具体的事不满"},
            {"lemma": "unsatisfied", "note": "没有得到满足"},
            {"lemma": "consist of", "note": "短语"},
        ],
    })
    rows = {
        row._lemma_edit.text().lower(): row._note_edit.text()
        for row in page._rows
        if row._lemma_edit.text().strip()
    }
    assert rows["dissatisfied"] == "对具体的事不满"
    assert rows["unsatisfied"] == "没有得到满足"
    assert "consist of" not in rows
    assert page._summary.text() == "不满的近义词"
    assert saved["n"] == 0
    assert ws["word_link_groups"] == []
    page.close()
