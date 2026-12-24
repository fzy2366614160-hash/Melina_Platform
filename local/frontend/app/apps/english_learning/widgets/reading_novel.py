# -*- coding: utf-8 -*-
"""小说专区：对齐 demo 的 English_Component/reading_engine/novel/app.py。

与 demo 一致的三块能力（**无需手动导入即可看小说**）：
  - 在线书库：进入「小说」Tab 即抓取主页书库，支持关键词搜索、封面展示；
  - 我的书架：追书（加入/移出书架）并记录阅读进度，可继续阅读；
  - 本地导入：导入 txt -> 剔除前言/目录 -> 章节分隔 -> 生成导航目录。

章节正文（在线）带中文逐句翻译，复用本应用统一的 SegmentedReader（含 TTS/划词/翻译）。

后台网络/图片均在 Worker / ImageLoader 中执行，且 Worker 引用被显式持有，
避免线程在运行中因失去 Python 引用被 GC 销毁而崩溃（0xC0000409）。
"""
from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from PySide2.QtCore import QSize, Qt, QTimer, Signal
from PySide2.QtGui import QIcon, QPixmap
from PySide2.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMenu, QMessageBox, QProgressBar, QPushButton, QSizePolicy,
    QSplitter, QStackedWidget, QTabWidget, QVBoxLayout, QWidget,
)

# 复用 demo 的爬虫 / 书架 / 本地处理器 / 图片加载 / 线程封装
from reading_engine.novel.scraper import YingYuXiaoshuoScraper
from reading_engine.novel.models import BookInfo, ChapterContent, ChapterInfo
from reading_engine.novel.library import Library
from reading_engine.novel.text_processor import LocalTextProcessor
from reading_engine.common.imageloader import ImageLoader
from reading_engine.common.worker import Worker

from app.apps.english_learning import model as elm
from app.apps.english_learning.widgets.reader_widget import ReadRow, SegmentedReader
from app.common.widgets.left_panel_guard import (
    configure_protected_left_splitter,
    reapply_splitter_left_width,
)


COVER_ICON_SIZE = (72, 96)


class _ElideList(QListWidget):
    """目录/书单：超出列宽省略，不出现横向滚动条，也不按最长标题撑开父级。"""

    def __init__(self, parent=None, *, pref_w: int = 280, min_w: int = 0) -> None:
        super().__init__(parent)
        self._pref_w = pref_w
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.ElideRight)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        if min_w > 0:
            self.setMinimumWidth(min_w)

    def sizeHint(self) -> QSize:  # type: ignore[override]
        sh = super().sizeHint()
        return QSize(self._pref_w, max(120, sh.height()))

    def minimumSizeHint(self) -> QSize:  # type: ignore[override]
        floor = self.minimumWidth() if self.minimumWidth() > 0 else 160
        return QSize(min(self._pref_w, floor), 80)


def _toc_item(text: str, data) -> QListWidgetItem:
    item = QListWidgetItem(text)
    item.setData(Qt.UserRole, data)
    item.setToolTip(text)
    return item
DETAIL_COVER_HEIGHT = 190


def abs_cover_url(url: str) -> str:
    """封面链接补齐为绝对 URL（相对路径以本站为前缀）"""
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        return YingYuXiaoshuoScraper.BASE_URL + url
    return url


