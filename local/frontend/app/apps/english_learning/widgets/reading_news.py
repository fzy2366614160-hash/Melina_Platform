# -*- coding: utf-8 -*-
"""新闻模块：平台卡片主页（1/2 响应式网格）+ 配图 + 阅读页。

对齐 English_Component/reading_engine/rss/app.py 的 UX，但适配阅读/听力容器与 workspace：
  - 主页：每个新闻平台一张卡片（名称 / 分类 / 条数 / 最新几条标题 + 缩略图），
    总体 2 列灵活布局，宽度很窄时自动变 1 列。
  - 点卡片内标题 → 阅读页（左侧详情大图 + 正文，内置 TTS / 划词 / 翻译）。
  - 复用 demo 的 RssEngine / FeedSource / ImageLoader / Worker，不重写引擎逻辑。
"""
from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Any, Dict, List, Optional

from PySide2.QtCore import QTimer, Qt, QSize, QUrl
from PySide2.QtGui import QDesktopServices, QIcon, QPixmap
from PySide2.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

# ── 防御：主线程预加载 RSS 引擎及其 C 扩展依赖（feedparser 等）──
# 子线程（Worker.run）首次 import 这些库会触发 Windows 原生崩溃，故需在主线程先初始化。
try:
    import reading_engine.rss.engine  # noqa: F401
except Exception:  # pragma: no cover
    pass

from reading_engine.rss.engine import RssEngine
from reading_engine.rss.models import FeedResult, FeedSource, NewsItem
from reading_engine.common.imageloader import ImageLoader
from reading_engine.common.worker import Worker

from app.common.acquisition.mappers import workspace_source_to_spec
from app.common.acquisition.rss_client import FetchOutcome, RssAcquisitionClient

import urllib.parse as _urlparse

from app.apps.english_learning import model as elm
from app.apps.english_learning.widgets.reader_widget import ReadRow, SegmentedReader


def _abs_url(url: str, base: str) -> str:
    """把 RSS 中可能是相对 / 协议相对的图片地址补齐为绝对 URL。"""
    if not url:
        return url
    if url.startswith("//"):
        return "https:" + url
    if url.startswith(("http://", "https://")):
        return url
    return _urlparse.urljoin(base, url)


