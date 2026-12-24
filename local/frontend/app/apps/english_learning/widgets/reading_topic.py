# -*- coding: utf-8 -*-
"""专题文章页：LLM 驱动的英文知识文章搜索引擎（专题文章模块的第一阶段）。

复用平台级 app.common.web_search.search_service（SearXNG + 大模型意图改写/过滤）。
首页/新闻/小说之外，这里提供按主题检索 + 抓取正文的通用入口。
"""
from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
import threading
from typing import Any, Dict, List, Optional

from PySide2.QtCore import QThread, Qt, Signal
from PySide2.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning.widgets.reader_widget import ReadRow, SegmentedReader

# ── 防御：主线程预加载正文抓取链（trafilatura / lxml 等 C 扩展）──
# 与新闻页同理，避免 _FetchThread 子线程首次 import 触发 Windows 崩溃 0xC0000409。
try:
    import reading_engine.article.reader  # noqa: F401
except Exception:
    pass


class _SearchWorker(QThread):
    done = Signal(dict)
    error = Signal(str)

    def __init__(self, query: str, num: int, smart: bool, llm_config: Dict[str, Any]):
        super().__init__()
        self._query = query
        self._num = num
        self._smart = smart
        self._llm = llm_config

    def run(self) -> None:
        try:
            from app.common.web_search import search_web
            out = search_web(
                self._query, num_results=self._num,
                smart=self._smart, llm_config=self._llm if self._smart else None,
                language="en",
            )
            self.done.emit(out)
        except Exception as e:
            self.error.emit(str(e))


class _FetchThread(QThread):
    done = Signal(dict)

    def __init__(self, url: str):
        super().__init__()
        self._url = url

    def run(self) -> None:
        from app.common.web_search import fetch_article_text
        self.done.emit(fetch_article_text(self._url))