def esc(s: str) -> str:
    return (str(s or "")
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


# ======================================================================
# 书籍详情页（内嵌于小说路由栈，非弹窗）：封面 + 简介 + 章节选择
# ======================================================================
class BookDetailPage(QWidget):
    """点开一本书展示的路由页：封面、简介与章节选择。

    由 NovelPage 在用户点击某本书时切换到本页（路由切换，不弹窗）；
    双击章节或点「阅读选中章节」→ chapter_selected(int)，由 NovelPage 加载阅读器。
    """

    chapter_selected = Signal(int)        # 用户选定的章节号，开始阅读
    back_requested = Signal()             # 返回书库
    shelf_changed = Signal()              # 收藏改变了书架

    def __init__(self, scraper: YingYuXiaoshuoScraper, img_loader: ImageLoader,
                 parent: QWidget | None = None,
                 workers: Optional[Set[Worker]] = None,
                 ws: Optional[Dict[str, Any]] = None,
                 library=None,
                 on_save=None):
        super().__init__(parent)
        self._scraper = scraper
        self._img_loader = img_loader
        self._book: Optional[BookInfo] = None
        self._chapters: list[ChapterInfo] = []
        self._start_chapter = 0
        self._ws = ws or {}
        self._library = library
        self._on_save = on_save
        # 持有后台线程引用，防止 QThread 在运行中 GC 崩溃
        self._workers: Set[Worker] = workers if workers is not None else set()
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)

        bar = QHBoxLayout()
        back = QPushButton("← 返回书库")
        back.setProperty("secondary", True)
        back.clicked.connect(lambda: self.back_requested.emit())
        bar.addWidget(back)
        self._fav_btn = QPushButton("☆ 收藏")
        self._fav_btn.setProperty("secondary", True)
        self._fav_btn.clicked.connect(self._on_fav)
        bar.addWidget(self._fav_btn)
        bar.addStretch(1)
        layout.addLayout(bar)

        top = QHBoxLayout()
        self.cover_label = QLabel()
        self.cover_label.setFixedWidth(140)
        self.cover_label.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        self.cover_label.setStyleSheet(
            "background:#e9edf2; border:1px solid #dfe4ea; border-radius:6px;")
        self.cover_label.setMinimumHeight(DETAIL_COVER_HEIGHT)
        top.addWidget(self.cover_label, 0, Qt.AlignTop)

        right = QVBoxLayout()
        self.header = QLabel("")
        self.header.setWordWrap(True)
        right.addWidget(self.header)
        self.intro_label = QLabel()
        self.intro_label.setWordWrap(True)
        self.intro_label.setStyleSheet("color:#444;")
        right.addWidget(self.intro_label, 1)
        top.addLayout(right, 1)
        layout.addLayout(top)

        row = QHBoxLayout()
        row.addWidget(QLabel("章节选择（双击章节开始阅读）："))
        self.count_label = QLabel("加载中...")
        row.addStretch(1)
        row.addWidget(self.count_label)
        layout.addLayout(row)

        self.chapter_list = _ElideList(pref_w=360)
        self.chapter_list.itemDoubleClicked.connect(self._on_chapter_double_clicked)
        layout.addWidget(self.chapter_list, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        read_btn = QPushButton("阅读选中章节")
        read_btn.clicked.connect(self._read_selected)
        back_btn = QPushButton("返回书库")
        back_btn.setProperty("secondary", True)
        back_btn.clicked.connect(lambda: self.back_requested.emit())
        btns.addWidget(read_btn)
        btns.addWidget(back_btn)
        layout.addLayout(btns)

    def set_book(self, book: BookInfo, start_chapter: int = 0) -> None:
        self._book = book
        self._start_chapter = start_chapter
        if self._is_fav(book.book_id) and self._library is not None:
            self._library.add_online_book(book)
            self.shelf_changed.emit()
        self._refresh_fav()
        self.header.setStyleSheet(label_css(FONT_H3, "#1f2937", weight=800))
        self.header.setText(
            f"<b>{esc(book.display_name)}</b><br>"
            f"<span style='color:#7f8c8d'>作者：{esc(book.author)}　"
            f"类型：{esc(book.category) or '-'}　"
            f"难度：{esc(book.difficulty) or '-'}</span>")
        self.intro_label.setText(book.intro or "（暂无简介）")
        self._load_cover()
        self._load_chapters()

    # ── 收藏 ──
    def _fav_ids(self) -> set:
        return set(str(x) for x in (self._ws.get("reading", {}).get("novel_favs") or []))

    def _is_fav(self, bid: str) -> bool:
        return str(bid) in self._fav_ids()

    def _refresh_fav(self) -> None:
        fav = self._book is not None and self._is_fav(self._book.book_id)
        self._fav_btn.setText("★ 已收藏" if fav else "☆ 收藏")
        self._fav_btn.setProperty("fav", fav)

    def _on_fav(self) -> None:
        if self._book is None:
            return
        rd = self._ws.setdefault("reading", {})
        favs = self._fav_ids()
        bid = str(self._book.book_id)
        if bid in favs:
            favs.discard(bid)
            self._remove_from_library(bid)
        else:
            favs.add(bid)
            if self._library is not None:
                self._library.add_online_book(self._book)
        rd["novel_favs"] = list(favs)
        if callable(self._on_save):
            self._on_save()
        self._refresh_fav()
        self.shelf_changed.emit()

    def _remove_from_library(self, book_id: str) -> None:
        lib = self._library
        if lib is None:
            return
        key = str(book_id or "")
        books = getattr(lib, "_data", {}).get("online_books") or []
        kept = [
            row for row in books
            if str((row.get("book") or {}).get("book_id") or "") != key
        ]
        if len(kept) != len(books):
            lib._data["online_books"] = kept
            lib._save()

    def _load_cover(self) -> None:
        url = abs_cover_url(self._book.cover_url) if self._book and self._book.cover_url else ""
        if not url:
            self.cover_label.setText("无封面")
            return
        tag = ("detail_cover", id(self), url)
        # 复用页面时先解绑旧的连接，避免重复连接累积
        try:
            self._img_loader.loaded.disconnect(self._on_cover_loaded)
        except RuntimeError:
            pass
        self._img_loader.loaded.connect(self._on_cover_loaded)
        self._img_loader.load(url, tag)

    def _on_cover_loaded(self, tag, pixmap: QPixmap) -> None:
        if not isinstance(tag, tuple) or len(tag) != 3:
            return
        if tag[0] == "detail_cover" and tag[1] == id(self):
            self.cover_label.setPixmap(pixmap.scaledToHeight(
                DETAIL_COVER_HEIGHT, Qt.SmoothTransformation))

    def _load_chapters(self) -> None:
        if self._book is None:
            return
        self.count_label.setText("章节加载中...")
        self.chapter_list.clear()
        worker = Worker(self._scraper.get_chapter_list, self._book.book_id)
        worker.finished_ok.connect(self._on_chapters_loaded)
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda _=None, w=worker: self._workers.discard(w))
        self._workers.add(worker)
        worker.start()

    def _on_chapters_loaded(self, result: tuple) -> None:
        book, chapters = result
        if self._book is None:
            return
        if book.title_cn:
            self._book.title_cn = book.title_cn
        if book.title_en:
            self._book.title_en = book.title_en
        if book.author and book.author != "未知作者":
            self._book.author = book.author
        if book.cover_url:
            self._book.cover_url = book.cover_url
        self._chapters = chapters
        self.count_label.setText(f"共 {len(chapters)} 章")
        self.chapter_list.clear()
        for ch in chapters:
            self.chapter_list.addItem(_toc_item(f"[{ch.index}] {ch.title}", ch.index))
        # 定位到上次阅读进度
        if 0 <= self._start_chapter < self.chapter_list.count():
            self.chapter_list.setCurrentRow(self._start_chapter)

    def _on_error(self, err: str) -> None:
        self.count_label.setText("章节加载失败")
        QMessageBox.warning(self, "加载失败", f"无法获取章节列表：\n{err.splitlines()[-1]}")

    def _on_chapter_double_clicked(self, item: QListWidgetItem) -> None:
        self.chapter_selected.emit(item.data(Qt.UserRole))

    def _read_selected(self) -> None:
        if self._book is None:
            return
        item = self.chapter_list.currentItem()
        if item is None:
            QMessageBox.information(self, "提示", "请先选择一个章节")
            return
        self.chapter_selected.emit(item.data(Qt.UserRole))


