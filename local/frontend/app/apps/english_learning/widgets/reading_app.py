# -*- coding: utf-8 -*-
"""阅读/听力 应用容器：顶部右上角「阅读 / 听力」切换 + 内部子 Tab（主页/新闻/小说/专题文章）。

对应需求：
- 进入应用后，右上角有一个左右结构的切换按钮，可在「阅读 / 听力」之间切换。
- 当前先开发阅读模式；听力模式下，任意阅读资料都可借 TTS 变为听力资源（阅读器切换到听力模式自动朗读）。
- 两个模式共用同一套「打开功能」与「推荐功能」；阅读 / 听力历史各自独立维护（见 model.reading_record）。
- 首页分区展示（历史记录 + 小说专区 + 新闻专区 + 专题文章），点击历史项经 request_open 交给本容器路由到对应子页打开。

注：本模块首页/新闻/小说/专题文章子页指阅读/听力**应用内部**的 Tab，不是英语系统总首页。
"""
from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning.widgets.reading_home import ReadingHomePage
from app.apps.english_learning.widgets.reading_news import NewsPage
from app.apps.english_learning.widgets.reading_novel import NovelPage
from app.apps.english_learning.widgets.reading_topic import TopicArticlePage
from reading_engine.novel.library import Library

# ─────────────────────────────────────────────────────────────────────────────
# 统一深色主题
# 修复：阅读/听力 子模块嵌套控件（QWidget/QFrame/QListWidget 等）此前没有全局样式，
# 回退到系统默认浅色 → 表现为「白屏」。对照 demo 的 common/style.APP_QSS 思路，
# 这里统一一套深色 QSS 应用到整个容器（含所有子页），既消除白屏也统一视觉。
# 各组件自身 setStyleSheet 的更具体规则仍会覆盖此处。
# ─────────────────────────────────────────────────────────────────────────────
READING_DARK_QSS = """
* {
    font-family: "Microsoft YaHei", "PingFang SC", "Segoe UI", sans-serif;
    font-size:" + str(FONT_XS) + "px;
    color: #e2e8f0;
}
QWidget { background-color: #0b1220; }
QListWidget, QTextBrowser, QTextEdit, QPlainTextEdit, QLineEdit, QTableWidget {
    background-color: #0f172a; color: #e2e8f0;
    border: 1px solid #334155; border-radius: 8px; padding: 6px;
}
QListWidget::item { padding: 8px 10px; border-radius: 6px; }
QListWidget::item:selected { background-color: #1e3a8a; color: #f8fafc; }
QListWidget::item:hover { background-color: #1e293b; }
QPushButton {
    background-color: #1e293b; color: #e2e8f0;
    border: 1px solid #334155; border-radius: 8px; padding: 7px 16px;
}
QPushButton:hover { border-color: #3b82f6; color: #ffffff; }
QPushButton:pressed { background-color: #334155; }
QPushButton:disabled { background-color: #1e293b; color: #475569; }
QPushButton[primary="true"] { background-color: #2563eb; color: #ffffff; border: none; }
QPushButton[primary="true"]:hover { background-color: #1d4ed8; }
QPushButton[secondary="true"] {
    background-color: #1e293b; color: #93c5fd; border: 1px solid #334155;
}
QPushButton[secondary="true"]:hover { border-color: #3b82f6; color: #ffffff; }
QPushButton[danger="true"] { background-color: #e74c3c; color: #ffffff; border: none; }
QPushButton[danger="true"]:hover { background-color: #c0392b; }
QTabWidget::pane { border: 1px solid #334155; border-radius: 8px; }
QTabBar::tab {
    background: #0f172a; color: #94a3b8; padding: 8px 22px;
    border-top-left-radius: 8px; border-top-right-radius: 8px; margin-right: 4px;
}
QTabBar::tab:selected { background: #1e293b; color: #ffffff; font-weight: bold; }
QLineEdit { padding: 8px 10px; background-color: #0f172a; color: #e2e8f0;
            border: 1px solid #334155; border-radius: 8px; }
QComboBox { padding: 6px; background-color: #0f172a; color: #e2e8f0;
            border: 1px solid #334155; border-radius: 8px; }
QComboBox QAbstractItemView { background-color: #0f172a; color: #e2e8f0;
                              selection-background-color: #1e3a8a; }
QProgressBar { border: 1px solid #334155; border-radius: 6px; text-align: center;
               background: #0f172a; color: #e2e8f0; }
QProgressBar::chunk { background-color: #2563eb; border-radius: 6px; }
QHeaderView::section { background-color: #1e293b; color: #e2e8f0;
                       padding: 6px; border: none; }
QScrollArea { background: transparent; border: none; }
QCheckBox { spacing: 6px; }
QCheckBox::indicator { width: 16px; height: 16px; }
"""


