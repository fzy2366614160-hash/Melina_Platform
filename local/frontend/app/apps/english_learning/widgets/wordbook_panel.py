# -*- coding: utf-8 -*-
"""
固定单词本应用（与「单词表」完全独立，数据定死、不可增删）。

- WordBookLauncher：首页词书列表（卡片网格），点击某词书进入场景
- WordBookView：词书场景，左=单词树（列表+检索），右=单词详情
  - 右侧详情通过有道爬取（后台线程，带 loading）
  - 星标反映「是否已在本地单词表收藏」：收藏=黄星，未收藏=无颜色
  - 点击单词即时切到右栏（不卡顿），查询未完成时星标显示 loading
  - 收藏/取消收藏只改动本地单词表，不影响词书本身

数据来源：data/word_books.json（由 data/build_word_books.py 从开源大纲词表生成）
"""

from __future__ import annotations

import json
import os
import random
import threading
import time
from datetime import date
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import QEvent, QSize, Qt, QThread, QTimer, Signal

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, font, label_css
from .learning_events import record, WORD_FILTERED, WORD_STUDIED
from PySide2.QtGui import QColor, QFontMetrics
from PySide2.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QInputDialog,
    QPlainTextEdit,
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
from app.apps.english_learning.unified_lookup import _fetch_youdao_word, classify_query, QueryKind
from app.apps.english_learning.widgets.mini_dict_popup import MiniDictPopup, invoke_owner, find_owner
from app.apps.english_learning.widgets.selectable_text import SelectableText
from app.apps.english_learning.widgets.spinner import Spinner
from app.apps.english_learning.widgets.word_detail_panel import _render_collins_section
from app.common.tts import TTSExampleGroup


# ── 「不考虑」状态：独立于个人词库(ws["words"]) 的专属存储 ──────────────────────────
# 单词书单词大多不在个人词库里。若只在 ws["words"] 的 consider 标志上记录，状态会
# 无处落库、导致左树绿✕不显示（这正是「之前标的词不变绿」的根因）。故按 (词书id, lemma)
# 单独存储「不考虑」集合，保证任意单词都能可靠标记与读取，且不污染个人词库。
def _ignore_store(ws: Dict[str, Any]) -> Dict[str, List[str]]:
    return ws.setdefault("wordbook_ignore", {})


def _ignored_lemmas(ws: Dict[str, Any], bid: str) -> set:
    lst = _ignore_store(ws).get(str(bid), []) or []
    return {str(x).strip().lower() for x in lst}


def book_filtered_count(ws: Dict[str, Any], bid: str, book_words: List[str]) -> int:
    """词书「已过滤」词数：过滤模式 cursor 在原始词表中的位置。

    cursor 存的是 lemma（已处理过的当前/上一词），其原始序号即已走过的词数
    （过滤模式顺序前进，cursor 之前的词都已被收藏或忽略处理过）。返回该序号，
    封皮据此展示「已过滤 X / 总数」。
    """
    from app.apps.english_learning.word_pools import filtered_lemmas

    return len(filtered_lemmas(ws, {"id": bid, "words": book_words}))


def _append_new_words_task(ws: Dict[str, Any], lemmas: List[str], source_name: str) -> None:
    """把词书里新加的生词写进今天的「生单词学习」任务，其它来源就会避开这些词。"""
    from datetime import date

    plan = ws.get("daily_plan")
    if not isinstance(plan, dict) or str(plan.get("date") or "") != date.today().isoformat():
        return
    task = None
    for item in plan.get("tasks") or []:
        if isinstance(item, dict) and item.get("kind") == "new_words":
            task = item
            break
    if task is None:
        return
    selected = task.setdefault("selected", [])
    have = {str(x.get("lemma") or "").strip().lower() for x in selected if isinstance(x, dict)}
    for lem in lemmas:
        key = str(lem).strip().lower()
        if not key or key in have:
            continue
        have.add(key)
        selected.append({"lemma": key, "book_id": None, "fav_type": "yellow", "source": source_name})


def _mark_ignored(ws: Dict[str, Any], bid: str, lemma: str) -> None:
    lem = lemma.strip().lower()
    if not lem:
        return
    d = _ignore_store(ws)
    key = str(bid)
    d.setdefault(key, [])
    if lem not in {str(x).strip().lower() for x in d[key]}:
        d[key].append(lem)


def mark_ignored_everywhere(ws: Dict[str, Any], lemma: str) -> List[str]:
    """在「所有包含该词的词书」中标记为不考虑（跨词书跟随）。

    例：四级书里把 complete 设为不考虑，六级等其它含 complete 的词书也跟随标记。
    词书单词列表定死，遍历全部词书判断 lemma 是否在其中即可。
    返回受影响（新被标记）的词书 id 列表（含原始 bid）。
    """
    lem = lemma.strip().lower()
    if not lem:
        return []
    affected: List[str] = []
    for bid in books_containing_lemma(lem):
        before = _ignored_lemmas(ws, bid)
        _mark_ignored(ws, bid, lem)
        if lem not in before:
            affected.append(bid)
    return affected


def unmark_ignored(ws: Dict[str, Any], bid: str, lemma: str) -> bool:
    """取消某词在某词书的「不考虑」标记（收藏即重设 consider 时调用）。

    返回是否真的发生过变更。
    """
    lem = lemma.strip().lower()
    if not lem:
        return False
    d = _ignore_store(ws)
    key = str(bid)
    lst = d.get(key)
    if not isinstance(lst, list):
        return False
    new = [x for x in lst if str(x).strip().lower() != lem]
    if len(new) != len(lst):
        d[key] = new
        return True
    return False


# ── 数据加载 ────────────────────────────────────────────────────────────────

_WORD_BOOKS_CACHE: Optional[List[Dict[str, Any]]] = None
_LEMMA_BOOK_INDEX: Optional[Dict[str, List[str]]] = None


def load_word_books() -> List[Dict[str, Any]]:
    """读取打包的固定词书数据（定死，不增删）。词表不变，只解析一次。"""
    global _WORD_BOOKS_CACHE
    if _WORD_BOOKS_CACHE is not None:
        return _WORD_BOOKS_CACHE
    if bool(getattr(__import__("sys"), "frozen", False)):
        from app.common.runtime_mode import bundle_dir

        path = os.path.join(bundle_dir(), "app", "apps", "english_learning", "data", "word_books.json")
    else:
        path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "data", "word_books.json"))
    books: List[Dict[str, Any]] = []
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            books = [b for b in (data.get("books") or []) if isinstance(b, dict)]
        except Exception:
            books = []
    _WORD_BOOKS_CACHE = books
    return books


def books_containing_lemma(lemma: str) -> List[str]:
    """lemma 出现在哪些词书里。索引只建一次，过滤时不再整表扫描。"""
    global _LEMMA_BOOK_INDEX
    lem = str(lemma or "").strip().lower()
    if not lem:
        return []
    if _LEMMA_BOOK_INDEX is None:
        index: Dict[str, List[str]] = {}
        for book in load_word_books():
            bid = str(book.get("id") or "")
            if not bid:
                continue
            for raw in book.get("words") or []:
                key = str(raw).strip().lower()
                if key:
                    index.setdefault(key, []).append(bid)
        _LEMMA_BOOK_INDEX = index
    return list(_LEMMA_BOOK_INDEX.get(lem, []))


def _star_word_example(ws: Dict[str, Any], lemma: str, en: str, zh: str) -> bool:
    """把例句写入单词的精选，不依赖主窗口。已有同一句则直接算成功。"""
    lemma = str(lemma or "").strip()
    en = str(en or "").strip()
    if not lemma or not en:
        return False
    words = ws.setdefault("words", [])
    if not isinstance(words, list):
        words = []
        ws["words"] = words
    word = elm.find_word_by_lemma(words, lemma)
    if word is None:
        word = elm.default_word_shell(lemma)
        word["favorited"] = False
        words.append(word)
    sentences = ws.setdefault("sentences_v2", [])
    if not isinstance(sentences, list):
        sentences = []
        ws["sentences_v2"] = sentences
    owned = {str(item) for item in (word.get("starred_example_ids") or [])}
    for sent in sentences:
        if (
            isinstance(sent, dict)
            and str(sent.get("id") or "") in owned
            and str(sent.get("en") or "").strip().lower() == en.lower()
        ):
            return True
    elm.add_starred_example(word, sentences, en, str(zh or "").strip(), dependency=lemma)
    return True


_EXAMPLE_TARGET = 10
_PREFETCH_AHEAD = 10
_PREFETCH_GAP = 6.0


def next_prefetch_lemma(pool: List[str], idx: int, ready: set, gave_up: set, ahead: int = _PREFETCH_AHEAD) -> str:
    """当前词之后、按顺序还没查好的第一个词。窗口是后面 ahead 个。"""
    start = max(0, idx) + 1
    window = list(pool)[start:start + max(0, ahead)]
    for lemma in window:
        if lemma in ready or lemma in gave_up:
            continue
        return str(lemma)
    return ""


def _usable_example_count(youdao: Dict[str, Any]) -> int:
    count = 0
    for ex in (youdao or {}).get("examples") or []:
        if isinstance(ex, dict) and str(ex.get("en") or "").strip():
            count += 1
    return count


def _has_meanings(data: Any) -> bool:
    """有可用释义。失败、超时、空结果都不算。"""
    if not isinstance(data, dict) or str(data.get("error") or "").strip():
        return False
    for item in data.get("meanings") or []:
        if isinstance(item, dict) and str(item.get("definition") or "").strip():
            return True
    return False


def _detail_cache_ready(data: Any) -> bool:
    """有释义，并且首页例句已经取到或确认过，才直接显示。空例句不能靠旧标记糊弄过去。"""
    if not _has_meanings(data):
        return False
    if _usable_example_count(data) > 0:
        return True
    return bool((data or {}).get("_homepage_examples_checked"))


