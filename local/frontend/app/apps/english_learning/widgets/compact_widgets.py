"""紧凑英语控件：供「英语小窗(english_mini)」与「草稿纸-英语助手面板」复用。

只保留用户需要的核心功能：今日计划 / 单词书（列表+过滤+学习） / 阅读 / 查词收藏。
单词书的「过滤模式 / 学习模式」直接复用主应用权威组件（WordbookSessionPage /
StudySessionPanel），保证与小窗口体验一致、逻辑只改一处。
阅读/听力依赖较重模块，全部惰性导入，缺失时该 tab 显示提示而非崩溃。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, font, label_css
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, QThread, Signal
from PySide2.QtGui import QPixmap
from PySide2.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import favorite_actions as fav
from app.apps.english_learning import model as elm
from app.apps.english_learning.model import (
    _word_lemma_map,
    find_word_by_lemma,
)
from app.apps.english_learning.widgets.wordbook_panel import (
    WordbookSessionPage,
    _WordHead,
    _ignored_lemmas,
    book_filtered_count,
    load_word_books,
)


# ── 通用样式 ──────────────────────────────────────────────────────────────────
_BG = "#0b1220"
_PANEL = "#111c30"
_CARD = "#1e293b"
_BORDER = "#334155"
_PRIMARY = "#2563eb"
_PRIMARY_H = "#1d4ed8"
_TEXT = "#e2e8f0"
_MUTED = "#94a3b8"
_ACCENT = "#60a5fa"

_BTN_QSS = (
    f"QPushButton {{ background:{_PRIMARY}; color:white; border:none; border-radius:6px;"
    f" padding:7px 12px; font-size:" + str(FONT_XS) + "px; font-weight:600; }}"
    f"QPushButton:hover {{ background:{_PRIMARY_H}; }}"
)
_BTN_GHOST_QSS = (
    f"QPushButton {{ background:{_PANEL}; color:{_TEXT}; border:1px solid {_BORDER};"
    f" border-radius:6px; padding:6px 10px; font-size:" + str(FONT_XS) + "px; }}"
    f"QPushButton:hover {{ border-color:{_PRIMARY}; }}"
)
_BTN_ON_QSS = (
    f"QPushButton {{ background:{_PRIMARY}; color:white; border:none; border-radius:6px;"
    f" padding:6px 10px; font-size:" + str(FONT_XS) + "px; font-weight:600; }}"
)
_LINE_QSS = (
    f"QLineEdit {{ background:{_PANEL}; color:{_TEXT}; border:1px solid {_BORDER};"
    f" border-radius:6px; padding:6px 8px; font-size:" + str(FONT_XS) + "px; }}"
)
_LIST_QSS = (
    f"QListWidget {{ background:{_PANEL}; border:none; border-radius:8px; }}"
    f"QListWidget::item {{ padding:9px 10px; color:{_TEXT}; border-bottom:1px solid {_CARD}; }}"
    f"QListWidget::item:selected {{ background:{_CARD}; }}"
)


def _wrap_scroll(widget: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setStyleSheet("QScrollArea { background:transparent; border:none; }")
    sa.setWidget(widget)
    return sa


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _cursor_filtered_lemmas(ws: Dict[str, Any], book: Dict[str, Any]) -> set:
    """cursor 之前的词算已过滤。当前正停着的那个词还没处理完，不算。"""
    from app.apps.english_learning.word_pools import filtered_lemmas

    return set(filtered_lemmas(ws, book))


def _is_yellow_book_fav(ws: Dict[str, Any], lemma: str) -> bool:
    w = find_word_by_lemma(ws.get("words") or [], lemma)
    if not w or not w.get("favorited"):
        return False
    if elm.fav_source_of(w) == "search":
        return False
    return elm.fav_type_of(w) == "yellow"


def _is_red_book_fav(ws: Dict[str, Any], lemma: str) -> bool:
    w = find_word_by_lemma(ws.get("words") or [], lemma)
    if not w or not w.get("favorited"):
        return False
    if elm.fav_source_of(w) == "search":
        return False
    return elm.fav_type_of(w) == "red"


def _yellow_filtered_count(ws: Dict[str, Any], book: Dict[str, Any]) -> int:
    from app.apps.english_learning.word_pools import book_yellow_filtered

    return len(book_yellow_filtered(ws, book))


def eligible_study_lemmas(ws: Dict[str, Any], book: Dict[str, Any]) -> List[str]:
    """这本书当前可以加入生单词学习的词。见 word_pools.book_new_pool。"""
    from app.apps.english_learning.word_pools import book_new_pool

    return book_new_pool(ws, book)


class WordBookMiniWidget(QWidget):
    """单词书（紧凑）：书列表 → 书的单词列表（可筛选/搜索）→ 过滤 / 学习模式。"""

    word_added = Signal(dict)  # 收藏/取消收藏后发出，供上层触发主应用单词表刷新
    session_active = Signal(bool)

    def __init__(
        self,
        ws: Dict[str, Any],
        on_save,
        on_lookup: Callable[[str], None],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._ws = ws
        self._on_save = on_save
        self._on_lookup = on_lookup
        self._books = load_word_books()
        self._book = None
        self._book_words: List[str] = []
        self._filtered_set: set = set()
        self._word_filter = "all"  # all / unlearned / learned / fav
        self._word_search = ""
        self._build_ui()

    # ---- UI ----
    def _build_ui(self) -> None:
        self.setObjectName("WordBookMiniRoot")
        self.setAutoFillBackground(True)
        self.setStyleSheet("#WordBookMiniRoot { background:#0b1220; color:#e2e8f0; }")
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)

        self._stack.addWidget(self._build_list_page())
        self._stack.addWidget(self._build_detail_page())
        self._stack.addWidget(self._build_session_page())

    def open_word_link_page(self, kind: str, lemma: str = "", group_id: str = "") -> None:
        """小窗口里加入组、查看组，仍在这一页堆栈里打开，不另开窗口。"""
        from app.apps.english_learning.widgets.word_link_panel import WordLinkButtons, WordLinkNavigator

        if not hasattr(self, "_link_nav"):
            self._link_nav = WordLinkNavigator(
                self._stack,
                self._ws,
                self._on_save,
                on_return=self._after_word_link_page,
            )
        self._link_nav.open(kind, lemma, group_id)

    def _after_word_link_page(self) -> None:
        for buttons in self.findChildren(WordLinkButtons):
            buttons.reload()

    def _build_list_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 4, 4, 4)
        v.setSpacing(8)

        self._book_list = QListWidget()
        self._book_list.setStyleSheet(_LIST_QSS)
        for b in self._books:
            name = str(b.get("name", "未命名"))
            cnt = len(b.get("words") or [])
            item = QListWidgetItem(f"{name}  ·  {cnt} 词")
            item.setData(Qt.UserRole, b.get("id"))
            self._book_list.addItem(item)
        self._book_list.itemClicked.connect(self._on_book_clicked)
        v.addWidget(self._book_list, 1)
        return w

    def _build_detail_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 4, 4, 4)
        v.setSpacing(6)

        top = QHBoxLayout()
        self._btn_back = QPushButton("← 返回")
        self._btn_back.setStyleSheet(_BTN_GHOST_QSS)
        self._btn_back.clicked.connect(lambda: self._stack.setCurrentIndex(0))
        top.addWidget(self._btn_back)
        self._book_title = QLabel("")
        self._book_title.setStyleSheet(f"font-size:" + str(FONT_XS) + "px; font-weight:700; color:{_TEXT};")
        top.addWidget(self._book_title, 1)
        v.addLayout(top)

        self._book_info = QLabel("")
        self._book_info.setWordWrap(True)
        self._book_info.setMinimumWidth(0)
        self._book_info.setMinimumHeight(int(FONT_XS * 1.6 * 3))
        self._book_info.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._book_info.setStyleSheet(label_css(FONT_XS, _MUTED))
        v.addWidget(self._book_info)

        # 两个模式入口
        row = QHBoxLayout()
        row.setSpacing(8)
        self._btn_filter = QPushButton("过滤模式")
        self._btn_filter.setStyleSheet(_BTN_QSS)
        self._btn_filter.clicked.connect(lambda: self._enter_mode("filter"))
        self._btn_study = QPushButton("学习模式")
        self._btn_study.setStyleSheet(_BTN_QSS)
        self._btn_study.clicked.connect(lambda: self._enter_mode("study"))
        row.addWidget(self._btn_filter, 1)
        row.addWidget(self._btn_study, 1)
        v.addLayout(row)

        # 搜索框
        self._search = QLineEdit()
        self._search.setPlaceholderText("搜索本单词书的单词…")
        self._search.setStyleSheet(_LINE_QSS)
        self._search.textChanged.connect(self._on_search)
        v.addWidget(self._search)

        # 筛选 chips
        chips = QHBoxLayout()
        chips.setSpacing(6)
        self._chip_btns: Dict[str, QPushButton] = {}
        for key, lab in (("all", "全部"), ("unlearned", "未学"),
                         ("learned", "已学"), ("fav", "收藏")):
            b = QPushButton(lab)
            b.setStyleSheet(_BTN_ON_QSS if key == "all" else _BTN_GHOST_QSS)
            b.clicked.connect(lambda _=False, k=key: self._on_chip(k))
            self._chip_btns[key] = b
            chips.addWidget(b, 1)
        v.addLayout(chips)

        # 单词列表（可滚动）
        self._word_list = QListWidget()
        self._word_list.setStyleSheet(_LIST_QSS)
        self._word_list.itemClicked.connect(self._on_word_clicked)
        v.addWidget(self._word_list, 1)
        return w

    def _build_session_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self._session_host = QWidget()
        sh = QVBoxLayout(self._session_host)
        sh.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self._session_host, 1)
        return w

    # ---- 交互 ----
    def _back_from_session(self) -> None:
        """从过滤/学习模式返回单词列表：先刷新列表与统计，再切回。\n\n        否则收藏/忽略虽已写入 ws，但列表与「收藏 N」计数仍是旧值，用户会误以为没生效。\n        """
        self._refresh_book_view()
        self.session_active.emit(False)
        self._stack.setCurrentIndex(1)

    def _book_info_text(self, total: int, filtered: int, favs: int, reds: int, reviewable: int) -> str:
        held = max(0, _yellow_filtered_count(self._ws, self._book) - reviewable)
        lines = [
            f"共 {total} 词  ·  已过滤 {filtered}",
            f"黄星收藏 {favs}  ·  红星收藏 {reds}",
            f"可复习 {reviewable}",
        ]
        if held:
            lines.append(f"另有 {held} 个黄星暂不可学")
        return "\n".join(lines)

    def _book_star_counts(self) -> tuple:
        favs = sum(1 for x in self._book_words if _is_yellow_book_fav(self._ws, x))
        reds = sum(1 for x in self._book_words if _is_red_book_fav(self._ws, x))
        return favs, reds

    def _refresh_book_view(self) -> None:
        if not self._book:
            return
        words = self._book.get("words") or []
        self._filtered_set = set(_cursor_filtered_lemmas(self._ws, self._book))
        favs, reds = self._book_star_counts()
        filtered = len(self._filtered_set)
        reviewable = len(eligible_study_lemmas(self._ws, self._book))
        self._book_info.setText(self._book_info_text(len(words), filtered, favs, reds, reviewable))
        self._render_words()

    def _on_book_clicked(self, item: QListWidgetItem) -> None:
        bid = item.data(Qt.UserRole)
        self._book = next((b for b in self._books if b.get("id") == bid), None)
        if not self._book:
            return
        self._book_words = [str(x).strip() for x in (self._book.get("words") or []) if str(x).strip()]
        words = self._book.get("words") or []
        self._filtered_set = set(_cursor_filtered_lemmas(self._ws, self._book))
        favs, reds = self._book_star_counts()
        filtered = len(self._filtered_set)
        reviewable = len(eligible_study_lemmas(self._ws, self._book))
        self._book_title.setText(str(self._book.get("name", "")))
        self._book_info.setText(self._book_info_text(len(words), filtered, favs, reds, reviewable))
        self._word_filter = "all"
        self._word_search = ""
        self._search.setText("")
        self._highlight_chip("all")
        self._render_words()
        self._stack.setCurrentIndex(1)

    def _highlight_chip(self, key: str) -> None:
        for k, b in self._chip_btns.items():
            b.setStyleSheet(_BTN_ON_QSS if k == key else _BTN_GHOST_QSS)

    def _on_chip(self, key: str) -> None:
        self._word_filter = key
        self._highlight_chip(key)
        self._render_words()

    def _on_search(self, text: str) -> None:
        self._word_search = (text or "").strip().lower()
        self._render_words()

    def _render_words(self) -> None:
        self._word_list.clear()
        if not self._book_words:
            return
        q = self._word_search
        for lem in self._book_words:
            low = lem.lower()
            if q and q not in low:
                continue
            learned = low in self._filtered_set
            fav = _is_fav(self._ws, lem)
            if self._word_filter == "learned" and not learned:
                continue
            if self._word_filter == "unlearned" and learned:
                continue
            if self._word_filter == "fav" and not fav:
                continue
            mark = "★ " if fav else ("✓ " if learned else "· ")
            item = QListWidgetItem(f"{mark}{lem}")
            item.setData(Qt.UserRole, lem)
            self._word_list.addItem(item)

    def _on_word_clicked(self, item: QListWidgetItem) -> None:
        lem = item.data(Qt.UserRole)
        if lem and self._on_lookup:
            self._on_lookup(lem)

    def _enter_mode(self, mode: str) -> None:
        if not self._book:
            return
        host = self._session_host
        while host.layout().count():
            it = host.layout().takeAt(0)
            widget = it.widget()
            if widget is not None:
                widget.deleteLater()

        if mode == "filter":
            ses = WordbookSessionPage(
                self._ws,
                self._book,
                "filter",
                on_favorite_toggle=self._on_fav_toggle,
                on_save=self._on_save,
                on_back=self._back_from_session,
            )
            host.layout().addWidget(ses)
        else:
            pool = eligible_study_lemmas(self._ws, self._book)
            if not pool:
                msg = QLabel("当前没有可抽取的单词（需：该书黄星收藏 + 未遗忘封锁 + 今日未选）。")
                msg.setStyleSheet(f"color:{_MUTED}; font-size:" + str(FONT_XS) + "px;")
                msg.setWordWrap(True)
                host.layout().addWidget(msg)
                back = QPushButton("← 返回")
                back.setMinimumHeight(40)
                back.setStyleSheet(_BTN_GHOST_QSS)
                back.clicked.connect(self._back_from_session)
                host.layout().addWidget(back, 0)
            else:
                try:
                    from app.apps.english_learning.widgets.study_session import StudySessionPanel

                    ses = StudySessionPanel(
                        self._ws, pool, "study", str(self._book.get("name", "")), self._on_save
                    )
                    ses.finished.connect(self._back_from_session)
                    host.layout().addWidget(ses)
                except Exception as e:  # noqa: BLE001
                    err = QLabel(f"学习模块加载失败：{e}")
                    err.setStyleSheet(f"color:{_MUTED}; font-size:" + str(FONT_XS) + "px;")
                    err.setWordWrap(True)
                    host.layout().addWidget(err)
                    back = QPushButton("← 返回")
                    back.setMinimumHeight(40)
                    back.setStyleSheet(_BTN_GHOST_QSS)
                    back.clicked.connect(self._back_from_session)
                    host.layout().addWidget(back, 0)
        self.session_active.emit(True)
        self._stack.setCurrentIndex(2)

    def _on_fav_toggle(self, lemma: str, want: bool, fav_type: str, source: str) -> None:
        fav.toggle_wordbook_favorite(
            self._ws,
            lemma,
            want,
            fav_type=fav_type or "yellow",
            fav_source=source or "wordbook",
        )
        self._on_save()
        w = find_word_by_lemma(self._ws.get("words") or [], lemma)
        self.word_added.emit({
            "lemma": lemma,
            "favorited": bool(want),
            "fav_type": fav_type if want else None,
        })


def _is_fav(ws: Dict[str, Any], lemma: str) -> bool:
    w = find_word_by_lemma(ws.get("words") or [], lemma)
    return bool(w and w.get("favorited"))


class _DictQueryThread(QThread):
    """查词请求。网络在这条线程里，界面只收结果。"""

    ready = Signal(int, object)

    def __init__(self, seq: int, text: str, ws: Optional[Dict[str, Any]], parent=None) -> None:
        super().__init__(parent)
        self._seq = seq
        self._text = text
        self._ws = ws if isinstance(ws, dict) else {}

    def run(self) -> None:
        from app.apps.english_learning.dict_lookup import lookup_dict_query

        try:
            result = lookup_dict_query(self._text, self._ws)
        except Exception:
            result = {
                "found": False,
                "word": None,
                "translation": "",
                "error": "这次没有取到释义。请再试一次。",
                "source": "none",
            }
        self.ready.emit(self._seq, result)


class DictMiniWidget(QWidget):
    """查词 / 收藏（紧凑）。单一可滚动内容区整合音标/释义/例句/柯林斯 + 收藏 + 划词开关。"""

    word_added = Signal(dict)

    def __init__(
        self,
        ws: Dict[str, Any],
        on_save,
        on_lookup: Callable[[str], None],
        on_toggle_selector,
        selector_state: Callable[[], bool],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._ws = ws
        self._on_save = on_save
        self._on_lookup = on_lookup
        self._on_toggle_selector = on_toggle_selector
        self._selector_state = selector_state
        self._current_word = None
        self._fav_type = None
        self._lookup_seq = 0
        self._lookup_threads: List[QThread] = []
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(6)
        self._input = QLineEdit()
        self._input.setPlaceholderText("输入单词…")
        self._input.setStyleSheet(_LINE_QSS)
        self._input.returnPressed.connect(self._do_lookup)
        row.addWidget(self._input, 1)
        btn = QPushButton("查询")
        btn.setStyleSheet(_BTN_QSS)
        btn.clicked.connect(self._do_lookup)
        row.addWidget(btn, 0)
        self._btn_search = btn
        root.addLayout(row)
        self._lookup_status = QLabel("")
        self._lookup_status.setWordWrap(True)
        self._lookup_status.setStyleSheet(label_css(FONT_XS, _ACCENT))
        self._lookup_status.setVisible(False)
        root.addWidget(self._lookup_status)

        self._word_lab = QLabel("")
        self._word_lab.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._word_lab.setStyleSheet(label_css(FONT_H3, _TEXT, weight=700))
        from app.apps.english_learning.widgets.word_link_panel import WordLinkButtons

        self._links = WordLinkButtons(self._ws, compact=True)
        self._links.setVisible(False)
        self._ph_lab = QLabel("")
        self._ph_lab.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._ph_lab.setStyleSheet(label_css(FONT_XS, _MUTED))
        self._head = _WordHead(self._word_lab, self._links, self._ph_lab)
        self._head.setVisible(False)
        root.addWidget(self._head, 0)

        # 单一可滚动内容区：释义 / 例句 / 柯林斯。音标在上面那一行，和加入组并排。
        self._content = QTextBrowser()
        self._content.setStyleSheet(
            f"QTextBrowser {{ background:{_PANEL}; color:{_TEXT}; border:none;"
            f" border-radius:8px; font-size:" + str(FONT_XS) + "px; line-height:1.6; }}"
        )
        self._content.setMinimumHeight(180)
        self._content.setOpenExternalLinks(False)
        root.addWidget(self._content, 1)

        fav_row = QHBoxLayout()
        fav_row.setSpacing(8)
        self._star_y = QPushButton("☆ 黄星")
        self._star_y.setStyleSheet(_BTN_GHOST_QSS)
        self._star_y.clicked.connect(lambda: self._toggle_fav("yellow"))
        self._star_r = QPushButton("☆ 红星")
        self._star_r.setStyleSheet(_BTN_GHOST_QSS)
        self._star_r.clicked.connect(lambda: self._toggle_fav("red"))
        fav_row.addWidget(self._star_y, 1)
        fav_row.addWidget(self._star_r, 1)
        root.addLayout(fav_row)

        self._btn_selector = QPushButton("启用划词监听")
        self._btn_selector.setCheckable(True)
        self._btn_selector.setStyleSheet(_BTN_QSS + "QPushButton:checked { background:#16a34a; }")
        self._btn_selector.clicked.connect(self._on_toggle_selector_clicked)
        root.addWidget(self._btn_selector)

        try:
            self._btn_selector.setChecked(bool(self._selector_state()))
        except Exception:  # noqa: BLE001
            pass

    # ---- 查询 ----
    def _do_lookup(self) -> None:
        lemma = self._input.text().strip()
        if not lemma:
            return
        from app.common.workers import run_worker

        self._lookup_seq += 1
        seq = self._lookup_seq
        self._show_lookup_busy(True)
        from PySide2.QtCore import QEventLoop
        from PySide2.QtWidgets import QApplication

        QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)
        thread = _DictQueryThread(seq, lemma, self._ws, parent=self)
        thread.ready.connect(self._on_lookup_ready)
        run_worker(self._lookup_threads, thread)

    def _show_lookup_busy(self, busy: bool) -> None:
        self._btn_search.setEnabled(not busy)
        self._btn_search.setText("查询中" if busy else "查询")
        self._lookup_status.setText("正在查询…" if busy else "")
        self._lookup_status.setVisible(busy)
        if busy:
            self._head.setVisible(False)
            self._content.setHtml(
                f"<p style='color:{_MUTED}; line-height:1.6;'>正在查询…</p>"
            )
            self._lookup_status.repaint()
            self._btn_search.repaint()

    def _on_lookup_ready(self, seq: int, result: object) -> None:
        if seq != self._lookup_seq:
            return
        self._show_lookup_busy(False)
        data = result if isinstance(result, dict) else {}
        word = data.get("word") if data.get("found") else None
        if isinstance(word, dict) and (
            word.get("meanings") or word.get("phonetic_uk") or word.get("phonetic_us")
        ):
            self._show_word_inline(word)
            return
        translation = str(data.get("translation") or "").strip()
        self._current_word = None
        self._fav_type = None
        self._update_stars()
        query = self._input.text().strip()
        if translation:
            self._word_lab.setText(query)
            self._ph_lab.setText("")
            self._links.set_lemma("")
            self._head.setVisible(bool(query))
            self._head.reflow()
            self._content.setHtml(
                f"<p style='color:{_TEXT}; line-height:1.6;'>{_esc(translation)}</p>"
            )
            return
        self._head.setVisible(False)
        reason = str(data.get("error") or "").strip() or f"未找到「{query}」的释义"
        self._content.setHtml(
            f"<p style='color:{_MUTED}; line-height:1.6;'>{_esc(reason)}</p>"
        )

    def _show_word_inline(self, word: Dict[str, Any]) -> None:
        self._current_word = word
        lemma = str(word.get("lemma", ""))
        self._show_lookup_head(lemma, word)

        parts: List[str] = []
        # 释义
        mparts = []
        for m in (word.get("meanings") or [])[:6]:
            if not isinstance(m, dict):
                continue
            pos = str(m.get("pos", "")).strip()
            defn = str(m.get("definition", "")).strip()
            if pos or defn:
                mparts.append(f"<p style='margin:2px 0; line-height:1.6;'>"
                              f"<b style='color:{_ACCENT}'>{_esc(pos)}</b> {_esc(defn)}</p>")
        if mparts:
            parts.append("<p style='color:#93c5fd; font-weight:600; line-height:1.4;'>释义</p>")
            parts.extend(mparts)
        else:
            parts.append("<p style='color:#64748b; line-height:1.6;'>无释义数据</p>")

        # 例句
        exs: List[str] = []
        top_ex = word.get("examples") or []
        if isinstance(top_ex, list):
            for e in top_ex[:6]:
                exs.append(_extract_example(e))
        for m in (word.get("meanings") or []):
            if isinstance(m, dict):
                for e in (m.get("examples") or []):
                    exs.append(_extract_example(e))
        exs = [x.strip() for x in exs if x and x.strip()][:6]
        if exs:
            parts.append("<p style='color:#93c5fd; font-weight:600; line-height:1.4;'>例句</p>")
            for x in exs:
                parts.append(f"<p style='color:#cbd5e1; margin:2px 0 2px 8px; line-height:1.6;'>"
                             f"{_esc(x)}</p>")

        # 柯林斯
        collins_text = str(word.get("collins_text") or "")
        collins = word.get("collins") or []
        if collins_text:
            parts.append("<p style='color:#93c5fd; font-weight:600; line-height:1.4;'>柯林斯</p>")
            parts.append(
                f"<p style='color:#cbd5e1; margin:2px 0 2px 8px; line-height:1.6; "
                f"white-space:pre-wrap;'>{_esc(collins_text)}</p>"
            )
        elif isinstance(collins, list) and collins:
            parts.append("<p style='color:#93c5fd; font-weight:600; line-height:1.4;'>柯林斯</p>")
            for c in collins[:4]:
                if isinstance(c, str):
                    parts.append(f"<p style='color:#cbd5e1; margin:2px 0 2px 8px; line-height:1.6;'>"
                                 f"{_esc(c)}</p>")
                elif isinstance(c, dict):
                    parts.append(f"<p style='color:#cbd5e1; margin:2px 0 2px 8px; line-height:1.6;'>"
                                 f"{_esc(c.get('text') or c.get('en') or '')}</p>")

        self._content.setHtml("".join(parts))

        existing = find_word_by_lemma(self._ws.get("words") or [], lemma)
        if existing and existing.get("favorited"):
            ft = existing.get("fav_type")
            self._fav_type = ft if ft in ("yellow", "red") else "yellow"
        else:
            self._fav_type = None
        self._update_stars()

    def _show_lookup_head(self, lemma: str, word: Dict[str, Any]) -> None:
        """查到一个词后，单词和音标中间放加入组。放不下就换行。"""
        uk = str(word.get("phonetic_uk") or "").strip().strip("/")
        us = str(word.get("phonetic_us") or "").strip().strip("/")
        lines = []
        if uk:
            lines.append(f"英 /{uk}/")
        if us and us != uk:
            lines.append(f"美 /{us}/")
        elif not lines and (uk or us):
            lines.append(f"/{uk or us}/")
        self._word_lab.setText(lemma)
        self._ph_lab.setText("\n".join(lines))
        self._links.set_lemma(lemma)
        self._head.setVisible(bool(lemma))
        self._head.reflow()

    def _update_stars(self) -> None:
        y_on = self._fav_type == "yellow"
        r_on = self._fav_type == "red"
        self._star_y.setText("★ 黄星" if y_on else "☆ 黄星")
        self._star_r.setText("★ 红星" if r_on else "☆ 红星")

    def _toggle_fav(self, kind: str) -> None:
        if self._current_word is None:
            return
        lemma = str(self._current_word.get("lemma", "")).strip().lower()
        if not lemma:
            return
        new_type = None if self._fav_type == kind else kind
        self._fav_type = new_type
        self._update_stars()
        self._apply_fav(lemma, new_type)

    def _apply_fav(self, lemma: str, fav_type: Optional[str]) -> None:
        word = fav.set_word_favorite_state(
            self._ws,
            lemma,
            fav_type,
            fav_source="search",
            word_shell=self._current_word if isinstance(self._current_word, dict) else None,
        )
        self._on_save()
        self.word_added.emit(word)

    def _on_toggle_selector_clicked(self) -> None:
        if self._on_toggle_selector:
            self._on_toggle_selector()
        try:
            self._btn_selector.setChecked(bool(self._selector_state()))
        except Exception:  # noqa: BLE001
            pass


class _SceneCard(QFrame):
    """一级场景卡片：整卡可点，删除按钮单独吃掉点击。"""

    clicked = Signal()

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        child = self.childAt(event.pos())
        if isinstance(child, QPushButton):
            super().mouseReleaseEvent(event)
            return
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class WritingMiniWidget(QWidget):
    """小窗写作：一级场景卡片 → 二级题目列表 → 全屏写作（与主应用同一篇文章）。"""

    session_active = Signal(bool)

    def __init__(self, ws: Dict[str, Any], on_save, parent=None) -> None:
        super().__init__(parent)
        self._ws = ws
        self._on_save = on_save
        self._top_id = ""
        self._cols = 0
        self._editor = None
        self._article_page = None
        self._knowledge_page = None
        self._build_ui()
        self._rebuild_cards()

    def _writing(self) -> Dict[str, Any]:
        from app.apps.english_learning.widgets.writing_app import _ensure

        return _ensure(self._ws)

    def _collections(self) -> List[Dict[str, Any]]:
        cols = self._writing().setdefault("collections", [])
        return cols if isinstance(cols, list) else []

    def _build_ui(self) -> None:
        self.setObjectName("WritingMiniRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_home())
        self._stack.addWidget(self._build_topics())
        self._stack.addWidget(self._build_editor_page())
        self._stack.addWidget(self._build_essays_page())
        root.addWidget(self._stack, 1)

    def _build_home(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(8)
        title = QLabel("写作场景")
        title.setFont(font(FONT_H3))
        title.setStyleSheet(label_css(FONT_H3, _TEXT, weight=800))
        outer.addWidget(title, 0)

        scroll = QScrollArea()
        scroll.setObjectName("WritingMiniHomeScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("#WritingMiniHomeScroll { background:transparent; border:none; }")
        host = QWidget()
        host_lay = QVBoxLayout(host)
        host_lay.setContentsMargins(0, 0, 0, 0)
        host_lay.setSpacing(10)
        self._grid = QGridLayout()
        self._grid.setSpacing(10)
        self._cards_wrap = QWidget()
        self._cards_wrap.setLayout(self._grid)
        host_lay.addWidget(self._cards_wrap, 0)
        self._empty = QLabel("还没有一级场景。")
        self._empty.setFont(font(FONT_BODY))
        self._empty.setStyleSheet(label_css(FONT_BODY, _MUTED))
        host_lay.addWidget(self._empty, 0)
        host_lay.addStretch(1)
        scroll.setWidget(host)
        outer.addWidget(scroll, 1)

        essays = QPushButton("写作记录")
        essays.setStyleSheet(_BTN_GHOST_QSS)
        essays.setMinimumHeight(40)
        essays.setAutoDefault(False)
        essays.setCursor(Qt.PointingHandCursor)
        essays.clicked.connect(self._open_essays)
        outer.addWidget(essays, 0)
        add = QPushButton("+ 新增一级场景")
        add.setStyleSheet(_BTN_QSS)
        add.setMinimumHeight(40)
        add.setAutoDefault(False)
        add.setCursor(Qt.PointingHandCursor)
        add.clicked.connect(self._add_top)
        outer.addWidget(add, 0)
        return page

    def _build_essays_page(self) -> QWidget:
        from app.apps.english_learning.widgets.my_essays import MyEssaysList

        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)
        back = QPushButton("← 返回")
        back.setStyleSheet(_BTN_GHOST_QSS)
        back.setMinimumHeight(40)
        back.setAutoDefault(False)
        back.clicked.connect(lambda: self._stack.setCurrentIndex(0))
        lay.addWidget(back, 0)
        self._essays = MyEssaysList(self._ws)
        self._essays.open_node.connect(self._open_essay_node)
        lay.addWidget(self._essays, 1)
        return page

    def _open_essays(self) -> None:
        self._essays.refresh()
        self._stack.setCurrentIndex(3)

    def _open_essay_node(self, node_id: str) -> None:
        node = self._find(node_id)
        if node is not None:
            self._open_editor(node)

    def _build_topics(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        back = QPushButton("← 场景")
        back.setStyleSheet(_BTN_GHOST_QSS)
        back.setMinimumHeight(40)
        back.setCursor(Qt.PointingHandCursor)
        back.clicked.connect(self._back_home)
        bar.addWidget(back, 0)
        self._topic_title = QLabel("")
        self._topic_title.setFont(font(FONT_H3))
        self._topic_title.setStyleSheet(label_css(FONT_H3, _TEXT, weight=800))
        self._topic_title.setWordWrap(True)
        bar.addWidget(self._topic_title, 1)
        lay.addLayout(bar)

        self._topic_list = QListWidget()
        self._topic_list.setObjectName("WritingMiniTopics")
        self._topic_list.setFont(font(FONT_BODY))
        self._topic_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._topic_list.setTextElideMode(Qt.ElideRight)
        self._topic_list.setStyleSheet(
            "#WritingMiniTopics { background:#111c30; border:none; border-radius:8px; }"
            "#WritingMiniTopics::item { padding:8px 10px; min-height:46px; }"
            "#WritingMiniTopics::item:selected { background:#1e3a8a; }"
        )
        self._topic_list.itemClicked.connect(self._on_topic_clicked)
        lay.addWidget(self._topic_list, 1)

        self._topic_empty = QLabel("这个场景还没有题目。")
        self._topic_empty.setFont(font(FONT_BODY))
        self._topic_empty.setStyleSheet(label_css(FONT_BODY, _MUTED))
        lay.addWidget(self._topic_empty, 0)

        add = QPushButton("+ 新增题目")
        add.setStyleSheet(_BTN_QSS)
        add.setMinimumHeight(40)
        add.setCursor(Qt.PointingHandCursor)
        add.clicked.connect(self._add_topic)
        lay.addWidget(add, 0)
        return page

    def _build_editor_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        bar = QHBoxLayout()
        back = QPushButton("← 题目列表")
        back.setStyleSheet(_BTN_GHOST_QSS)
        back.setMinimumHeight(40)
        back.setAutoDefault(False)
        back.setDefault(False)
        back.setCursor(Qt.PointingHandCursor)
        back.clicked.connect(self._back_topics)
        bar.addWidget(back, 0)
        lay.addLayout(bar)
        self._editor_host = QVBoxLayout()
        self._editor_host.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(self._editor_host, 1)
        return page

    def _ensure_editor(self):
        if self._editor is not None:
            return self._editor
        from app.apps.english_learning.widgets.writing_app import NodeEditor

        editor = NodeEditor(self._ws, self._on_save, show_child_manager=False)
        editor.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._editor_host.addWidget(editor, 1)
        self._editor = editor
        return editor

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        if self._stack.currentIndex() == 0:
            self._rebuild_cards()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        cols = 1 if self.width() < 560 else 2
        if cols != self._cols and self._stack.currentIndex() == 0:
            self._rebuild_cards()

    def _rebuild_cards(self) -> None:
        self._cols = 1 if self.width() < 560 else 2
        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        nodes = [n for n in self._collections() if isinstance(n, dict)]
        self._empty.setVisible(not nodes)
        for col in range(self._cols):
            self._grid.setColumnStretch(col, 1)
        for idx, node in enumerate(nodes):
            self._grid.addWidget(self._make_card(node), idx // self._cols, idx % self._cols)

    def _make_card(self, node: Dict[str, Any]) -> QFrame:
        card = _SceneCard()
        card.setObjectName("WritingMiniCard")
        card.setCursor(Qt.PointingHandCursor)
        card.setStyleSheet(
            "#WritingMiniCard { background:#1e293b; border:1px solid #334155; border-radius:10px; }"
            "#WritingMiniCard:hover { border-color:#3b82f6; }"
        )
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        name = QLabel(str(node.get("title") or "未命名"))
        name.setFont(font(FONT_EMPH))
        name.setWordWrap(True)
        name.setStyleSheet(label_css(FONT_EMPH, "#f8fafc", weight=800))
        head.addWidget(name, 1)
        delete = QPushButton("删除")
        delete.setStyleSheet(_BTN_GHOST_QSS)
        delete.setMinimumHeight(40)
        delete.setCursor(Qt.PointingHandCursor)
        node_id = str(node.get("id") or "")
        delete.clicked.connect(lambda _=False, nid=node_id: self._delete_top(nid))
        head.addWidget(delete, 0)
        lay.addLayout(head)
        from app.apps.english_learning.widgets.my_essays import node_has_written_article

        children = [c for c in (node.get("children") or []) if isinstance(c, dict)]
        written = sum(1 for child in children if node_has_written_article(child))
        meta = QLabel(f"已写 {written} · 共 {len(children)} 个题目")
        meta.setFont(font(FONT_XS))
        meta.setStyleSheet(label_css(FONT_XS, "#facc15" if written else _MUTED))
        lay.addWidget(meta, 0)
        card.clicked.connect(lambda nid=node_id: self._open_top(nid))
        return card

    def _find(self, node_id: str) -> Optional[Dict[str, Any]]:
        for top in self._collections():
            if str(top.get("id") or "") == node_id:
                return top
            for child in top.get("children") or []:
                if isinstance(child, dict) and str(child.get("id") or "") == node_id:
                    return child
        return None

    def open_topic(self, title: str) -> None:
        """按今日计划里的题目标题打开写作。对不上就停在场景列表。"""
        wanted = (title or "").strip()
        if wanted:
            for top in self._collections():
                if not isinstance(top, dict):
                    continue
                for child in top.get("children") or []:
                    if isinstance(child, dict) and str(child.get("title") or "").strip() == wanted:
                        self._top_id = str(top.get("id") or "")
                        self._fill_topics(top)
                        self._open_editor(child)
                        return
        self._stack.setCurrentIndex(0)
        self._rebuild_cards()
        self.session_active.emit(False)

    def _open_top(self, node_id: str) -> None:
        node = self._find(node_id)
        if node is None:
            return
        self._top_id = node_id
        self._fill_topics(node)
        self._stack.setCurrentIndex(1)
        self.session_active.emit(False)

    def _fill_topics(self, node: Dict[str, Any]) -> None:
        self._topic_title.setText(str(node.get("title") or "未命名"))
        self._topic_list.clear()
        children = [c for c in (node.get("children") or []) if isinstance(c, dict)]
        from app.apps.english_learning.widgets.my_essays import (
            node_has_written_article,
            paint_written_item,
        )

        for child in children:
            title = str(child.get("title") or "未命名题目")
            item = QListWidgetItem(title)
            item.setData(Qt.UserRole, str(child.get("id") or ""))
            item.setToolTip(title)
            paint_written_item(item, node_has_written_article(child))
            self._topic_list.addItem(item)
        self._topic_empty.setVisible(not children)

    def _on_topic_clicked(self, item: QListWidgetItem) -> None:
        node = self._find(str(item.data(Qt.UserRole) or ""))
        if node is not None:
            self._open_editor(node)

    def open_article_fill(self, card: Dict[str, Any], topic: str, on_done=None,
                          on_change=None, context=None) -> None:
        """文章卡片全屏：留在小窗里，铺满当前页，不另开窗口。"""
        from app.apps.english_learning.widgets.cards import ArticleWriteSurface

        if self._article_page is not None:
            self._stack.removeWidget(self._article_page)
            self._article_page.deleteLater()
            self._article_page = None
        page = ArticleWriteSurface(card, topic or "", on_change=on_change, context=context)

        def _leave() -> None:
            self._stack.setCurrentIndex(2)
            if callable(on_done):
                on_done()

        page.exit_requested.connect(_leave)
        self._stack.addWidget(page)
        self._article_page = page
        self._stack.setCurrentWidget(page)
        self.session_active.emit(True)

    def open_knowledge_fill(self, card: Dict[str, Any], on_done=None, on_change=None) -> None:
        """知识卡全屏：留在小窗里，铺满当前页，不另开窗口。"""
        from app.apps.english_learning.widgets.cards import KnowledgeReadSurface

        if self._knowledge_page is not None:
            self._stack.removeWidget(self._knowledge_page)
            self._knowledge_page.deleteLater()
            self._knowledge_page = None
        page = KnowledgeReadSurface(card, on_change=on_change)
        back = self._stack.currentIndex()

        def _leave() -> None:
            self._stack.setCurrentIndex(back)
            if callable(on_done):
                on_done()
            self.session_active.emit(False)

        page.exit_requested.connect(_leave)
        self._stack.addWidget(page)
        self._knowledge_page = page
        self._stack.setCurrentWidget(page)
        self.session_active.emit(True)

    def flush_pending(self) -> None:
        editor = getattr(self, "_editor", None)
        if editor is not None:
            editor.flush()

    def _open_editor(self, node: Dict[str, Any]) -> None:
        editor = self._ensure_editor()
        editor.set_node(node, is_top=False)
        self._stack.setCurrentIndex(2)
        self.session_active.emit(True)

    def _back_home(self) -> None:
        self._stack.setCurrentIndex(0)
        self._rebuild_cards()
        self.session_active.emit(False)

    def _back_topics(self) -> None:
        editor = self._editor
        if editor is not None:
            editor.flush()
            if callable(self._on_save):
                self._on_save()
        node = self._find(self._top_id)
        if node is not None:
            self._fill_topics(node)
            self._stack.setCurrentIndex(1)
        else:
            self._back_home()
            return
        self.session_active.emit(False)

    def _add_top(self) -> None:
        node = {
            "id": elm.new_id("cn"),
            "title": "新场景",
            "category": "其他",
            "body": "",
            "blocks": [],
            "children": [],
        }
        self._collections().append(node)
        if callable(self._on_save):
            self._on_save()
        self._rebuild_cards()

    def _delete_top(self, node_id: str) -> None:
        data = self._writing()
        data["collections"] = [
            n for n in (data.get("collections") or [])
            if not (isinstance(n, dict) and str(n.get("id") or "") == node_id)
        ]
        if callable(self._on_save):
            self._on_save()
        self._rebuild_cards()

    def _add_topic(self) -> None:
        top = self._find(self._top_id)
        if not isinstance(top, dict):
            return
        child = {"id": elm.new_id("cc"), "title": "新题目", "body": "", "blocks": []}
        top.setdefault("children", []).append(child)
        if callable(self._on_save):
            self._on_save()
        self._fill_topics(top)
        self._open_editor(child)


def _extract_example(e: Any) -> str:
    if isinstance(e, str):
        return e
    if isinstance(e, dict):
        for k in ("en", "sentence", "text"):
            if e.get(k):
                return str(e.get(k))
    return ""
