# -*- coding: utf-8 -*-
"""
英语学习主窗口 — 重构版。

Tab 结构：首页 | 单词表 | 短语表 | 例句表 | 单词书 | 阅读 | 写作 | 口语 | 汇总 | 设置
搜索栏：仅首页、单词表、短语表、例句表有搜索栏（位于各 tab 内容顶部）
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
import os
import shutil
from typing import Any, Dict, List, Optional

from PySide2.QtCore import QThread, Qt, QUrl, Signal
from PySide2.QtGui import QDesktopServices
from PySide2.QtWidgets import (
    QDialog,
    QFileDialog,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning import theme as el_theme
from app.apps.english_learning.unified_lookup import QueryKind, classify_query
from app.apps.english_learning.widgets.phrase_panel import PhraseDetailPanel, PhraseLeftPanel
from app.apps.english_learning.widgets.sentence_panel import SentenceListPanel, SentenceDetailPanel
from app.apps.english_learning.widgets.daily_plan_view import (
    ComprehensiveDailyPlanPage,
)
from app.apps.english_learning.widgets.card_browser import CardBrowserPage
from app.common.storage import JsonStorage


class _ExampleCrawlerThread(QThread):
    """后台爬取例句线程（避免阻塞 UI）。"""

    result_ready = Signal(str, list)
    error_ready = Signal(str, str)

    def __init__(self, key: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._key = key

    def run(self) -> None:
        try:
            from app.apps.english_learning.unified_lookup import _fetch_youdao_word
            data = _fetch_youdao_word(self._key)
            self.result_ready.emit(self._key, data.get("examples") or [])
        except Exception as e:  # noqa: BLE001
            self.error_ready.emit(self._key, str(e))


class EnglishLearningWindow(QWidget):
    """英语学习主窗口。"""

    def __init__(self, workspace: Dict[str, Any], storage: JsonStorage, parent=None, embedded: bool = True) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._storage = storage
        elm.ensure_workspace_shape(self._ws)
        if embedded:
            self.setWindowFlags(Qt.Widget)

        self.setWindowTitle("英语学习")
        self.setObjectName("EnglishLearningRoot")
        self.setAutoFillBackground(True)
        from app.common.shell_palette import install_dark_surface

        install_dark_surface(self)
        self.setStyleSheet(
            "#EnglishLearningRoot { background:#0b1220; color:#e5e7eb; }"
            "#EnglishLearningRoot QStackedWidget, #EnglishLearningRoot QSplitter,"
            "#EnglishLearningRoot QScrollArea, #EnglishLearningRoot QTabWidget"
            " { background:#0b1220; color:#e5e7eb; }"
            "#EnglishLearningRoot QScrollArea { border:none; }"
        )

        self._current_section = "home"
        # 「卡片跳转返回」上下文：从写作/口语/汇总卡双击单词跳转「单词表」时压栈，
        # 记录来源页面与位置，供「← 返回」按钮恢复（压栈行为）。
        self._return_frame: Optional[Dict[str, Any]] = None
        # 内部导航标志：跳转/返回流程中的 navigate_to 不清除返回上下文。
        self._internal_nav = False
        self._word_edit_mode = False
        self._phrase_edit_mode = False
        self._sentence_edit_mode = False
        self._pending_lookup: Optional[Dict[str, Any]] = None
        self._pending_phrase: Optional[Dict[str, Any]] = None
        self._pending_sentence: Optional[Dict[str, Any]] = None
        self._lookup_thread: Optional[QThread] = None
        # 例句缓存（会话内，关闭应用即清空）
        self._example_cache: Dict[str, List[Dict[str, str]]] = {}
        self._example_threads: Dict[str, "_ExampleCrawlerThread"] = {}

        # nav
        self._NAV_KEYS = ("home", "today_plan", "words", "phrases", "sentences", "wordbooks", "reading", "writing", "spoken", "cards", "settings")
        self._NAV_LABELS = ("首页", "今日计划", "单词表", "短语表", "例句表", "单词书", "阅读/听力", "写作", "口语", "汇总", "设置")
        self._SECTION_TO_NAV = {k: i for i, k in enumerate(self._NAV_KEYS)}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Tab 栏 ──
        tab_bar = QFrame()
        tab_bar.setObjectName("elTabBar")
        tab_bar.setStyleSheet(
            "#elTabBar { background:#0f172a; border-bottom:1px solid #1f2937; }"
        )
        tab_lay = QHBoxLayout(tab_bar)
        tab_lay.setContentsMargins(10, 6, 10, 6)
        tab_lay.setSpacing(6)
        self._nav_btns: List[QPushButton] = []
        _tab_css = (
            "QPushButton { background:transparent; color:#94a3b8; border:none; border-radius:6px; "
            "padding:6px 12px; font-size:" + str(FONT_EMPH) + "px; font-weight:700; }"
            "QPushButton:hover { color:#e2e8f0; background:#1e293b; }"
            "QPushButton:checked { color:#fff; background:#2563eb; }"
        )
        for i, (key, lab) in enumerate(zip(self._NAV_KEYS, self._NAV_LABELS)):
            btn = QPushButton(lab)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(_tab_css)
            btn.clicked.connect(lambda _=False, k=key: self.navigate_to(k))
            tab_lay.addWidget(btn, 0)
            self._nav_btns.append(btn)
        docs = QPushButton("英语文档")
        docs.setCursor(Qt.PointingHandCursor)
        docs.setStyleSheet(_tab_css)
        docs.clicked.connect(self._open_english_docs)
        tab_lay.addWidget(docs, 0)
        tab_lay.addStretch(1)
        root.addWidget(tab_bar)
        self._tab_bar = tab_bar

        # ── 主内容区 ──
        self._body_split = QSplitter(Qt.Horizontal)
        self._body_split.setChildrenCollapsible(False)

        # 左侧面板
        self._left_panel = QWidget()
        self._left_panel.setMinimumWidth(200)
        self._left_panel.setMaximumWidth(360)
        left_lay = QVBoxLayout(self._left_panel)
        left_lay.setContentsMargins(6, 8, 6, 8)
        left_lay.setSpacing(8)
        self._left_stack = QStackedWidget()
        # 0: 空（首页/设置不显示左侧栏）
        self._left_stack.addWidget(QWidget())
        # 1: 单词列表
        self._list_words = QListWidget()
        list_css = (
            "QListWidget { background:#0f172a; color:#e2e8f0; border:1px solid #334155; border-radius:8px; "
            "font-size:" + str(FONT_BODY) + "px; padding:4px; }"
            "QListWidget::item { padding:4px 6px; border-radius:6px; min-height:32px; }"
            "QListWidget::item:selected { background:#1e3a8a; color:#f8fafc; }"
        )
        self._list_words.setStyleSheet(list_css)
        self._list_words.currentItemChanged.connect(self._on_word_list_changed)
        self._left_stack.addWidget(self._build_words_left_panel())
        # 2: 短语两栏（依赖词 | 短语）
        self._phrase_tree = PhraseLeftPanel()
        self._phrase_tree.dependency_selected.connect(self._on_phrase_dep_selected)
        self._phrase_tree.phrase_selected.connect(self._on_phrase_selected)
        self._left_stack.addWidget(self._wrap_list_with_add(
            self._phrase_tree, "录入短语", self._on_import_phrases,
            extra_buttons=[("📚 短语学习", self._open_phrase_study)],
        ))
        # 3: 例句树
        from app.apps.english_learning.widgets.sentence_panel import SentenceTreePanel
        self._sentence_tree = SentenceTreePanel()
        self._sentence_tree.dependency_selected.connect(self._on_sentence_dep_selected)
        self._left_stack.addWidget(self._wrap_list_with_add(
            self._sentence_tree, "录入例句", self._on_import_sentences,
            extra_buttons=[("📝 例句学习", self._open_sentence_study)],
        ))
        # 4: 写作列表
        self._list_writing = QListWidget()
        self._list_writing.setStyleSheet(list_css)
        self._list_writing.currentItemChanged.connect(self._on_writing_list_changed)
        self._left_stack.addWidget(self._wrap_list_with_add(self._list_writing, "添加写作", self._on_add_writing_excerpt))
        left_lay.addWidget(self._left_stack, 1)
        self._body_split.addWidget(self._left_panel)

        # 右侧主区域
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(8, 8, 8, 8)
        rv.setSpacing(8)
        self._stack_main = QStackedWidget()
        self._built_page_indices: set[int] = set()
        self._lazy_page_indices: set[int] = set()

        # ── 各页面（重页 6–10 懒加载）──
        self._build_pages()

        rv.addWidget(self._stack_main, 1)

        self._body_split.addWidget(right)
        self._body_split.setSizes([0, 1200])

        from app.common.widgets.left_panel_guard import configure_protected_left_splitter
        configure_protected_left_splitter(self._body_split, left_index=0)
        self._locked_left_w = 240
        self._body_split.splitterMoved.connect(self._on_splitter_moved)

        root.addWidget(self._body_split, 1)

        self.navigate_to("home")
        # 异步检测模型与连接状态（不阻塞首屏）
        if hasattr(self, "_system_status"):
            self._system_status.start()

    # ═══════════════════════════════════════════════════════════════════════
    # 页面构建
    # ═══════════════════════════════════════════════════════════════════════

    def _build_pages(self) -> None:
        """构建所有 tab 页面。"""
        # 0: 首页（顶部搜索栏 + 单词书区域；后续可继续添加更多布局应用）
        from app.apps.english_learning.widgets.wordbook_panel import WordBookLauncher, BookShelf
        self._home = WordBookLauncher(
            self._ws,
            on_favorite_toggle=self._on_wordbook_favorite_toggle,
            on_save=self._after_wordbook_mutate,
        )
        # 首页搜索栏。整页放进滚动区，单词书封面和作文区按内容高度展开，不再互相挤扁。
        home_page = QWidget()
        home_page.setObjectName("EnglishHomePage")
        home_lay = QVBoxLayout(home_page)
        home_lay.setContentsMargins(12, 12, 12, 12)
        home_lay.setSpacing(12)
        from app.apps.english_learning.widgets.unified_search_bar import UnifiedSearchBar
        self._home_search = UnifiedSearchBar(self._ws, expected_kind=None, parent=self)
        self._home_search.lookup_finished.connect(self._on_lookup_result)
        home_lay.addWidget(self._home_search, 0)
        shelf_head = QHBoxLayout()
        shelf_head.setSpacing(10)
        shelf_title = QLabel("单词书")
        shelf_title.setStyleSheet(label_css(FONT_H3, "#e2e8f0", weight=800))
        shelf_head.addWidget(shelf_title, 1)
        all_books = QPushButton("全部单词书")
        all_books.setCursor(Qt.PointingHandCursor)
        all_books.setMinimumHeight(int(FONT_BODY * 1.6 + 8))
        all_books.setStyleSheet(el_theme.btn_ghost_qss())
        all_books.clicked.connect(lambda: self.navigate_to("wordbooks"))
        shelf_head.addWidget(all_books, 0)
        home_lay.addLayout(shelf_head)
        self._home_shelf = BookShelf(self._home._books)
        self._home_shelf.book_clicked.connect(lambda bid: self._open_word_book(bid))
        self._home_shelf.refresh_stats(self._ws)
        home_lay.addWidget(self._home_shelf, 0)

        # 全局汇总（卡片式仪表盘：单词卡 / 句子卡 / 知识卡，含全部来源统计）
        home_lay.addWidget(self._build_summary_section(), 0)
        home_lay.addWidget(self._build_my_essays_section(), 0)

        # 模型与连接状态面板（异步检测 TTS / ASR / 外网，loading 持续转动）
        from app.apps.english_learning.widgets.system_status_panel import SystemStatusPanel
        self._system_status = SystemStatusPanel()
        home_lay.addWidget(self._system_status, 0)

        home_lay.addStretch(1)
        home_scroll = QScrollArea()
        home_scroll.setObjectName("EnglishHomeScroll")
        home_scroll.setWidgetResizable(True)
        home_scroll.setFrameShape(QFrame.NoFrame)
        home_scroll.setStyleSheet("#EnglishHomeScroll { background:transparent; border:none; }")
        home_scroll.setWidget(home_page)
        self._stack_main.addWidget(home_scroll)

        # 0.5: 今日计划（综合每日计划）
        self._today_plan_page = ComprehensiveDailyPlanPage(
            self._ws, on_save=lambda: self._save(background_remote=True)
        )
        self._today_plan_page.request_jump.connect(self._on_daily_booth_jump)
        self._today_plan_page.plan_changed.connect(self._refresh_today_booth)
        self._stack_main.addWidget(self._today_plan_page)

        # 1: 单词表
        words_page = QWidget()
        words_lay = QVBoxLayout(words_page)
        words_lay.setContentsMargins(0, 0, 0, 0)
        words_lay.setSpacing(0)
        # 跳转返回条：从卡片双击单词跳转过来时显示「← 返回」，点此回到原页面与位置。
        self._words_back_btn = QPushButton("← 返回")
        self._words_back_btn.setCursor(Qt.PointingHandCursor)
        self._words_back_btn.setFixedHeight(34)
        self._words_back_btn.setStyleSheet(
            "QPushButton { background:#1e293b; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:8px; padding:4px 14px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
            "QPushButton:hover { border-color:#3b82f6; }"
        )
        self._words_back_btn.setVisible(False)
        self._words_back_btn.clicked.connect(self._on_return_from_word)
        words_lay.addWidget(self._words_back_btn, 0)
        self._words_search = UnifiedSearchBar(self._ws, expected_kind=QueryKind.WORD, parent=self)
        self._words_search.lookup_finished.connect(self._on_lookup_result)
        words_lay.addWidget(self._words_search, 0)
        from app.apps.english_learning.widgets.word_detail_panel import WordDetailPanel
        self._word_detail = WordDetailPanel()
        self._word_detail.set_workspace(self._ws, lambda: self._save(background_remote=True))
        self._word_detail.set_sentences_v2(self._ws.get("sentences_v2") or [])
        self._word_detail.favorite_toggled.connect(self._on_word_favorite_toggled_v2)
        self._word_detail.consider_toggled.connect(self._on_word_consider_toggled)
        self._word_detail.edit_saved.connect(self._on_word_edit_saved)
        self._word_detail.ai_analyze_requested.connect(self._on_ai_analyze)
        self._word_detail.ai_fill_requested.connect(self._on_ai_fill)
        self._word_detail.example_starred.connect(self._on_example_starred)
        # 兼容旧信号名
        words_lay.addWidget(self._word_detail, 1)
        self._stack_main.addWidget(words_page)

        # 2: 短语表
        phrases_page = QWidget()
        phrases_lay = QVBoxLayout(phrases_page)
        phrases_lay.setContentsMargins(0, 0, 0, 0)
        phrases_lay.setSpacing(0)
        self._phrases_search = UnifiedSearchBar(self._ws, expected_kind=QueryKind.PHRASE, parent=self)
        self._phrases_search.lookup_finished.connect(self._on_lookup_result)
        phrases_lay.addWidget(self._phrases_search, 0)
        from app.apps.english_learning.widgets.phrase_panel import PhraseDetailPanel
        self._phrase_detail = PhraseDetailPanel()
        self._phrase_detail.set_sentences_v2(self._ws.get("sentences_v2") or [])
        self._phrase_detail.phrase_card_clicked.connect(self._on_phrase_card_clicked)
        self._phrase_detail.example_starred.connect(self._on_phrase_example_starred)
        self._phrase_detail.favorite_toggled.connect(self._on_phrase_favorite_toggled_v2)
        self._phrase_detail.edit_saved.connect(self._on_phrase_edit_saved)
        phrases_lay.addWidget(self._phrase_detail, 1)
        self._stack_main.addWidget(phrases_page)

        # 3: 例句表（左列表 | 右详情）
        sentences_page = QWidget()
        sentences_lay = QVBoxLayout(sentences_page)
        sentences_lay.setContentsMargins(0, 0, 0, 0)
        sentences_lay.setSpacing(0)
        self._sentences_search = UnifiedSearchBar(self._ws, expected_kind=QueryKind.SENTENCE, parent=self)
        self._sentences_search.lookup_finished.connect(self._on_lookup_result)
        sentences_lay.addWidget(self._sentences_search, 0)

        self._sentence_list = SentenceListPanel()
        self._sentence_list.save_sentence.connect(self._on_sentence_saved)
        self._sentence_list.delete_sentence.connect(self._on_sentence_deleted)
        self._sentence_list.sentence_clicked.connect(self._on_sentence_selected)
        self._sentence_detail = SentenceDetailPanel()
        self._sentence_detail.save_sentence.connect(self._on_sentence_saved)
        self._sentence_detail.delete_sentence.connect(self._on_sentence_deleted)
        self._sentence_detail.record_requested.connect(self._on_sentence_record_requested)

        self._sentence_split = QSplitter(Qt.Horizontal)
        self._sentence_split.setChildrenCollapsible(False)
        self._sentence_split.addWidget(self._sentence_list)
        # 白线（列表 | 详情 分隔）
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setStyleSheet("QFrame { background:#334155; max-width:1px; }")
        self._sentence_split.addWidget(sep)
        self._sentence_split.addWidget(self._sentence_detail)
        self._sentence_split.setSizes([440, 1, 640])
        self._sentence_split.handle(1).setEnabled(False)
        self._sentence_split.handle(2).setEnabled(False)
        sentences_lay.addWidget(self._sentence_split, 1)
        self._stack_main.addWidget(sentences_page)

        # 3.5: 单词书（固定词书浏览：封面网格 + 单词浏览，复用 self._home launcher）
        wordbooks_page = QWidget()
        wb_lay = QVBoxLayout(wordbooks_page)
        wb_lay.setContentsMargins(0, 0, 0, 0)
        wb_lay.setSpacing(0)
        wb_lay.addWidget(self._home, 1)
        self._stack_main.addWidget(wordbooks_page)
        self._built_page_indices.update({0, 1, 2, 3, 4, 5})

        # 6–10：写作 / 口语 / 题库 / 汇总 / 阅读 — 首次进入 tab 时再构建（含 torch 等重 import）
        for idx in range(6, 11):
            ph = QWidget()
            ph.setObjectName(f"elLazyPage{idx}")
            ph.setStyleSheet("background:#0b1220;")
            self._stack_main.addWidget(ph)
            self._lazy_page_indices.add(idx)

        # 11: 设置
        from app.apps.english_learning.widgets.settings_panel import SettingsPanel
        self._settings_panel = SettingsPanel()
        self._stack_main.addWidget(self._settings_panel)
        self._built_page_indices.add(11)

    def _replace_stack_page_at(self, index: int, widget: QWidget) -> None:
        old = self._stack_main.widget(index)
        self._stack_main.removeWidget(old)
        old.deleteLater()
        self._stack_main.insertWidget(index, widget)

    def _ensure_lazy_page(self, index: int) -> None:
        if index not in self._lazy_page_indices:
            return
        if index == 6:
            from app.apps.english_learning.widgets.writing_app import WritingApp

            self._writing_app = WritingApp(
                self._ws, on_save=self._on_writing_saved, on_open_cards=self._open_cards
            )
            self._writing_app.navigate_to_word.connect(self._on_card_navigate_word)
            self._writing_app.navigate_to_sentence.connect(self._on_card_navigate_sentence)
            self._replace_stack_page_at(6, self._writing_app)
        elif index == 7:
            from app.apps.english_learning.widgets.speaking_app import SpeakingApp

            self._speaking_app = SpeakingApp(
                self._ws,
                on_save=self._on_spoken_saved,
                on_open_cards=self._open_cards,
                on_open_bank=self._open_speaking_bank,
            )
            self._speaking_app.navigate_to_word.connect(self._on_card_navigate_word)
            self._speaking_app.navigate_to_sentence.connect(self._on_card_navigate_sentence)
            self._replace_stack_page_at(7, self._speaking_app)
        elif index == 8:
            from app.apps.english_learning.widgets.speaking_bank import SpeakingBankPage

            self._speaking_bank = SpeakingBankPage(self._ws, on_save=self._on_spoken_saved)
            self._replace_stack_page_at(8, self._speaking_bank)
        elif index == 9:
            self._card_browser = CardBrowserPage(self._ws, on_save=self._save)
            self._card_browser.word_requested.connect(self._on_card_navigate_word)
            self._replace_stack_page_at(9, self._card_browser)
        elif index == 10:
            from app.apps.english_learning.widgets.reading_app import ReadingListeningApp

            self._reading_app = ReadingListeningApp(self._ws, on_save=self._save)
            self._reading_app.fill_changed.connect(self._tab_bar.setHidden)
            self._replace_stack_page_at(10, self._reading_app)
        self._lazy_page_indices.discard(index)
        self._built_page_indices.add(index)

    # ═══════════════════════════════════════════════════════════════════════
    # 导航
    # ═══════════════════════════════════════════════════════════════════════

    def _open_english_docs(self) -> None:
        """打开文档应用里的英语文档分区，不另存一份单词数据。"""
        win = self.window()
        opener = getattr(win, "open_notebook_folder", None)
        if opener is None:
            return
        from app.apps.notebook.model import NB_ENGLISH

        opener(NB_ENGLISH)

    def apply_tab_access(self, allowed: Optional[List[str]]) -> None:
        """None 表示不限制。有名单时藏起没授权的标签，并离开当前无权的页。"""
        self._allowed_tabs = None if allowed is None else {str(tab) for tab in allowed}
        first = None
        for key, btn in zip(self._NAV_KEYS, self._nav_btns):
            show = self._allowed_tabs is None or key in self._allowed_tabs
            btn.setVisible(show)
            if show and first is None:
                first = key
        if self._allowed_tabs is not None and self._current_section not in self._allowed_tabs and first:
            self.navigate_to(first)

    def navigate_to(self, section: str) -> None:
        """切换到指定 tab。"""
        # 非内部导航（用户点击 tab / 其它入口）→ 清除「卡片跳转返回」上下文。
        if not getattr(self, "_internal_nav", False):
            self._return_frame = None
            if hasattr(self, "_words_back_btn"):
                self._words_back_btn.setVisible(False)
        if section == "audio":
            section = "words"
        if section not in self._SECTION_TO_NAV:
            return
        allowed = getattr(self, "_allowed_tabs", None)
        if allowed is not None and section not in allowed:
            return
        self._current_section = section
        self._word_edit_mode = False
        self._phrase_edit_mode = False
        self._sentence_edit_mode = False

        # 同步 tab 选中态
        idx = self._SECTION_TO_NAV[section]
        for i, btn in enumerate(self._nav_btns):
            btn.blockSignals(True)
            btn.setChecked(i == idx)
            btn.blockSignals(False)

        # 左侧栏映射
        left_map = {
            "home": 0, "today_plan": 0, "words": 1, "phrases": 2, "sentences": 3,
            "wordbooks": 0, "reading": 0, "writing": 0, "spoken": 0, "cards": 0, "settings": 0,
        }
        self._left_stack.setCurrentIndex(left_map.get(section, 0))

        # 中间区映射
        center_map = {
            "home": 0, "today_plan": 1, "words": 2, "phrases": 3, "sentences": 4,
            "wordbooks": 5, "writing": 6, "spoken": 7, "cards": 9, "reading": 10, "settings": 11,
        }
        stack_idx = center_map.get(section, 0)
        if stack_idx in self._lazy_page_indices:
            self._ensure_lazy_page(stack_idx)
        self._stack_main.setCurrentIndex(stack_idx)
        if section == "home" and hasattr(self, "_my_essays"):
            self._my_essays.refresh()

        # 左侧栏显示/隐藏
        # 注意：只有「单词表/短语表/例句表」三个 tab 在主窗口左栏有内容
        # （index 1/2/3 = 词列表 / 短语树 / 例句树）。其余 tab（首页、今日计划、单词书、
        # 写作、阅读、口语、汇总、设置）左栏都是空面板（index 0），必须隐藏，
        # 否则会渲染出一条左侧空白列（尤其写作/阅读/口语——短语表因为有内容所以看不出）。
        if section != "reading":
            reading = getattr(self, "_reading_app", None)
            if reading is not None and getattr(reading, "_filled", False):
                reading.set_reader_fill(False)
        show_left = section in ("words", "phrases", "sentences")
        if show_left:
            # 显示左栏：恢复最小/最大宽度，并把多余宽度给右侧（左栏=左导航/列表内容）
            self._left_panel.setMinimumWidth(200)
            self._left_panel.setMaximumWidth(360)
            sizes = self._body_split.sizes()
            left_w = int(getattr(self, "_locked_left_w", 240) or 240)
            if not sizes or sizes[0] < 160:
                total = sum(sizes) if sizes else 1200
                self._body_split.setSizes([left_w, max(400, total - left_w)])
            self._left_panel.setVisible(True)
        else:
            # 隐藏左栏（写作/首页/阅读等无左导航的 tab）。
            # 关键：只 setVisible(False) + 清零最小宽度，**不要**再调 setSizes([0,...])。
            # 因为对「当前可见」的子项调用 setSizes 会让 QSplitter 按尺寸推断可见性，
            # 把本应隐藏的左栏重新 show 出来（钳在 minWidth），形成「左侧空白列」。
            # setVisible(False) 后 splitter 会自动把全部宽度给右栏，无需手动 setSizes。
            self._left_panel.setMinimumWidth(0)
            self._left_panel.setMaximumWidth(16777215)
            self._left_panel.setVisible(False)

        # 各 tab 初始化
        if section == "home":
            self._home.refresh_stats(self._ws)
            self._refresh_summary()
            if hasattr(self, "_home_shelf"):
                self._home_shelf.refresh_stats(self._ws)
        elif section == "wordbooks":
            self._home.refresh_stats(self._ws)
        elif section == "words":
            self._refresh_word_list()
            wid = str(self._ws.get("current_word_id") or "")
            w = elm.find_word(self._ws["words"], wid) if wid else None
            if w and w.get("favorited"):
                self._show_word_detail_cached(w)
                self._sync_word_list_selection(wid)
            elif self._ws.get("words"):
                # 找第一个收藏的词
                first_fav = None
                for x in self._ws["words"]:
                    if isinstance(x, dict) and x.get("favorited"):
                        first_fav = x
                        break
                if first_fav:
                    self._sync_word_list_selection(str(first_fav["id"]))
                    self._show_word_detail_cached(first_fav)
                else:
                    self._word_detail.show_empty()
            else:
                self._word_detail.show_empty()
        elif section == "phrases":
            self._refresh_phrase_tree()
            self._phrase_detail.show_empty()
        elif section == "sentences":
            self._refresh_sentence_tree()
            self._sentence_list.show_empty()
            self._sentence_detail.show_empty()
        elif section == "reading":
            if hasattr(self, "_reading_app"):
                self._reading_app.refresh()
        elif section == "settings":
            self._settings_panel.reload()
        elif section == "cards":
            self._card_browser.refresh()

    def _on_splitter_moved(self, *_args) -> None:
        sizes = self._body_split.sizes()
        if sizes and sizes[0] >= 160:
            self._locked_left_w = int(sizes[0])

    def on_shell_right_panel_changed(self, collapsed: bool = False) -> None:
        del collapsed
        if not getattr(self, "_left_panel", None) or not self._left_panel.isVisible():
            return
        from app.common.widgets.left_panel_guard import reapply_splitter_left_width
        reapply_splitter_left_width(self._body_split, getattr(self, "_locked_left_w", 240))

    # ═══════════════════════════════════════════════════════════════════════
    # 搜索结果处理
    # ═══════════════════════════════════════════════════════════════════════

    def _on_lookup_result(self, result: Dict[str, Any]) -> None:
        """统一搜索结果回调。"""
        try:
            if not isinstance(result, dict):
                return

            kind = result.get("kind", QueryKind.WORD)
            found = result.get("found", False)
            in_library = result.get("in_library", False)
            error = result.get("error", "")

            if error and not found:
                QMessageBox.information(self, "查询", error[:800])
                return

            if kind == QueryKind.WORD:
                self._handle_word_result(result, in_library)
            elif kind == QueryKind.PHRASE:
                self._handle_phrase_result(result, in_library)
            elif kind == QueryKind.SENTENCE:
                self._handle_sentence_result(result)
        finally:
            # 跳转流程的查询为异步：结束即解除内部导航标志，恢复「手动导航清除返回上下文」。
            self._internal_nav = False

    def _handle_word_result(self, result: Dict[str, Any], in_library: bool) -> None:
        """处理单词查询结果。"""
        word = result.get("word")
        if not isinstance(word, dict):
            return

        if in_library:
            # 已在词库：跳转高亮（本地数据即时显示，例句按需异步加载）
            wid = str(word.get("id", ""))
            self.navigate_to("words")
            self._show_word_detail_cached(word)
            self._sync_word_list_selection(wid)
            self._scroll_to_word_in_list(wid)
        else:
            # 未在词库：展示爬取结果（已含 _raw_examples），不高亮左侧
            self._pending_lookup = word
            self.navigate_to("words")
            raw = word.get("_raw_examples") or []
            key = str(word.get("lemma", "") or word.get("text", "")).lower()
            self._example_cache[key] = raw
            self._word_detail.show_word(word, in_library=False, examples=raw, loading=False)
            # 清除左侧高亮
            self._list_words.blockSignals(True)
            self._list_words.clearSelection()
            self._list_words.blockSignals(False)

    def _handle_phrase_result(self, result: Dict[str, Any], in_library: bool) -> None:
        """处理短语查询结果。"""
        word = result.get("word")
        if not isinstance(word, dict):
            return

        if in_library:
            pid = str(word.get("id", ""))
            self.navigate_to("phrases")
            self._show_phrase_detail_cached(word)
            self._phrase_tree.highlight_phrase(pid)
        else:
            # 未在词库：直接展示爬虫结果（已含 _raw_examples）
            self._pending_phrase = word
            self.navigate_to("phrases")
            raw = word.get("_raw_examples") or []
            key = str(word.get("text", "")).lower()
            self._example_cache[key] = raw
            self._phrase_detail.show_phrase_detail(word, examples=raw, loading=False)

    def _handle_sentence_result(self, result: Dict[str, Any]) -> None:
        """处理句子查询结果。"""
        translation = result.get("translation", "")
        sentence_text = result.get("sentence_text", "")

        self.navigate_to("sentences")
        self._sentence_list.show_translation_result(sentence_text, translation)
        self._pending_sentence = {
            "en": sentence_text,
            "zh": translation,
        }

    def handle_sentence_lookup_text(self, text: str, result: Optional[Dict[str, Any]] = None) -> None:
        """划词选中整句：结果由后台线程算好后，在「例句表」呈现。"""
        if not isinstance(result, dict):
            from app.apps.english_learning.unified_lookup import UnifiedLookup
            result = UnifiedLookup(self._ws).lookup(text)
        self._handle_sentence_result(result)

    def _get_ws_for_popup(self) -> Dict[str, Any]:
        """供划词弹窗沿 parent 链取回 workspace，用于判断单词是否已收藏。"""
        return self._ws

    # ═══════════════════════════════════════════════════════════════════════
    # 单词功能
    # ═══════════════════════════════════════════════════════════════════════

    def _refresh_word_list(self) -> None:
        """刷新左侧单词列表：只显示收藏的单词，字体放大，无星号。"""
        self._list_words.blockSignals(True)
        self._list_words.clear()
        for w in self._ws["words"]:
            if not isinstance(w, dict):
                continue
            # 只显示收藏的单词
            if not w.get("favorited"):
                continue
            # 按当前收藏分类 tab 过滤
            if not self._word_tab_matches(w):
                continue
            it = QListWidgetItem()
            it.setData(Qt.UserRole, str(w.get("id", "")))
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(6, 6, 10, 6)
            lay.setSpacing(8)
            bar = QFrame()
            bar.setFixedWidth(4)
            bar.setMinimumHeight(24)
            complete = elm.word_is_complete(w)
            color = "#22c55e" if complete else "#ef4444"
            bar.setStyleSheet(f"QFrame {{ background:{color}; border:none; border-radius:2px; }}")
            lab = QLabel(str(w.get("lemma", "未命名")))
            lab.setStyleSheet(
                "QLabel { background:transparent; color:#e2e8f0; font-size:" + str(FONT_XS) + "px; border:none; }"
            )
            lay.addWidget(bar, 0)
            lay.addWidget(lab, 1)
            it.setSizeHint(row.sizeHint())
            self._list_words.addItem(it)
            self._list_words.setItemWidget(it, row)
        self._list_words.blockSignals(False)

    # ── 单词表收藏分类 tab ──

    def _build_words_left_panel(self) -> QWidget:
        """单词表左侧面板：收藏分类 tab + 词列表 + 录入按钮。"""
        wrap = QWidget()
        vl = QVBoxLayout(wrap)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(6)

        self._word_tab = "all"
        self._word_tab_btns = QButtonGroup(self)
        self._word_tab_btns.setExclusive(True)
        self._WORD_TABS = [
            ("all", "全部"),
            ("red", "应用加强型"),
            ("search", "检索收藏型"),
            ("wordbook", "单词书收录"),
        ]
        # 两列网格：每行最多 2 个按钮，按钮拉伸填满列宽，避免文字被截断（不再挤成一行）
        tab_grid = QGridLayout()
        tab_grid.setSpacing(6)
        tab_grid.setContentsMargins(0, 0, 0, 0)
        for i, (tid, tlabel) in enumerate(self._WORD_TABS):
            b = QPushButton(tlabel)
            b.setCheckable(True)
            b.setMinimumHeight(42)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setStyleSheet(self._word_tab_qss(False))
            b.clicked.connect(lambda _=False, t=tid: self._on_word_tab_changed(t))
            self._word_tab_btns.addButton(b)
            row, col = divmod(i, 2)
            tab_grid.addWidget(b, row, col)
            if tid == "all":
                b.setChecked(True)
        vl.addLayout(tab_grid)

        vl.addWidget(self._list_words, 1)

        btn = QPushButton("+ 录入单词")
        btn.setStyleSheet(el_theme.btn_primary_qss())
        btn.setMinimumHeight(42)
        btn.clicked.connect(self._on_import_words)
        vl.addWidget(btn, 0)
        return wrap

    def _word_tab_qss(self, checked: bool) -> str:
        if checked:
            return (
                "QPushButton { background:#1e3a8a; color:#f8fafc; border:1px solid #3b82f6;"
                " border-radius:6px; font-size:" + str(FONT_BODY) + "px; font-weight:700; padding:8px 10px; }"
            )
        return (
            "QPushButton { background:#0f172a; color:#cbd5e1; border:1px solid #334155;"
            " border-radius:6px; font-size:" + str(FONT_BODY) + "px; padding:8px 10px; }"
            "QPushButton:hover { border-color:#3b82f6; }"
        )

    def _on_word_tab_changed(self, tab: str) -> None:
        self._word_tab = tab
        for b in self._word_tab_btns.buttons():
            b.setStyleSheet(self._word_tab_qss(b.isChecked()))
        self._refresh_word_list()

    def _word_tab_matches(self, w: Dict[str, Any]) -> bool:
        """判断单词是否匹配当前收藏分类 tab。"""
        ft = elm.fav_type_of(w)
        src = elm.fav_source_of(w)
        tab = getattr(self, "_word_tab", "all")
        if tab == "all":
            return True
        if tab == "red":
            return ft == "red"
        if tab == "search":
            return ft == "yellow" and src == "search"
        if tab == "wordbook":
            return ft == "yellow" and src == "wordbook"
        return True

    def _on_word_list_changed(self, cur: Optional[QListWidgetItem], _prev: Optional[QListWidgetItem]) -> None:
        if not cur:
            return
        wid = str(cur.data(Qt.UserRole) or "")
        if wid:
            self._select_word_id(wid)

    def _select_word_id(self, word_id: str) -> None:
        self._ws["current_word_id"] = word_id
        self._word_edit_mode = False
        if self._current_section != "words":
            self.navigate_to("words")
        w = elm.find_word(self._ws["words"], word_id)
        if w:
            self._show_word_detail_cached(w)
        else:
            self._word_detail.show_empty()
        # 后台异步保存，避免每次点击单词都同步写库导致卡顿
        self._save(background_remote=True)
        self._sync_word_list_selection(word_id)
        self._scroll_to_word_in_list(word_id)
        if hasattr(self, "_home"):
            self._home.refresh_stats(self._ws)

    # ── 例句缓存 / 异步爬取 ────────────────────────────────────────────────────

    def _get_or_crawl_examples(self, key: str, is_phrase: bool):
        """返回 (examples, loading)。命中缓存则立即返回；否则启动后台爬取并返回 loading。"""
        k = (key or "").strip().lower()
        if not k:
            return None, False
        if k in self._example_cache:
            return self._example_cache[k], False
        self._start_example_crawl(k, is_phrase)
        return None, True

    def _start_example_crawl(self, key: str, is_phrase: bool) -> None:
        if key in self._example_threads:
            return

        def _on_done(kk: str, exs: List[Dict[str, str]]) -> None:
            self._example_cache[kk] = exs
            self._example_threads.pop(kk, None)
            if is_phrase and self._current_section == "phrases" and self._phrase_detail._current_phrase:
                if str(self._phrase_detail._current_phrase.get("text", "")).lower() == kk:
                    self._phrase_detail.show_examples(exs)
            elif (not is_phrase) and self._current_section == "words" and self._word_detail._current_word:
                if str(self._word_detail._current_word.get("lemma", "")).lower() == kk:
                    self._word_detail.show_examples(exs)

        def _on_err(kk: str, _err: str) -> None:
            self._example_threads.pop(kk, None)
            if is_phrase and self._current_section == "phrases" and self._phrase_detail._current_phrase:
                if str(self._phrase_detail._current_phrase.get("text", "")).lower() == kk:
                    self._phrase_detail.show_examples([])
            elif (not is_phrase) and self._current_section == "words" and self._word_detail._current_word:
                if str(self._word_detail._current_word.get("lemma", "")).lower() == kk:
                    self._word_detail.show_examples([])

        t = _ExampleCrawlerThread(key, parent=self)
        self._example_threads[key] = t
        t.result_ready.connect(_on_done)
        t.error_ready.connect(_on_err)
        t.start()

    def _show_word_detail_cached(self, word: Dict[str, Any]) -> None:
        lemma = str(word.get("lemma", "") or word.get("text", ""))
        key = lemma.lower()
        raw = word.get("_raw_examples") or []
        if raw and key not in self._example_cache:
            self._example_cache[key] = raw
        examples, loading = self._get_or_crawl_examples(key, False)
        self._word_detail.show_word(word, in_library=True, examples=examples, loading=loading)

    def _show_phrase_detail_cached(self, phrase: Dict[str, Any]) -> None:
        text = str(phrase.get("text", ""))
        key = text.lower()
        raw = phrase.get("_raw_examples") or []
        if raw and key not in self._example_cache:
            self._example_cache[key] = raw
        examples, loading = self._get_or_crawl_examples(key, True)
        self._phrase_detail.show_phrase_detail(phrase, examples=examples, loading=loading)

    def _sync_word_list_selection(self, word_id: str) -> None:
        self._list_words.blockSignals(True)
        for i in range(self._list_words.count()):
            it = self._list_words.item(i)
            if it and str(it.data(Qt.UserRole) or "") == word_id:
                self._list_words.setCurrentItem(it)
                break
        self._list_words.blockSignals(False)

    def _scroll_to_word_in_list(self, word_id: str) -> None:
        """滚动到指定单词位置。"""
        for i in range(self._list_words.count()):
            it = self._list_words.item(i)
            if it and str(it.data(Qt.UserRole) or "") == word_id:
                self._list_words.scrollToItem(it)
                break

    def _on_word_favorite_toggled_v2(
        self, word_id: str, fav_type: str, *, show_detail: bool = True
    ) -> None:
        """收藏类型切换（单词表搜索详情面板发出的信号）。

        fav_type:
          - "yellow"  → 检索收藏（fav_type=yellow, fav_source=search）
          - "red"     → 应用加强（fav_type=red）
          - ""        → 取消收藏
        黄/红二选一：已选同色再次点击即取消；切换类型直接覆盖。

        show_detail: 收藏后是否自动跳转到单词详情。划词弹窗点击收藏时传 False，
        仅完成入库/标星，不跳走（避免打断阅读）。
        """
        # ── 取消收藏：彻底从本地收藏表移除该单词 ──
        # 统一收藏表 words 中的条目即「已收藏」的唯一来源；取消收藏 = 彻底删除该条目。
        # 注意：短语表(phrases)与例句表(sentences_v2)独立于 words，依赖该词的短语/例句不受影响。
        if not fav_type:
            from app.apps.english_learning import favorite_actions as fav

            w = fav.unfavorite_word_by_id(self._ws, word_id)
            if w:
                # 3) 保留当前词数据到 _pending_lookup，使「再次点击收藏」可重新入库
                #    （收藏只看来源：在单词表应用中再次收藏一律归类为检索收藏）
                if self._ws.get("current_word_id") == word_id:
                    self._pending_lookup = w
                self._save(background_remote=True)
                self._refresh_word_list()
                # 重新以「未收藏」态渲染详情，用户可再次点星收藏
                if show_detail:
                    self._word_detail.show_word(
                        w, in_library=False,
                        examples=w.get("examples_v2") or [], loading=False,
                    )
                if hasattr(self, "_home"):
                    self._home.refresh_stats(self._ws)
            else:
                self._refresh_word_list()
            return

        ft = fav_type if fav_type in ("yellow", "red") else "yellow"

        # ── 已在词库：仅更新收藏类型 ──
        from app.apps.english_learning import favorite_actions as fav

        w = elm.find_word(self._ws["words"], word_id)
        if w:
            fav.apply_word_favorite(self._ws, w, fav_type=ft, fav_source=w.get("fav_source") or "search")
            self._save(background_remote=True)
            self._refresh_word_list()
            self._sync_word_list_selection(word_id)
            if show_detail:
                self._show_word_detail_cached(w)  # 星星样式随黄/红切换即时更新
            if hasattr(self, "_home"):
                self._home.refresh_stats(self._ws)
            return

        # ── 不在词库：需入库（来自搜索结果 _pending_lookup）──
        if self._pending_lookup:
            pending = self._pending_lookup
            lemma = str(pending.get("lemma", "") or pending.get("text", "")).strip()
            if not lemma:
                return
            # 已存在同名词：直接标收藏，复用既有词
            existing = elm.find_word_by_lemma(self._ws["words"], lemma)
            if existing:
                fav.apply_word_favorite(
                    self._ws, existing, fav_type=ft, fav_source=existing.get("fav_source") or "search"
                )
                self._pending_lookup = None
                self._save(background_remote=True)
                self._refresh_word_list()
                if show_detail:
                    self._select_word_id(str(existing["id"]))
                if hasattr(self, "_home"):
                    self._home.refresh_stats(self._ws)
                return
            # 真正入库
            fav.add_word_favorite(self._ws, pending, fav_type=ft, fav_source="search")
            self._pending_lookup = None
            self._save(background_remote=True)
            self._refresh_word_list()
            if show_detail:
                self._select_word_id(str(pending["id"]))
            if hasattr(self, "_home"):
                self._home.refresh_stats(self._ws)

    def _on_popup_favorite(self, word: Any, fav_type: str) -> None:
        """划词弹窗（MiniDictPopup）的黄/红星收藏：按 lemma 入库并标收藏类型。

        - "yellow" → 检索收藏型（fav_type=yellow, fav_source=search）
        - "red"    → 应用加强型
        - "none"   → 取消收藏（按 lemma 找到已入库词后取消）

        注意：收藏动作本身不跳转单词详情（show_detail=False），避免打断阅读流。
        """
        if not isinstance(word, dict):
            return
        lemma = str(word.get("lemma", "") or word.get("text", "") or "").strip()
        if not lemma:
            return
        if not fav_type:
            w = elm.find_word_by_lemma(self._ws["words"], lemma)
            if w:
                self._on_word_favorite_toggled_v2(str(w["id"]), "", show_detail=False)
            return
        # 复用既有收藏逻辑：把划到的完整词条作为 pending 入库并标收藏
        self._pending_lookup = dict(word)
        self._on_word_favorite_toggled_v2(None, fav_type, show_detail=False)

    def _on_popup_detail(self, word: Any) -> None:
        """划词弹窗「查看单词详情」按钮：跳转到单词详情面板并展示该词。"""
        if not isinstance(word, dict):
            return
        lemma = str(word.get("lemma", "") or word.get("text", "") or "").strip()
        if not lemma:
            return
        self.navigate_to("words")
        # 优先从词库复用（收藏状态更准确），否则展示划词查到的释义
        existing = elm.find_word_by_lemma(self._ws["words"], lemma)
        if existing:
            self._show_word_detail_cached(existing)
        else:
            self._show_word_detail_cached(word)

    def _on_word_consider_toggled(self, word_id: str, consider: bool) -> None:
        """「不考虑该单词」按钮：置为不考虑（consider=False）。

        - 已收藏单词：点击后同时取消收藏（favorited=False）并设为不考虑，按钮随之置灰；
        - 未收藏单词：直接设为不考虑。
        重新收藏（黄/红星标）会把 consider 改回 True、按钮解除置灰变绿（见 _on_word_favorite_toggled_v2）。
        """
        w = elm.find_word(self._ws["words"], word_id)
        if not w:
            return
        elm.set_consider(w, False)
        if w.get("favorited"):
            from app.apps.english_learning import favorite_actions as fav

            if self._ws.get("current_word_id") == word_id:
                self._pending_lookup = w
            fav.unfavorite_word_entry(self._ws, w)
        self._save(background_remote=True)
        self._refresh_word_list()
        if elm.find_word(self._ws["words"], word_id):
            self._sync_word_list_selection(word_id)
            self._show_word_detail_cached(w)
        else:
            self._word_detail.show_word(
                w, in_library=False,
                examples=w.get("examples_v2") or [], loading=False,
            )
        if hasattr(self, "_home"):
            self._home.refresh_stats(self._ws)

    def _on_word_edit_saved(self, word: Dict[str, Any]) -> None:
        """编辑保存。"""
        self._save()
        self._refresh_word_list()
        self._show_word_detail_cached(word)
        if hasattr(self, "_home"):
            self._home.refresh_stats(self._ws)

    def _on_ai_analyze(self, lemma: str) -> None:
        """AI 解析单词。"""
        from app.apps.english_learning.word_ai_service import ai_analyze_word
        try:
            result = ai_analyze_word(lemma)
            self._word_detail.show_ai_result(result)
        except Exception as e:
            QMessageBox.warning(self, "AI 解析", f"解析失败：{e}")

    def _on_ai_fill(self, word_id: str) -> None:
        """AI 填充单词。"""
        w = elm.find_word(self._ws["words"], word_id)
        if not w:
            return
        from app.apps.english_learning.word_ai_service import ai_fill_word
        try:
            sentences_v2 = self._ws.setdefault("sentences_v2", [])
            result = ai_fill_word(w, sentences_v2)
            # 应用 AI 填充结果
            if result.get("notes"):
                w["notes"] = result["notes"]
            if result.get("variant_words"):
                w["variant_words"] = result["variant_words"]
            if result.get("synonym_refs"):
                w["synonym_refs"] = result["synonym_refs"]
            if result.get("confusing_refs"):
                w["confusing_refs"] = result["confusing_refs"]
            # 精选例句：通过 ID 关联到 sentences_v2
            if result.get("starred_examples"):
                for ex in result["starred_examples"]:
                    if isinstance(ex, dict):
                        en = str(ex.get("en", "")).strip()
                        zh = str(ex.get("zh", "")).strip()
                        if en:
                            elm.add_starred_example(w, sentences_v2, en, zh)
                self._word_detail.set_sentences_v2(sentences_v2)
            self._save()
            self._show_word_detail_cached(w)
        except Exception as e:
            QMessageBox.warning(self, "AI 填充", f"填充失败：{e}")

    def _on_example_starred(self, word_id: str, example: Dict[str, str]) -> None:
        """将网页例句加入精选（依赖词已自动填为查询单词本身，无需弹窗）。"""
        w = elm.find_word(self._ws["words"], word_id)
        if not w:
            if self._pending_lookup and str(self._pending_lookup.get("id")) == word_id:
                w = self._pending_lookup
            else:
                return

        en = str(example.get("en", "")).strip()
        zh = str(example.get("zh", "")).strip()
        dep = str(example.get("_dependency", "")).strip()

        # 添加例句到 sentences_v2 并关联到单词（依赖词仅作为例句表标签，不再创建单词/短语条目）
        sentences_v2 = self._ws.setdefault("sentences_v2", [])
        elm.add_starred_example(w, sentences_v2, en, zh, dependency=dep)

        self._save()
        self._word_detail.set_sentences_v2(sentences_v2)

    # ═══════════════════════════════════════════════════════════════════════
    # 短语功能
    # ═══════════════════════════════════════════════════════════════════════

    def _refresh_phrase_tree(self) -> None:
        phrases = self._ws.get("phrases") or []
        self._phrase_tree.reload(phrases)

    def _on_phrase_dep_selected(self, dep: str) -> None:
        """依赖词被选中：填充左侧短语栏 + 主区展示卡片 + 高亮。"""
        phrases = elm.phrases_for_dependency(self._ws.get("phrases") or [], dep)
        self._phrase_tree.show_phrases_for_dependency(dep, phrases)
        self._phrase_tree.highlight_dependency(dep)
        self._phrase_detail.show_dependency_cards(dep, phrases)

    def _on_phrase_selected(self, phrase_id: str) -> None:
        """短语被选中，展示详情。"""
        phrase = elm.find_phrase(self._ws.get("phrases") or [], phrase_id)
        if phrase:
            self._show_phrase_detail_cached(phrase)
            self._phrase_tree.highlight_phrase(phrase_id)

    def _on_phrase_card_clicked(self, phrase_id: str) -> None:
        """短语卡片被点击。"""
        self._on_phrase_selected(phrase_id)

    def _on_phrase_edit_saved(self, phrase: Dict[str, Any]) -> None:
        """短语编辑保存：更新库并重渲染（保留例句缓存）。"""
        phrases = self._ws.setdefault("phrases", [])
        pid = str(phrase.get("id", ""))
        for i, p in enumerate(phrases):
            if isinstance(p, dict) and str(p.get("id")) == pid:
                phrases[i] = phrase
                break
        self._save()
        self._refresh_phrase_tree()
        self._show_phrase_detail_cached(phrase)
        self._phrase_tree.highlight_phrase(pid)

    def _on_phrase_favorite_toggled_v2(self, phrase_id: str, is_favorited: bool) -> None:
        """短语收藏：入库（弹窗填依赖词+释义）或取消收藏删除。"""
        p = elm.find_phrase(self._ws.get("phrases") or [], phrase_id)
        if p:
            if is_favorited:
                p["favorited"] = True
                self._save()
                self._refresh_phrase_tree()
                self._show_phrase_detail_cached(p)
                self._phrase_tree.highlight_phrase(phrase_id)
            else:
                self._ws["phrases"] = [
                    x for x in self._ws["phrases"]
                    if isinstance(x, dict) and str(x.get("id")) != phrase_id
                ]
                self._save()
                self._refresh_phrase_tree()
                self._phrase_detail.show_empty()
            return

        # 不在库：搜索到的 pending 短语点击收藏
        if is_favorited and self._pending_phrase:
            pp = self._pending_phrase
            text = str(pp.get("text", "")).strip()
            if not text:
                return
            existing = elm.find_phrase_by_text(self._ws.get("phrases") or [], text)
            if existing:
                existing["favorited"] = True
                self._pending_phrase = None
                self._save()
                self._refresh_phrase_tree()
                self._show_phrase_detail_cached(existing)
                self._phrase_tree.highlight_phrase(str(existing["id"]))
                return

            # 弹窗填写依赖词 + 释义
            from app.apps.english_learning.widgets.phrase_panel import PhraseDependencyDialog
            crawled_meaning = ""
            for m in pp.get("meanings") or []:
                if isinstance(m, dict):
                    crawled_meaning = str(m.get("definition", ""))
                    if crawled_meaning:
                        break
            dlg = PhraseDependencyDialog(text, crawled_meaning, parent=self)
            if dlg.exec_() == QDialog.Accepted:
                pp["dependency"] = dlg.dependency
                meaning = dlg.meaning
                if meaning:
                    pp["meanings"] = [{
                        "id": "", "pos": "", "definition": meaning,
                        "frequency_rank": 1, "examples": [],
                    }]
                pp["favorited"] = True
                # 依赖词自动创建（若不在库中）
                if dlg.dependency:
                    elm.ensure_dependency_exists(self._ws, dlg.dependency)
                self._ws.setdefault("phrases", []).append(pp)
                self._pending_phrase = None
                self._save()
                self._refresh_phrase_tree()
                self._show_phrase_detail_cached(pp)
                self._phrase_tree.highlight_phrase(str(pp["id"]))

    def _on_phrase_example_starred(self, phrase_id: str, example: Dict[str, str]) -> None:
        """短语例句加入精选（依赖词已自动填为查询短语本身，无需弹窗）。"""
        phrase = elm.find_phrase(self._ws.get("phrases") or [], phrase_id)
        if not phrase:
            return

        en = str(example.get("en", "")).strip()
        zh = str(example.get("zh", "")).strip()
        dep = str(example.get("_dependency", "")).strip()

        # 添加例句到 sentences_v2 并关联到短语（依赖词仅作为例句表标签，不创建单词/短语条目）
        sentences_v2 = self._ws.setdefault("sentences_v2", [])
        elm.add_starred_example(phrase, sentences_v2, en, zh, dependency=dep)

        self._save()
        self._phrase_detail.set_sentences_v2(sentences_v2)

    # ═══════════════════════════════════════════════════════════════════════
    # 例句功能
    # ═══════════════════════════════════════════════════════════════════════

    def _refresh_sentence_tree(self) -> None:
        sentences = self._ws.get("sentences_v2") or []
        self._sentence_tree.reload(sentences)

    def _on_sentence_dep_selected(self, dep: str) -> None:
        """例句依赖词被选中；dep 为空表示“显示全部”。"""
        all_sentences = self._ws.get("sentences_v2") or []
        if dep:
            sentences = elm.sentences_for_dependency(all_sentences, dep)
        else:
            sentences = all_sentences
        self._sentence_list.show_sentences(dep, sentences)
        self._sentence_tree.highlight_dependency(dep)
        self._sentence_detail.show_empty()

    def _on_sentence_selected(self, sid: str) -> None:
        """点击例句列表中的卡片，右侧展示详情。"""
        s = elm.find_sentence_entry(self._ws.get("sentences_v2") or [], sid)
        if s:
            self._sentence_detail.show_sentence(s)

    def _on_sentence_record_requested(self, sid: str) -> None:
        """例句录音。"""
        from app.apps.english_learning.widgets.word_detail_panel import RecordDialog
        dlg = RecordDialog(self)
        if dlg.exec_() == QDialog.Accepted and dlg.recorded_path:
            from app.common.data_paths import normalize_media_ref

            s = elm.find_sentence_entry(self._ws.get("sentences_v2") or [], sid)
            if s:
                s["audio_path"] = normalize_media_ref(dlg.recorded_path)
                self._save()
                self._sentence_detail.show_sentence(s)

    def _on_sentence_saved(self, sentence: Dict[str, Any]) -> None:
        """例句保存（编辑或搜索后收藏）。依赖词/短语仅作为例句表标签，不创建单词/短语条目。"""
        sentences = self._ws.setdefault("sentences_v2", [])
        sid = str(sentence.get("id", ""))
        exists = any(isinstance(s, dict) and str(s.get("id")) == sid for s in sentences)
        if not exists:
            sentences.append(sentence)
        self._save()
        self._refresh_sentence_tree()
        # 刷新右侧列表与详情
        dep = str(sentence.get("dependency", ""))
        if dep:
            remaining = elm.sentences_for_dependency(sentences, dep)
            self._sentence_list.show_sentences(dep, remaining)
            self._sentence_tree.highlight_dependency(dep)
        self._sentence_detail.show_sentence(sentence)

    def _on_sentence_deleted(self, sentence_id: str) -> None:
        """删除例句。"""
        sentences = self._ws.get("sentences_v2") or []
        self._ws["sentences_v2"] = [
            s for s in sentences
            if isinstance(s, dict) and str(s.get("id")) != sentence_id
        ]
        self._save()
        self._refresh_sentence_tree()
        cur = getattr(self._sentence_detail, "_current", None)
        if isinstance(cur, dict) and str(cur.get("id")) == sentence_id:
            self._sentence_detail.show_empty()
        dep = self._sentence_list._current_dep
        if dep:
            remaining = elm.sentences_for_dependency(self._ws.get("sentences_v2") or [], dep)
            self._sentence_list.show_sentences(dep, remaining)

    # ═══════════════════════════════════════════════════════════════════════
    # 录入功能
    # ═══════════════════════════════════════════════════════════════════════

    def _on_import_words(self) -> None:
        """录入单词弹窗。"""
        from app.apps.english_learning.widgets.import_dialog import ImportWordsDialog
        dlg = ImportWordsDialog(self)
        dlg.words_imported.connect(self._do_import_words)
        dlg.exec_()

    def _do_import_words(self, words: List[Dict[str, str]]) -> None:
        """批量录入单词。"""
        added = 0
        skipped = 0
        for item in words:
            word_text = str(item.get("word", "")).strip()
            if not word_text:
                continue
            existing = elm.find_word_by_lemma(self._ws["words"], word_text)
            if existing:
                skipped += 1
                continue
            nw = elm.default_word_shell(word_text)
            example = str(item.get("example", "")).strip()
            if example:
                sentences_v2 = self._ws.setdefault("sentences_v2", [])
                elm.add_starred_example(nw, sentences_v2, example, "")
            nw["favorited"] = True
            self._ws["words"].append(nw)
            added += 1
        self._save()
        self._refresh_word_list()
        if hasattr(self, "_home"):
            self._home.refresh_stats(self._ws)
        QMessageBox.information(
            self, "录入完成",
            f"成功录入 {added} 个单词，跳过 {skipped} 个已存在的单词。"
        )

    def _on_import_phrases(self) -> None:
        """录入短语弹窗。"""
        from app.apps.english_learning.widgets.import_dialog import ImportPhrasesDialog
        dlg = ImportPhrasesDialog(self)
        dlg.phrases_imported.connect(self._do_import_phrases)
        dlg.exec_()

    def _do_import_phrases(self, phrases: List[Dict[str, str]]) -> None:
        """批量录入短语。"""
        added = 0
        skipped = 0
        for item in phrases:
            text = str(item.get("text", "")).strip()
            if not text:
                continue
            existing = elm.find_phrase_by_text(self._ws.get("phrases") or [], text)
            if existing:
                skipped += 1
                continue
            np = elm.default_phrase_shell(text, dependency=str(item.get("dependency", "")))
            meaning = str(item.get("meaning", "")).strip()
            if meaning:
                np["meanings"] = [{
                    "id": "",
                    "pos": "",
                    "definition": meaning,
                    "frequency_rank": 1,
                    "examples": [],
                }]
            np["favorited"] = True
            self._ws.setdefault("phrases", []).append(np)
            added += 1
        self._save()
        self._refresh_phrase_tree()
        QMessageBox.information(
            self, "录入完成",
            f"成功录入 {added} 个短语，跳过 {skipped} 个已存在的短语。"
        )

    def _on_import_sentences(self) -> None:
        """录入例句弹窗。"""
        from app.apps.english_learning.widgets.import_dialog import ImportSentencesDialog
        dlg = ImportSentencesDialog(self)
        dlg.sentences_imported.connect(self._do_import_sentences)
        dlg.exec_()

    def _do_import_sentences(self, sentences: List[Dict[str, str]]) -> None:
        """批量录入例句。"""
        added = 0
        for item in sentences:
            en = str(item.get("en", "")).strip()
            if not en:
                continue
            ns = elm.default_sentence_entry(en, dependency=str(item.get("dependency", "")))
            ns["zh"] = str(item.get("zh", "")).strip()
            self._ws.setdefault("sentences_v2", []).append(ns)
            added += 1
        self._save()
        self._refresh_sentence_tree()
        QMessageBox.information(self, "录入完成", f"成功录入 {added} 条例句。")

    # ═══════════════════════════════════════════════════════════════════════
    # 首页 / 其他 tab 回调
    # ═══════════════════════════════════════════════════════════════════════

    def _on_home_item(self, section: str, item_id: str) -> None:
        """主页列表点击。"""
        if section == "practice":
            # 「听说读写」模块已移除，统一进入阅读
            self.navigate_to("reading")
            return
        self.navigate_to(section)
        if not item_id:
            return
        if section == "words":
            self._select_word_id(item_id)
        elif section == "sentences":
            # 旧句子表兼容
            pass
        elif section == "writing":
            # 写作集内部自行管理节点（文集二级树），进入写作应用即可
            if hasattr(self, "_writing_app"):
                self._writing_app.refresh()
        elif section == "spoken":
            item = elm.find_spoken_scene(self._ws.get("spoken_scenes") or [], item_id)
            if item:
                self._spoken_editor.set_workspace(self._ws)
                self._spoken_editor.load_item(item)

        # ═══════════════════════════════════════════════════════════════════════
        # 单词书（固定词书）
        # ═══════════════════════════════════════════════════════════════════════

    def _open_word_book(self, book_id: str) -> None:
        """从首页单词书区域点某书：先跳到单词书 tab，再开启浏览。"""
        self.navigate_to("wordbooks")
        self._home._on_card_clicked(book_id)

    def _after_wordbook_mutate(self) -> None:
        """词书内（收藏/过滤/复习集合/艾宾浩斯）变更后的统一落盘 + 封面刷新。"""
        self._save(background_remote=True)
        self._home.refresh_stats(self._ws)
        if hasattr(self, "_home_shelf"):
            self._home_shelf.refresh_stats(self._ws)

    # ── 今日计划（首页摊位 + 跳转） ─────────────────────────────────────────────

    def _build_today_plan_booth(self) -> QWidget:
        """首页「今日计划」摊位：未生成=大按钮；已生成=描述区 + 进入学习。"""
        w = QFrame()
        w.setObjectName("TodayPlanBooth")
        w.setStyleSheet(
            "QFrame#TodayPlanBooth { background:#0b1220; border:1px solid #334155; border-radius:10px; }"
        )
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)
        self._today_booth_lay = lay
        self._refresh_today_booth()
        return w

    def _refresh_today_booth(self) -> None:
        if not hasattr(self, "_today_booth_lay"):
            return
        lay = self._today_booth_lay
        while lay.count():
            it = lay.takeAt(0)
            wgt = it.widget()
            if wgt is not None:
                wgt.deleteLater()
        from app.apps.english_learning.widgets.daily_plan_view import get_today_plan, plan_progress

        plan = get_today_plan(self._ws)
        if not plan:
            btn = QPushButton("生成今日计划")
            btn.setMinimumHeight(40)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(
                "QPushButton { background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
                "stop:0 #1d4ed8, stop:1 #2563eb); color:#fff; border:none;"
                " border-radius:10px; font-size:" + str(FONT_EMPH) + "px; font-weight:800; }"
                "QPushButton:hover { background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
                "stop:0 #1e40af, stop:1 #1d4ed8); }"
            )
            btn.clicked.connect(self._on_booth_generate)
            lay.addWidget(btn, 0)
            return
        p = plan_progress(self._ws)
        row = QHBoxLayout()
        row.setSpacing(12)
        lab = QLabel(f"今日计划已生成：{p['done']} / {p['target']} 项已完成")
        lab.setStyleSheet(label_css(FONT_BODY, "#e2e8f0", weight=700))
        row.addWidget(lab, 1)
        enter = QPushButton("进入计划 ›")
        enter.setMinimumHeight(38)
        enter.setCursor(Qt.PointingHandCursor)
        enter.setStyleSheet(el_theme.btn_primary_qss())
        enter.clicked.connect(lambda _=False: self.navigate_to("today_plan"))
        row.addWidget(enter, 0)
        lay.addLayout(row, 0)

    def _on_booth_generate(self) -> None:
        if hasattr(self, "_today_plan_page"):
            self._today_plan_page._on_generate()
        self._refresh_today_booth()

    def _on_daily_booth_jump(self, kind: str, ref_id: str) -> None:
        """每日计划摊位点击 → 跳转到对应 tab 复习界面并定位。"""
        if kind == "word":
            w = elm.find_word(self._ws["words"], ref_id)
            if w:
                self._select_word_id(str(w["id"]))
            else:
                self.navigate_to("words")
        elif kind == "phrase":
            self.navigate_to("phrases")
            if hasattr(self, "_phrase_panel"):
                self._phrase_panel.select_by_ref_id(ref_id)
        elif kind == "sentence":
            self.navigate_to("sentences")
            if hasattr(self, "_sentence_list"):
                self._sentence_list.select_by_ref_id(ref_id)
        elif kind == "news_read":
            self.navigate_to("reading")
            app = getattr(self, "_reading_app", None)
            if app is not None:
                try:
                    app._select_tab_by_key("news")
                except Exception:
                    pass
        elif kind == "novel_read":
            self.navigate_to("reading")
            app = getattr(self, "_reading_app", None)
            if app is not None:
                try:
                    nid = ref_id.split("|", 1)[0] if "|" in ref_id else ref_id
                    app._route_open("novel", {"ref_id": nid, "kind": "novel"})
                except Exception:
                    pass
        elif kind == "essay":
            self.navigate_to("writing")
            app = getattr(self, "_writing_app", None)
            if app is not None and ref_id:
                app.open_topic(ref_id)
        elif kind == "mock":
            self.navigate_to("spoken")

    def _on_today_word_clicked(self, lemma: str) -> None:
        """今日计划列表点击单词 → 跳转到单词表并定位。"""
        w = elm.find_word_by_lemma(self._ws.get("words") or [], lemma)
        if w:
            self._select_word_id(str(w["id"]))
        else:
            self.navigate_to("words")

    def _on_wordbook_favorite_toggle(
        self, lemma: str, want: bool, fav_type: str = "yellow", fav_source: str = "wordbook"
    ) -> bool:
        """
        词书内收藏/取消收藏（二级分类）：只改动本地单词表，不影响词书本身。
        - fav_type: "yellow"(检索收藏,默认) | "red"(应用加强型)
        - fav_source: "wordbook"(词书浏览) | "search"(搜索栏) | "filter" | "review"
        两种收藏互斥：点红 → 置 fav_type="red" 且封锁黄；取消 → 清空。
        返回切换后的收藏状态。
        """
        from app.apps.english_learning import favorite_actions as fav

        ok = fav.toggle_wordbook_favorite(
            self._ws, lemma, want, fav_type=fav_type, fav_source=fav_source or "wordbook"
        )
        self._save(background_remote=True)
        # 过滤模式连点时，不要在这一下里重画单词表和封面。先让下一个词出来。
        from PySide2.QtCore import QTimer
        QTimer.singleShot(0, self._refresh_wordbook_side_effects)
        return ok

    def _refresh_wordbook_side_effects(self) -> None:
        self._home.refresh_stats(self._ws)
        if hasattr(self, "_home_shelf"):
            self._home_shelf.refresh_stats(self._ws)
        self._refresh_word_list()

    # ═══════════════════════════════════════════════════════════════════════
    # 写作 / 口语（保持原有逻辑）
    # ═══════════════════════════════════════════════════════════════════════

    def _on_writing_list_changed(self, cur: Optional[QListWidgetItem], _prev: Optional[QListWidgetItem]) -> None:
        if not cur:
            return
        wid = str(cur.data(Qt.UserRole) or "")
        if not wid:
            return
        item = elm.find_writing_excerpt(self._ws.get("writing_excerpts") or [], wid)
        if item and hasattr(self, "_writing_app"):
            # 旧写作 excerpt 编辑器已弃用，转由 WritingApp 统一管理
            self._writing_app.refresh()

    def _on_spoken_scene_selected(self, scene_id: str) -> None:
        if hasattr(self, "_speaking_app"):
            self._speaking_app.jump_node(scene_id)
        self.navigate_to("spoken")

    def _on_add_writing_excerpt(self) -> None:
        item = elm.default_writing_excerpt("", "", "", [], theme="科技类", title="未命名写作")
        self._ws.setdefault("writing_excerpts", []).append(item)
        self._save()
        self._refresh_writing_excerpts()
        self.navigate_to("writing")
        if hasattr(self, "_writing_app"):
            self._writing_app.refresh()

    def _on_add_spoken_usage(self) -> None:
        if hasattr(self, "_speaking_app"):
            self._speaking_app.add_top()
        self._save()
        self.navigate_to("spoken")

    def _on_writing_saved(self, _item: Optional[Dict[str, Any]] = None) -> None:
        # 后台合并保存：避免大 workspace 同步 json.dump 直接卡住主线程（创建卡片时约 1s 卡顿）。
        self._save(background_remote=True)
        self._refresh_writing_excerpts()
        if hasattr(self, "_home"):
            self._home.refresh_stats(self._ws)

    def _on_spoken_saved(self, _item: Optional[Dict[str, Any]] = None) -> None:
        self._save(background_remote=True)
        self._refresh_spoken_usage()
        if hasattr(self, "_home"):
            self._home.refresh_stats(self._ws)

    # ═══════════════════════════════════════════════════════════════════════
    # 通用组件：汇总页 / 卡片内跳转
    # ═══════════════════════════════════════════════════════════════════════

    def _build_summary_section(self) -> QWidget:
        """首页「全局汇总」卡片仪表盘：单词卡 / 句子卡 / 知识卡（含全部来源）实时计数。"""
        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background:#0f172a; border:1px solid #334155; border-radius:12px; }"
        )
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(10)

        head = QLabel("全局汇总")
        head.setStyleSheet(label_css(FONT_BODY, "#e2e8f0", weight=800))
        lay.addWidget(head)

        row = QHBoxLayout()
        row.setSpacing(12)
        self._summary_counts: Dict[str, QLabel] = {}
        for kind, title, accent, hint in (
            ("word", "单词卡", "#3b82f6", "写作 / 口语 / 首页的单词卡"),
            ("sentence", "句子卡", "#22c55e", "写作 / 口语 / 首页的句子卡"),
            ("knowledge", "知识卡", "#a78bfa", "写作 / 口语 / 首页的知识卡"),
            ("links", "联系组", "#f59e0b", "全局查看和添加，不挂在某一篇文章上"),
        ):
            row.addWidget(self._make_summary_card(kind, title, accent, hint), 1)
        lay.addLayout(row)

        self._refresh_summary()
        return frame

    def _build_my_essays_section(self) -> QWidget:
        from app.apps.english_learning.widgets.my_essays import MyEssaysList

        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background:#0f172a; border:1px solid #334155; border-radius:12px; }"
        )
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(8)
        head = QLabel("写作记录")
        head.setStyleSheet(label_css(FONT_BODY, "#e2e8f0", weight=800))
        lay.addWidget(head)
        self._my_essays = MyEssaysList(self._ws)
        self._my_essays.setMinimumHeight(280)
        self._my_essays.open_node.connect(self._open_my_essay)
        lay.addWidget(self._my_essays)
        frame.setMinimumHeight(340)
        return frame

    def _open_my_essay(self, node_id: str) -> None:
        self.navigate_to("writing")
        if node_id and hasattr(self, "_writing_app"):
            self._writing_app._jump_node(node_id)

    def _make_summary_card(self, kind: str, title: str, accent: str, hint: str) -> QFrame:
        card = QFrame()
        card.setCursor(Qt.PointingHandCursor)
        card.setStyleSheet(
            "QFrame {{ background:#111c33; border:none; border-left:4px solid {ac};"
            " border-radius:10px; }}"
            "QFrame:hover {{ background:#16233f; }}".format(ac=accent)
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)
        t = QLabel(title)
        t.setStyleSheet(label_css(FONT_BODY, "#e2e8f0", weight=700))
        lay.addWidget(t)
        cnt = QLabel("0")
        cnt.setStyleSheet(f"font-size:" + str(FONT_PAGE) + "px; font-weight:800; color:{accent};")
        lay.addWidget(cnt)
        h = QLabel(hint)
        h.setWordWrap(True)
        h.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        lay.addWidget(h)
        self._summary_counts[kind] = cnt
        if kind == "links":
            card.mousePressEvent = lambda _e: self.open_word_link_page("browse")  # type: ignore[assignment]
        else:
            card.mousePressEvent = lambda _e, k=kind: self._open_cards(k)  # type: ignore[assignment]
        return card

    def _refresh_summary(self) -> None:
        """刷新首页全局汇总卡片计数。"""
        if not hasattr(self, "_summary_counts"):
            return
        counts = {
            "word": len(elm.collect_all_word_cards(self._ws)),
            "sentence": len(elm.collect_all_sentence_cards(self._ws)),
            "knowledge": len(elm.collect_all_knowledge(self._ws)),
            "links": len(self._ws.get("word_link_groups") or []),
        }
        for k, lab in self._summary_counts.items():
            lab.setText(str(counts.get(k, 0)))

    def open_word_link_page(self, kind: str, lemma: str = "", group_id: str = "") -> None:
        """在主页面堆栈上打开联系组，不另开窗口。"""
        from app.apps.english_learning.widgets.word_link_panel import WordLinkButtons, WordLinkNavigator

        if not hasattr(self, "_link_nav"):
            self._link_nav = WordLinkNavigator(
                self._stack_main,
                self._ws,
                lambda: self._save(background_remote=True),
                on_return=self._after_word_link_page,
            )
        self._link_nav.open(kind, lemma, group_id)

    def _after_word_link_page(self) -> None:
        self._refresh_summary()
        for buttons in self.findChildren(WordLinkButtons):
            buttons.reload()

    def _open_cards(self, kind: str = "word") -> None:
        """打开汇总页并定位到指定 tab（word / sentence / knowledge）。"""
        self.navigate_to("cards")
        self._card_browser.set_initial_tab(kind)
        self._card_browser.refresh()

    def _open_speaking_bank(self) -> None:
        """打开口语题库页（按一/二级汇总的全部口语题卡，可在此查询/新增录音）。"""
        self._ensure_lazy_page(8)
        if hasattr(self, "_speaking_bank"):
            self._stack_main.setCurrentWidget(self._speaking_bank)
            self._speaking_bank.refresh()

    # ── 短语 / 例句 复习 ──
    def _open_phrase_study(self) -> None:
        """打开短语复习界面（按依赖词分组逐个复习）。"""
        from app.apps.english_learning.widgets.phrase_study_widget import PhraseStudyWidget
        w = PhraseStudyWidget(self._ws, on_save=self._save, parent=self)
        w.finished.connect(self._close_study)
        self._open_study(w)

    def _open_sentence_study(self) -> None:
        """打开例句复习界面（逐句轮播，需逐字输入才能标记记忆状态）。"""
        from app.apps.english_learning.widgets.sentence_study_widget import SentenceStudyWidget
        w = SentenceStudyWidget(self._ws, on_save=self._save, parent=self)
        w.finished.connect(self._close_study)
        self._open_study(w)

    def _open_study(self, widget: QWidget) -> None:
        """将复习界面压入主堆叠并切换；记录返回目标（当前 tab 页）。"""
        self._study_return = self._stack_main.currentWidget()
        self._stack_main.addWidget(widget)
        self._stack_main.setCurrentWidget(widget)

    def _close_study(self) -> None:
        """关闭复习界面，回到进入前的 tab 页。"""
        w = self._stack_main.currentWidget()
        if getattr(self, "_study_return", None) is not None:
            self._stack_main.setCurrentWidget(self._study_return)
            self._study_return = None
        if w is not None:
            self._stack_main.removeWidget(w)
            w.deleteLater()

    def _on_card_navigate_word(self, lemma: str) -> None:
        """卡片内双击单词：压栈记录来源页面与位置，跳转「单词表」并查询该词。

        与旧行为（就地定位或原地展开详情）不同，这里统一跳到「单词表」tab 进行查询；
        并显示「← 返回」按钮，点击后回到跳转前的页面与位置（压栈行为）。
        """
        lemma = str(lemma or "").strip()
        if not lemma:
            return
        # 压栈：记录当前页面与位置（供「返回」恢复）。
        self._return_frame = self._capture_nav_state()
        self._words_back_btn.setVisible(True)
        # 跳转并编程触发搜索栏查询该词（而非仅定位已有词库）。
        self._internal_nav = True
        self.navigate_to("words")
        self._words_search.set_text(lemma)
        self._words_search.search(lemma)

    def _capture_nav_state(self) -> Dict[str, Any]:
        """记录当前所在页面（应用 tab）与位置，供跳转后「返回」恢复。

        写作 / 口语应用内部有子 tab 与滚动位置，一并记录；其余页面只需 section。
        """
        section = self._current_section
        frame: Dict[str, Any] = {"section": section, "pos": None}
        if section == "writing" and hasattr(self, "_writing_app"):
            frame["pos"] = self._writing_app.save_position()
        elif section == "spoken" and hasattr(self, "_speaking_app"):
            frame["pos"] = self._speaking_app.save_position()
        return frame

    def _on_return_from_word(self) -> None:
        """从「单词表」返回跳转前的页面与位置（压栈行为）。"""
        frame = self._return_frame
        self._return_frame = None
        self._words_back_btn.setVisible(False)
        if not isinstance(frame, dict):
            return
        section = frame.get("section") or "writing"
        self._internal_nav = True
        try:
            self.navigate_to(section)
        finally:
            self._internal_nav = False
        pos = frame.get("pos")
        if section == "writing" and hasattr(self, "_writing_app") and pos:
            self._writing_app.restore_position(pos)
        elif section == "spoken" and hasattr(self, "_speaking_app") and pos:
            self._speaking_app.restore_position(pos)
        # 清空搜索栏残留内容，避免返回后还停留在上次查询结果。
        self._words_search.set_text("")

    def _on_card_navigate_sentence(self, en: str) -> None:
        en = str(en or "").strip().lower()
        sid = ""
        for s in (self._ws.get("sentences_v2") or []):
            if isinstance(s, dict) and str(s.get("en", "")).strip().lower() == en:
                sid = str(s.get("id", ""))
                break
        self.navigate_to("sentences")
        if sid:
            self._on_sentence_selected(sid)

    # ═══════════════════════════════════════════════════════════════════════
    # 写作 / 口语（保持原有逻辑）
    # ═══════════════════════════════════════════════════════════════════════

    # 「听说读写」组合模块已移除：阅读独立为「阅读」tab（见 navigate_to("reading")）；
    # 写作 / 口语 / 听力 / 口语练习分别由 WritingApp / SpokenEditor 等承载。

    # ═══════════════════════════════════════════════════════════════════════
    # 数据刷新
    # ═══════════════════════════════════════════════════════════════════════

    def _refresh_all(self) -> None:
        self._refresh_word_list()
        self._refresh_phrase_tree()
        self._refresh_sentence_tree()
        self._refresh_writing_excerpts()
        self._refresh_spoken_usage()
        self._home.refresh_stats(self._ws)
        if hasattr(self, "_refresh_today_booth"):
            self._refresh_today_booth()
        if hasattr(self, "_today_plan_page"):
            self._today_plan_page.refresh()
        if hasattr(self, "_card_browser"):
            self._card_browser.refresh()

    def _refresh_writing_excerpts(self) -> None:
        if not hasattr(self, "_list_writing"):
            return
        self._list_writing.blockSignals(True)
        self._list_writing.clear()
        excerpts = self._ws.get("writing_excerpts") or []
        if not excerpts:
            it = QListWidgetItem("（暂无写作，点击上方添加）")
            it.setFlags(it.flags() & ~Qt.ItemIsSelectable)
            self._list_writing.addItem(it)
            self._list_writing.blockSignals(False)
            if hasattr(self, "_writing_editor"):
                self._writing_editor.clear_editor()
            return
        for e in excerpts:
            if not isinstance(e, dict):
                continue
            title = str(e.get("title", "") or e.get("en", "") or "")[:50]
            theme = str(e.get("theme", "") or "")
            label = f"[{theme}] {title}" if theme else title
            it = QListWidgetItem(label or "（空）")
            it.setData(Qt.UserRole, str(e.get("id", "")))
            self._list_writing.addItem(it)
        self._list_writing.blockSignals(False)

    def _refresh_spoken_usage(self) -> None:
        if hasattr(self, "_speaking_app"):
            self._speaking_app.refresh()
        if hasattr(self, "_speaking_bank"):
            self._speaking_bank.refresh()

    def _open_plan(self, plan_id: str) -> None:
        p = elm.find_plan(self._ws["plans"], plan_id)
        if not p:
            return
        self._ws["current_plan_id"] = plan_id
        # 跳转到单词表并展示计划中的单词
        self.navigate_to("words")
        # 高亮计划中的第一个单词
        word_ids = p.get("word_ids") or []
        if word_ids:
            first_wid = str(word_ids[0])
            w = elm.find_word(self._ws["words"], first_wid)
            if w:
                self._select_word_id(first_wid)

    # ═══════════════════════════════════════════════════════════════════════
    # 工具方法
    # ═══════════════════════════════════════════════════════════════════════

    def _wrap_list_with_add(
        self, lst: QWidget, add_label: str, handler, extra_buttons=None
    ) -> QWidget:
        wrap = QWidget()
        vl = QVBoxLayout(wrap)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(6)
        # 按钮宽度撑满左栏：单词=单栏宽；短语=两栏总宽；例句=单栏宽
        btn = QPushButton(f"+ {add_label}")
        btn.setStyleSheet(el_theme.btn_primary_qss())
        btn.setMinimumHeight(42)
        btn.clicked.connect(handler)
        vl.addWidget(btn)
        # 额外按钮（如「短语学习」「例句学习」），样式弱于主按钮
        for label, h in (extra_buttons or []):
            eb = QPushButton(label)
            eb.setStyleSheet(
                "QPushButton { background:#1e293b; color:#e2e8f0; border:1px solid #334155;"
                " border-radius:8px; padding:4px 10px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
                "QPushButton:hover { border-color:#3b82f6; }"
            )
            eb.setMinimumHeight(32)
            eb.clicked.connect(h)
            vl.addWidget(eb)
        vl.addWidget(lst, 1)
        return wrap

    @staticmethod
    def _sync_list_selection(lst: QListWidget, item_id: str) -> None:
        lst.blockSignals(True)
        for i in range(lst.count()):
            it = lst.item(i)
            if it and str(it.data(Qt.UserRole) or "") == item_id:
                lst.setCurrentItem(it)
                break
        lst.blockSignals(False)

    def flush_pending(self) -> None:
        app = getattr(self, "_writing_app", None)
        if app is not None and hasattr(app, "flush_pending"):
            app.flush_pending()

    def _save(self, background_remote: bool = False) -> None:
        self._storage.save_english_learning_workspace(self._ws, background_remote=background_remote)

    # ═══════════════════════════════════════════════════════════════════════
    # 兼容旧接口
    # ═══════════════════════════════════════════════════════════════════════

    def _on_search(self) -> None:
        """兼容旧入口。"""
        if self._current_section == "home":
            self._home_search._on_search()
        elif self._current_section == "words":
            self._words_search._on_search()
        elif self._current_section == "phrases":
            self._phrases_search._on_search()
        elif self._current_section == "sentences":
            self._sentences_search._on_search()

    def _on_word_searched(self, lemma: str) -> None:
        """兼容旧入口。"""
        pass

    def _on_favorite_lookup(self) -> None:
        """兼容旧入口：收藏 pending lookup 的单词。"""
        if self._pending_lookup:
            word = self._pending_lookup
            lemma = str(word.get("lemma", "")).strip()
            if not lemma:
                return
            if elm.find_word_by_lemma(self._ws["words"], lemma):
                QMessageBox.information(self, "收藏", "该词已在词库中。")
                return
            word["favorited"] = True
            elm.migrate_word_shape(word)
            self._ws["words"].append(word)
            self._pending_lookup = None
            self._save()
            self._refresh_word_list()
            self._select_word_id(str(word["id"]))

    def _on_add_word(self) -> None:
        """兼容旧入口。"""
        self._on_import_words()

    def _on_add_sentence(self) -> None:
        """兼容旧入口。"""
        self._on_import_sentences()