def _store_youdao(cache: Dict[str, Any], lemma: str, youdao: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """成功才写入。失败时丢掉该词的旧失败记录，方便下一次重新请求。"""
    data = dict(youdao) if isinstance(youdao, dict) else {}
    head = str(data.get("headword") or "").strip().lower()
    if head.startswith("lj:"):
        head = head[3:].strip()
    if head and head != str(lemma or "").strip().lower():
        cache.pop(lemma, None)
        return None
    if not _has_meanings(data):
        cache.pop(lemma, None)
        return None
    data["_examples_checked"] = _usable_example_count(data) >= _EXAMPLE_TARGET
    cache[lemma] = data
    return data


class _FullWidthLabel(QLabel):
    """按实际列宽换行，高度跟行数走，不按整句不换行的宽度把右侧裁掉。"""

    def __init__(self, text: str, px: int, color: str, *, rich: bool = False) -> None:
        super().__init__()
        self.setWordWrap(True)
        self.setMinimumWidth(48)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        if rich:
            self.setTextFormat(Qt.RichText)
            self.setText(text)
            self.setStyleSheet("background:transparent; border:none;")
        else:
            self.setText(text)
            self.setStyleSheet(label_css(px, color))

    def minimumSizeHint(self) -> QSize:  # type: ignore[override]
        return QSize(48, self.fontMetrics().lineSpacing() + 4)

    def hasHeightForWidth(self) -> bool:  # type: ignore[override]
        return True

    def heightForWidth(self, width: int) -> int:  # type: ignore[override]
        return QLabel.heightForWidth(self, max(48, int(width)))

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        height = self.heightForWidth(max(48, self.width()))
        if height > 0 and self.maximumHeight() != height:
            self.setMaximumHeight(height)
            self.setMinimumHeight(height)


class _ColumnScroll(QScrollArea):
    """一列内容自己滚动。宽度跟视口走，高度按内容撑开，不和旁边那一列共用滚动条。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._syncing = False

    def sizeHint(self) -> QSize:  # type: ignore[override]
        # 列高跟窗口走，不能把三条例句的内容高度报成窗口的最小高度。
        return QSize(160, 120)

    def minimumSizeHint(self) -> QSize:  # type: ignore[override]
        return QSize(48, 48)

    def setWidget(self, widget: QWidget) -> None:  # noqa: N802
        super().setWidget(widget)
        if widget is not None:
            widget.setMinimumWidth(0)
            widget.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._sync_height()

    def event(self, event) -> bool:  # noqa: N802
        ok = super().event(event)
        if event.type() == QEvent.LayoutRequest:
            self._sync_height()
        return ok

    def _sync_height(self) -> None:
        if self._syncing:
            return
        content = self.widget()
        lay = content.layout() if content is not None else None
        width = self.viewport().width()
        if lay is None or width <= 0:
            return
        if lay.hasHeightForWidth():
            height = lay.heightForWidth(width)
        else:
            height = content.sizeHint().height()
        height = max(int(height), content.sizeHint().height())
        if height <= 0 or content.minimumHeight() == height:
            return
        bar = self.verticalScrollBar()
        kept = bar.value()
        self._syncing = True
        try:
            content.setMinimumHeight(height)
            bar.setValue(min(kept, bar.maximum()))
        finally:
            self._syncing = False


def _build_example_card(en: str, zh: str, *, on_star, on_select, en_px: int, zh_px: int) -> QFrame:
    """例句卡片：英文和译文都占满这一列，「加入精选」单独放在下面。"""
    card = QFrame()
    card.setObjectName("ExampleCard")
    card.setMinimumWidth(0)
    card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
    card.setStyleSheet(
        "#ExampleCard { background:#1e293b; border:none; border-radius:8px; }"
    )
    lay = QVBoxLayout(card)
    lay.setContentsMargins(10, 8, 10, 8)
    lay.setSpacing(6)
    en_lab = SelectableText(en, font_size=en_px, color="#e2e8f0")
    en_lab.word_selected.connect(on_select)
    lay.addWidget(en_lab)
    if zh:
        zh_lab = _FullWidthLabel(zh, zh_px, "#94a3b8")
        lay.addWidget(zh_lab)
    btn_row = QHBoxLayout()
    btn_row.setContentsMargins(0, 0, 0, 0)
    btn_row.addStretch(1)
    btn_add = QPushButton("加入精选")
    btn_add.setCursor(Qt.PointingHandCursor)
    btn_add.setFocusPolicy(Qt.NoFocus)
    btn_add.setFixedSize(120, 36)
    btn_add.setStyleSheet(
        "QPushButton { background:transparent; color:#93c5fd; border:1px solid #334155; "
        "border-radius:6px; padding:0px 10px; font-size:" + str(FONT_XS) + "px; }"
        "QPushButton:hover { background:#0f172a; }"
    )
    btn_add.clicked.connect(lambda _=False, e=en, z=zh, b=btn_add: on_star(e, z, b))
    btn_row.addWidget(btn_add, 0, Qt.AlignRight)
    lay.addLayout(btn_row)
    return card


def study_copies_ready(text: str, lemma: str) -> tuple:
    """学习模式抄写校验。至少三遍且每一遍都与当前单词一致，多抄几遍也可以。"""
    target = " ".join(str(lemma or "").strip().lower().split())
    tokens = [part.strip().lower() for part in str(text or "").replace("\u3000", " ").split() if part.strip()]
    if not target:
        return False, "没有当前单词。"
    wrong = [tok for tok in tokens if tok != target]
    correct = len(tokens) - len(wrong)
    if wrong:
        shown = "、".join(wrong[:3])
        return False, f"有写错的：{shown}"
    if correct < 3:
        left = 3 - correct
        return False, f"再抄 {left} 遍。空格或回车分开，多抄也行。"
    return True, "三遍都对，可以点会或不会。"


def _fav_lemma_set(ws: Dict[str, Any]) -> set:
    """本地单词表中已收藏(黄星)的词元集合（小写）。"""
    out = set()
    for w in (ws.get("words") or []):
        if isinstance(w, dict) and w.get("favorited"):
            t = str(w.get("lemma", "")).strip().lower()
            if t:
                out.add(t)
    return out


# ── 后台爬取线程 ──────────────────────────────────────────────────────────────

class WordBookCrawlerThread(QThread):
    """后台爬取有道 + 本地收藏判定，避免点击卡顿。"""

    result_ready = Signal(str, dict, bool)  # lemma, youdao_dict, local_favorited

    def __init__(self, ws: Dict[str, Any], lemma: str, parent=None) -> None:
        super().__init__(parent)
        self._ws = ws
        self._lemma = lemma

    def run(self) -> None:
        try:
            youdao = _fetch_youdao_word(self._lemma)
        except Exception:
            youdao = {"lemma": self._lemma, "meanings": [], "examples": [], "error": "crawl_failed"}
        fav = bool(str(self._lemma).strip().lower() in _fav_lemma_set(self._ws))
        self.result_ready.emit(self._lemma, youdao, fav)


# ── 词书列表（首页） ──────────────────────────────────────────────────────────

class WordBookLauncher(QWidget):
    """首页词书卡片网格；点击进入词书场景。"""

    book_selected = Signal(str)

    def __init__(
        self,
        workspace: Dict[str, Any],
        on_favorite_toggle: Callable[[str, bool], bool],
        on_save: Callable[[], None] = lambda: None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._on_fav = on_favorite_toggle
        self._on_save = on_save
        self._books = load_word_books()

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        title = QLabel("单词书")
        title.setStyleSheet(label_css(FONT_PAGE, "#e2e8f0", weight=800))
        root.addWidget(title)
        sub = QLabel("点击词书查看单词，详情由有道爬取；星标表示是否已收藏到本地单词表。")
        sub.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        root.addWidget(sub)

        # 词书场景视图（page1）
        self._view = WordBookView(
            workspace,
            on_back=self.show_launcher,
            on_favorite_toggle=self._on_fav,
            on_save=self._on_save,
        )

        # 词书封面网格（page0）：固定宽高书封，自适应列数
        page0 = QWidget()
        p0 = QVBoxLayout(page0)
        p0.setContentsMargins(0, 0, 0, 0)
        p0.setSpacing(8)

        # 单词书应用只保留「过滤模式 + 学习模式」，不再提供复习/测试入口

        self._cover_scroll = QScrollArea()
        self._cover_scroll.setWidgetResizable(True)
        self._cover_scroll.setFrameShape(QFrame.NoFrame)
        self._cover_scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        self._cover_inner = QWidget()
        self._cover_grid = QGridLayout(self._cover_inner)
        self._cover_grid.setContentsMargins(14, 14, 14, 14)
        self._cover_grid.setSpacing(14)
        self._cover_scroll.setWidget(self._cover_inner)
        p0.addWidget(self._cover_scroll, 1)

        self._covers: Dict[str, "_BookCover"] = {}
        self._cur_cols = 0
        self._build_covers()
        self.refresh_stats(self._ws)

        # 堆叠：0=封面网格，1=词书场景
        self._stack = QStackedWidget()
        self._stack.addWidget(page0)
        self._stack.addWidget(self._view)
        root.addWidget(self._stack, 1)

    def _cover_cols(self) -> int:
        w = (self._cover_scroll.viewport().width() if getattr(self, "_cover_scroll", None) else 0) or self.width() or 800
        return max(2, (int(w) - 32) // (_BookCover.COVER_W + 16))

    def _build_covers(self) -> None:
        """按当前宽度重建封面网格（固定宽高书封，自适应列数）。"""
        for i in reversed(range(self._cover_grid.count())):
            it = self._cover_grid.takeAt(i)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        self._covers = {}
        cols = self._cover_cols()
        self._cur_cols = cols
        for i, b in enumerate(self._books):
            r, c = divmod(i, cols)
            cov = _BookCover(b)
            cov.clicked.connect(lambda _=False, bid=b["id"]: self._on_card_clicked(bid))
            self._cover_grid.addWidget(cov, r, c)
            self._covers[b["id"]] = cov

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if getattr(self, "_cover_grid", None) is None:
            return
        new_cols = self._cover_cols()
        if getattr(self, "_cur_cols", 0) != new_cols:
            self._build_covers()

    def _on_card_clicked(self, book_id: str) -> None:
        book = next((b for b in self._books if b["id"] == book_id), None)
        if not book:
            return
        self._view.load_book(book)
        self._stack.setCurrentIndex(1)

    def show_launcher(self) -> None:
        self.refresh_stats(self._ws)
        self._stack.setCurrentIndex(0)

    def refresh_stats(self, ws: Dict[str, Any]) -> None:
        """刷新各词书「已过滤 X / 总数」统计（进展来自过滤模式 cursor 位置）。"""
        self._ws = ws
        for bid, cov in self._covers.items():
            book = next((b for b in self._books if b["id"] == bid), None)
            if not book:
                continue
            words = book.get("words") or []
            cnt = book_filtered_count(ws, bid, words)
            cov.set_progress(cnt, len(words))

    def _launch_global_review(self) -> None:
        """单词书复习入口已移除：单词书应用只保留过滤模式 + 学习模式。"""
        QMessageBox.information(
            self, "提示",
            "单词书复习已合并到「学习模式」（过滤模式下点「加入到复习」后，"
            "在「学习模式」中按复习集合抽取练习）。",
        )


class _BookCover(QFrame):
    """单词书封面（固定宽高，书形）。"""

    clicked = Signal(str)

    COVER_W = 300
    COVER_H = 450

    # 各词书封面配色（渐变起止色）
    _THEMES = {
        "cet4": ("#2563eb", "#1e3a8a"),
        "cet6": ("#0891b2", "#155e75"),
        "tem8": ("#7c3aed", "#4c1d95"),
        "ielts": ("#db2777", "#9d174d"),
        "toefl": ("#ea580c", "#9a3412"),
        "gre": ("#dc2626", "#7f1d1d"),
    }

    def __init__(self, book: Dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self._book_id = book.get("id", "")
        self.setFixedSize(self.COVER_W, self.COVER_H)
        self.setCursor(Qt.PointingHandCursor)
        c1, c2 = self._THEMES.get(self._book_id, ("#334155", "#1e293b"))
        self.setStyleSheet(
            "QFrame {{ background:qlineargradient(x1:0,y1:0,x2:0.85,y2:1,"
            "stop:0 {c1}, stop:1 {c2}); border:none; border-radius:8px; }}"
            "QFrame:hover {{ border:2px solid #fbbf24; }}".format(c1=c1, c2=c2)
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 16, 12, 14)
        lay.setSpacing(8)

        tag = QLabel("单词书")
        tag.setStyleSheet(label_css(FONT_XS, "rgba(255,255,255,0.7)"))
        lay.addWidget(tag, 0)

        name = QLabel(book.get("name", ""))
        name.setStyleSheet(label_css(FONT_EMPH, "#fff", weight=800))
        name.setWordWrap(True)
        lay.addWidget(name, 1)

        total = len(book.get("words") or [])
        self._prog = QLabel(f"已过滤 0 / {total}")
        self._prog.setStyleSheet(label_css(FONT_XS, "rgba(255,255,255,0.85)"))
        lay.addWidget(self._prog, 0)

        self._bar = QFrame()
        self._bar.setFixedHeight(4)
        self._bar.setStyleSheet("QFrame { background:rgba(255,255,255,0.22); border-radius:2px; }")
        lay.addWidget(self._bar, 0)

    def set_progress(self, filtered: int, total: int) -> None:
        self._prog.setText(f"已过滤 {filtered} / {total}")
        ratio = (filtered / total) if total else 0
        self._bar.setStyleSheet(
            "QFrame {{ background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            "stop:0 #fbbf24, stop:{ratio} #fbbf24,"
            "stop:{ratio} rgba(255,255,255,0.22), stop:1 rgba(255,255,255,0.22));"
            "border-radius:2px; }}".format(ratio=f"{ratio:.3f}")
        )

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self._book_id)
        super().mousePressEvent(event)


class _MoreCover(QFrame):
    """单词书区域末尾的「更多」入口，尺寸与封面一致。"""

    clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(_BookCover.COVER_W, _BookCover.COVER_H)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(
            "QFrame { background:#1e293b; border:1px dashed #475569; border-radius:8px; }"
            "QFrame:hover { border:2px solid #3b82f6; }"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lab = QLabel("更多 ›")
        lab.setAlignment(Qt.AlignCenter)
        lab.setStyleSheet(label_css(FONT_EMPH, "#93c5fd", weight=800))
        lay.addWidget(lab)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class _AddWordsPreviewDialog(QDialog):
    """新增单词书单词：先浏览将要加入今日计划的单词列表，确认后再添加。"""

    def __init__(self, lemmas: List[str], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("新增单词预览")
        self.setMinimumSize(420, 480)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        tip = QLabel(f"以下 {len(lemmas)} 个单词将被添加到「今日计划」：")
        tip.setWordWrap(True)
        tip.setStyleSheet(label_css(FONT_XS, "#cbd5e1"))
        root.addWidget(tip)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(
            "QScrollArea { background:#0f172a; border:1px solid #334155; border-radius:8px; }"
        )
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(6)
        for lem in lemmas:
            lab = QLabel(str(lem))
            lab.setStyleSheet(label_css(FONT_BODY, "#e2e8f0", extra="padding:4px 6px"))
            lay.addWidget(lab)
        lay.addStretch(1)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        add = QPushButton("添加到今日计划")
        add.setMinimumHeight(40)
        add.setCursor(Qt.PointingHandCursor)
        add.setStyleSheet(el_theme.btn_primary_qss())
        add.clicked.connect(self.accept)
        btn_row.addWidget(add, 0)
        cancel = QPushButton("取消")
        cancel.setMinimumHeight(40)
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.setStyleSheet(el_theme.btn_ghost_qss())
        cancel.clicked.connect(self.reject)
        btn_row.addWidget(cancel, 0)
        btn_row.addStretch(1)
        root.addLayout(btn_row)


class BookShelf(QWidget):
    """主页「单词书」：只放已设为学习的词书，封面完整露出，多出来的向右滚动。"""

    book_clicked = Signal(str)
    more_clicked = Signal()

    def __init__(self, books: List[Dict[str, Any]], parent=None) -> None:
        super().__init__(parent)
        self._books = list(books)
        self._shown_ids: List[str] = []
        self.setObjectName("BookShelf")
        self.setStyleSheet(
            "#BookShelf { background:#0b1220; border:1px solid #334155; border-radius:10px; }"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(0)

        self._scroll = QScrollArea()
        self._scroll.setObjectName("BookShelfScroll")
        self._scroll.setWidgetResizable(False)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setStyleSheet("#BookShelfScroll { background:transparent; border:none; }")
        self._inner = QWidget()
        self._row = QHBoxLayout(self._inner)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(14)
        self._scroll.setWidget(self._inner)
        root.addWidget(self._scroll, 1)
        self._covers: Dict[str, "_BookCover"] = {}
        self._fit_height(False)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._covers:
            self._pin_inner_size()

    def _fit_height(self, has_books: bool) -> None:
        if not has_books:
            self.setFixedHeight(int(FONT_BODY * 1.6) + 36)
            return
        bar = self._scroll.horizontalScrollBar().sizeHint().height()
        self._inner.setFixedHeight(_BookCover.COVER_H)
        self.setFixedHeight(_BookCover.COVER_H + 20 + bar + 8)

    def _pin_inner_size(self) -> None:
        """滚动区不会跟着子控件变宽。封面加进去之后要把内容宽度写死，否则主页只剩一块空白。"""
        hint = self._row.sizeHint()
        width = max(int(hint.width()), _BookCover.COVER_W)
        height = _BookCover.COVER_H
        self._inner.setMinimumSize(width, height)
        self._inner.resize(width, height)

    def _clear_row(self) -> None:
        while self._row.count():
            item = self._row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._covers = {}

    def _show_books(self, books: List[Dict[str, Any]]) -> None:
        self._clear_row()
        if not books:
            self._inner.setMinimumSize(0, 0)
            self._inner.setMaximumSize(16777215, 16777215)
            self._scroll.setWidgetResizable(True)
            self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            tip = QLabel("还没有设为学习的单词书。到「单词书」里打开一本，点「设为学习」。")
            tip.setWordWrap(True)
            tip.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
            self._row.addWidget(tip, 1)
            self._fit_height(False)
            return
        self._scroll.setWidgetResizable(False)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        for book in books:
            cov = _BookCover(book)
            bid = str(book.get("id") or "")
            cov.clicked.connect(lambda _=False, book_id=bid: self.book_clicked.emit(book_id))
            self._row.addWidget(cov, 0)
            self._covers[bid] = cov
        self._row.addStretch(1)
        self._fit_height(True)
        self._pin_inner_size()

    def refresh_stats(self, ws: Dict[str, Any]) -> None:
        """只展示已设为学习的词书，并刷新「已过滤」进度。"""
        shown = [
            book for book in self._books
            if elm.is_wordbook_learning(ws, str(book.get("id") or ""))
        ]
        ids = [str(book.get("id") or "") for book in shown]
        if ids != self._shown_ids:
            self._shown_ids = ids
            self._show_books(shown)
        for bid, cov in self._covers.items():
            book = next((b for b in self._books if b["id"] == bid), None)
            if not book:
                continue
            words = book.get("words") or []
            cov.set_progress(book_filtered_count(ws, bid, words), len(words))


# ── 词书场景（左单词树 + 右详情） ──────────────────────────────────────────────

class WordBookView(QWidget):
    """词书场景：左=单词树，右=有道详情 + 本地收藏星标。"""

    def __init__(
        self,
        workspace: Dict[str, Any],
        on_back: Callable[[], None],
        on_favorite_toggle: Callable[[str, bool], bool],
        on_save: Callable[[], None] = lambda: None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._on_back = on_back
        self._on_fav = on_favorite_toggle
        self._on_save = on_save
        self._book: Optional[Dict[str, Any]] = None
        self._current_lemma = ""
        self._current_fav_type = ""
        self._last_youdao: Dict[str, Any] = {}
        self._items: Dict[str, QListWidgetItem] = {}
        self._thread: Optional[WordBookCrawlerThread] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 浏览根（顶栏 + 工具条 + 主体），作为二级页面的第 0 页
        self._browse_root = QWidget()
        brows = QVBoxLayout(self._browse_root)
        brows.setContentsMargins(0, 0, 0, 0)
        brows.setSpacing(0)

        # 顶栏
        top = QHBoxLayout()
        top.setContentsMargins(12, 10, 12, 10)
        top.setSpacing(10)
        back = QPushButton("← 返回单词书")
        back.setStyleSheet(el_theme.btn_ghost_qss())
        back.setMinimumHeight(34)
        back.clicked.connect(lambda: self._on_back())
        top.addWidget(back, 0)
        self._title = QLabel("")
        self._title.setStyleSheet(label_css(FONT_H3, "#e2e8f0", weight=800))
        top.addWidget(self._title, 1)
        # 单词书「学习状态」开关（细致模式计划生成时只列学习中的词书）
        self._learn_btn = QPushButton("设为学习")
        self._learn_btn.setCheckable(True)
        self._learn_btn.setMinimumHeight(int(round(FONT_BODY * 1.6 + 8)))
        self._learn_btn.setCursor(Qt.PointingHandCursor)
        self._learn_btn.setStyleSheet(self._mode_btn_qss(False))
        self._learn_btn.clicked.connect(self._toggle_learning)
        top.addWidget(self._learn_btn, 0)
        brows.addLayout(top)

        # 模式工具条：过滤模式 + 学习模式（点击即进入全屏会话页，不再弹窗）
        tool = QHBoxLayout()
        tool.setContentsMargins(12, 0, 12, 8)
        tool.setSpacing(8)
        self._filter_btn = QPushButton("过滤模式")
        self._filter_btn.setMinimumHeight(int(round(FONT_BODY * 1.6 + 8)))
        self._filter_btn.setCursor(Qt.PointingHandCursor)
        self._filter_btn.setStyleSheet(self._mode_btn_qss(False))
        self._filter_btn.clicked.connect(lambda _=False: self._open_session("filter"))
        tool.addWidget(self._filter_btn, 0)
        # 单词学习只能在「今日计划」里进入；词书内改为「新增单词书单词」，
        # 即向今日计划再添加本词书的可学单词（与已选考核词不重复、未被艾宾浩斯封锁）。
        self._add_words_btn = QPushButton("新增单词书单词")
        self._add_words_btn.setMinimumHeight(int(round(FONT_BODY * 1.6 + 8)))
        self._add_words_btn.setCursor(Qt.PointingHandCursor)
        self._add_words_btn.setStyleSheet(self._mode_btn_qss(False))
        self._add_words_btn.clicked.connect(lambda _=False: self._add_book_words_to_plan())
        tool.addWidget(self._add_words_btn, 0)
        tool.addStretch(1)
        brows.addLayout(tool)

        # 主体：左树 | 白线 | 右详情
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)

        left = QWidget()
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(8, 0, 8, 8)
        left_lay.setSpacing(6)

        # 单词书应用：左树始终按「本词书」展示（收藏分类 tab 属于「单词表」应用）
        self._mode = "book"

        # 隐藏不考虑的单词（仅本词书模式有效，过滤/学习模式用）
        self._hide_ignored = QCheckBox("隐藏不考虑的单词")
        self._hide_ignored.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        self._hide_ignored.stateChanged.connect(self._reload_list)
        left_lay.addWidget(self._hide_ignored, 0)

        self._filter = QLineEdit()
        self._filter.setPlaceholderText("检索本词书单词…")
        self._filter.setStyleSheet(el_theme.dialog_input_qss())
        self._filter.setMinimumHeight(34)
        self._filter.textChanged.connect(self._apply_filter)
        left_lay.addWidget(self._filter)
        self._list = QListWidget()
        self._list.setStyleSheet(
            "QListWidget { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; font-size:" + str(FONT_BODY) + "px; padding:4px; }"
            "QListWidget::item { padding:4px 6px; border-radius:6px; min-height:28px; }"
            "QListWidget::item:selected { background:#1e3a8a; color:#f8fafc; }"
            "QListWidget::item:hover { background:#1e293b; }"
        )
        self._list.currentItemChanged.connect(self._on_word_changed)
        left_lay.addWidget(self._list, 1)
        split.addWidget(left)

        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setStyleSheet("QFrame { background:#334155; max-width:1px; }")
        split.addWidget(sep)

        right = QWidget()
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(8, 0, 8, 8)
        right_lay.setSpacing(8)

        # 右栏头部：单词 + 星标（loading / 黄 / 红 / 无）
        head = QHBoxLayout()
        head.setSpacing(8)
        self._word_lab = QLabel("")
        self._word_lab.setWordWrap(True)
        self._word_lab.setMinimumWidth(0)
        self._word_lab.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._word_lab.setStyleSheet(label_css(FONT_PAGE, "#e2e8f0", weight=800))
        head.addWidget(self._word_lab, 1)
        self._star_spin = Spinner(size=20)
        self._star_spin.setVisible(False)
        head.addWidget(self._star_spin, 0)
        # 黄色星标（检索收藏，默认）
        self._star_btn = QPushButton("☆")
        self._star_btn.setFixedSize(44, 44)
        self._star_btn.setCursor(Qt.PointingHandCursor)
        self._star_btn.setStyleSheet(
            "QPushButton { background:transparent; color:#64748b; border:none; font-size:" + str(FONT_H2) + "px; padding:0; margin:0; }"
            "QPushButton:hover:!disabled { color:#fbbf24; }"
            "QPushButton:disabled { color:#475569; }"
        )
        self._star_btn.clicked.connect(lambda: self._on_star_clicked("yellow"))
        head.addWidget(self._star_btn, 0)
        # 红色星标（应用加强型）
        self._star_red_btn = QPushButton("☆")
        self._star_red_btn.setFixedSize(44, 44)
        self._star_red_btn.setCursor(Qt.PointingHandCursor)
        self._star_red_btn.setStyleSheet(
            "QPushButton { background:transparent; color:#64748b; border:none; font-size:" + str(FONT_H2) + "px; padding:0; margin:0; }"
            "QPushButton:hover:!disabled { color:#ef4444; }"
            "QPushButton:disabled { color:#475569; }"
        )
        self._star_red_btn.clicked.connect(lambda: self._on_star_clicked("red"))
        head.addWidget(self._star_red_btn, 0)
        right_lay.addLayout(head)

        self._detail_scroll = QScrollArea()
        self._detail_scroll.setWidgetResizable(True)
        self._detail_scroll.setFrameShape(QFrame.NoFrame)
        self._detail_scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        self._detail_inner = QWidget()
        self._detail_inner.setStyleSheet("background:transparent;")
        self._detail_lay = QVBoxLayout(self._detail_inner)
        self._detail_lay.setContentsMargins(0, 0, 0, 0)
        self._detail_lay.setSpacing(10)
        self._detail_scroll.setWidget(self._detail_inner)
        right_lay.addWidget(self._detail_scroll, 1)
        split.addWidget(right)

        split.setSizes([300, 1, 640])
        split.handle(1).setEnabled(False)
        split.handle(2).setEnabled(False)
        brows.addWidget(split, 1)

        # 二级页面：0=浏览（左树+右详情），1=会话（过滤/学习，全屏）
        self._page_stack = QStackedWidget()
        self._page_stack.addWidget(self._browse_root)
        self._session_page: Optional["WordbookSessionPage"] = None
        root.addWidget(self._page_stack, 1)

        self._show_placeholder()

    # ── 加载词书 ──

    def load_book(self, book: Dict[str, Any]) -> None:
        self._book = book
        self._title.setText(book.get("name", ""))
        self._filter.clear()
        # 重置过滤模式按钮态（每次进入词书）
        self._filter_btn.setStyleSheet(self._mode_btn_qss(False))
        # 同步「学习状态」开关
        self._sync_learn_btn()
        # 迁移：早期「不考虑」只写进了 ws["words"].consider（且单词书单词大多不在个人词库、
        # 状态常丢失）。把已落库且属于本词书的可恢复部分并入专属忽略集。
        self._migrate_ignored(book)
        # 左树始终展示本词书单词
        self._reload_list()
        self._show_placeholder()

    def _migrate_ignored(self, book: Dict[str, Any]) -> None:
        """把 ws["words"] 中 consider==False 且属于本词书的词并入专属忽略存储。"""
        bid = str(book.get("id", ""))
        book_lemmas = {
            str(w).strip().lower() for w in (book.get("words") or []) if str(w).strip()
        }
        if not book_lemmas:
            return
        for w in (self._ws.get("words") or []):
            if isinstance(w, dict) and not w.get("consider", True):
                lem = str(w.get("lemma", "")).strip().lower()
                if lem and lem in book_lemmas:
                    _mark_ignored(self._ws, bid, lem)

    # ── 左树模式切换 ──

    def _mode_btn_qss(self, checked: bool) -> str:
        if checked:
            return (
                "QPushButton { background:#1e3a8a; color:#f8fafc; border:1px solid #3b82f6;"
                " border-radius:6px; font-size:" + str(FONT_XS) + "px; font-weight:700; padding:4px 8px; }"
            )
        return (
            "QPushButton { background:#0f172a; color:#cbd5e1; border:1px solid #334155;"
            " border-radius:6px; font-size:" + str(FONT_XS) + "px; padding:4px 8px; }"
            "QPushButton:hover { border-color:#3b82f6; }"
        )

    def _reload_list(self) -> None:
        self._load_book_list()

    def _is_ignored(self, lemma: str) -> bool:
        """该词是否已被「不考虑」（读专属忽略存储，与个人词库成员无关）。"""
        return lemma.strip().lower() in _ignored_lemmas(self._ws, self._book.get("id", ""))

    def _book_star_info(self, wrec: Optional[Dict[str, Any]], lemma: str = "") -> tuple:
        """返回 (前缀, 颜色) 用于左树标记。

        四种状态：
        ① 未收藏 → 无星，默认色
        ② 外部收藏（fav_source==search）→ 白星 ☆
        ③ 忽略（不考虑）→ 绿色 ✕
        ④ 词书收藏（fav_source 为 wordbook/filter，红黄统一）→ 黄星 ★
        """
        if self._is_ignored(lemma):
            return ("✕ ", "#22c55e")  # 状态③：不再考虑
        if wrec is not None and wrec.get("favorited"):
            src = elm.fav_source_of(wrec)
            if src == "search":
                return ("☆ ", "#cbd5e1")  # 状态②：外部收藏（白星）
            if elm.fav_type_of(wrec) == "red":
                return ("★ ", "#ef4444")  # 状态④a：应用增强（红星）
            return ("★ ", "#fbbf24")  # 状态④b：词书收藏（黄星）
        return ("", "#e2e8f0")  # 状态①：未收藏

    def _load_book_list(self) -> None:
        """本词书模式：列出词书单词（隐藏 consider=False 的节点），按四态标星。"""
        self._list.blockSignals(True)
        self._list.clear()
        self._items = {}
        book = self._book
        if book is None:
            self._list.blockSignals(False)
            return
        hide = self._hide_ignored.isChecked()
        for w in book.get("words") or []:
            lemma = str(w)
            low = lemma.strip().lower()
            wrec = elm.find_word_by_lemma(self._ws.get("words") or [], lemma)
            if hide and self._is_ignored(lemma):
                continue
            prefix, color = self._book_star_info(wrec, lemma)
            item = QListWidgetItem(prefix + lemma)
            item.setData(Qt.UserRole, lemma)
            item.setForeground(QColor(color))
            self._list.addItem(item)
            self._items[low] = item
        self._list.blockSignals(False)

    def _apply_filter(self, text: str) -> None:
        t = text.strip().lower()
        for i in range(self._list.count()):
            it = self._list.item(i)
            lem = str(it.data(Qt.UserRole) or "")
            it.setHidden(bool(t) and t not in lem.lower())

    def _on_word_changed(self, cur: Optional[QListWidgetItem], _prev) -> None:
        if not cur:
            return
        lemma = str(cur.data(Qt.UserRole) or "")
        if lemma:
            self._select_word(lemma)

    # ── 选中单词：即时切右栏 + 后台查询 ──

    def _select_word(self, lemma: str) -> None:
        self._current_lemma = lemma
        self._word_lab.setText(lemma)
        # 星标 loading
        self._star_spin.setVisible(True)
        self._star_btn.setVisible(False)
        # 详情 loading
        self._clear_detail()
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(Spinner(size=24), 0)
        lab = QLabel("正在查询有道 / 本地收藏状态…")
        lab.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
        row.addWidget(lab, 0)
        row.addStretch(1)
        wrap = QWidget()
        wrap.setLayout(row)
        self._detail_lay.addWidget(wrap)

        # 后台线程
        if self._thread and self._thread.isRunning():
            self._thread.quit()
        self._thread = WordBookCrawlerThread(self._ws, lemma, parent=self)
        self._thread.result_ready.connect(self._on_result)
        self._thread.start()

    def _on_result(self, lemma: str, youdao: Dict[str, Any], local_fav: bool) -> None:
        if lemma != self._current_lemma:
            return
        w = elm.find_word_by_lemma(self._ws.get("words") or [], lemma)
        ft = elm.fav_type_of(w) if w else ""
        self._current_fav_type = ft
        self._last_youdao = youdao
        self._set_star(ft)
        self._render_detail(youdao)

    # ── 星标（黄=检索收藏 / 红=应用加强型，二选一） ──

    def _fav_source_for(self) -> str:
        """在词书浏览中收藏 → wordbook；收藏模式视图下 → search。"""
        return "wordbook" if self._book is not None else "search"

    def _set_star(self, fav_type: str) -> None:
        self._star_spin.setVisible(False)
        self._star_btn.setVisible(True)
        self._star_red_btn.setVisible(True)
        ft = fav_type or ""
        if ft == "yellow":
            y_text, y_color, y_enabled = "★", "#fbbf24", True
        elif ft == "red":
            y_text, y_color, y_enabled = "★", "#64748b", False  # 黄星被红星封锁
        else:
            y_text, y_color, y_enabled = "☆", "#64748b", True
        self._star_btn.setText(y_text)
        self._star_btn.setEnabled(y_enabled)
        self._star_btn.setStyleSheet(
            "QPushButton { background:transparent; color:" + y_color + "; border:none; font-size:" + str(FONT_PAGE) + "px; }"
            "QPushButton:hover:!disabled { color:#fbbf24; }"
            "QPushButton:disabled { color:#475569; }"
        )
        if ft == "red":
            r_text, r_color, r_enabled = "★", "#ef4444", True
        else:
            r_text, r_color, r_enabled = "☆", "#64748b", True
        self._star_red_btn.setText(r_text)
        self._star_red_btn.setEnabled(r_enabled)
        self._star_red_btn.setStyleSheet(
            "QPushButton { background:transparent; color:" + r_color + "; border:none; font-size:" + str(FONT_PAGE) + "px; }"
            "QPushButton:hover:!disabled { color:#ef4444; }"
            "QPushButton:disabled { color:#475569; }"
        )
        self._star_btn.setProperty("fav", ft in ("yellow", "red"))
        self._star_red_btn.setProperty("fav", ft == "red")

    def _on_star_clicked(self, which: str) -> None:
        if not self._current_lemma:
            return
        ft = self._current_fav_type
        if which == "yellow":
            if ft == "red":
                return  # 已被红星封锁，黄星不可点
            if ft == "yellow":
                want, new_type, src = False, "", ""
            else:
                want, new_type, src = True, "yellow", self._fav_source_for()
        else:  # red
            if ft == "red":
                want, new_type, src = False, "", ""
            else:
                want, new_type, src = True, "red", self._fav_source_for()
        ok = self._on_fav(self._current_lemma, want, new_type, src)
        if not ok and want:
            return
        self._current_fav_type = new_type
        self._set_star(new_type)
        self._sync_list_marker(self._current_lemma, new_type)
        if want:
            # 收藏即重设 consider：清除「不考虑」标记，并刷新详情按钮态
            unmark_ignored(self._ws, self._book.get("id", ""), self._current_lemma)
            self._sync_ignore_in_list(self._current_lemma)
            if callable(self._on_save):
                self._on_save()
            self._render_detail(self._last_youdao)

    def _sync_list_marker(self, lemma: str, fav_type: str) -> None:
        """收藏状态变化后同步左树标记（四态星标）。"""
        item = self._items.get(lemma.lower())
        if item is not None:
            wrec = elm.find_word_by_lemma(self._ws.get("words") or [], lemma)
            prefix, color = self._book_star_info(wrec)
            item.setText(prefix + lemma)
            item.setForeground(QColor(color))

    def _toggle_learning(self) -> None:
        """词书「学习状态」开关：开启后该词书出现在细致模式计划生成的可选词书列表。"""
        if not self._book:
            return
        bid = self._book.get("id", "")
        on = not elm.is_wordbook_learning(self._ws, bid)
        elm.set_wordbook_learning(self._ws, bid, on)
        self._on_save()
        self._sync_learn_btn()

    def _sync_learn_btn(self) -> None:
        on = bool(self._book and elm.is_wordbook_learning(self._ws, self._book.get("id", "")))
        self._learn_btn.setChecked(on)
        self._learn_btn.setText("✓ 学习中" if on else "设为学习")
        self._learn_btn.setStyleSheet(self._mode_btn_qss(on))

    # ── 学习 / 复习 / 测试会话（全屏页面路由） ──

    def _open_session(self, mode: str) -> None:
        """打开过滤 / 学习 顺序播放会话：在应用内全屏切换页面，而非弹窗。"""
        if not self._book:
            return
        # 若会话页已存在则复用，否则新建并挂到第 1 页
        if self._session_page is None:
            self._session_page = WordbookSessionPage(
                self._ws, self._book, mode,
                on_favorite_toggle=self._on_fav,
                on_save=self._on_save,
                on_ignore_sync=self._sync_ignore_in_list,
                on_back=self._exit_session,
                parent=self,
            )
            self._page_stack.addWidget(self._session_page)
        else:
            self._session_page.reset(self._book, mode)
        self._page_stack.setCurrentWidget(self._session_page)

    def _exit_session(self) -> None:
        """会话结束/返回：回到浏览页并刷新左侧列表（含绿✕标记）。"""
        self._page_stack.setCurrentWidget(self._browse_root)
        self._filter_btn.setStyleSheet(self._mode_btn_qss(False))
        self._reload_list()

    def _sync_ignore_in_list(self, lemma: str) -> None:
        """过滤模式「不考虑该单词」后，左侧列表立即打绿✕（状态③）。"""
        item = self._items.get(str(lemma).strip().lower())
        if item is None:
            return
        w = elm.find_word_by_lemma(self._ws.get("words") or [], lemma)
        prefix, color = self._book_star_info(w, lemma)
        item.setText(prefix + lemma)
        item.setForeground(QColor(color))
        if self._hide_ignored.isChecked():
            item.setHidden(True)

    def _add_book_words_to_plan(self) -> None:
        """向今日计划再添加本词书的可学单词（新增单词书单词）。

        候选池：本词书「词书收藏」词（fav_source 为 wordbook/filter）且
        consider=True、未被艾宾浩斯封锁、且不在今日计划已收录中（去重）。
        流程：选择数量 → 生成新增列表供浏览 → 确认后并入今日计划。
        """
        if not self._book:
            return
        bid = str(self._book.get("id", ""))
        from app.apps.english_learning.word_pools import book_new_pool

        pool = book_new_pool(self._ws, self._book)

        if not pool:
            QMessageBox.information(
                self, "提示",
                "当前词书没有可新增的单词。\n"
                "需满足：在这本书里用单词书收藏（不是检索收藏）、已经过滤、"
                "未被「不考虑」、未处于艾宾浩斯封锁期、且不在今日计划已收录中。",
            )
            return

        cnt, ok = QInputDialog.getInt(
            self, "新增单词书单词",
            f"本词书可新增 {len(pool)} 个单词\n（已排除今日已收录与艾宾浩斯封锁词）\n本次添加多少个？",
            min(20, len(pool)), 1, len(pool),
        )
        if not ok:
            return
        if len(pool) < cnt:
            cnt = len(pool)
        chosen = random.sample(pool, cnt)

        dlg = _AddWordsPreviewDialog(chosen, self)
        if dlg.exec_() != QDialog.Accepted:
            return
        elm.add_lemmas_to_today_word_plan(self._ws, chosen, {"book": bid})
        _append_new_words_task(self._ws, chosen, str(self._book.get("name") or bid))
        self._on_save()
        QMessageBox.information(self, "已完成", f"已向今日计划新增 {len(chosen)} 个单词，可在「今日计划」中开始学习。")

    # ── 详情渲染 ──

    def _clear_detail(self) -> None:
        while self._detail_lay.count():
            it = self._detail_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

    def _show_placeholder(self) -> None:
        self._clear_detail()
        self._word_lab.setText("")
        self._star_spin.setVisible(False)
        self._star_btn.setVisible(False)
        self._star_red_btn.setVisible(False)
        lab = QLabel("在左侧选择单词查看详情（有道爬取 + 本地收藏状态）。")
        lab.setWordWrap(True)
        lab.setStyleSheet(label_css(FONT_BODY, "#64748b", extra="padding:24px"))
        self._detail_lay.addWidget(lab)
        self._detail_lay.addStretch(1)

    def _section_title(self, text: str) -> None:
        sec = QLabel(text)
        sec.setStyleSheet(label_css(FONT_EMPH, "#93C5FD", weight=700))
        self._detail_lay.addWidget(sec)

    def _render_detail(self, data: Dict[str, Any]) -> None:
        self._clear_detail()
        from app.apps.english_learning.widgets.word_link_panel import WordLinkButtons

        lemma = str(getattr(self, "_current_lemma", "") or data.get("lemma") or data.get("headword") or "")
        if lemma:
            self._detail_lay.addWidget(WordLinkButtons(self._ws, lemma))
        uk = str(data.get("phonetic_uk", "") or "")
        us = str(data.get("phonetic_us", "") or "")
        lines = []
        if uk:
            lines.append(f"英 {uk}")
        if us:
            lines.append(f"美 {us}")
        if lines:
            ph = QLabel("\n".join(lines))
            ph.setWordWrap(True)
            ph.setMinimumWidth(0)
            ph.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            ph.setStyleSheet(label_css(FONT_EMPH, "#94a3b8"))
            self._detail_lay.addWidget(ph)

        # 「不考虑该单词」按钮：已忽略则置灰禁用；否则为绿色矩形（点击 → 设为不考虑）。
        # 收藏（黄/红星标）会取消「不考虑」标记，使本按钮解除置灰并变绿。
        self._render_consider_button()

        meanings = data.get("meanings") or []
        if meanings:
            self._section_title("释义")
            for m in meanings[:12]:
                if not isinstance(m, dict):
                    continue
                pos = str(m.get("pos", "")).strip()
                dfn = str(m.get("definition", "")).strip()
                row = QLabel(f"<b>{pos}</b> {dfn}" if pos else dfn)
                row.setTextFormat(Qt.RichText)
                row.setWordWrap(True)
                row.setStyleSheet(label_css(FONT_H3, "#e2e8f0"))
                self._detail_lay.addWidget(row)
        else:
            tip = QLabel("（未从有道获取到释义）")
            tip.setStyleSheet(label_css(FONT_BODY, "#64748b"))
            self._detail_lay.addWidget(tip)

        # 柯林斯释义（有道「柯林斯」tab）：释义下方
        _render_collins_section(self._detail_lay, data.get("collins"))

        examples = data.get("examples") or []
        if examples:
            en_texts = [
                str(ex.get("en", "")).strip()
                for ex in examples[:8]
                if isinstance(ex, dict) and str(ex.get("en", "")).strip()
            ]
            group = TTSExampleGroup("例句")
            group.set_texts(en_texts)
            self._detail_lay.addWidget(group)
            for ex in examples[:10]:
                if not isinstance(ex, dict):
                    continue
                en = str(ex.get("en", "")).strip()
                zh = str(ex.get("zh", "")).strip()
                if not en:
                    continue
                card = _build_example_card(
                    en, zh,
                    on_star=self._on_star_example,
                    on_select=self._on_example_word_selected,
                    en_px=FONT_H2,
                    zh_px=FONT_H3,
                )
                self._detail_lay.addWidget(card)

        self._detail_lay.addStretch(1)

    # ── 例句收藏（加入精选 + 划词查词，与单词表一致） ──

    def _on_example_word_selected(self, text: str, global_pos: Any) -> None:
        """例句英文被划选：弹词典（点击外部自动消失，可黄/红星收藏）。"""
        try:
            kind = classify_query(text)
        except Exception:
            return
        if kind not in (QueryKind.WORD, QueryKind.PHRASE, QueryKind.SENTENCE):
            return
        self._get_example_popup().lookup_and_show(text, global_pos)

    def _get_example_popup(self):
        from app.apps.english_learning.widgets.mini_dict_popup import MiniDictPopup, invoke_owner, find_owner
        if not hasattr(self, "_example_popup") or self._example_popup is None:
            self._example_popup = MiniDictPopup(self)
            self._example_popup.favorite_toggled.connect(
                lambda w, ft: (invoke_owner(self, "_on_popup_favorite", w, ft))
            )
            self._example_popup.detail_requested.connect(
                lambda w: (invoke_owner(self, "_on_popup_detail", w))
            )
        return self._example_popup

    def _on_star_example(self, en: str, zh: str, btn=None) -> None:
        """例句「加入精选」：依赖词取当前单词 lemma（与单词表一致）。"""
        lemma = (self._current_lemma or "").strip()
        if not lemma:
            return
        owner = find_owner(self, "_on_example_starred")
        if owner is not None:
            w = elm.find_word_by_lemma(self._ws.get("words") or [], lemma)
            if w is None:
                w = elm.default_word_shell(lemma)
                w["favorited"] = False
                self._ws.setdefault("words", []).append(w)
            example = {"en": str(en).strip(), "zh": str(zh).strip(), "_dependency": lemma}
            owner._on_example_starred(w.get("id", ""), example)
        elif not _star_word_example(self._ws, lemma, en, zh):
            return
        else:
            saver = getattr(self, "_on_save", None)
            if callable(saver):
                saver()
        if btn is not None:
            btn.setText("已精选 ✓")
            btn.setEnabled(False)

    # ── 「不考虑该单词」按钮（详情区，释义下方/上方） ──

    def _render_consider_button(self) -> None:
        """渲染「不考虑该单词」按钮：已忽略则置灰禁用，否则绿色矩形可点击。"""
        lemma = self._current_lemma
        ignored = self._is_ignored(lemma) if lemma else True
        btn = QPushButton("不考虑该单词")
        btn.setMinimumHeight(34)
        btn.setCursor(Qt.PointingHandCursor)
        if ignored:
            btn.setStyleSheet(
                "QPushButton { background:#334155; color:#64748b; border:none; "
                "border-radius:8px; padding:8px 12px; font-weight:700; font-size:" + str(FONT_XS) + "px; }"
            )
            btn.setEnabled(False)
        else:
            btn.setStyleSheet(
                "QPushButton { background:#16a34a; color:white; border:none; "
                "border-radius:8px; padding:8px 12px; font-weight:700; font-size:" + str(FONT_XS) + "px; }"
                "QPushButton:hover { background:#15803d; }"
            )
            btn.clicked.connect(lambda _=False: self._on_consider_clicked())
        self._detail_lay.addWidget(btn, 0)

    def _on_consider_clicked(self) -> None:
        """点击「不考虑该单词」：跨词书标记为不考虑，并取消收藏（若存在）。"""
        lemma = self._current_lemma
        if not lemma:
            return
        mark_ignored_everywhere(self._ws, lemma)
        w = elm.find_word_by_lemma(self._ws.get("words") or [], lemma)
        if w and w.get("favorited"):
            # 取消收藏（want=False）
            self._on_fav(lemma, False, "", "")
        if callable(self._on_save):
            self._on_save()
        self._sync_ignore_in_list(lemma)
        # 重新渲染详情以更新按钮态（置灰禁用）
        self._render_detail(self._last_youdao)


# ── 过滤 / 学习 顺序播放会话（应用内全屏页面，非窗口） ──────────────────────────

class _BarButton(QPushButton):
    """底栏三个动作始终同一行，均分宽度。"""

    def sizeHint(self) -> QSize:  # type: ignore[override]
        hint = super().sizeHint()
        return QSize(max(int(hint.width()), self.fontMetrics().horizontalAdvance(self.text()) + 28), 36)

    def minimumSizeHint(self) -> QSize:  # type: ignore[override]
        return QSize(48, 36)


class _WordHead(QWidget):
    """单词、加入组、音标。同一行放得下才并排，放不下就换行，不裁字。"""

    def __init__(self, word: QLabel, links: QWidget, phonetic: QLabel) -> None:
        super().__init__()
        self._word = word
        self._links = links
        self._phonetic = phonetic
        self._placing = False
        for widget in (word, links, phonetic):
            widget.setParent(self)
        word.setFont(font(FONT_H2))
        phonetic.setFont(font(FONT_XS))
        phonetic.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(int(FONT_H2 * 1.6))

    def reflow(self) -> None:
        if self._placing:
            return
        self._placing = True
        try:
            width = self.width() if self.width() >= 40 else 320
            self.setFixedHeight(max(int(FONT_H2 * 1.6) + 4, self._place(width)))
        finally:
            self._placing = False

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if self._placing or self.width() < 40:
            return
        self.reflow()

    def _links_size(self) -> tuple:
        if not self._links.isVisible():
            return 0, 0
        lay = self._links.layout()
        if lay is not None:
            lay.activate()
        hint = self._links.sizeHint()
        return max(int(hint.width()), 1), max(int(hint.height()), int(FONT_XS * 1.6))

    def _place(self, width: int) -> int:
        margin_x = 12
        inner = max(40, int(width) - margin_x * 2)
        gap = 8
        text = self._word.text()
        fm = QFontMetrics(font(FONT_H2))
        word_w = (fm.horizontalAdvance(text) + 8) if text else 0
        word_h = max(fm.lineSpacing() + 4, int(FONT_H2 * 1.6))
        links_w, links_h = self._links_size()
        lines = [ln for ln in (self._phonetic.text() or "").split("\n") if ln.strip()]
        pfm = QFontMetrics(font(FONT_XS))
        phon_w = (max(pfm.horizontalAdvance(ln) for ln in lines) + 8) if lines else 0
        line_h = max(pfm.lineSpacing(), int(FONT_XS * 1.6))
        phon_h = line_h * max(len(lines), 1) if lines else 0
        extras = (gap + links_w if links_w else 0) + (gap + phon_w if phon_w else 0)
        one_row = bool(text) and word_w + extras <= inner
        y = 2
        if one_row:
            row_h = max(word_h, links_h, phon_h)
            self._word.setWordWrap(False)
            self._word.setGeometry(margin_x, y, word_w, row_h)
            x = margin_x + word_w
            if links_w:
                x += gap
                self._links.setGeometry(x, y + max(0, (row_h - links_h) // 2), links_w, links_h)
                x += links_w
            if phon_w:
                self._place_phonetic(margin_x, y, inner, row_h, phon_w, phon_h)
            return y + row_h + 2
        wrap = word_w > inner
        self._word.setWordWrap(wrap)
        if wrap:
            self._word.setGeometry(margin_x, y, inner, word_h)
            word_box_h = max(word_h, self._word.heightForWidth(inner))
        else:
            word_box_h = word_h
        self._word.setGeometry(margin_x, y, inner if wrap else max(word_w, 1), word_box_h)
        y += word_box_h + 4
        if links_w and phon_w and links_w + gap + phon_w <= inner:
            row_h = max(links_h, phon_h)
            self._links.setGeometry(margin_x, y, links_w, links_h)
            self._place_phonetic(margin_x, y, inner, row_h, phon_w, phon_h)
            return y + row_h + 2
        if links_w:
            self._links.setGeometry(margin_x, y, min(links_w, inner), links_h)
            y += links_h + 4
        if phon_w:
            if phon_w > inner:
                self._phonetic.setWordWrap(True)
                self._phonetic.setGeometry(margin_x, y, inner, line_h)
                ph = max(line_h, self._phonetic.heightForWidth(inner))
            else:
                self._phonetic.setWordWrap(False)
                ph = phon_h
                self._place_phonetic(margin_x, y, inner, ph, phon_w, ph)
                return y + ph + 2
            self._phonetic.setGeometry(margin_x, y, inner, ph)
            y += ph
        return y + 2

    def _place_phonetic(self, margin_x: int, y: int, inner: int, row_h: int, phon_w: int, phon_h: int) -> None:
        """同一行放得下时，音标贴在这一行的右边，不跟在加入组后面。"""
        self._phonetic.setWordWrap(False)
        self._phonetic.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        x = margin_x + max(0, inner - phon_w)
        self._phonetic.setGeometry(x, y + max(0, (row_h - phon_h) // 2), min(phon_w, inner), phon_h)


class WordbookSessionPage(QWidget):
    """单词书过滤 / 学习 顺序播放会话（全屏页面路由）。

    布局要求（用户明确）：
    - 不是弹窗/窗口，而是切换页面，全屏显示。
    - 过滤模式：
      ① 单词（大字体）居中偏上，约 30% 高度位置；
      ② 中部「显示释义」按钮，点击后才爬取释义与例句；
      ③ 点击后该按钮消失，单词以下区域被分为左右两部分：左=释义，右=例句，两列各自滚动；
      ④ 没有「上一个/下一个」按钮，只能通过动作（不考虑 / 收藏）切换下一个；
      ⑤ cursor 遇到已收藏单词（黄/红/检索收藏）时跳过，不再测试；
      ⑥ 「不考虑该单词」后左侧列表立即打绿✕（同步回浏览页）。
    - 学习模式：
      单词 + 「会 ✓ / 不会 ✗」，同样无上/下按钮，靠动作切换。
    """

    _more_ready = Signal(str, object)

    def __init__(self, ws, book, mode, *, on_favorite_toggle, on_save,
                 on_ignore_sync=None, on_back=None, parent=None):
        super().__init__(parent)
        self._ws = ws
        self._book = book
        self._mode = mode  # "filter" | "study"
        self._on_fav = on_favorite_toggle
        self._on_save = on_save
        self._on_ignore_sync = on_ignore_sync
        self._on_back = on_back
        self._bid = str(book.get("id", ""))
        self._thread = None
        self._current = ""
        self._last_youdao: Dict[str, Any] = {}
        self._revealed = False
        # 下一个单词（C）的有道数据缓存：切换时免等待
        self._cache: Dict[str, Any] = {}
        self._prefetch_thread: Optional[WordBookCrawlerThread] = None
        self._fetch_gen = 0
        self._filter_sent_at = 0.0
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.timeout.connect(self._fetch_current)
        self._prefetch_timer = QTimer(self)
        self._prefetch_timer.setSingleShot(True)
        self._prefetch_timer.timeout.connect(self._prefetch_kick)
        self._prefetch_not_before = 0.0
        self._prefetch_fails: Dict[str, int] = {}
        self._user_fetch_pending = False
        self._example_note = ""
        self._more_ready.connect(self._on_more_examples, Qt.QueuedConnection)
        self._more_busy = False
        self._gloss_open = True
        self._build_pool()
        self._idx = self._load_cursor()
        self._build_ui()
        self._goto(self._idx)

    # ── 对外重置（复用页面） ──

    def reset(self, book, mode: str) -> None:
        self._book = book
        self._mode = mode
        self._bid = str(book.get("id", ""))
        self._fetch_gen += 1
        if self._thread and self._thread.isRunning():
            self._thread.quit()
        if self._prefetch_thread and self._prefetch_thread.isRunning():
            self._prefetch_thread.quit()
        self._filter_timer.stop()
        self._prefetch_timer.stop()
        self._cache = {}
        self._prefetch_thread = None
        self._prefetch_fails = {}
        self._prefetch_not_before = 0.0
        self._user_fetch_pending = False
        self._example_note = ""
        self._revealed = False
        self._build_pool()
        self._idx = self._load_cursor()
        self._goto(self._idx)

    def _title(self) -> str:
        name = str(self._book.get("name", ""))
        return f"{'过滤' if self._mode == 'filter' else '学习'}模式 · {name}"

    # ── 池与 cursor ──

    def _is_favored(self, w: Optional[Dict[str, Any]]) -> bool:
        """已收藏判定（黄/红/检索收藏任一）：过滤模式 cursor 应跳过。"""
        if not w or not w.get("favorited"):
            return False
        return True  # favorited 已涵盖 yellow/red/search 三种

    def _is_ignored(self, lemma: str) -> bool:
        """该词是否已被「不考虑」（读专属忽略存储，与个人词库成员无关）。"""
        return lemma.strip().lower() in _ignored_lemmas(self._ws, self._bid)

    def _orig_words(self) -> List[str]:
        """词书原始单词顺序（小写、去空、保序）；cursor 与「已过滤数」都基于它。"""
        out = []
        for w in (self._book.get("words") or []):
            lem = str(w).strip().lower()
            if lem and lem not in out:
                out.append(lem)
        return out

    def _build_pool(self) -> None:
        words = [str(w).strip().lower() for w in (self._book.get("words") or []) if str(w).strip()]
        words = [w for w in words if w]  # 去空
        if self._mode == "study":
            from app.apps.english_learning.word_pools import book_new_pool

            self._pool = book_new_pool(self._ws, self._book)
            return
        # 过滤模式：词书全部单词，但跳过已收藏（黄/红/检索收藏）的词
        pool = []
        seen = set()
        for lem in words:
            if lem in seen:
                continue
            seen.add(lem)
            w = elm.find_word_by_lemma(self._ws.get("words") or [], lem)
            if self._is_favored(w):
                continue  # 已收藏 → 跳过
            if self._is_ignored(lem):
                continue  # 已不考虑 → 跳过
            pool.append(lem)
        self._pool = pool

    def _cursor_store(self) -> Dict[str, Any]:
        return self._ws.setdefault("wordbook_cursor", {}).setdefault(self._bid, {})

    def _load_cursor(self) -> int:
        """cursor 基于「词书原始顺序」定位，杜绝因池增删导致的序号漂移。

        - 旧版存储为池索引整数或缺失 → 退化为 0；
        - 新版存储为 lemma 字符串：在原始词表中找到其序号，向前继续找
          第一个「待处理」词（未收藏且未忽略）作为起始位置。若全部处理完则回到末位。
        """
        if not self._pool:
            return 0
        raw = self._cursor_store().get(self._mode)
        # 旧版：整数池索引
        if isinstance(raw, int):
            return max(0, min(raw, len(self._pool) - 1))
        lem = str(raw or "").strip().lower()
        orig = self._orig_words()
        if not lem or lem not in set(orig):
            # 没有有效 cursor → 从第一个待处理词开始
            return 0
        start = orig.index(lem)
        # 从 start 向后找第一个仍在池（待处理）的词
        for i in range(start, len(orig)):
            if orig[i] in set(self._pool):
                return self._pool.index(orig[i])
        return 0

    def _save_cursor(self) -> None:
        """记下当前 lemma。写盘放到下一帧，先把下一个词画出来。"""
        if self._current:
            self._cursor_store()[self._mode] = self._current
        self._persist_later()

    def _report_cloud_progress(self, *, lemma: str = "", action: str = "", left_filter: bool = False) -> None:
        if getattr(self, "_mode", None) != "filter" and not left_filter:
            return
        try:
            from app.common.english_progress_client import progress_payload, report_english_progress

            report_english_progress(
                progress_payload(
                    self._ws,
                    book_id=getattr(self, "_bid", ""),
                    mode="filter",
                    cursor=str(self._current or ""),
                    lemma=lemma,
                    action=action,
                    left_filter=left_filter,
                )
            )
        except Exception:
            return

    def _persist_later(self) -> None:
        if not callable(self._on_save):
            return
        QTimer.singleShot(0, self._on_save)

    def _filtered_count(self) -> int:
        """该词书「已过滤」词数 = cursor 在原始词表中的序号（走过的词都被处理过）。"""
        raw = self._cursor_store().get(self._mode)
        if isinstance(raw, int):
            return max(0, min(raw, len(self._orig_words())))
        lem = str(raw or "").strip().lower()
        orig = self._orig_words()
        if lem and lem in set(orig):
            return orig.index(lem)
        return 0

    def hasHeightForWidth(self) -> bool:  # type: ignore[override]
        # 打开释义后布局会按宽度重算高度。拖窗口时这会把高度锁成三条例句。
        return False

    def sizeHint(self) -> QSize:  # type: ignore[override]
        return QSize(420, 480)

    def minimumSizeHint(self) -> QSize:  # type: ignore[override]
        # 三个长按钮的文字宽度不能把主窗口撑成整屏。
        return QSize(420, 280)

    # ── UI ──

    def _build_ui(self) -> None:
        self.setObjectName("WordbookSessionRoot")
        self.setStyleSheet(
            "#WordbookSessionRoot { background:#0b1220; color:#e2e8f0; }"
            "#WordbookSessionRoot QScrollArea { background:transparent; border:none; }"
            "#WordbookSessionRoot QScrollBar:vertical { width:6px; background:transparent; margin:0; }"
            "#WordbookSessionRoot QScrollBar::handle:vertical { background:#475569; min-height:28px; border-radius:3px; }"
            "#WordbookSessionRoot QScrollBar::add-line:vertical, #WordbookSessionRoot QScrollBar::sub-line:vertical { height:0; width:0; }"
            "#WordbookSessionRoot QScrollBar::add-page:vertical, #WordbookSessionRoot QScrollBar::sub-page:vertical { background:transparent; }"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        root.setSizeConstraint(QLayout.SetNoConstraint)

        top = QHBoxLayout()
        top.setContentsMargins(8, 4, 8, 0)
        top.setSpacing(8)
        back = QPushButton("← 返回")
        back.setStyleSheet(el_theme.btn_ghost_qss())
        back.setMinimumHeight(36)
        back.setCursor(Qt.PointingHandCursor)
        back.clicked.connect(self._on_back_clicked if self._on_back else self.close)
        top.addWidget(back, 0)
        prog_host = QWidget()
        prog_host.setMinimumWidth(0)
        prog_host.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        prog_lay = QVBoxLayout(prog_host)
        prog_lay.setContentsMargins(0, 0, 0, 0)
        prog_lay.setSpacing(0)
        self._prog = QLabel("")
        self._prog.setWordWrap(True)
        self._prog.setMinimumWidth(0)
        self._prog.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._prog.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        prog_lay.addWidget(self._prog)
        top.addWidget(prog_host, 1)
        root.addLayout(top)

        self._word_lab = QLabel("")
        self._word_lab.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._word_lab.setWordWrap(False)
        self._word_lab.setMinimumHeight(int(FONT_H2 * 1.6))
        self._word_lab.setStyleSheet(label_css(FONT_H2, "#f8fafc", weight=800))
        from app.apps.english_learning.widgets.word_link_panel import WordLinkButtons

        self._links = WordLinkButtons(self._ws, compact=True)
        self._links.setVisible(False)
        self._ph_lab = QLabel("")
        self._ph_lab.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._ph_lab.setWordWrap(False)
        self._ph_lab.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        self._word_zone = _WordHead(self._word_lab, self._links, self._ph_lab)
        root.addWidget(self._word_zone, 0)

        self._body = QWidget()
        self._bottom_lay = QVBoxLayout(self._body)
        self._bottom_lay.setContentsMargins(12, 4, 12, 8)
        self._bottom_lay.setSpacing(8)
        root.addWidget(self._body, 1)

        bar = QWidget()
        bar.setObjectName("WordbookSessionBar")
        bar.setMinimumWidth(0)
        bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        bar.setStyleSheet("#WordbookSessionBar { background:#0b1220; border-top:1px solid #334155; }")
        self._bar_lay = QHBoxLayout(bar)
        self._bar_lay.setContentsMargins(8, 8, 8, 8)
        self._bar_lay.setSpacing(8)
        self._build_actions()
        root.addWidget(bar, 0)
        self.setMinimumSize(360, 240)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        self._word_zone.reflow()

    def _build_actions(self) -> None:
        # 清空旧按钮
        while self._bar_lay.count():
            it = self._bar_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        if self._mode == "filter":
            self._act_ignore_btn = _BarButton("✕ 不考虑该单词")
            self._act_ignore_btn.setFixedHeight(36)
            self._act_ignore_btn.setMinimumWidth(0)
            self._act_ignore_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self._act_ignore_btn.setCursor(Qt.PointingHandCursor)
            self._act_ignore_btn.setStyleSheet(el_theme.btn_ghost_qss())
            self._act_ignore_btn.clicked.connect(lambda _=False: self._act_ignore())
            self._bar_lay.addWidget(self._act_ignore_btn, 1)

            self._act_fav_btn = _BarButton("★ 收藏并进入复习")
            self._act_fav_btn.setFixedHeight(36)
            self._act_fav_btn.setMinimumWidth(0)
            self._act_fav_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self._act_fav_btn.setCursor(Qt.PointingHandCursor)
            self._act_fav_btn.setStyleSheet(el_theme.btn_primary_qss())
            self._act_fav_btn.clicked.connect(lambda _=False: self._act_fav_yellow())
            self._bar_lay.addWidget(self._act_fav_btn, 1)

            self._act_fav_red_btn = _BarButton("★ 加入应用增强单词表")
            self._act_fav_red_btn.setFixedHeight(36)
            self._act_fav_red_btn.setMinimumWidth(0)
            self._act_fav_red_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self._act_fav_red_btn.setCursor(Qt.PointingHandCursor)
            self._act_fav_red_btn.setStyleSheet(
                "QPushButton { background:transparent; color:#fca5a5; border:1px solid #7f1d1d;"
                " border-radius:8px; padding:0px 12px; min-height:36px; max-height:36px; font-size:" + str(FONT_BODY) + "px; font-weight:700; }"
                "QPushButton:hover { background:#7f1d1d; color:#fecaca; }"
            )
            self._act_fav_red_btn.clicked.connect(lambda _=False: self._act_fav_red())
            self._bar_lay.addWidget(self._act_fav_red_btn, 1)
        else:
            self._act_know_btn = QPushButton("会 ✓")
            self._act_know_btn.setFixedHeight(36)
            self._act_know_btn.setCursor(Qt.PointingHandCursor)
            self._act_know_btn.setStyleSheet(el_theme.btn_primary_qss())
            self._act_know_btn.clicked.connect(lambda _=False: self._act_known(True))
            self._bar_lay.addWidget(self._act_know_btn, 0)

            self._act_not_btn = QPushButton("不会 ✗")
            self._act_not_btn.setFixedHeight(36)
            self._act_not_btn.setCursor(Qt.PointingHandCursor)
            self._act_not_btn.setStyleSheet(
                "QPushButton { background:#7f1d1d; color:#fecaca; border:none; border-radius:8px;"
                " padding:0px 12px; min-height:36px; max-height:36px; font-size:" + str(FONT_BODY) + "px; font-weight:700; }"
                "QPushButton:hover { background:#991b1b; }"
                "QPushButton:disabled { background:#334155; color:#64748b; }"
            )
            self._act_not_btn.clicked.connect(lambda _=False: self._act_known(False))
            self._act_know_btn.setEnabled(False)
            self._act_not_btn.setEnabled(False)
            self._bar_lay.addWidget(self._act_not_btn, 0)

    # ── 流转 ──

    def _sync_link_buttons(self) -> None:
        """过滤模式跟单词走。学习模式要点过显示释义才出现。"""
        show = bool(self._current) and (self._mode != "study" or self._revealed)
        self._links.set_lemma(self._current)
        self._links.setVisible(show)
        self._word_zone.reflow()

    def _clear_bottom(self) -> None:
        while self._bottom_lay.count():
            it = self._bottom_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

    def _goto(self, idx: int) -> None:
        self._gloss_open = True
        if not self._pool:
            self._idx = 0
            self._current = ""
            self._prog.setText("（没有需要过滤的单词）")
            self._word_lab.setText("")
            self._ph_lab.setText("")
            self._links.setVisible(False)
            self._word_zone.reflow()
            self._clear_bottom()
            tip = QLabel("当前词书没有可过滤的单词（已收藏或已不考虑的词会被跳过）。")
            tip.setWordWrap(True)
            tip.setStyleSheet(label_css(FONT_BODY, "#94a3b8", extra="padding:24px"))
            self._bottom_lay.addWidget(tip)
            self._bottom_lay.addStretch(1)
            return
        self._idx = max(0, min(idx, len(self._pool) - 1))
        self._current = self._pool[self._idx]
        self._revealed = False
        self._ph_lab.setText("")
        # 命中缓存则立即填充音标，切换时免等待
        cached = self._cache.get(self._current)
        if _detail_cache_ready(cached):
            self._last_youdao = dict(cached)
            self._apply_phonetic(self._last_youdao)
        else:
            self._last_youdao = {}
        self._update_prog()
        self._example_note = ""
        self._render_word_only()
        self._sync_link_buttons()
        if self._mode == "filter":
            self._filter_timer.stop()
        self._prefetch_kick()

    def _render_word_only(self) -> None:
        """过滤模式初始态：只显示单词 + 「显示释义」按钮（不爬取释义）。"""
        self._copy_edit = None
        self._copy_status = None
        self._word_lab.setText(self._current)
        self._clear_bottom()
        if self._mode == "filter":
            host = QWidget()
            host_lay = QVBoxLayout(host)
            host_lay.setContentsMargins(0, 8, 0, 0)
            host_lay.setSpacing(12)
            reveal = QPushButton("显示释义")
            reveal.setMinimumHeight(36)
            reveal.setMaximumWidth(220)
            reveal.setCursor(Qt.PointingHandCursor)
            reveal.setStyleSheet(el_theme.btn_primary_qss())
            reveal.clicked.connect(lambda _=False: self._reveal())
            host_lay.addWidget(reveal, 0, Qt.AlignHCenter)
            hold = QLabel("释义和例句显示在这里。")
            hold.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
            hold.setStyleSheet(label_css(FONT_BODY, "#64748b", extra="padding:12px;"))
            host_lay.addWidget(hold, 1)
            self._bottom_lay.addWidget(host, 1)
        else:
            # 学习模式：已缓存则直接显示音标，否则立即发起爬取（音标），不展示释义。
            # 会 / 不会之前都要先把单词抄对三遍。
            if self._current not in self._cache:
                self._fetch_current()
            self._bottom_lay.addWidget(self._build_study_copy(), 0)
            reveal = QPushButton("显示释义")
            reveal.setMinimumHeight(36)
            reveal.setMaximumWidth(220)
            reveal.setCursor(Qt.PointingHandCursor)
            reveal.setStyleSheet(el_theme.btn_primary_qss())
            reveal.clicked.connect(lambda _=False: self._reveal())
            self._bottom_lay.addWidget(reveal, 0, Qt.AlignLeft)
            self._bottom_lay.addStretch(1)

    def _build_study_copy(self) -> QWidget:
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(8, 12, 8, 0)
        lay.setSpacing(8)
        hint = QLabel("把这个单词抄三遍。不认识也要抄完，才能进入下一个。")
        hint.setWordWrap(True)
        hint.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        edit = QPlainTextEdit()
        edit.setObjectName("WordbookStudyCopy")
        edit.setFont(font(FONT_BODY))
        edit.setPlaceholderText("连续输入三遍，空格或回车分开")
        edit.setFixedHeight(int(FONT_BODY * 1.6 * 3 + 16))
        edit.setMaximumWidth(480)
        edit.setStyleSheet(
            "#WordbookStudyCopy { background:#0b1220; color:#f8fafc; "
            "border:1px solid #334155; border-radius:8px; padding:8px; }"
        )
        status = QLabel("")
        status.setWordWrap(True)
        status.setStyleSheet(label_css(FONT_XS, "#fbbf24"))
        edit.textChanged.connect(lambda e=edit: self._on_study_copy_changed(e))
        lay.addWidget(hint, 0)
        lay.addWidget(edit, 0, Qt.AlignLeft)
        lay.addWidget(status, 0)
        self._copy_edit = edit
        self._copy_status = status
        self._on_study_copy_changed(edit)
        QTimer.singleShot(0, edit.setFocus)
        return host

    def _on_study_copy_changed(self, edit: Optional[QPlainTextEdit] = None) -> None:
        current = getattr(self, "_copy_edit", None)
        if edit is not None and edit is not current:
            return
        if current is None:
            return
        ok, msg = study_copies_ready(current.toPlainText(), self._current)
        status = getattr(self, "_copy_status", None)
        if status is not None:
            status.setText(msg)
            status.setStyleSheet(label_css(FONT_XS, "#86efac" if ok else "#fbbf24"))
        for btn in (getattr(self, "_act_know_btn", None), getattr(self, "_act_not_btn", None)):
            if btn is not None:
                btn.setEnabled(ok)

    def _reveal(self) -> None:
        """点击「显示释义」后才爬取释义与例句，并展示为左释义 / 右例句。"""
        self._revealed = True
        self._clear_bottom()
        cached = self._cache.get(self._current)
        if _detail_cache_ready(cached):
            self._last_youdao = dict(cached)
            self._render_revealed(self._last_youdao)
            return
        # loading 占位
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(Spinner(size=22), 0)
        lab = QLabel("正在爬取释义与例句…")
        lab.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
        row.addWidget(lab, 0)
        row.addStretch(1)
        wrap = QWidget()
        wrap.setLayout(row)
        self._bottom_lay.addWidget(wrap, 0)
        self._bottom_lay.addStretch(1)
        self._fetch_current()

    def _fetch_current(self) -> None:
        if self._mode == "filter":
            prefetch = self._prefetch_thread
            if prefetch is not None and prefetch.isRunning():
                if getattr(prefetch, "_target", "") != self._current:
                    self._user_fetch_pending = True
                return
            wait = 0.0
            if self._filter_sent_at:
                wait = 6.0 - (time.monotonic() - self._filter_sent_at)
            if wait > 0.05:
                self._show_filter_wait(wait)
                self._filter_timer.start(int(wait * 1000))
                return
            self._filter_sent_at = time.monotonic()
            if self._revealed:
                self._show_filter_loading()
        self._fetch_gen += 1
        gen = self._fetch_gen
        if self._thread and self._thread.isRunning():
            self._thread.quit()
        self._thread = WordBookCrawlerThread(self._ws, self._current, self)
        self._thread.result_ready.connect(
            lambda lemma, youdao, fav, g=gen: self._on_result(lemma, youdao, fav, g)
        )
        self._thread.finished.connect(lambda _=None, thr=self._thread: self._discard(thr))
        self._thread.start()

    def _on_result(self, lemma: str, youdao: Dict[str, Any], local_fav: bool, gen: int = 0) -> None:
        if gen != self._fetch_gen or lemma != self._current:
            return
        stored = _store_youdao(self._cache, lemma, youdao)
        if stored is None:
            stored = self._cache.get(lemma) if _detail_cache_ready(self._cache.get(lemma)) else None
        if stored is not None:
            self._last_youdao = dict(stored)
            self._apply_phonetic(self._last_youdao)
            if self._mode == "study" or not self._revealed:
                QTimer.singleShot(0, self._prefetch_kick)
                return
            self._render_revealed(self._last_youdao)
            QTimer.singleShot(0, self._prefetch_kick)
            return
        self._last_youdao = dict(youdao) if isinstance(youdao, dict) else {}
        if self._mode == "study" or not self._revealed:
            QTimer.singleShot(0, self._prefetch_kick)
            return
        reason = str(self._last_youdao.get("error") or "")
        if self._mode == "filter" and "限流" not in reason:
            self._filter_sent_at = 0.0
        self._show_reveal_miss(reason)
        QTimer.singleShot(0, self._prefetch_kick)

    def _show_reveal_miss(self, reason: str = "") -> None:
        """这次请求没有释义：留下重试，而不是把空结果当成最终内容。"""
        from app.apps.english_learning.vocab_crawler import public_crawl_error

        self._clear_bottom()
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addStretch(1)
        note = (reason or "").strip()
        if "限流" in note:
            text = note
        elif note:
            text = public_crawl_error(note)
        else:
            text = "这次没有取到释义。请再试一次。"
        tip = QLabel(text)
        tip.setWordWrap(True)
        tip.setAlignment(Qt.AlignCenter)
        tip.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
        lay.addWidget(tip)
        retry = QPushButton("再试一次")
        retry.setMinimumHeight(44)
        retry.setCursor(Qt.PointingHandCursor)
        retry.setStyleSheet(el_theme.btn_primary_qss())
        retry.clicked.connect(lambda _=False: self._reveal())
        lay.addWidget(retry, 0, Qt.AlignHCenter)
        lay.addStretch(1)
        self._bottom_lay.addWidget(host, 1)

    def _show_filter_loading(self) -> None:
        self._clear_bottom()
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(Spinner(size=22), 0)
        lab = QLabel("正在爬取释义与例句…")
        lab.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
        row.addWidget(lab, 0)
        row.addStretch(1)
        wrap = QWidget()
        wrap.setLayout(row)
        self._bottom_lay.addWidget(wrap, 0)
        self._bottom_lay.addStretch(1)

    def _show_filter_wait(self, wait: float) -> None:
        """过滤模式两次查词至少隔 6 秒。到点再由定时器发起请求。"""
        if not self._revealed:
            return
        seconds = max(1, int(round(wait)))
        self._clear_bottom()
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(Spinner(size=22), 0)
        lab = QLabel(f"两次查询至少隔 6 秒，还要等 {seconds} 秒。")
        lab.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
        row.addWidget(lab, 0)
        row.addStretch(1)
        wrap = QWidget()
        wrap.setLayout(row)
        self._bottom_lay.addWidget(wrap, 0)
        self._bottom_lay.addStretch(1)

    def _apply_phonetic(self, youdao: Dict[str, Any]) -> None:
        """根据有道数据设置英/美音标（缓存命中时即时填充）。"""
        uk = str((youdao or {}).get("phonetic_uk", "") or "").strip()
        us = str((youdao or {}).get("phonetic_us", "") or "").strip()
        lines = []
        if uk:
            lines.append(f"英 {uk}")
        if us:
            lines.append(f"美 {us}")
        self._ph_lab.setText("\n".join(lines))
        self._word_zone.reflow()

    def _prefetch_ready(self) -> set:
        return {lemma for lemma, data in self._cache.items() if _detail_cache_ready(data)}

    def _prefetch_gave_up(self) -> set:
        return {lemma for lemma, count in self._prefetch_fails.items() if count >= 2}

    def _prefetch_kick(self) -> None:
        """按顺序把当前词后面的 10 个查好。一次只查一个，查完再查下一个空位。"""
        if self._thread is not None and self._thread.isRunning():
            return
        if self._filter_timer.isActive():
            return
        prefetch = self._prefetch_thread
        if prefetch is not None and prefetch.isRunning():
            return
        if self._user_fetch_pending:
            self._user_fetch_pending = False
            self._fetch_current()
            return
        lemma = next_prefetch_lemma(
            self._pool, self._idx, self._prefetch_ready(), self._prefetch_gave_up(),
        )
        if not lemma:
            return
        wait = self._prefetch_not_before - time.monotonic()
        if wait > 0.05:
            self._prefetch_timer.start(int(wait * 1000))
            return
        self._prefetch_not_before = time.monotonic() + _PREFETCH_GAP
        t = WordBookCrawlerThread(self._ws, lemma, self)
        t._target = lemma  # type: ignore[attr-defined]
        t.result_ready.connect(self._on_prefetch_done)
        t.finished.connect(lambda _=None, thr=t: self._discard_prefetch(thr))
        self._prefetch_thread = t
        t.start()

    def _prefetch_next(self) -> None:
        self._prefetch_kick()

    def _discard_prefetch(self, thr: "WordBookCrawlerThread") -> None:
        if self._prefetch_thread is thr:
            self._prefetch_thread = None
        QTimer.singleShot(0, self._prefetch_kick)

    def _on_prefetch_done(self, lemma: str, youdao: Dict[str, Any], local_fav: bool) -> None:
        stored = _store_youdao(self._cache, lemma, youdao)
        ready = _detail_cache_ready(stored)
        reason = str((youdao or {}).get("error") or "")
        blocked = (not ready) and ("限流" in reason or bool((youdao or {}).get("examples_blocked")))
        if ready:
            self._prefetch_fails.pop(lemma, None)
            self._prefetch_not_before = time.monotonic() + _PREFETCH_GAP
        else:
            fails = self._prefetch_fails.get(lemma, 0) + 1
            self._prefetch_fails[lemma] = fails
            pause = 60.0 if blocked and fails < 2 else _PREFETCH_GAP
            self._prefetch_not_before = time.monotonic() + pause
        showing = str(self._last_youdao.get("lemma") or "") == lemma and _has_meanings(self._last_youdao)
        if stored is not None and lemma == self._current and self._revealed and not showing:
            self._last_youdao = dict(stored)
            self._apply_phonetic(self._last_youdao)
            self._render_revealed(self._last_youdao)
            self._user_fetch_pending = False
        QTimer.singleShot(0, self._prefetch_kick)

    def _discard(self, thr: "WordBookCrawlerThread") -> None:
        if self._thread is thr:
            self._thread = None

    def _render_revealed(self, youdao: Dict[str, Any]) -> None:
        """单词固定在顶。下面始终左释义、右例句，两列各自滚动，例句和译文在同一列里。"""
        self._clear_bottom()
        self._sync_link_buttons()
        _h = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

        row = QWidget()
        columns = QHBoxLayout(row)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(12)

        ll = QWidget()
        lv = QVBoxLayout(ll)
        lv.setContentsMargins(6, 6, 6, 6)
        lv.setSpacing(8)
        sec = QLabel("释义")
        sec.setStyleSheet(label_css(FONT_H3, "#93c5fd", weight=700))
        lv.addWidget(sec)
        meanings = youdao.get("meanings") or []
        if meanings:
            for m in meanings[:12]:
                if not isinstance(m, dict):
                    continue
                pos = str(m.get("pos", "")).strip()
                dfn = str(m.get("definition", "")).strip()
                r = _FullWidthLabel(
                    f"<p style='margin:4px 0; line-height:1.7; font-size:" + str(FONT_BODY) + "px; color:#e2e8f0;'>"
                    f"<b style='color:#93c5fd'>{_h(pos)}</b> {_h(dfn)}</p>",
                    FONT_BODY, "#e2e8f0", rich=True,
                )
                lv.addWidget(r)
        else:
            tip = QLabel("（未从有道获取到释义）")
            tip.setStyleSheet(label_css(FONT_XS, "#64748b"))
            lv.addWidget(tip)
        forms = youdao.get("forms") or []
        if forms:
            form_title = QLabel("词形")
            form_title.setStyleSheet(label_css(FONT_H3, "#93c5fd", weight=700))
            lv.addWidget(form_title)
            for f in forms[:8]:
                if not isinstance(f, dict):
                    continue
                line = QLabel(f"{f.get('label', '')}  {f.get('word', '')}".strip())
                line.setWordWrap(True)
                line.setStyleSheet(label_css(FONT_BODY, "#cbd5e1"))
                lv.addWidget(line)
        _render_collins_section(
            lv, youdao.get("collins"),
            title_px=FONT_H3, body_px=FONT_BODY, sub_px=FONT_BODY,
        )
        lv.addStretch(1)
        left_scroll = _ColumnScroll()
        left_scroll.setWidget(ll)
        if self._gloss_open:
            columns.addWidget(left_scroll, 1)
        toggle = QPushButton("‹" if self._gloss_open else "›", row)
        toggle.setObjectName("GlossRail")
        toggle.setCursor(Qt.PointingHandCursor)
        toggle.setFocusPolicy(Qt.NoFocus)
        toggle.setFlat(True)
        toggle.setFixedSize(28, 36)
        toggle.setToolTip("收起释义" if self._gloss_open else "展开释义")
        toggle.setStyleSheet(
            "QPushButton#GlossRail { background: transparent; border: none; color: #94a3b8;"
            " padding: 0; font-size:" + str(FONT_XS) + "px; }"
            "QPushButton#GlossRail:hover { color: #e2e8f0; }"
        )
        toggle.clicked.connect(self._toggle_gloss)
        self._gloss_row = row
        self._gloss_left = left_scroll if self._gloss_open else None
        self._gloss_toggle = toggle
        row.installEventFilter(self)
        QTimer.singleShot(0, self._place_gloss_toggle)

        rl = QWidget()
        rv = QVBoxLayout(rl)
        rv.setContentsMargins(6, 6, 6, 6)
        rv.setSpacing(8)
        sec2 = QLabel("例句")
        sec2.setStyleSheet(label_css(FONT_H3, "#93c5fd", weight=700))
        rv.addWidget(sec2)
        examples = youdao.get("examples") or []
        expanded = bool(youdao.get("examples_more"))
        limit = 12 if expanded else 3
        shown = 0
        if examples:
            for ex in examples:
                if shown >= limit:
                    break
                if not isinstance(ex, dict):
                    continue
                en = str(ex.get("en", "")).strip()
                zh = str(ex.get("zh", "")).strip()
                if not en:
                    continue
                card = _build_example_card(
                    en, zh,
                    on_star=self._on_star_example,
                    on_select=self._on_example_word_selected,
                    en_px=FONT_BODY,
                    zh_px=FONT_EMPH,
                )
                rv.addWidget(card)
                shown += 1
        if shown == 0:
            tip = QLabel("（未从有道获取到例句）")
            tip.setStyleSheet(label_css(FONT_XS, "#64748b"))
            rv.addWidget(tip)
        if not expanded:
            more = QPushButton("正在获取例句…" if self._more_busy else "查看更多例句")
            more.setEnabled(not self._more_busy)
            more.setMinimumHeight(int(FONT_BODY * 1.6 + 8))
            more.setCursor(Qt.PointingHandCursor)
            more.setStyleSheet(el_theme.btn_ghost_qss())
            more.clicked.connect(self._load_more_examples)
            rv.addWidget(more)
        note = str(getattr(self, "_example_note", "") or "").strip()
        if note:
            note_lab = QLabel(note)
            note_lab.setWordWrap(True)
            note_lab.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
            rv.addWidget(note_lab)
        rv.addStretch(1)
        right_scroll = _ColumnScroll()
        right_scroll.setWidget(rl)
        columns.addWidget(right_scroll, 1)
        self._bottom_lay.addWidget(row, 1)

    def eventFilter(self, obj, event) -> bool:  # type: ignore[override]
        if obj is getattr(self, "_gloss_row", None) and event.type() == QEvent.Resize:
            self._place_gloss_toggle()
        return super().eventFilter(obj, event)

    def _place_gloss_toggle(self) -> None:
        row = getattr(self, "_gloss_row", None)
        btn = getattr(self, "_gloss_toggle", None)
        if row is None or btn is None:
            return
        left = getattr(self, "_gloss_left", None)
        boundary = left.geometry().right() if left is not None and self._gloss_open else 0
        x = boundary - btn.width() // 2
        x = max(0, min(x, max(0, row.width() - btn.width())))
        y = max(0, (row.height() - btn.height()) // 2)
        btn.move(x, y)
        btn.raise_()

    def _toggle_gloss(self) -> None:
        """收起左边释义，把宽度让给例句。换一个词时会重新打开。"""
        self._gloss_open = not self._gloss_open
        if self._revealed and self._last_youdao:
            self._render_revealed(self._last_youdao)

    def _load_more_examples(self) -> None:
        if self._more_busy or not self._current:
            return
        held = [
            item for item in (self._last_youdao.get("examples") or [])
            if isinstance(item, dict) and str(item.get("en") or "").strip()
        ]
        if len(held) > 3:
            data = dict(self._last_youdao)
            data["examples_more"] = True
            self._cache[self._current] = data
            self._last_youdao = data
            self._render_revealed(data)
            return
        self._more_busy = True
        self._example_note = ""
        lemma = self._current
        btn = self.sender()
        if isinstance(btn, QPushButton):
            btn.setEnabled(False)
            btn.setText("正在获取例句…")

        def _run() -> None:
            from app.apps.english_learning.vocab_crawler import fetch_more_examples

            try:
                rows = fetch_more_examples(lemma, limit=12)
            except Exception:
                rows = []
            self._more_ready.emit(lemma, rows)

        threading.Thread(target=_run, daemon=True).start()

    def _on_more_examples(self, lemma: str, rows: object) -> None:
        self._more_busy = False
        if lemma != self._current or not self._revealed:
            return
        fresh = [item for item in (rows or []) if isinstance(item, dict)]
        if not fresh:
            self._example_note = "这次没有取到更多例句。"
            if self._last_youdao:
                self._render_revealed(self._last_youdao)
            return
        merged: List[Dict[str, Any]] = []
        seen = set()
        for item in list(self._last_youdao.get("examples") or []) + fresh:
            if not isinstance(item, dict):
                continue
            en = str(item.get("en") or "").strip()
            key = en.lower()
            if not en or key in seen:
                continue
            seen.add(key)
            merged.append({
                "en": en,
                "zh": str(item.get("zh") or "").strip(),
                "source": item.get("source") or "network",
            })
            if len(merged) >= 12:
                break
        data = dict(self._last_youdao)
        data["examples"] = merged
        data["examples_more"] = True
        data["error"] = ""
        self._cache[lemma] = data
        self._last_youdao = data
        self._render_revealed(data)

    def _on_example_word_selected(self, text: str, global_pos: Any) -> None:
        """例句英文被划选（选中单个词或短语）：弹词典（点击外部自动消失）。"""
        try:
            kind = classify_query(text)
        except Exception:
            return
        if kind not in (QueryKind.WORD, QueryKind.PHRASE, QueryKind.SENTENCE):
            return
        self._get_example_popup().lookup_and_show(text, global_pos)

    def _get_example_popup(self):
        from app.apps.english_learning.widgets.mini_dict_popup import MiniDictPopup, invoke_owner, find_owner
        if not hasattr(self, "_example_popup") or self._example_popup is None:
            self._example_popup = MiniDictPopup(self)
            self._example_popup.favorite_toggled.connect(
                lambda w, ft: (invoke_owner(self, "_on_popup_favorite", w, ft))
            )
            self._example_popup.detail_requested.connect(
                lambda w: (invoke_owner(self, "_on_popup_detail", w))
            )
        return self._example_popup

    def _on_star_example(self, en: str, zh: str, btn=None) -> None:
        """例句「加入精选」：依赖词取当前单词 lemma（与单词表一致）。"""
        lemma = (self._current or "").strip()
        if not lemma:
            return
        owner = find_owner(self, "_on_example_starred")
        if owner is not None:
            w = elm.find_word_by_lemma(self._ws.get("words") or [], lemma)
            if w is None:
                w = elm.default_word_shell(lemma)
                w["favorited"] = False
                self._ws.setdefault("words", []).append(w)
            example = {"en": str(en).strip(), "zh": str(zh).strip(), "_dependency": lemma}
            owner._on_example_starred(w.get("id", ""), example)
        elif not _star_word_example(self._ws, lemma, en, zh):
            return
        else:
            if callable(self._on_save):
                self._on_save()
        if btn is not None:
            btn.setText("已精选 ✓")
            btn.setEnabled(False)

    # ── 动作 ──

    def _set_fav(self, lemma: str, fav_type: str) -> None:
        self._on_fav(lemma, True, fav_type, "wordbook")
        w = elm.find_word_by_lemma(self._ws.get("words") or [], lemma)
        if w and self._last_youdao:
            yd = self._last_youdao
            if not w.get("meanings") and yd.get("meanings"):
                w["meanings"] = yd["meanings"]
            if not w.get("phonetic_uk") and yd.get("phonetic_uk"):
                w["phonetic_uk"] = yd["phonetic_uk"]
            if not w.get("phonetic_us") and yd.get("phonetic_us"):
                w["phonetic_us"] = yd["phonetic_us"]
            elm.migrate_word_shape(w)

    def _act_fav_yellow(self) -> None:
        """过滤模式：收藏（黄）并进入下一个。"""
        self._set_fav(self._current, "yellow")
        self._advance()

    def _act_fav_red(self) -> None:
        """过滤模式：加入应用增强单词表（红星收藏）并进入下一个。"""
        self._set_fav(self._current, "red")
        self._advance()

    def _act_ignore(self) -> None:
        """过滤模式：不考虑该单词（置绿✕）。

        跨词书跟随：在「所有含该词的词书」中标记不考虑（如四级设 complete 为不考虑，
        则六级等其它含 complete 的词书也跟随）。左侧列表同步仅针对当前词书。
        """
        affected = mark_ignored_everywhere(self._ws, self._current)
        # 若当前词书不在受影响列表（理论上不会），也确保本词书标记
        if self._bid not in affected:
            _mark_ignored(self._ws, self._bid, self._current)
        if callable(self._on_ignore_sync):
            self._on_ignore_sync(self._current)
        self._advance()

    def _act_known(self, known: bool) -> None:
        """学习模式：会 / 不会。抄对三遍之后才进入下一个。"""
        edit = getattr(self, "_copy_edit", None)
        text = edit.toPlainText() if edit is not None else ""
        ok, msg = study_copies_ready(text, self._current)
        if not ok:
            status = getattr(self, "_copy_status", None)
            if status is not None:
                status.setText(msg)
            return
        w = elm.find_word_by_lemma(self._ws.get("words") or [], self._current)
        ft = elm.fav_type_of(w) if w else ""
        if w and elm.review_method_for(w) == 1:
            elm.mark_review(w, known)
            record(WORD_STUDIED, ref_id=self._current, meta={"fav_type": ft})
        elif w and not getattr(self, "_told_stage", False):
            self._told_stage = True
            QMessageBox.information(
                self, "复习阶段",
                "这个词已经到造句或听写阶段，请在今日计划里复习。这里点「会」不会推进进度。",
            )
        self._advance()

    def _on_back_clicked(self) -> None:
        if getattr(self, "_mode", None) == "filter":
            self._report_cloud_progress(left_filter=True)
        if callable(self._on_back):
            self._on_back()

    def _advance(self) -> None:
        # 埋点：过滤模式每前进一步 = 过滤了一个词（仅计指定单词书）
        finished = str(getattr(self, "_current", "") or "")
        if getattr(self, "_mode", None) == "filter":
            record(WORD_FILTERED, book_id=getattr(self, "_bid", None), count=1)
            self._bump_today_filtered()
        nxt = self._idx + 1
        if nxt >= len(self._pool):
            self._save_cursor()
            if getattr(self, "_mode", None) == "filter":
                self._report_cloud_progress(lemma=finished, action="advance", left_filter=True)
            self._finish()
            return
        self._idx = nxt
        self._save_cursor()
        self._goto(self._idx)
        if getattr(self, "_mode", None) == "filter":
            self._report_cloud_progress(lemma=finished, action="advance")

    def _today_store(self) -> Dict[str, Any]:
        """按词书记下今天过滤了多少个。退出再进不会清零，过了今天才换新计数。"""
        store = self._ws.setdefault("wordbook_filter_today", {})
        today = date.today().isoformat()
        if store.get("date") != today:
            store.clear()
            store["date"] = today
            store["books"] = {}
        books = store.get("books")
        if not isinstance(books, dict):
            books = {}
            store["books"] = books
        return store

    def _today_filtered(self) -> int:
        books = self._today_store().get("books") or {}
        try:
            return int(books.get(self._bid) or 0)
        except (TypeError, ValueError):
            return 0

    def _bump_today_filtered(self) -> None:
        books = self._today_store().setdefault("books", {})
        books[self._bid] = self._today_filtered() + 1

    def _update_prog(self) -> None:
        filtered = self._filtered_count()
        self._prog.setText(
            f"已过滤 {filtered} / {len(self._orig_words())}\n"
            f"今日已过滤 {self._today_filtered()} 个 · {self._title()}"
        )

    def _finish(self) -> None:
        if callable(self._on_back):
            self._on_back()
        return