# ======================================================================
# 小说专区主页
# ======================================================================
class NovelPage(QWidget):
    """小说专区：在线书库 + 我的书架 + 本地导入，复用统一阅读器。"""

    def __init__(self, ws: Dict[str, Any], on_save=None, get_mode=None, library=None, parent=None):
        super().__init__(parent)
        self._ws = ws
        self._on_save = on_save
        self._get_mode = get_mode or (lambda: "read")

        self._scraper = YingYuXiaoshuoScraper()
        self._library = library if library is not None else Library()  # 追书 + 本地导入 持久化（JSON）
        self._processor = LocalTextProcessor()
        self._img_loader = ImageLoader(parent=self)
        self._img_loader.loaded.connect(self._on_image_loaded)
        # 持有后台抓取线程引用，避免线程在运行中因无引用被 GC 销毁而崩溃（0xC0000409）
        self._workers: Set[Worker] = set()

        # 当前阅读状态
        self._cur_online_book: Optional[BookInfo] = None
        self._cur_online_chapters: list[ChapterInfo] = []
        self._cur_online_content: Optional[ChapterContent] = None
        self._cur_local_book: Optional[Dict[str, Any]] = None

        self._build_ui()
        # 不在 __init__ 调用 refresh()：容器在「小说」tab 真正被选中时才加载，
        # 避免打开英语程序（停在首页）时同步发起网络请求。

    # ------------------------------------------------------------------
    # UI 搭建
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        self._status = QLabel("就绪")
        self._status.setWordWrap(False)
        self._status.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._status.setFixedHeight(int(FONT_XS * 1.6))
        self._status.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        root.addWidget(self._status)

        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)

        # ---- 浏览区：在线书库 / 我的书架 / 本地导入 ----
        self._browse = QTabWidget()
        self._browse.setTabPosition(QTabWidget.North)
        self._browse.currentChanged.connect(self._on_browse_tab_changed)

        # Tab1 在线书库
        online_tab = QWidget()
        ov = QVBoxLayout(online_tab)
        ov.setContentsMargins(0, 6, 0, 0)
        search_row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("输入书名搜索，如：小王子")
        self.search_edit.returnPressed.connect(self._do_search)
        search_btn = QPushButton("搜索")
        search_btn.clicked.connect(self._do_search)
        home_btn = QPushButton("主页书库")
        home_btn.setProperty("secondary", True)
        home_btn.clicked.connect(self._load_homepage)
        search_row.addWidget(self.search_edit, 1)
        search_row.addWidget(search_btn)
        search_row.addWidget(home_btn)
        ov.addLayout(search_row)

        self.online_book_list = _ElideList(pref_w=420)
        self.online_book_list.setIconSize(self._cover_qsize())
        self.online_book_list.itemDoubleClicked.connect(self._open_book_detail)
        ov.addWidget(self.online_book_list, 1)

        online_btns = QHBoxLayout()
        open_btn = QPushButton("查看章节")
        open_btn.clicked.connect(self._open_book_detail)
        follow_btn = QPushButton("加入书架")
        follow_btn.setProperty("secondary", True)
        follow_btn.clicked.connect(self._follow_selected_book)
        online_btns.addStretch(1)
        online_btns.addWidget(open_btn)
        online_btns.addWidget(follow_btn)
        ov.addLayout(online_btns)
        self._browse.addTab(online_tab, "在线书库")

        # Tab2 我的书架
        shelf_tab = QWidget()
        sv = QVBoxLayout(shelf_tab)
        sv.setContentsMargins(0, 6, 0, 0)
        self.shelf_list = _ElideList(pref_w=420)
        self.shelf_list.setIconSize(self._cover_qsize())
        self.shelf_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.shelf_list.customContextMenuRequested.connect(self._on_shelf_menu)
        self.shelf_list.itemDoubleClicked.connect(self._open_shelf_book)
        sv.addWidget(self.shelf_list, 1)
        shelf_btns = QHBoxLayout()
        continue_btn = QPushButton("继续阅读")
        continue_btn.clicked.connect(self._continue_reading)
        detail_btn = QPushButton("章节概览")
        detail_btn.setProperty("secondary", True)
        detail_btn.clicked.connect(self._open_shelf_book)
        unfollow_btn = QPushButton("移出书架")
        unfollow_btn.setProperty("danger", True)
        unfollow_btn.clicked.connect(self._unfollow_selected_book)
        shelf_btns.addWidget(continue_btn)
        shelf_btns.addWidget(detail_btn)
        shelf_btns.addStretch(1)
        shelf_btns.addWidget(unfollow_btn)
        sv.addLayout(shelf_btns)
        self._browse.addTab(shelf_tab, "我的书架")

        # Tab3 本地导入
        local_tab = QWidget()
        lv = QVBoxLayout(local_tab)
        lv.setContentsMargins(0, 6, 0, 0)
        import_row = QHBoxLayout()
        import_btn = QPushButton("导入 txt 文件...")
        import_btn.clicked.connect(self._import_local_book)
        import_row.addWidget(import_btn)
        import_row.addStretch(1)
        lv.addLayout(import_row)
        self.local_list = _ElideList(pref_w=420)
        self.local_list.itemDoubleClicked.connect(self._open_local_book)
        lv.addWidget(self.local_list, 1)
        local_btns = QHBoxLayout()
        read_local_btn = QPushButton("阅读")
        read_local_btn.clicked.connect(self._open_local_book)
        del_local_btn = QPushButton("删除")
        del_local_btn.setProperty("danger", True)
        del_local_btn.clicked.connect(self._remove_local_book)
        local_btns.addWidget(read_local_btn)
        local_btns.addStretch(1)
        local_btns.addWidget(del_local_btn)
        lv.addLayout(local_btns)
        self._browse.addTab(local_tab, "本地导入")

        self._stack.addWidget(self._browse)

        # ---- 阅读区 ----
        reader_widget = QWidget()
        rp = QVBoxLayout(reader_widget)
        rp.setContentsMargins(0, 0, 0, 0)
        rp.setSpacing(0)
        self._reader_head = QWidget()
        reader_top = QHBoxLayout(self._reader_head)
        reader_top.setContentsMargins(0, 0, 0, 0)
        back_btn = QPushButton("← 返回书库")
        back_btn.setProperty("secondary", True)
        back_btn.clicked.connect(self._back_to_browse)
        self.reader_title = QLabel("阅读")
        self.reader_title.setWordWrap(False)
        self.reader_title.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.reader_title.setFixedHeight(int(FONT_BODY * 1.6))
        self.reader_title.setStyleSheet(label_css(FONT_BODY, "#e2e8f0", weight=700))
        tip = QLabel("悬浮段落可看翻译 · 划词可查词")
        tip.setWordWrap(False)
        tip.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        tip.setFixedHeight(int(FONT_XS * 1.6))
        tip.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        reader_top.addWidget(back_btn)
        reader_top.addWidget(self.reader_title, 1)
        reader_top.addWidget(tip)

        self.progress_bar = QProgressBar()
        self.progress_bar.setMinimumWidth(72)
        self.progress_bar.setMaximumWidth(160)
        self.progress_bar.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.progress_bar.setFormat("进度 %v/%m")
        reader_top.addWidget(self.progress_bar)
        rp.addWidget(self._reader_head)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setObjectName("novelReaderSplit")
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(8)
        splitter.setStyleSheet(
            "QSplitter#novelReaderSplit::handle { background:#334155; margin:4px 0; }"
        )
        self.reader_chapter_list = _ElideList(pref_w=300, min_w=220)
        self.reader_chapter_list.currentRowChanged.connect(self._on_reader_chapter_selected)
        splitter.addWidget(self.reader_chapter_list)
        self.reader = SegmentedReader(parent=self)
        self.reader.setMinimumWidth(160)
        self.reader.set_fill_handler(self._on_reader_fill)
        splitter.addWidget(self.reader)
        configure_protected_left_splitter(splitter, left_index=0)
        splitter.splitterMoved.connect(self._on_reader_split_moved)
        self._reader_split = splitter
        self._toc_w = 300
        self._reader_split_ready = False
        self._toc_narrow = False
        rp.addWidget(splitter, 1)

        nav_row = QHBoxLayout()
        self.prev_btn = QPushButton("← 上一章")
        self.prev_btn.setProperty("secondary", True)
        self.prev_btn.clicked.connect(lambda _=False: self._step_chapter(-1))
        self.next_btn = QPushButton("下一章 →")
        self.next_btn.setProperty("secondary", True)
        self.next_btn.clicked.connect(lambda _=False: self._step_chapter(1))
        nav_row.addWidget(self.prev_btn)
        nav_row.addStretch(1)
        nav_row.addWidget(self.next_btn)
        rp.addLayout(nav_row)

        self._stack.addWidget(reader_widget)

        # ---- 书籍详情页（点击书籍后的路由页，非弹窗）----
        self._book_detail_page = BookDetailPage(
            self._scraper, self._img_loader,
            self, workers=self._workers, ws=self._ws,
            library=self._library, on_save=self._on_save,
        )
        self._book_detail_page.chapter_selected.connect(self._on_detail_chapter_selected)
        self._book_detail_page.back_requested.connect(self._back_to_browse)
        self._book_detail_page.shelf_changed.connect(self._refresh_shelf)
        self._stack.addWidget(self._book_detail_page)

    @staticmethod
    def _cover_qsize():
        from PySide2.QtCore import QSize
        return QSize(*COVER_ICON_SIZE)

    def _set_status(self, text: str) -> None:
        self._status.setText(text)

    # ------------------------------------------------------------------
    # 进入 Tab / 刷新
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        # 在线书库仅在首次（列表为空）时抓主页，避免每次切 Tab 都重抓
        if self.online_book_list.count() == 0:
            self._load_homepage()
        self._refresh_shelf()
        self._refresh_local_list()

    def _on_browse_tab_changed(self, index: int) -> None:
        # 切到书架 / 本地导入 时刷新对应列表（本地操作，开销小）
        if index == 1:
            self._refresh_shelf()
        elif index == 2:
            self._refresh_local_list()

    # ------------------------------------------------------------------
    # 封面图加载
    # ------------------------------------------------------------------
    def _request_cover(self, book: BookInfo, kind: str, key: str) -> None:
        """kind: 'list'（在线书库）/ 'shelf'（书架）；key: book_id"""
        if not book.cover_url:
            return
        self._img_loader.load(abs_cover_url(book.cover_url), (kind, key))

    def _make_cover_icon(self, pixmap: QPixmap) -> QIcon:
        scaled = pixmap.scaled(
            COVER_ICON_SIZE[0], COVER_ICON_SIZE[1],
            Qt.KeepAspectRatio, Qt.SmoothTransformation)
        return QIcon(scaled)

    def _on_image_loaded(self, tag, pixmap: QPixmap) -> None:
        if not isinstance(tag, tuple) or len(tag) != 2:
            return
        kind, key = tag
        if kind == "list":
            target = self.online_book_list
        elif kind == "shelf":
            target = self.shelf_list
        else:
            return
        for row in range(target.count()):
            item = target.item(row)
            data = item.data(Qt.UserRole)
            book_id = data.book_id if isinstance(data, BookInfo) else data
            if book_id == key:
                item.setIcon(self._make_cover_icon(pixmap))
                return

    # ------------------------------------------------------------------
    # 在线书库：主页 / 搜索
    # ------------------------------------------------------------------
    def _load_homepage(self) -> None:
        self._set_status("正在加载主页书库...")
        self.online_book_list.clear()
        self.online_book_list.addItem("（加载中…）")
        worker = Worker(self._scraper.get_homepage_books)
        worker.finished_ok.connect(self._on_books_loaded)
        worker.failed.connect(self._on_load_failed)
        worker.finished.connect(lambda _=None, w=worker: self._workers.discard(w))
        self._workers.add(worker)
        worker.start()

    def _do_search(self) -> None:
        keyword = self.search_edit.text().strip()
        if not keyword:
            self._load_homepage()
            return
        self._set_status(f"正在搜索：{keyword} ...")
        self.online_book_list.clear()
        self.online_book_list.addItem("（加载中…）")
        worker = Worker(self._scraper.search_books, keyword)
        worker.finished_ok.connect(self._on_books_loaded)
        worker.failed.connect(self._on_load_failed)
        worker.finished.connect(lambda _=None, w=worker: self._workers.discard(w))
        self._workers.add(worker)
        worker.start()

    def _put_favorites_on_shelf(self, books: list) -> None:
        """以前只点了收藏、没进书架的书，在书库列表里出现时补进书架。"""
        favs = set(str(x) for x in (self._ws.get("reading", {}).get("novel_favs") or []))
        if not favs:
            return
        added = False
        for book in books:
            if str(getattr(book, "book_id", "") or "") in favs and self._library.add_online_book(book):
                added = True
        if added:
            self._refresh_shelf()

    def _on_books_loaded(self, books: list) -> None:
        self._set_status(f"共 {len(books)} 本书")
        self.online_book_list.clear()
        for book in books:
            item = QListWidgetItem(
                f"{book.display_name}\n"
                f"作者：{book.author}　类型：{book.category or '-'}　难度：{book.difficulty or '-'}\n"
                f"{(book.intro or '')[:80]}..."
            )
            item.setData(Qt.UserRole, book)
            self.online_book_list.addItem(item)
            self._request_cover(book, "list", book.book_id)
        self._put_favorites_on_shelf(books)

    def _on_load_failed(self, err: str) -> None:
        self._set_status(f"加载失败：{err.splitlines()[-1] if err else '未知错误'}")
        if self.online_book_list.count() <= 1:
            self.online_book_list.clear()
        self.online_book_list.addItem(
            f"⚠ 加载失败：{err.splitlines()[-1] if err else '未知错误'}\n"
            f"（检查网络；可点「主页书库」重试）")

    # ------------------------------------------------------------------
    # 书籍详情 / 追书
    # ------------------------------------------------------------------
    def _selected_book(self) -> Optional[BookInfo]:
        item = self.online_book_list.currentItem()
        if item is None:
            return None
        return item.data(Qt.UserRole)

    def _open_book_detail(self) -> None:
        book = self._selected_book()
        if book is None:
            QMessageBox.information(self, "提示", "请先选择一本书")
            return
        self._show_book_detail_page(book, start_chapter=0)

    def _show_book_detail_page(self, book: BookInfo, start_chapter: int) -> None:
        self._book_detail_page.set_book(book, start_chapter)
        self._stack.setCurrentWidget(self._book_detail_page)

    def _on_detail_chapter_selected(self, chapter_index: int) -> None:
        book = self._book_detail_page._book
        if book is None:
            return
        self._start_online_reading(book, chapter_index)

    def _follow_selected_book(self) -> None:
        book = self._selected_book()
        if book is None:
            QMessageBox.information(self, "提示", "请先选择一本书")
            return
        if self._library.add_online_book(book):
            self._set_status(f"已加入书架：{book.title_cn}")
            self._refresh_shelf()
        else:
            QMessageBox.information(self, "提示", "这本书已经在书架里了")

    def _on_shelf_menu(self, pos) -> None:
        item = self.shelf_list.itemAt(pos)
        if item is None:
            return
        self.shelf_list.setCurrentItem(item)
        menu = QMenu(self.shelf_list)
        remove = menu.addAction("移出书架")
        chosen = menu.exec_(self.shelf_list.mapToGlobal(pos))
        if chosen is remove:
            self._unfollow_selected_book()

    def _unfollow_selected_book(self) -> None:
        item = self.shelf_list.currentItem()
        if item is None:
            return
        book_id = str(item.data(Qt.UserRole) or "")
        self._book_detail_page._remove_from_library(book_id)
        rd = self._ws.setdefault("reading", {})
        rd["novel_favs"] = [str(x) for x in (rd.get("novel_favs") or []) if str(x) != book_id]
        if callable(self._on_save):
            self._on_save()
        if self._book_detail_page._book is not None and str(self._book_detail_page._book.book_id) == book_id:
            self._book_detail_page._refresh_fav()
        self._refresh_shelf()

    # ------------------------------------------------------------------
    # 书架
    # ------------------------------------------------------------------
    def _refresh_shelf(self) -> None:
        reload = getattr(self._library, "_load", None)
        if callable(reload):
            reload()
        self.shelf_list.clear()
        for item_data in self._library.list_online_books():
            book = BookInfo.from_dict(item_data["book"])
            progress = item_data.get("progress", 0)
            item = QListWidgetItem(
                f"{book.display_name}\n作者：{book.author}　阅读进度：第 {progress + 1} 章"
            )
            item.setData(Qt.UserRole, book.book_id)
            item.setData(Qt.UserRole + 1, book)
            self.shelf_list.addItem(item)
            self._request_cover(book, "shelf", book.book_id)

    def _shelf_selected(self) -> Optional[tuple]:
        item = self.shelf_list.currentItem()
        if item is None:
            return None
        book = item.data(Qt.UserRole + 1)
        record = self._library.get_online_book(book.book_id)
        progress = record.get("progress", 0) if record else 0
        return book, progress

    def _open_shelf_book(self) -> None:
        sel = self._shelf_selected()
        if sel is None:
            return
        book, progress = sel
        self._show_book_detail_page(book, start_chapter=progress)

    def _continue_reading(self) -> None:
        sel = self._shelf_selected()
        if sel is None:
            QMessageBox.information(self, "提示", "请先在书架选择一本书")
            return
        book, progress = sel
        self._start_online_reading(book, progress)

    # ------------------------------------------------------------------
    # 在线阅读
    # ------------------------------------------------------------------
    def _show_reader_page(self) -> None:
        self._status.hide()
        self._stack.setCurrentIndex(1)
        QTimer.singleShot(0, self._sync_reader_toc)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._sync_reader_toc()

    def _on_reader_fill(self, on: bool) -> None:
        head = getattr(self, "_reader_head", None)
        if head is not None:
            head.setVisible(not on)
        self._sync_reader_toc()

    def _sync_reader_toc(self) -> None:
        """窗口变窄时收起左侧目录，正文占满这一页。点过全屏时也收起。"""
        listing = getattr(self, "reader_chapter_list", None)
        split = getattr(self, "_reader_split", None)
        if listing is None or split is None:
            return
        filled = bool(getattr(self.reader, "_fill_btn", None) and self.reader._fill_btn.isChecked())
        hide = filled or self.width() < 1080
        if hide == self._toc_narrow and listing.isVisible() == (not hide):
            return
        self._toc_narrow = hide
        listing.setVisible(not hide)
        if hide:
            listing.setMinimumWidth(0)
            split.setSizes([0, max(1, split.width())])
            return
        listing.setMinimumWidth(220)
        self._reader_split_ready = False
        self._apply_reader_split()

    def _apply_reader_split(self) -> None:
        split = getattr(self, "_reader_split", None)
        if split is None or split.width() < 80 or self._reader_split_ready or self._toc_narrow:
            return
        self._reader_split_ready = True
        reapply_splitter_left_width(split, int(self._toc_w), min_content=180)

    def _on_reader_split_moved(self, *_args) -> None:
        sizes = self._reader_split.sizes()
        if sizes and sizes[0] >= 180:
            self._toc_w = int(sizes[0])

    def _start_online_reading(self, book: BookInfo, chapter_index: int) -> None:
        self._cur_online_book = book
        self._cur_local_book = None
        self._cur_online_content = None
        self.reader_title.setText(f"<b>{esc(book.display_name)}</b>")
        self._set_status("正在加载章节列表...")
        worker = Worker(self._scraper.get_chapter_list, book.book_id)
        worker.finished_ok.connect(
            lambda result, idx=chapter_index: self._on_reader_chapters_loaded(result, idx))
        worker.failed.connect(self._on_load_failed)
        worker.finished.connect(lambda _=None, w=worker: self._workers.discard(w))
        self._workers.add(worker)
        worker.start()

    def _on_reader_chapters_loaded(self, result: tuple, chapter_index: int) -> None:
        _book, chapters = result
        self._cur_online_book = _book
        self._cur_online_chapters = chapters
        self.reader_chapter_list.blockSignals(True)
        self.reader_chapter_list.clear()
        for ch in chapters:
            self.reader_chapter_list.addItem(
                _toc_item(f"[{ch.index}] {ch.title}", ch.index)
            )
        self.reader_chapter_list.blockSignals(False)
        self.progress_bar.setMaximum(max(1, len(chapters)))
        self._show_reader_page()
        self._load_online_chapter(chapter_index)

    def _load_online_chapter(self, chapter_index: int) -> None:
        if self._cur_online_book is None:
            return
        self._set_status(f"正在加载第 {chapter_index + 1} 章...")
        self.reader.set_loading("加载中...")
        self._cur_online_content = None
        worker = Worker(self._scraper.get_chapter_content,
                        self._cur_online_book.book_id, chapter_index)
        worker.finished_ok.connect(self._on_chapter_content_loaded)
        worker.failed.connect(self._on_load_failed)
        worker.finished.connect(lambda _=None, w=worker: self._workers.discard(w))
        self._workers.add(worker)
        worker.start()

        # 选中左侧目录 & 更新进度
        for row in range(self.reader_chapter_list.count()):
            item = self.reader_chapter_list.item(row)
            if item.data(Qt.UserRole) == chapter_index:
                self.reader_chapter_list.blockSignals(True)
                self.reader_chapter_list.setCurrentRow(row)
                self.reader_chapter_list.blockSignals(False)
                break
        self.progress_bar.setValue(chapter_index + 1)
        self._library.update_online_progress(
            self._cur_online_book.book_id, chapter_index)

    def _on_chapter_content_loaded(self, content: ChapterContent) -> None:
        self._cur_online_content = content
        self._set_status("")
        # 统一阅读模型：每个段落作为一行（与翻译一一对应）
        rows = [
            ReadRow(text=p, translation=t)
            for p, t in zip(content.paragraphs, content.translations)
            if str(p or "").strip()
        ]
        if not rows and content.paragraphs:
            rows = [ReadRow(text=p) for p in content.paragraphs if str(p or "").strip()]
        self.reader.set_rows(rows, title=content.title, source="novel")
        if not rows:
            self._set_status("这一章没有读到英文正文。")
        # 记录阅读历史（含章节序号与封面）
        if self._cur_online_book is not None:
            elm.reading_record(
                self._ws, self._get_mode(), "novel",
                {"title": self._cur_online_book.display_name,
                 "ref_id": self._cur_online_book.book_id,
                 "url": f"{YingYuXiaoshuoScraper.BASE_URL}/book/"
                        f"{self._cur_online_book.book_id}/chapter/{content.chapter_index}",
                 "chapter": content.chapter_index,
                 "cover": getattr(self._cur_online_book, "cover_url", "") or ""})
            if callable(self._on_save):
                self._on_save()

    def _on_reader_chapter_selected(self, row: int) -> None:
        if row < 0:
            return
        item = self.reader_chapter_list.item(row)
        if item is None:
            return
        chapter_index = item.data(Qt.UserRole)
        if self._cur_online_book is not None:
            self._load_online_chapter(chapter_index)
        elif self._cur_local_book is not None:
            self._show_local_chapter(chapter_index)

    def _step_chapter(self, delta: int) -> None:
        row = self.reader_chapter_list.currentRow()
        target = row + delta
        if 0 <= target < self.reader_chapter_list.count():
            item = self.reader_chapter_list.item(target)
            chapter_index = item.data(Qt.UserRole)
            self.reader_chapter_list.setCurrentRow(target)
            if self._cur_online_book is not None:
                self._load_online_chapter(chapter_index)
            elif self._cur_local_book is not None:
                self._show_local_chapter(chapter_index)

    # ------------------------------------------------------------------
    # 本地书籍
    # ------------------------------------------------------------------
    def _import_local_book(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择书籍文件", "", "文本文件 (*.txt);;所有文件 (*)")
        if not path:
            return
        self._set_status("正在解析导入文件...")
        worker = Worker(self._process_local_file, path)
        worker.finished_ok.connect(self._on_local_file_processed)
        worker.failed.connect(self._on_load_failed)
        worker.finished.connect(lambda _=None, w=worker: self._workers.discard(w))
        self._workers.add(worker)
        worker.start()

    def _process_local_file(self, path: str):
        raw = Path(path).read_bytes()
        text = None
        for enc in ("utf-8", "gbk", "utf-16", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except (UnicodeDecodeError, UnicodeError):
                continue
        if text is None:
            raise ValueError("无法识别文件编码")
        chapters = self._processor.process(text)
        if not chapters:
            raise ValueError("未能从文件中解析出正文内容")
        return Path(path).stem, chapters, path

    def _on_local_file_processed(self, result: tuple) -> None:
        title, chapters, path = result
        self._library.add_local_book(title, chapters, source_path=path)
        self._set_status(f"导入成功：{title}（{len(chapters)} 节）")
        QMessageBox.information(
            self, "导入成功",
            f"《{title}》导入完成，共分隔出 {len(chapters)} 节。\n"
            f"已在「本地导入」标签页生成导航目录。")
        self._refresh_local_list()

    def _refresh_local_list(self) -> None:
        self.local_list.clear()
        for book in self._library.list_local_books():
            item = QListWidgetItem(
                f"{book['title']}\n共 {len(book['chapters'])} 节　"
                f"阅读进度：第 {book.get('progress', 0) + 1} 节"
            )
            item.setData(Qt.UserRole, book["book_id"])
            self.local_list.addItem(item)

    def _open_local_book(self) -> None:
        item = self.local_list.currentItem()
        if item is None:
            return
        book = self._library.get_local_book(item.data(Qt.UserRole))
        if book is None:
            return
        self._cur_local_book = book
        self._cur_online_book = None
        self._cur_online_content = None
        self.reader_title.setText(f"<b>{esc(book['title'])}</b>（本地）")
        self.reader_chapter_list.blockSignals(True)
        self.reader_chapter_list.clear()
        for i, ch in enumerate(book["chapters"]):
            self.reader_chapter_list.addItem(_toc_item(str(ch["title"]), i))
        self.reader_chapter_list.blockSignals(False)
        self.progress_bar.setMaximum(max(1, len(book["chapters"])))
        self._show_reader_page()
        progress = min(book.get("progress", 0), len(book["chapters"]) - 1)
        self.reader_chapter_list.setCurrentRow(progress)
        self._show_local_chapter(progress)

    def _show_local_chapter(self, index: int) -> None:
        if self._cur_local_book is None:
            return
        chapters = self._cur_local_book["chapters"]
        if not (0 <= index < len(chapters)):
            return
        ch = chapters[index]
        # 本地书无翻译：按 \n 切分成行（空行跳过）
        rows = [
            ReadRow(text=ln.strip())
            for ln in ch["content"].split("\n") if ln.strip()
        ]
        self.reader.set_rows(rows, title=ch["title"], source="novel")
        self.progress_bar.setValue(index + 1)
        self._library.update_local_progress(self._cur_local_book["book_id"], index)
        elm.reading_record(
            self._ws, self._get_mode(), "novel",
            {"title": self._cur_local_book["title"],
             "ref_id": self._cur_local_book["book_id"],
             "chapter": index,
             "cover": self._cur_local_book.get("cover") or ""})
        if callable(self._on_save):
            self._on_save()

    def _remove_local_book(self) -> None:
        item = self.local_list.currentItem()
        if item is None:
            return
        self._library.remove_local_book(item.data(Qt.UserRole))
        self._refresh_local_list()

    # ------------------------------------------------------------------
    # 由首页历史路由进入
    # ------------------------------------------------------------------
    def open_item(self, item: Dict[str, Any]) -> None:
        """由首页历史（kind=novel）路由进入：从书架/本地书记录的最近进度继续阅读。

        - 本地书：book_id 在本地书库，直接打开并从已读章节继续；
        - 在线书：item["ref_id"] 为 book_id，抓取并从书架记录的进度继续；
        - 旧式本地导入（含 text）：给出提示。
        """
        book_id = str(item.get("book_id") or item.get("ref_id") or item.get("id") or "")
        text = item.get("text")
        if text:  # 旧式本地导入小说
            self.reader.set_loading("（暂不支持打开旧式导入小说，请到「本地导入」重新导入 txt）")
            return
        if not book_id:
            return
        # 本地书优先：无需网络，直接按进度打开
        lrec = self._library.get_local_book(book_id)
        if lrec is not None:
            self._cur_local_book = lrec
            self._cur_online_book = None
            self._cur_online_content = None
            self.reader_title.setText(f"<b>{esc(lrec['title'])}</b>（本地）")
            self.reader_chapter_list.blockSignals(True)
            self.reader_chapter_list.clear()
            for i, ch in enumerate(lrec["chapters"]):
                self.reader_chapter_list.addItem(_toc_item(str(ch["title"]), i))
            self.reader_chapter_list.blockSignals(False)
            self.progress_bar.setMaximum(max(1, len(lrec["chapters"])))
            self._show_reader_page()
            start = min(lrec.get("progress", 0), len(lrec["chapters"]) - 1)
            self.reader_chapter_list.setCurrentRow(start)
            self._show_local_chapter(start)
            return
        # 在线书：从书架记录的进度继续（而不是永远从第 0 章开始）
        rec = self._library.get_online_book(book_id)
        start = rec.get("progress", 0) if rec else 0
        self._set_status("正在加载书籍…")
        worker = Worker(self._scraper.get_chapter_list, book_id)
        worker.finished_ok.connect(
            lambda result, idx=start: self._on_reader_chapters_loaded(result, idx))
        worker.failed.connect(self._on_load_failed)
        worker.finished.connect(lambda _=None, w=worker: self._workers.discard(w))
        self._workers.add(worker)
        worker.start()

    def _back_to_browse(self) -> None:
        self.reader.set_filled(False)
        self._status.show()
        self._stack.setCurrentIndex(0)
        self._refresh_shelf()
        self._refresh_local_list()

    def set_mode(self, mode: str) -> None:
        self.reader.set_mode(mode)