class TopicArticlePage(QWidget):
    """专题文章：搜索 + 结果列表 + 阅读器。"""

    def __init__(self, ws: Dict[str, Any], on_save=None, get_mode=None, parent=None):
        super().__init__(parent)
        self._ws = ws
        self._on_save = on_save
        self._get_mode = get_mode or (lambda: "read")
        self._results: List[Dict[str, Any]] = []
        self._intro_shown = False
        self._search_worker: Optional[_SearchWorker] = None
        self._fetch_thread: Optional[_FetchThread] = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        left = QWidget()
        left.setMinimumWidth(220)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(8, 8, 8, 8)
        ll.setSpacing(8)

        head = QLabel("专题文章 · 搜索引擎")
        head.setStyleSheet(label_css(FONT_H3, "#f1f5f9", weight=800))
        ll.addWidget(head)

        bar = QHBoxLayout()
        self._query = QLineEdit()
        self._query.setPlaceholderText("输入检索词，如：black hole explained simply")
        self._query.returnPressed.connect(self._on_search)
        bar.addWidget(self._query, 1)
        self._search_btn = QPushButton("搜索")
        self._search_btn.setFixedHeight(36)
        self._query.setFixedHeight(36)
        self._search_btn.setStyleSheet(
            "QPushButton { background:#2563eb; color:#ffffff; border:none;"
            " border-radius:8px; padding:4px 20px; font-size:" + str(FONT_XS) + "px; font-weight:800; }"
            "QPushButton:hover { background:#1d4ed8; }"
        )
        self._search_btn.clicked.connect(self._on_search)
        bar.addWidget(self._search_btn)
        ll.addLayout(bar)

        opt = QHBoxLayout()
        self._smart = QCheckBox("智能模式（LLM 改写+过滤）")
        self._num = QComboBox()
        self._num.addItems(["5", "10", "20"])
        self._num.setCurrentText("10")
        opt.addWidget(self._smart)
        opt.addStretch(1)
        opt.addWidget(QLabel("数量"))
        opt.addWidget(self._num)
        ll.addLayout(opt)

        self._status = QLabel("")
        self._status.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        ll.addWidget(self._status)

        self._list = QListWidget()
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._list.setTextElideMode(Qt.ElideRight)
        self._list.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._list.setStyleSheet(
            "QListWidget { background:#0f172a; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:8px; font-size:" + str(FONT_XS) + "px; padding:4px; }"
            "QListWidget::item { padding:6px 8px; border-radius:6px; min-height:34px; }"
            "QListWidget::item:selected { background:#1e3a8a; color:#f8fafc; }"
        )
        self._list.currentItemChanged.connect(self._on_result_selected)
        ll.addWidget(self._list, 1)

        split = QSplitter(Qt.Horizontal)
        split.setObjectName("topicSearchSplit")
        split.setChildrenCollapsible(False)
        split.setHandleWidth(8)
        split.setStyleSheet(
            "QSplitter#topicSearchSplit::handle { background:#334155; margin:4px 0; }"
        )
        split.addWidget(left)
        self._reader = SegmentedReader(parent=self)
        self._reader.setMinimumWidth(160)
        self._reader.set_fill_handler(lambda on: left.setVisible(not on))
        split.addWidget(self._reader)
        from app.common.widgets.left_panel_guard import configure_protected_left_splitter

        configure_protected_left_splitter(split, left_index=0)
        split.splitterMoved.connect(self._on_split_moved)
        self._split = split
        self._left_w = 320
        self._split_ready = False
        root.addWidget(split, 1)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_split()

    def _apply_split(self) -> None:
        split = getattr(self, "_split", None)
        if split is None or split.width() < 80 or self._split_ready:
            return
        self._split_ready = True
        from app.common.widgets.left_panel_guard import reapply_splitter_left_width

        reapply_splitter_left_width(split, self._left_w, min_content=180)

    def _on_split_moved(self, *_args) -> None:
        sizes = self._split.sizes()
        if sizes and sizes[0] >= 180:
            self._left_w = int(sizes[0])

    # ------------------------------------------------------------------
    def _on_search(self) -> None:
        q = self._query.text().strip()
        if not q:
            return
        self._list.clear()
        self._results = []
        self._status.setText("搜索中…")
        self._search_btn.setEnabled(False)
        llm = {}
        try:
            from app.apps.english_learning.config import get_llm_config
            llm = get_llm_config()
        except Exception:
            llm = {}
        self._search_worker = _SearchWorker(
            q, int(self._num.currentText()), self._smart.isChecked(), llm
        )
        self._search_worker.done.connect(self._on_search_done)
        self._search_worker.error.connect(lambda m: self._status.setText(f"搜索失败：{m}"))
        self._search_worker.start()

    def _on_search_done(self, out: Dict[str, Any]) -> None:
        self._search_btn.setEnabled(True)
        if not out.get("ok"):
            self._status.setText("搜索失败：" + str(out.get("error", "")))
            return
        self._results = out.get("results", [])
        for r in self._results:
            it = QListWidgetItem()
            it.setText(f"{r.get('title','')}\n  {r.get('host','')}")
            it.setToolTip(r.get("url", ""))
            self._list.addItem(it)
        n = len(self._results)
        msg = f"返回 {n} 条"
        if out.get("expanded"):
            msg += "（已扩大范围补足）"
        if out.get("intent") and out["intent"].get("intent"):
            msg += f" ｜ 意图：{out['intent']['intent']}"
        self._status.setText(msg)

    def _on_result_selected(self, cur, _prev) -> None:
        if not cur:
            return
        idx = self._list.row(cur)
        if 0 <= idx < len(self._results):
            self._fetch(self._results[idx])

    def _fetch(self, item: Dict[str, Any]) -> None:
        url = str(item.get("url", ""))
        if not url:
            return
        self._reader.set_loading("抓取正文中…")
        self._fetch_thread = _FetchThread(url)
        self._fetch_thread.done.connect(lambda a: self._on_fetched(a, url, item.get("title", "")))
        self._fetch_thread.start()

    def _on_fetched(self, art: Dict[str, Any], url: str, title: str) -> None:
        body = art.get("markdown") or art.get("text") or ""
        if not body:
            body = "（抓取失败：" + str(art.get("error", "无正文")) + "）"
        self._reader.set_mode(self._get_mode())
        paras = [p.strip() for p in body.split("\n") if p.strip()]
        if not paras:
            paras = [body]
        self._reader.set_rows([ReadRow(text=p) for p in paras], title=title or art.get("title", ""), source="topic")
        elm.reading_record(
            self._ws, self._get_mode(), "topic",
            {"title": title or art.get("title", ""), "url": url},
        )
        self._intro_shown = True
        if callable(self._on_save):
            self._on_save()

    def open_item(self, item: Dict[str, Any]) -> None:
        """由首页历史「继续阅读/听力」路由进入：按 url 抓取正文并展示。"""
        if not isinstance(item, dict):
            return
        self._fetch(item)

    def refresh(self) -> None:
        # 专题文章页由搜索驱动，进入时不自动发起网络检索。
        # 仅在首次进入（尚未展示任何内容）时在阅读器显示使用引导；已有内容则保留。
        if self._intro_shown:
            return
        self._intro_shown = True
        self._reader.set_mode(self._get_mode())
        self._reader.set_rows(
            [ReadRow(text="在左侧输入检索词（如：black hole explained simply），"
                          "搜索并阅读英文专题文章。")],
            title="专题文章 · 搜索引擎",
        )

    def set_mode(self, mode: str) -> None:
        self._reader.set_mode(mode)