def request_reader_fill(widget: QWidget, on: bool) -> None:
    """章节阅读请求铺满宿主：收起阅读子页签，并由外层收起自己的页签。"""
    host = widget
    while host is not None:
        setter = getattr(host, "set_reader_fill", None)
        if callable(setter):
            setter(bool(on))
            return
        host = host.parentWidget()


class ReadingListeningApp(QWidget):
    """阅读应用：子 Tab（主页/新闻/小说/专题文章）。章节阅读可以铺满当前窗口。"""

    fill_changed = Signal(bool)
    _TABS = ("home", "news", "listen", "novel", "topic")

    def __init__(self, workspace: Dict[str, Any], on_save: Optional[Callable[[], None]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setStyleSheet(READING_DARK_QSS)
        self._ws = workspace
        self._on_save = on_save
        elm._ensure_reading(self._ws)
        self._library = Library()  # 与首页/小说页共享，避免各自写库互相覆盖
        self._mode = "read"

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 顶部条：子 Tab + 右上角切换
        bar = QFrame()
        bar.setObjectName("rlBar")
        bar.setStyleSheet("QFrame#rlBar { background:#0f172a; border-bottom:1px solid #1f2937; }")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(10, 6, 10, 6)
        bl.setSpacing(6)

        self._tab_btns: List[QPushButton] = []
        for i, lab in enumerate(("主页", "新闻", "听力素材", "小说", "专题文章")):
            b = QPushButton(lab)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                "QPushButton { background:transparent; color:#94a3b8; border:none;"
                " border-radius:6px; padding:7px 16px; font-size:" + str(FONT_BODY) + "px; font-weight:700; }"
                "QPushButton:hover { color:#e2e8f0; background:#1e293b; }"
                "QPushButton:checked { color:#ffffff; background:#2563eb; }"
            )
            b.clicked.connect(lambda _=False, idx=i: self._select_tab(idx))
            bl.addWidget(b)
            self._tab_btns.append(b)
        bl.addStretch(1)
        root.addWidget(bar)
        self._bar = bar
        self._filled = False

        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)

        get_mode = lambda: self._mode  # noqa: E731
        # 首页是默认 tab 且很轻，构造时直接创建；其余子页【懒加载】：
        # 打开英语程序时不再同步构建新闻/小说/专题页，也不在启动时发起任何网络/RSS 抓取，
        # 避免启动卡顿，以及子线程未持有引用被 GC 销毁导致的崩溃（0xC0000409）。
        self._home = ReadingHomePage(self._ws, self._library, get_mode=get_mode)
        self._news: Optional["NewsPage"] = None
        self._novel: Optional["NovelPage"] = None
        self._topic: Optional["TopicArticlePage"] = None
        self._listen: Optional[QWidget] = None
        self._pages: Dict[str, QWidget] = {"home": self._home}

        # 首页发起的路由：打开历史项 / 进入对应子 Tab
        self._home.request_open.connect(self._route_open)
        self._home.goto_tab.connect(self._select_tab_by_key)

        self._stack.addWidget(self._home)
        self._select_tab(0)

    # ------------------------------------------------------------------
    # 子 Tab 切换
    # ------------------------------------------------------------------
    def _select_tab(self, idx: int) -> None:
        for i, b in enumerate(self._tab_btns):
            b.blockSignals(True)
            b.setChecked(i == idx)
            b.blockSignals(False)
        self._ensure_page(idx)
        page = self._pages[self._TABS[idx]]
        self._stack.setCurrentWidget(page)
        self._refresh_index(idx)

    def _ensure_page(self, idx: int) -> None:
        """懒加载指定 tab 的子页：仅首次进入时创建，避免启动时同步构建全部页面 + 发起抓取。"""
        if idx < 0 or idx >= len(self._TABS):
            return
        key = self._TABS[idx]
        if key in self._pages:
            return
        get_mode = lambda: self._mode  # noqa: E731
        if key == "news":
            page = NewsPage(self._ws, on_save=self._save, get_mode=get_mode)
            self._news = page
        elif key == "novel":
            page = NovelPage(self._ws, on_save=self._save, get_mode=get_mode, library=self._library)
            self._novel = page
        elif key == "topic":
            page = TopicArticlePage(self._ws, on_save=self._save, get_mode=get_mode)
            self._topic = page
        elif key == "listen":
            from app.apps.english_learning.widgets.listening_library import ListeningLibraryPage

            page = ListeningLibraryPage(self._ws, on_save=self._save, get_mode=get_mode)
            self._listen = page
        else:
            return
        self._pages[key] = page
        self._stack.addWidget(page)

    def _select_tab_by_key(self, key: str) -> None:
        if key in self._TABS:
            self._select_tab(self._TABS.index(key))

    def _refresh_index(self, idx: int) -> None:
        key = self._TABS[idx] if 0 <= idx < len(self._TABS) else ""
        page = self._pages.get(key)
        if page is not None:
            page.refresh()

    # ------------------------------------------------------------------
    # 首页发起的「打开」路由
    # ------------------------------------------------------------------
    def _route_open(self, kind: str, item: Dict[str, Any]) -> None:
        if kind == "novel":
            # 历史项仅存标题/ref_id，需按 ref_id 找回完整小说（含正文）再打开
            ref = str(item.get("ref_id") or item.get("id") or "")
            novel = elm.find_novel(self._ws.get("reading", {}).get("novels") or [], ref)
            target = novel if novel is not None else item
            self._select_tab_by_key("novel")
            if self._novel is not None:
                self._novel.open_item(target)
            return
        if kind == "news":
            self._select_tab_by_key("news")
            if self._news is not None:
                self._news.open_item(item)
            return
        if kind == "topic":
            self._select_tab_by_key("topic")
            if self._topic is not None:
                self._topic.open_item(item)
            return

    # ------------------------------------------------------------------
    # 阅读 / 听力 模式
    # ------------------------------------------------------------------
    def set_reader_fill(self, on: bool) -> None:
        on = bool(on)
        if self._filled == on:
            return
        self._filled = on
        self._bar.setVisible(not on)
        self.fill_changed.emit(on)

    def set_mode(self, mode: str) -> None:
        self._mode = "read" if mode != "listen" else "listen"
        for page in self._pages.values():
            page.set_mode(self._mode)

    @property
    def mode(self) -> str:
        return self._mode

    # ------------------------------------------------------------------
    # 保存 / 刷新
    # ------------------------------------------------------------------
    def _save(self) -> None:
        if callable(self._on_save):
            self._on_save()

    def set_save_handler(self, handler: Callable[[], None]) -> None:
        self._on_save = handler

    def refresh(self) -> None:
        """刷新当前可见子 Tab（进入本 Tab 时由主窗口调用）。"""
        self._refresh_index(self._stack.currentIndex())
