"""Smoke: 关键英语学习 widget 可实例化（捕获缺 import 的 NameError）。"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide2")

from PySide2.QtWidgets import QApplication


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def workspace():
    from app.apps.english_learning import model as elm

    ws: dict = {}
    elm.ensure_workspace_shape(ws)
    return ws


def test_grade_outage_is_not_shown_as_raw_server_text():
    from app.apps.english_learning.pending_reviews import grade_service_down, public_grade_error

    assert grade_service_down("Internal Server Error")
    shown = public_grade_error("HTTP 503 POST http://melina.com.cn/api/agent/job\ntunnel agent offline")
    assert "tunnel agent offline" in shown
    assert "云端后端没有挂上隧道" in shown
    assert not grade_service_down("LLM 未配置，无法批改例句。")
    assert not grade_service_down("tunnel agent offline")


def test_prefetch_fills_the_earliest_gap():
    from app.apps.english_learning.widgets.wordbook_panel import next_prefetch_lemma

    pool = [f"w{n}" for n in range(1, 61)]
    # 正在学第 41 个（下标 40），42 和 43 已经好了，下一个必须是 44，而不是跳到后面。
    ready = {"w42", "w43"}
    assert next_prefetch_lemma(pool, 40, ready, set()) == "w44"
    ready.update({f"w{n}" for n in range(44, 52)})
    # 窗口滑到第 43 个词时，44 到 51 已经好了，下一个是 52，补上后再到 53。
    assert next_prefetch_lemma(pool, 42, ready, set()) == "w52"
    ready.add("w52")
    assert next_prefetch_lemma(pool, 42, ready, set()) == "w53"
    assert next_prefetch_lemma(pool, 40, ready, set()) == ""


def test_wordbook_launcher_instantiates(qapp, workspace):
    from app.apps.english_learning.widgets.wordbook_panel import WordBookLauncher

    w = WordBookLauncher(workspace, lambda _l, _f: True)
    assert w is not None


def test_comprehensive_daily_plan_page_instantiates(qapp, workspace):
    from app.apps.english_learning.widgets.daily_plan_view import ComprehensiveDailyPlanPage

    page = ComprehensiveDailyPlanPage(workspace, on_save=lambda: None)
    assert page is not None


def test_segmented_reader_instantiates(qapp):
    from app.apps.english_learning.widgets.reader_widget import SegmentedReader

    reader = SegmentedReader()
    assert reader is not None


def test_unified_lookup_compat_aliases():
    from app.apps.english_learning.unified_lookup import (
        UnifiedLookup,
        UnifiedLookupService,
        _fetch_youdao_sentence_translation,
        _fetch_youdao_word,
    )

    assert UnifiedLookup is UnifiedLookupService
    assert callable(_fetch_youdao_word)
    assert callable(_fetch_youdao_sentence_translation)