def _esc(s: str) -> str:
    return (str(s or "")
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


THUMB_SIZE = (64, 44)


class NewsPage(QWidget):
    """新闻模块：平台卡片主页 + 阅读页。"""

    def __init__(self, ws: Dict[str, Any], on_save=None, get_mode=None, parent=None):
        super().__init__(parent)
        self._ws = ws
        self._on_save = on_save
        self._get_mode = get_mode or (lambda: "read")
        self._sources: List[FeedSource] = self._build_sources()
        self._engine = RssEngine()
        self._rss_client = RssAcquisitionClient()
        self._img_loader = ImageLoader(parent=self)
        self._img_loader.loaded.connect(self._on_image_loaded)
        self._results: Dict[str, tuple] = {}      # url -> (items, error)
        self._cards: List[Dict[str, Any]] = []     # 卡片（按源顺序），用于响应式重排
        self._cards_by_url: Dict[str, Dict[str, Any]] = {}
        self._current_link: str = ""
        self._cur_cols: int = 2
        # 持有后台抓取线程引用，避免线程在运行中因无引用被 GC 销毁而崩溃（0xC0000409）。
        self._workers: set = set()
        self._build_ui()
        # 注意：不在 __init__ 里调用 refresh()，由容器在「新闻」tab 真正被选中时才抓取，
        # 从而打开英语程序（停在首页）时不会在启动阶段发起任何网络请求。

    # ------------------------------------------------------------------
    def _build_sources(self) -> List[FeedSource]:
        out: List[FeedSource] = []
        for s in (self._ws.get("reading", {}).get("news_sources") or []):
            if isinstance(s, dict) and s.get("enabled", True) and s.get("url"):
                out.append(FeedSource(
                    name=s.get("name", ""),
                    url=s.get("url", ""),
                    category=s.get("category", ""),
                    enabled=True,
                ))
        return out

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        self._head = QWidget()
        bar = QHBoxLayout(self._head)
        bar.setContentsMargins(0, 0, 0, 0)
        title = QLabel("📰 新闻快报")
        title.setStyleSheet(label_css(FONT_H3, "#f1f5f9", weight=800))
        bar.addWidget(title, 1)
        self._open_link_btn = QPushButton("🌐 打开原文")
        self._open_link_btn.setProperty("secondary", True)
        self._open_link_btn.setFixedHeight(36)
        self._open_link_btn.setToolTip("在浏览器中打开当前新闻原文")
        self._open_link_btn.clicked.connect(self._open_original)
        self._refresh_all_btn = QPushButton("↻ 刷新全部")
        self._refresh_all_btn.setProperty("secondary", True)
        self._refresh_all_btn.setFixedHeight(36)
        self._refresh_all_btn.clicked.connect(self._refresh_all)
        bar.addWidget(self._open_link_btn)
        bar.addWidget(self._refresh_all_btn)
        root.addWidget(self._head)

        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)

        # 页 0：平台卡片主页
        self._home = QWidget()
        hl = QVBoxLayout(self._home)
        hl.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._grid_host = QWidget()
        self._grid = QGridLayout(self._grid_host)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(16)
        scroll.setWidget(self._grid_host)
        hl.addWidget(scroll, 1)
        self._stack.addWidget(self._home)

        # 页 1：阅读页
        self._reader_page = QWidget()
        rp = QVBoxLayout(self._reader_page)
        rp.setContentsMargins(0, 0, 0, 0)
        rp.setSpacing(8)
        self._reader_head = QWidget()
        top = QHBoxLayout(self._reader_head)
        top.setContentsMargins(0, 0, 0, 0)
        back = QPushButton("← 返回主页")
        back.setProperty("secondary", True)
        back.clicked.connect(self._leave_reader)
        top.addWidget(back)
        top.addStretch(1)
        top.addWidget(self._open_link_btn)  # 同一按钮在工具栏与阅读页复用
        rp.addWidget(self._reader_head)

        self._reader = SegmentedReader(parent=self)
        self._reader.set_fill_handler(self._on_reader_fill)
        rp.addWidget(self._reader, 1)
        self._stack.addWidget(self._reader_page)

    # ------------------------------------------------------------------
    # 刷新 / 抓取
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self._refresh_all()

    def _refresh_all(self) -> None:
        self._results.clear()
        self._clear_cards()
        for s in self._sources:
            self._add_loading_card(s)
        for s in self._sources:
            self._fetch_source(s)

    def _refresh_source(self, source: FeedSource) -> None:
        self._fetch_source(source)

    def _fetch_feed(self, source: FeedSource, limit: int) -> FetchOutcome | FeedResult:
        """优先走后端 acquisition API；失败时回退本地 RssEngine。"""
        raw = next(
            (
                s
                for s in (self._ws.get("reading", {}).get("news_sources") or [])
                if isinstance(s, dict) and str(s.get("url", "")).strip() == source.url
            ),
            {"name": source.name, "url": source.url, "category": source.category or "english_learning"},
        )
        spec = workspace_source_to_spec(raw)
        try:
            outcome = self._rss_client.refresh_one(spec, max_items=limit)
            if outcome.items or not outcome.error:
                return outcome
        except Exception:
            pass
        return self._engine.fetch_feed(source, limit)

    def _fetch_source(self, source: FeedSource) -> None:
        # 总超时保护：避免源不可达时卡片永久停留在「正在抓取」状态。
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(
            lambda: self._on_source_failed(source, "加载超时（请检查网络或代理设置）"))
        worker = Worker(self._fetch_feed, source, 12)
        # 持有引用直到线程结束，防止 QThread 在运行中因失去 Python 引用被销毁 → 崩溃
        worker.finished_ok.connect(
            lambda r, s=source: (timer.stop(), self._on_source_loaded(s, r)))
        worker.failed.connect(
            lambda e, s=source: (timer.stop(), self._on_source_failed(s, e)))
        worker.finished.connect(lambda _=None, w=worker: self._workers.discard(w))
        self._workers.add(worker)
        worker.start()
        timer.start(20000)

    def _on_source_loaded(self, source: FeedSource, result: FeedResult) -> None:
        self._results[source.url] = (result.items, result.error)
        self._upsert_card(source, self._make_card(source, result.items, result.error))

    def _on_source_failed(self, source: FeedSource, err: str) -> None:
        self._results[source.url] = ([], str(err).splitlines()[-1] if err else "加载失败")
        self._upsert_card(source, self._make_card(source, [], self._results[source.url][1]))

    # ------------------------------------------------------------------
    # 卡片网格（响应式 1/2）
    # ------------------------------------------------------------------
    def _clear_cards(self) -> None:
        self._cards = []
        self._cards_by_url.clear()
        while self._grid.count():
            it = self._grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    def _add_loading_card(self, source: FeedSource) -> None:
        self._upsert_card(source, self._make_card(source, [], "", loading=True))

    def _upsert_card(self, source: FeedSource, card: Dict[str, Any]) -> None:
        url = source.url
        idx = next((i for i, c in enumerate(self._cards)
                    if c["source"].url == url), None)
        if idx is None:
            self._cards.append(card)
        else:
            old = self._cards[idx]["frame"]
            old.setParent(None)
            old.deleteLater()
            self._cards[idx] = card
        self._cards_by_url[url] = card
        self._relayout()

    def _relayout(self) -> None:
        cols = 1 if self._grid_host.width() < 760 else 2
        # 清空并重建（卡片对象保留在 self._cards，仅重排）
        while self._grid.count():
            it = self._grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
        for i, c in enumerate(self._cards):
            self._grid.addWidget(c["frame"], i // cols, i % cols, Qt.AlignTop)
        self._cur_cols = cols

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._stack.currentIndex() == 0 and self._cards:
            cols = 1 if self._grid_host.width() < 760 else 2
            if cols != self._cur_cols:
                self._relayout()

    # ------------------------------------------------------------------
    # 单张卡片
    # ------------------------------------------------------------------
    def _make_card(self, source: FeedSource, items: List[NewsItem],
                   error: str, loading: bool = False) -> Dict[str, Any]:
        card = QFrame()
        card.setObjectName("newsCard")
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        card.setStyleSheet(
            "QFrame#newsCard { background:#0f172a; border:1px solid #334155;"
            " border-radius:12px; }")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        h = QHBoxLayout()
        name = QLabel(f"<b>{_esc(source.name)}</b>")
        name.setStyleSheet(label_css(FONT_BODY, "#f1f5f9"))
        cat = QLabel(_esc(source.category or "新闻"))
        cat.setStyleSheet("color:#94a3b8; font-size:" + str(FONT_XS) + "px; padding:1px 8px;"
                          " background:#1e293b; border-radius:8px;")
        if loading:
            cnt = QLabel("加载中…")
        elif error:
            cnt = QLabel("加载失败")
        else:
            cnt = QLabel(f"{len(items)} 条")
        cnt.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        h.addWidget(name)
        h.addWidget(cat)
        h.addStretch(1)
        h.addWidget(cnt)
        lay.addLayout(h)

        list_w: Optional[List[QLabel]] = None
        if loading:
            lay.addWidget(QLabel("正在抓取该平台最新新闻…"))
        elif error:
            err_lbl = QLabel(f"⚠ {_esc(error)}")
            err_lbl.setStyleSheet("color:#f87171;")
            lay.addWidget(err_lbl)
        else:
            # 对照原始 demo：每个平台一张卡片，卡片内用「带图标列表」紧密相邻展示条目，
            # 左=缩略图、右=标题+日期，点击进入阅读。图片必须真正发起加载，否则永远空白。
            shown = items[:4]
            thumbs: List[QLabel] = []
            for i, it in enumerate(shown):
                row = QWidget()
                row.setCursor(Qt.PointingHandCursor)
                rh = QHBoxLayout(row)
                rh.setContentsMargins(0, 6, 0, 6)
                rh.setSpacing(8)
                thumb = QLabel()
                thumb.setFixedSize(*THUMB_SIZE)
                thumb.setAttribute(Qt.WA_TransparentForMouseEvents, True)
                thumbs.append(thumb)
                rh.addWidget(thumb, 0, Qt.AlignTop)
                text = QLabel(f"{it.title}\n{it.published}")
                text.setWordWrap(True)
                text.setAttribute(Qt.WA_TransparentForMouseEvents, True)
                text.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
                rh.addWidget(text, 1)
                row.mousePressEvent = (  # type: ignore[method-assign]
                    lambda _ev, news=it, sn=source.name: self._show_news(news, sn)
                )
                lay.addWidget(row)
                if it.image_url:
                    self._img_loader.load(_abs_url(it.image_url, it.link), ("card", source.url, i))
            list_w = thumbs
            if not items:
                empty_lbl = QLabel("（该平台暂无可读新闻，点「↻ 刷新」重试）")
                empty_lbl.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
                lay.addWidget(empty_lbl)

        f = QHBoxLayout()
        refresh = QPushButton("↻ 刷新")
        refresh.setProperty("secondary", True)
        refresh.setFixedHeight(28)
        refresh.clicked.connect(lambda _=False, s=source: self._refresh_source(s))
        enter = QPushButton("进入 ›")
        enter.setProperty("primary", True)
        enter.setFixedHeight(28)
        enter.clicked.connect(lambda _=False, s=source: self._enter_source(s))
        f.addStretch(1)
        f.addWidget(refresh)
        f.addWidget(enter)
        lay.addLayout(f)

        return {"frame": card, "list": list_w, "source": source}

    def _enter_source(self, source: FeedSource) -> None:
        items, error = self._results.get(source.url, ([], ""))
        if not items:
            self._reader.set_loading(
                "（该平台暂无可读新闻，点「↻ 刷新」重试，或刷新全部）"
                if not error else f"（加载失败：{error}）")
            self._current_link = ""
            self._open_link_btn.setEnabled(False)
            self._stack.setCurrentIndex(1)
            return
        self._show_news(items[0], source.name)

    # ------------------------------------------------------------------
    # 阅读页
    # ------------------------------------------------------------------
    def _show_news(self, news: NewsItem, source_name: str) -> None:
        self._reader.hide_image()
        if news.image_url:
            cached = self._img_loader.cached(news.image_url)
            if cached is not None and not cached.isNull():
                self._reader.set_image_pixmap(cached)
            else:
                self._img_loader.load(_abs_url(news.image_url, news.link), ("detail", news.link))
        body = news.display_text()
        self._reader.set_mode(self._get_mode())
        if body:
            parts = [p.strip() for p in body.split("\n\n") if p.strip()]
            rows = [ReadRow(text=p) for p in parts] or [ReadRow(text=body)]
            self._reader.set_rows(rows, title=news.title)
        else:
            self._reader.set_loading(
                "（该条新闻没有正文内容，可点右上角「🌐 打开原文」在浏览器阅读）")
        self._current_link = news.link or ""
        self._open_link_btn.setEnabled(bool(self._current_link))
        self._stack.setCurrentIndex(1)
        elm.reading_record(
            self._ws, self._get_mode(), "news",
            {
                "title": news.title,
                "url": news.link,
                "author": news.author,
                "ref_id": news.link or news.title,
                "cover": getattr(news, "image_url", "") or "",
            })
        if callable(self._on_save):
            self._on_save()

    def open_item(self, item: Dict[str, Any]) -> None:
        """由首页历史路由进入：直接展示该条新闻（标题/摘要/原文链接）。"""
        self._reader.hide_image()
        title = str(item.get("title", ""))
        body = str(item.get("content") or item.get("summary") or "")
        self._reader.set_mode(self._get_mode())
        if body:
            parts = [p.strip() for p in body.split("\n\n") if p.strip()]
            rows = [ReadRow(text=p) for p in parts] or [ReadRow(text=body)]
            self._reader.set_rows(rows, title=title, source="news")
        else:
            self._reader.set_loading(
                "（该新闻未提供正文内容，可点右上角「🌐 打开原文」在浏览器阅读）")
        self._current_link = str(item.get("url", ""))
        self._open_link_btn.setEnabled(bool(self._current_link))
        self._stack.setCurrentIndex(1)
        elm.reading_record(
            self._ws, self._get_mode(), "news",
            {
                "title": title,
                "url": self._current_link,
                "ref_id": self._current_link,
                "cover": str(item.get("cover") or item.get("image") or ""),
            })

    def _leave_reader(self) -> None:
        self._reader.set_filled(False)
        self._stack.setCurrentIndex(0)

    def _on_reader_fill(self, on: bool) -> None:
        self._head.setVisible(not on)
        self._reader_head.setVisible(not on)

    def _open_original(self) -> None:
        if self._current_link:
            QDesktopServices.openUrl(QUrl(self._current_link))

    # ------------------------------------------------------------------
    # 图片加载回调
    # ------------------------------------------------------------------
    def _on_image_loaded(self, tag, pixmap: QPixmap) -> None:
        if not isinstance(tag, tuple) or len(tag) < 2:
            return
        kind = tag[0]
        if kind == "card":
            _, url, idx = tag
            card = self._cards_by_url.get(url)
            thumbs = (card or {}).get("list") or []
            if 0 <= idx < len(thumbs) and not pixmap.isNull():
                thumbs[idx].setPixmap(pixmap.scaled(
                    THUMB_SIZE[0], THUMB_SIZE[1],
                    Qt.KeepAspectRatio, Qt.SmoothTransformation))
        elif kind == "detail":
            _, link = tag
            if self._current_link == link:
                self._reader.set_image_pixmap(pixmap)

    # ------------------------------------------------------------------
    def set_mode(self, mode: str) -> None:
        self._reader.set_mode(mode)
