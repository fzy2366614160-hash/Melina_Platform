# -*- coding: utf-8 -*-
"""阅读/听力 首页：分区展示（历史记录 + 小说专区 + 新闻专区 + 专题文章）。

- 历史记录（阅读 / 听力 两套独立维护）在首页显示，可「继续阅读 / 继续听力」。
- 首页不按网站再划分；进入对应 Tab（新闻/小说/专题）才按数据源/分类细分。
- 点击历史项通过 request_open(kind, item) 交由容器路由到对应页打开。
"""
from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Any, Dict, List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtGui import QPixmap
from PySide2.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from reading_engine.common.imageloader import ImageLoader
from reading_engine.novel.library import Library


class ReadingHomePage(QWidget):
    """阅读/听力 首页（分区）。"""

    request_open = Signal(str, dict)   # (kind, item)
    goto_tab = Signal(str)             # ("news" | "novel" | "topic")

    # 历史条目 / 分区左侧图标
    _KIND_ICON = {
        "novel": "📖", "news": "📰", "topic": "📄",
        "read": "📚", "listen": "🎧",
    }
    _NOVEL_COVER_BASE = "https://www.yingyuxiaoshuo.com"

    def __init__(self, ws: Dict[str, Any], library: Optional[Library] = None,
                 get_mode=None, parent=None):
        super().__init__(parent)
        self._ws = ws
        self._library = library
        self._get_mode = get_mode or (lambda: "read")
        self._cover_labels: Dict[str, QLabel] = {}
        self._img_loader = ImageLoader(parent=self)
        self._img_loader.loaded.connect(self._on_image_loaded)
        self._build_ui()
        self.refresh()

    # ── UI 骨架 ──
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(14)

        self._mode_hint = QLabel()
        self._mode_hint.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        root.addWidget(self._mode_hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        body = QWidget()
        body.setObjectName("homeBody")
        body.setStyleSheet("QWidget#homeBody { background:#0b1220; }")
        self._body_lay = QVBoxLayout(body)
        self._body_lay.setContentsMargins(0, 0, 0, 0)
        self._body_lay.setSpacing(22)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        # 历史记录
        hist_zone = self._make_zone("🕘 历史记录")
        self._hist_grid = QGridLayout()
        self._hist_grid.setContentsMargins(0, 0, 0, 0)
        self._hist_grid.setSpacing(14)
        hist_zone.layout().addWidget(_grid_widget(self._hist_grid))
        self._body_lay.addWidget(hist_zone)

        # 小说专区（封面横向排列）：展示「我收藏的小说」
        novel_zone = self._make_zone("📚 我收藏的小说")
        self._novel_lay = QVBoxLayout()
        self._novel_lay.setContentsMargins(0, 0, 0, 0)
        self._novel_lay.setSpacing(10)
        novel_zone.layout().addLayout(self._novel_lay)
        self._body_lay.addWidget(novel_zone)

        # 新闻专区（竖条目：左图右文）
        news_zone = self._make_zone("📰 新闻专区")
        self._news_lay = QVBoxLayout()
        self._news_lay.setContentsMargins(0, 0, 0, 0)
        self._news_lay.setSpacing(10)
        news_zone.layout().addLayout(self._news_lay)
        self._body_lay.addWidget(news_zone)

        # 专题文章
        topic_zone = self._make_zone("📄 专题文章")
        self._topic_lay = QVBoxLayout()
        self._topic_lay.setContentsMargins(0, 0, 0, 0)
        self._topic_lay.setSpacing(10)
        topic_zone.layout().addLayout(self._topic_lay)
        self._body_lay.addWidget(topic_zone)

        self._body_lay.addStretch(1)

    def _make_zone(self, title: str) -> QFrame:
        zone = QFrame()
        zone.setObjectName("homeZone")
        zone.setStyleSheet(
            "QFrame#homeZone { background:#0f172a; border:none;"
            " border-radius:12px; padding:14px; }")
        zl = QVBoxLayout(zone)
        zl.setContentsMargins(0, 0, 0, 0)
        zl.setSpacing(10)
        t = QLabel(title)
        t.setStyleSheet(label_css(FONT_H3, "#f1f5f9", weight=700))
        zl.addWidget(t)
        return zone

    def _add_more_button(self, target_lay: QVBoxLayout, label: str, tab: str) -> None:
        b = QPushButton(label)
        b.setProperty("secondary", True)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False, t=tab: self.goto_tab.emit(t))
        target_lay.addWidget(b)

    # ── 刷新 ──
    def refresh(self) -> None:
        mode = self._get_mode() or "read"
        self._mode_hint.setText(
            "当前模式：阅读" if mode == "read" else "当前模式：听力（任意资料均可借 TTS 变为听力）")
        reading = self._ws.get("reading", {})
        read_hist = reading.get("history_read", []) or []
        listen_hist = reading.get("history_listen", []) or []
        all_hist = read_hist + listen_hist
        self._render_history(read_hist, listen_hist)
        self._render_novels()
        self._render_news()
        self._render_topic(all_hist)

    # ── 历史记录（去掉 HTML 标签，左侧加图标） ──
    def _render_history(self, read_hist, listen_hist) -> None:
        _clear_layout(self._hist_grid)
        col_read = QVBoxLayout()
        col_read.setSpacing(8)
        col_read.addWidget(self._col_title("阅读历史"))
        if not read_hist:
            col_read.addWidget(self._muted("（暂无阅读记录）"))
        for rec in read_hist[:8]:
            col_read.addWidget(self._hist_row(rec))
        col_read.addStretch(1)
        wrap_read = QWidget()
        wrap_read.setLayout(col_read)

        col_listen = QVBoxLayout()
        col_listen.setSpacing(8)
        col_listen.addWidget(self._col_title("听力历史"))
        if not listen_hist:
            col_listen.addWidget(self._muted("（暂无听力记录）"))
        for rec in listen_hist[:8]:
            col_listen.addWidget(self._hist_row(rec))
        col_listen.addStretch(1)
        wrap_listen = QWidget()
        wrap_listen.setLayout(col_listen)

        self._hist_grid.addWidget(wrap_read, 0, 0)
        self._hist_grid.addWidget(wrap_listen, 0, 1)

    def _hist_row(self, rec: Dict[str, Any]) -> QWidget:
        kind = str(rec.get("kind", ""))
        title = str(rec.get("title", "无标题"))
        at = str(rec.get("at", "")).replace("T", " ")[:16]
        icon = self._KIND_ICON.get(kind, "📄")
        # 小说历史附带章节信息（Bug4：章节/光标/封面持久化）
        ch = rec.get("chapter")
        if kind == "novel" and ch not in (None, ""):
            try:
                title = "%s · 第%d章" % (title, int(ch))
            except (TypeError, ValueError):
                title = "%s · %s" % (title, ch)
        return self._clickable_row(
            icon, title, at,
            lambda k=kind, r=rec: self.request_open.emit(k, r))

    # ── 小说专区（封面横向排列） ──
    def _render_novels(self) -> None:
        _clear_layout(self._novel_lay)
        if self._library is None:
            self._novel_lay.addWidget(
                self._muted("（暂无阅读过的小说，进入「小说」Tab 浏览在线书库）"))
            self._add_more_button(self._novel_lay, "进入小说专区 ›", "novel")
            return
        books: List[tuple] = []
        for rec in self._library.list_online_books():
            b = rec.get("book", {}) or {}
            books.append(("online", b.get("book_id"),
                          b.get("title_cn") or b.get("title_en") or b.get("title"),
                          b.get("author"), b.get("cover_url"),
                          rec.get("progress", 0)))
        for rec in self._library.list_local_books():
            books.append(("local", rec.get("book_id"), rec.get("title"),
                          "", None, rec.get("progress", 0)))
        # 只展示「我收藏的小说」
        books = [b for b in books if self._is_fav(b[1])]
        if not books:
            self._novel_lay.addWidget(
                self._muted("（暂无收藏的小说，打开一本小说后点击「☆ 收藏」即可加入此列表）"))
        else:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
            host = QWidget()
            row = QHBoxLayout(host)
            row.setContentsMargins(0, 4, 0, 4)
            row.setSpacing(14)
            for kind, bid, title, author, cover, prog in books:
                row.addWidget(self._novel_book_card(kind, bid, title, author, cover, prog))
            row.addStretch(1)
            scroll.setWidget(host)
            self._novel_lay.addWidget(scroll, 1)
        self._add_more_button(self._novel_lay, "进入小说专区 ›", "novel")

    # ── 小说收藏 ──
    def _fav_ids(self) -> set:
        return set(str(x) for x in (self._ws.get("reading", {}).get("novel_favs") or []))

    def _is_fav(self, bid: str) -> bool:
        return str(bid) in self._fav_ids()

    def toggle_novel_fav(self, bid: str) -> None:
        rd = self._ws.setdefault("reading", {})
        favs = self._fav_ids()
        if str(bid) in favs:
            favs.discard(str(bid))
        else:
            favs.add(str(bid))
        rd["novel_favs"] = list(favs)

    def _novel_book_card(self, kind, book_id, title, author, cover_url, progress) -> QFrame:
        card = QFrame()
        card.setFixedWidth(124)
        card.setCursor(Qt.PointingHandCursor)
        card.setStyleSheet(
            "QFrame { background:#0b1220; border:1px solid #1f2937; border-radius:10px; }"
            "QFrame:hover { border-color:#3b82f6; }")
        v = QVBoxLayout(card)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(6)

        cover = QLabel()
        cover.setFixedSize(112, 150)
        cover.setStyleSheet("background:#1e293b; border-radius:6px;")
        cover.setAlignment(Qt.AlignCenter)
        v.addWidget(cover)

        title_l = QLabel(title or "未命名")
        title_l.setWordWrap(True)
        title_l.setFixedHeight(36)
        title_l.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
        v.addWidget(title_l)

        prog_l = QLabel(f"第 {progress + 1} 章" if kind == "online"
                        else f"进度 {progress + 1}")
        prog_l.setStyleSheet(label_css(FONT_XS, "#64748b"))
        v.addWidget(prog_l)

        card.mousePressEvent = lambda e, bid=book_id, t=title: self.request_open.emit(
            "novel", {"ref_id": bid, "kind": "novel", "title": t})

        if cover_url:
            try:
                from app.apps.english_learning.widgets.reading_novel import abs_cover_url as _abs_cover_url
                url = _abs_cover_url(cover_url)
            except Exception:
                url = self._abs_cover(cover_url)
            self._cover_labels[book_id] = cover
            self._img_loader.load(url, ("home_novel", book_id))
        else:
            cover.setText("无封面")
            cover.setStyleSheet(
                "background:#1e293b; border-radius:6px; color:#64748b; font-size:" + str(FONT_XS) + "px;")
        return card

    def _abs_cover(self, url: str) -> str:
        if not url:
            return ""
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("/"):
            return self._NOVEL_COVER_BASE + url
        return url

    # ── 新闻专区（竖条目：左图右文，点击跳转新闻 Tab） ──
    def _render_news(self) -> None:
        _clear_layout(self._news_lay)
        sources = [s for s in self._ws.get("reading", {}).get("news_sources", [])
                   if isinstance(s, dict) and s.get("enabled", True) and s.get("url")]
        if not sources:
            self._news_lay.addWidget(self._muted("（暂无新闻源，进入「新闻」Tab 浏览）"))
        else:
            for s in sources:
                self._news_lay.addWidget(self._clickable_row(
                    "📰", s.get("name", "新闻源"), s.get("category", "新闻"),
                    lambda t="news": self.goto_tab.emit(t)))
        self._add_more_button(self._news_lay, "进入新闻专区 ›", "news")

    # ── 专题文章 ──
    def _render_topic(self, hist) -> None:
        _clear_layout(self._topic_lay)
        topic_items = [h for h in hist if str(h.get("kind")) == "topic"][:5]
        if not topic_items:
            self._topic_lay.addWidget(
                self._muted("（暂无专题文章记录，进入「专题文章」Tab 检索）"))
        else:
            for h in topic_items:
                self._topic_lay.addWidget(self._clickable_row(
                    "📄", h.get("title", "无标题"), "",
                    lambda r=h: self.request_open.emit("topic", r)))
        self._add_more_button(self._topic_lay, "进入专题文章 ›", "topic")

    # ── 通用小组件 ──
    def _clickable_row(self, icon: str, title: str, sub: str, on_click) -> QFrame:
        """带左侧图标的整行可点击条目：左=图标，右=标题(+副标题)。"""
        row = QFrame()
        row.setCursor(Qt.PointingHandCursor)
        row.setStyleSheet(
            "QFrame { background:#0b1220; color:#e2e8f0; border:none;"
            " border-radius:8px; }"
            "QFrame:hover { background:#111c30; }")
        h = QHBoxLayout(row)
        h.setContentsMargins(10, 10, 10, 10)
        h.setSpacing(10)
        ic = QLabel(icon)
        ic.setStyleSheet("font-size:" + str(FONT_H3) + "px;")
        h.addWidget(ic)
        v = QVBoxLayout()
        v.setSpacing(2)
        t = QLabel(title or "无标题")
        t.setWordWrap(True)
        t.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        v.addWidget(t)
        if sub:
            s = QLabel(sub)
            s.setStyleSheet(label_css(FONT_XS, "#64748b"))
            v.addWidget(s)
        h.addLayout(v, 1)
        row.mousePressEvent = lambda e: on_click()
        return row

    def _col_title(self, text: str) -> QLabel:
        t = QLabel(text)
        t.setStyleSheet(label_css(FONT_BODY, "#93c5fd", weight=700))
        return t

    def _muted(self, text: str) -> QLabel:
        l = QLabel(text)
        l.setStyleSheet(label_css(FONT_BODY, "#64748b", extra="padding:2px 4px"))
        return l

    # ── 封面图片加载回调 ──
    def _on_image_loaded(self, tag, pixmap: QPixmap) -> None:
        if not isinstance(tag, tuple) or len(tag) != 2:
            return
        if tag[0] == "home_novel":
            lbl = self._cover_labels.get(tag[1])
            if lbl is not None and not pixmap.isNull():
                lbl.setPixmap(pixmap.scaled(
                    112, 150, Qt.KeepAspectRatio, Qt.SmoothTransformation))


def _clear_layout(lay) -> None:
    """清空布局内的所有子控件（横向/纵向布局）。"""
    while lay.count():
        it = lay.takeAt(0)
        w = it.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()


def _grid_widget(inner: QGridLayout) -> QWidget:
    w = QWidget()
    w.setLayout(inner)
    return w


def load_novel_list(ws=None):
    """每日计划可选的小说 = 我的书架（在线追书 + 本地导入），不是收藏标记。"""
    del ws
    out = []
    try:
        from reading_engine.novel.library import Library
        lib = Library()
        for rec in lib.list_online_books():
            b = rec.get("book", {}) or {}
            bid = b.get("book_id")
            if not bid:
                continue
            title = b.get("title_cn") or b.get("title_en") or b.get("title") or bid
            out.append({"book_id": str(bid), "title": str(title), "kind": "online"})
        for rec in lib.list_local_books():
            bid = rec.get("book_id")
            if not bid:
                continue
            out.append({"book_id": str(bid), "title": str(rec.get("title") or bid), "kind": "local"})
    except Exception:
        pass
    return out
