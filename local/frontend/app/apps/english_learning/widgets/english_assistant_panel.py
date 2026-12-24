"""英语助手面板（紧凑版）。

嵌入草稿纸小窗。只保留用户需要的核心功能：
  - 今日计划（生成 / 查看 / 复习）
  - 单词书（过滤模式 + 学习模式（会/不会））
  - 阅读
  - 听力
  - 查词 / 收藏（含全局划词监听）

阅读/听力依赖较重模块（reading_engine 等），惰性导入，缺失时该 tab 显示提示而非崩溃。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, font, label_css
from typing import Any, Dict, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtGui import QCursor
from PySide2.QtWidgets import (
    QLabel,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning.widgets.mini_dict_popup import MiniDictPopup
from app.apps.english_learning.widgets.daily_plan_view import ComprehensiveDailyPlanPage
from app.apps.english_learning.widgets.compact_widgets import (
    DictMiniWidget,
    WordBookMiniWidget,
    WritingMiniWidget,
    _wrap_scroll,
)
from app.common.storage import JsonStorage


_BG = "#0b1220"
_MUTED = "#94a3b8"


class EnglishAssistantPanel(QWidget):
    """英语助手：草稿纸小窗里的紧凑标签页。

    与「英语大应用」(EnglishLearningWindow) 共享同一个 workspace 引用（由调用方注入
    ``ws`` 参数），保证收藏 / 过滤 / 学习等所有改动实时同步、只有一套逻辑。
    """

    word_added = Signal(dict)
    data_changed = Signal()  # 任意数据写回（收藏 / 过滤 cursor 前进 / 学习等）
    main_section_requested = Signal(str)  # 小窗没有的分区，交给主应用打开

    def __init__(self, storage: JsonStorage, parent: Optional[QWidget] = None,
                 ws: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(parent)
        self._storage = storage
        self._shared = ws is not None
        self._global_selector = None

        self._popup = MiniDictPopup()
        self._popup.favorite_toggled.connect(self._on_popup_fav)

        if ws is not None:
            self._ws = ws
            elm.ensure_workspace_shape(self._ws)
            self._popup.set_workspace(self._ws, on_save=self._save_workspace)
        else:
            self._reload_workspace()
        self._build_ui()

    # ---------- workspace ----------
    def _reload_workspace(self) -> None:
        try:
            self._ws = self._storage.load_english_learning_workspace()
        except Exception:  # noqa: BLE001
            self._ws = {"words": [], "sentences": [], "audio_clips": [], "plans": []}
        elm.ensure_workspace_shape(self._ws)
        self._popup.set_workspace(self._ws, on_save=self._save_workspace)

    def flush_pending(self) -> None:
        writing = getattr(self, "_writing", None)
        if writing is not None and hasattr(writing, "flush_pending"):
            writing.flush_pending()

    def _save_workspace(self) -> None:
        try:
            self._storage.save_english_learning_workspace(self._ws)
        except Exception:  # noqa: BLE001
            pass
        try:
            self.data_changed.emit()
        except Exception:  # noqa: BLE001
            pass

    def reload_data(self) -> None:
        if self._shared:
            # 共享引用：数据已由主应用实时更新，重新 load 会丢失共享引用，故跳过
            return
        self._reload_workspace()

    # ---------- 查词 / 划词 ----------
    def lookup_word(self, lemma: str) -> None:
        try:
            self._popup.lookup_and_show(lemma, QCursor.pos())
        except Exception:  # noqa: BLE001
            pass

    def _on_popup_fav(self, word: Any, fav_type: str) -> None:
        lemma = (word.get("lemma") if isinstance(word, dict) else None) or ""
        if not lemma:
            return
        from app.apps.english_learning import favorite_actions as fav

        shell = word if isinstance(word, dict) else None
        new_word = fav.set_word_favorite_state(
            self._ws,
            lemma,
            fav_type,
            fav_source="search",
            word_shell=shell,
        )
        self._save_workspace()
        self.word_added.emit(new_word)

    def _on_popup_favorite(self, word: Any, fav_type: str) -> None:
        """例句划词弹窗沿父级查找的收藏入口。"""
        self._on_popup_fav(word, fav_type)

    def selector_enabled(self) -> bool:
        return self._global_selector is not None and self._global_selector.enabled

    def toggle_selector(self) -> None:
        if self._global_selector is None:
            try:
                from app.apps.english_mini.global_selector import GlobalSelector

                self._global_selector = GlobalSelector(self._ws, self, on_save=self._save_workspace)
                self._global_selector.favorite_toggled.connect(self._on_popup_fav)
            except Exception:  # noqa: BLE001
                return
        if self.selector_enabled():
            self._global_selector.disable()
        else:
            self._global_selector.enable()

    # ---------- UI ----------
    def _build_ui(self) -> None:
        self.setObjectName("EnglishAssistantRoot")
        self.setAutoFillBackground(True)
        from app.common.shell_palette import install_dark_surface

        install_dark_surface(self)
        self.setStyleSheet(
            "#EnglishAssistantRoot { background:" + _BG + "; color:#e2e8f0; }"
            "#EnglishAssistantRoot QTabWidget::pane { border:1px solid #334155; border-radius:6px; background:" + _BG + "; }"
            "#EnglishAssistantRoot QTabBar::tab { background:#0f172a; color:#94a3b8; padding:2px 12px;"
            " min-height:34px; border-radius:6px; margin:2px; font-size:" + str(FONT_XS) + "px; }"
            "#EnglishAssistantRoot QTabBar::tab:selected { background:#2563eb; color:#ffffff; }"
            "#EnglishAssistantRoot QScrollBar:vertical { width:6px; background:transparent; margin:0; }"
            "#EnglishAssistantRoot QScrollBar::handle:vertical { background:#475569; min-height:24px; border-radius:3px; }"
            "#EnglishAssistantRoot QScrollBar::add-line:vertical, #EnglishAssistantRoot QScrollBar::sub-line:vertical"
            " { height:0; width:0; }"
            "#EnglishAssistantRoot QScrollBar::add-page:vertical, #EnglishAssistantRoot QScrollBar::sub-page:vertical"
            " { background:transparent; }"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        tabs = QTabWidget()

        # 1. 今日计划（自带滚动，compact 模式隐藏内层大标题）
        dp = ComprehensiveDailyPlanPage(self._ws, self._save_workspace, compact=True)
        dp.request_jump.connect(self._on_plan_jump)
        self._plan = dp
        tabs.addTab(dp, "今日计划")

        # 2. 单词书
        wb = WordBookMiniWidget(self._ws, self._save_workspace, on_lookup=self.lookup_word)
        wb.word_added.connect(self.word_added.emit)
        wb.session_active.connect(self._on_wordbook_session)
        tabs.addTab(wb, "单词书")

        # 3. 阅读（复用主应用 ReadingApp，含路由/封面/跳转，一次修复主应用与小窗通用）
        self._reading_holder = self._build_placeholder_tab(self._build_reading)
        self._reading_app = None
        tabs.addTab(self._reading_holder, "阅读")

        writing = WritingMiniWidget(self._ws, self._save_workspace)
        writing.session_active.connect(self._on_wordbook_session)
        tabs.addTab(writing, "写作")
        self._writing = writing

        from app.apps.english_learning.widgets.knowledge_intake import KnowledgeIntakePage

        tabs.addTab(KnowledgeIntakePage(self._ws, self._save_workspace), "知识收录")

        # 4. 查词 / 收藏
        dt = DictMiniWidget(
            self._ws,
            self._save_workspace,
            on_lookup=self.lookup_word,
            on_toggle_selector=self.toggle_selector,
            selector_state=self.selector_enabled,
        )
        dt.word_added.connect(self.word_added.emit)
        tabs.addTab(dt, "查词")
        self._dict_widget = dt

        self._stack = QStackedWidget()
        self._stack.addWidget(tabs)
        root.addWidget(self._stack, 1)
        self._tabs = tabs
        tab_bar = tabs.tabBar()
        tab_bar.setFont(font(FONT_XS))
        tab_bar.setMinimumHeight(34)

    def open_word_link_page(self, kind: str, lemma: str = "", group_id: str = "") -> None:
        """查词等页的加入组，在英语助手里打开，不另开窗口。"""
        from app.apps.english_learning.widgets.word_link_panel import WordLinkNavigator

        if not hasattr(self, "_link_nav"):
            self._link_nav = WordLinkNavigator(
                self._stack,
                self._ws,
                self._save_workspace,
                on_return=self._after_word_link_page,
            )
        self._link_nav.open(kind, lemma, group_id)

    def _after_word_link_page(self) -> None:
        from app.apps.english_learning.widgets.word_link_panel import WordLinkButtons

        for buttons in self.findChildren(WordLinkButtons):
            buttons.reload()

    def _on_wordbook_session(self, active: bool) -> None:
        """过滤/学习全屏时收起页签，避免和会话里的返回叠在一起。"""
        self._tabs.tabBar().setVisible(not active)

    def _on_plan_jump(self, kind: str, ref_id: str) -> None:
        """今日计划「去阅读 / 去写作」留在小窗；口语小窗没有，交给主应用。"""
        if kind in ("news_read", "novel_read"):
            self._tabs.setCurrentIndex(self._tabs.indexOf(self._reading_holder))
            app = self._ensure_reading_app()
            if app is None:
                return
            if kind == "news_read":
                app._select_tab_by_key("news")
            else:
                nid = ref_id.split("|", 1)[0] if "|" in (ref_id or "") else (ref_id or "")
                app._route_open("novel", {"ref_id": nid, "kind": "novel"})
            return
        if kind == "essay":
            self._tabs.setCurrentWidget(self._writing)
            self._writing.open_topic(ref_id or "")
            return
        if kind == "mock":
            self.main_section_requested.emit("spoken")

    def _ensure_reading_app(self):
        app = getattr(self, "_reading_app", None)
        if app is not None:
            return app
        holder = self._reading_holder
        self._realize_tab(holder, self._build_reading)
        return getattr(self, "_reading_app", None)

    # ---------- 惰性构建 ----------
    def _build_placeholder_tab(self, builder) -> QWidget:
        holder = QWidget()
        v = QVBoxLayout(holder)
        v.setContentsMargins(0, 0, 0, 0)
        v.addStretch(1)
        from PySide2.QtCore import QTimer

        QTimer.singleShot(0, lambda: self._realize_tab(holder, builder))
        return holder

    def _realize_tab(self, holder: QWidget, builder) -> None:
        if getattr(holder, "_realized", False):
            return
        holder._realized = True
        try:
            widget = builder()
        except Exception as e:  # noqa: BLE001
            msg = QLabel(f"该模块加载失败：{e}")
            msg.setStyleSheet(f"color:{_MUTED}; font-size:" + str(FONT_XS) + "px;")
            msg.setWordWrap(True)
            msg.setAlignment(Qt.AlignCenter)
            widget = msg
        while holder.layout().count():
            it = holder.layout().takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        # 阅读页自身已有目录分隔和正文滚动，再套一层会挤出横向滚动条并让分隔条拖不动。
        if isinstance(widget, QLabel) or widget.__class__.__name__ == "ReadingListeningApp":
            holder.layout().addWidget(widget, 1)
        else:
            holder.layout().addWidget(_wrap_scroll(widget))

    def _build_reading(self) -> QWidget:
        from app.apps.english_learning.widgets.reading_app import ReadingListeningApp

        page = ReadingListeningApp(self._ws, on_save=self._save_workspace)
        page.fill_changed.connect(self._on_wordbook_session)
        self._reading_app = page
        return page
