# -*- coding: utf-8 -*-
"""全局汇总页：单词卡 / 句子卡 / 知识卡 全表（对应需求「六、(一)2 全局可搜索性」）。

- 所有卡片（无论身处写作文集 / 口语场景 / 首页）在此汇聚；
- 排序规则：主页优先 + 试题深度优先（由 elm.collect_all_*_cards 保证）；
- 每张表（card）起始行标注其表名，并在左侧交替使用深蓝 / 深黄色带区分；
- 列数随外部宽度自适应（1/2/3 列）；
- 顶部提供搜索框，按单词 / 释义 / 问答内容实时过滤。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning import theme as el_theme

# 卡片类型强调色（与通用组件统一）
_ACCENT = {"word": "#3b82f6", "sentence": "#14b8a6", "knowledge": "#a78bfa"}

_MIN_COL_WIDTH = 360
_BAND = (el_theme.BG_PANEL, "#1c1605")  # 深蓝 / 深黄（交替）


def _entry_texts(entry: Dict[str, Any], kind: str):
    if kind == "knowledge":
        return (str(entry.get("question", "")), str(entry.get("answer", "")))
    return (str(entry.get("word", "")), str(entry.get("definition", "")))


def _section_has_match(card: Dict[str, Any], kind: str, query: str) -> bool:
    q = query.strip().lower()
    if not q:
        return True
    key = "qa" if kind == "knowledge" else "entries"
    for e in (card.get(key) or []):
        if not isinstance(e, dict):
            continue
        a, b = _entry_texts(e, kind)
        if q in a.lower() or q in b.lower():
            return True
    return False


_ORIGIN = {
    "writing": ("写作", "#38bdf8"),
    "spoken": ("口语", "#2dd4bf"),
    "home": ("首页", "#fbbf24"),
}


def _origin_chip(source_kind: str) -> QLabel:
    text, color = _ORIGIN.get(source_kind, ("其他", "#94a3b8"))
    chip = QLabel(text)
    chip.setStyleSheet(label_css(
        FONT_XS, color, weight=700,
        extra=f"border:1px solid {color}; border-radius:6px; padding:2px 10px;",
    ))
    chip.setMinimumHeight(int(FONT_XS * 1.6) + 6)
    return chip


class _CardSection(QFrame):
    """单张表的展示块：表名 + 来源标注 + 词条。知识卡改为整卡竖排问答。"""

    word_double_clicked = Signal(str)

    def __init__(self, card: Dict[str, Any], source_label: str, band: int,
                 kind: str, query: str = "", source_kind: str = "",
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._card = card
        self._kind = kind
        self._query = (query or "").strip().lower()
        self.setObjectName("_CardSec")
        accent = _ACCENT.get(kind, el_theme.ACCENT)
        bg = "#111827" if kind == "knowledge" else _BAND[band % 2]
        self.setStyleSheet(
            f"QFrame#_CardSec {{ background:{bg}; color:{el_theme.TEXT}; "
            f"border:1px solid {el_theme.BORDER}; border-left:4px solid {accent}; "
            f"border-radius:12px; }}"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)
        root.addLayout(self._header(str(card.get("title", "") or "未命名"), source_label, source_kind))

        if kind == "knowledge":
            root.addWidget(self._knowledge_body())
            self._grid = None
            self._last_cols = 1
            return

        self._grid_host = QWidget()
        self._grid = QGridLayout(self._grid_host)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(16)
        self._grid.setVerticalSpacing(8)
        root.addWidget(self._grid_host)
        self._last_cols = 0
        self._reflow(0)

    def _header(self, title: str, source_label: str, source_kind: str) -> QHBoxLayout:
        head = QHBoxLayout()
        head.setSpacing(12)
        tlab = QLabel(title)
        tlab.setWordWrap(True)
        tlab.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tlab.setStyleSheet(label_css(
            FONT_H3 if self._kind == "knowledge" else FONT_BODY,
            "#f8fafc", weight=700,
        ))
        head.addWidget(tlab, 1)
        meta = QVBoxLayout()
        meta.setSpacing(4)
        meta.addWidget(_origin_chip(source_kind), 0, Qt.AlignRight)
        where = QLabel(source_label or "")
        where.setStyleSheet(label_css(FONT_BODY, el_theme.TEXT_SECONDARY))
        where.setAlignment(Qt.AlignRight)
        meta.addWidget(where, 0, Qt.AlignRight)
        head.addLayout(meta, 0)
        return head

    def _knowledge_body(self) -> QWidget:
        host = QWidget()
        host.setStyleSheet("background:transparent;")
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        entries = self._entries()
        if not entries:
            empty = QLabel("（这张卡没有匹配的问答）" if self._query else "（这张卡还没有问答）")
            empty.setStyleSheet(label_css(FONT_BODY, el_theme.TEXT_DIM, extra="padding:8px 0;"))
            empty.setWordWrap(True)
            lay.addWidget(empty)
            return host
        for index, entry in enumerate(entries):
            if index:
                lay.addWidget(self._qa_rule())
            lay.addWidget(self._qa_block(entry))
        return host

    @staticmethod
    def _qa_rule() -> QFrame:
        line = QFrame()
        line.setObjectName("KnowledgeSummaryRule")
        line.setFixedHeight(1)
        line.setStyleSheet("#KnowledgeSummaryRule { background:#334155; border:none; }")
        return line

    def _qa_block(self, entry: Dict[str, Any]) -> QWidget:
        block = QWidget()
        block.setStyleSheet("background:transparent;")
        lay = QVBoxLayout(block)
        lay.setContentsMargins(0, 12, 0, 12)
        lay.setSpacing(8)
        lay.addLayout(self._qa_line(
            "问", str(entry.get("question") or ""), "#c4b5fd", FONT_EMPH, "#f8fafc",
        ))
        lay.addLayout(self._qa_line(
            "答", str(entry.get("answer") or ""), "#94a3b8", FONT_BODY, "#cbd5e1",
        ))
        return block

    @staticmethod
    def _qa_line(tag: str, text: str, tag_color: str, size: int, color: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        mark = QLabel(tag)
        mark.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        mark.setFixedWidth(40)
        mark.setMinimumHeight(int(size * 1.6))
        mark.setStyleSheet(label_css(FONT_BODY, tag_color, weight=700))
        body = QLabel(text or "（空）")
        body.setWordWrap(True)
        body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        body.setStyleSheet(label_css(size, color, weight=700 if tag == "问" else 400))
        row.addWidget(mark, 0, Qt.AlignTop)
        row.addWidget(body, 1)
        return row

    def _entries(self) -> List[Dict[str, Any]]:
        if self._kind == "knowledge":
            items = [e for e in (self._card.get("qa") or []) if isinstance(e, dict)]
        else:
            items = [e for e in (self._card.get("entries") or []) if isinstance(e, dict)]
        if self._query:
            items = [
                e for e in items
                if self._query in _entry_texts(e, self._kind)[0].lower()
                or self._query in _entry_texts(e, self._kind)[1].lower()
            ]
        return items

    def _reflow(self, width: int) -> None:
        if self._kind == "knowledge" or self._grid is None:
            return
        ncols = max(1, min(3, (width - 24) // _MIN_COL_WIDTH)) if width > 0 else 1
        if ncols == self._last_cols:
            return
        self._last_cols = ncols
        while self._grid.count():
            it = self._grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        entries = self._entries()
        for idx, e in enumerate(entries):
            col = idx % ncols
            row = idx // ncols
            self._grid.addWidget(self._make_row(e), row, col)
        if not entries:
            empty = QLabel("（该表无匹配内容）" if self._query else "（该表暂无内容）")
            empty.setStyleSheet(f"color:{el_theme.TEXT_DIM}; padding:6px;")
            self._grid.addWidget(empty, 0, 0)

    def _make_row(self, e: Dict[str, Any]) -> QWidget:
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(2, 2, 2, 2)
        rl.setSpacing(8)
        word = str(e.get("word", "") or "")
        wlab = QLabel(word)
        wlab.setStyleSheet(f"color:{el_theme.TEXT}; font-size:" + str(FONT_BODY) + "px; font-weight:700;")
        wlab.setCursor(Qt.PointingHandCursor)
        wlab.mouseDoubleClickEvent = lambda _e, lm=word: self.word_double_clicked.emit(lm)  # type: ignore[assignment]
        rl.addWidget(wlab, 0)
        defin = QLabel(str(e.get("definition", "") or ""))
        defin.setStyleSheet(f"color:{el_theme.TEXT_SECONDARY}; font-size:" + str(FONT_XS) + "px;")
        defin.setWordWrap(True)
        rl.addWidget(defin, 1)
        return row

    def reflow(self, width: int) -> None:
        self._reflow(width)


class CardBrowserPage(QWidget):
    """汇总页：单词卡 / 句子卡 / 知识卡 三个 tab + 顶部搜索框。"""

    word_requested = Signal(str)

    def __init__(self, workspace: Dict[str, Any], on_save: Optional[Callable[[], None]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._on_save = on_save
        self._bodies: Dict[str, QWidget] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # 搜索条
        search_row = QHBoxLayout()
        slabel = QLabel("搜索")
        slabel.setStyleSheet(f"color:{el_theme.TEXT_SECONDARY}; font-size:" + str(FONT_XS) + "px; font-weight:700;")
        self._search = QLineEdit()
        self._search.setPlaceholderText("按单词 / 释义 / 问答内容实时过滤…")
        self._search.setStyleSheet(el_theme.dialog_input_qss())
        self._search.textChanged.connect(lambda _: self.refresh())
        search_row.addWidget(slabel)
        search_row.addWidget(self._search, 1)
        root.addLayout(search_row)

        self._tabs = QTabWidget()
        self._tabs.setStyleSheet("QTabWidget::pane { border:none; background:#0b1220; }")
        root.addWidget(self._tabs, 1)
        for kind, label in (("word", "单词卡"), ("sentence", "句子卡"), ("knowledge", "知识卡")):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setStyleSheet("QScrollArea { background:#0b1220; border:none; }")
            # 防止内容少于视口时垂直居中（默认 AlignCenter）
            scroll.setAlignment(Qt.AlignTop)
            body = QWidget()
            bl = QVBoxLayout(body)
            bl.setContentsMargins(16, 14, 16, 14)
            bl.setSpacing(18)
            bl.addStretch(1)
            scroll.setWidget(body)
            self._bodies[kind] = body
            self._tabs.addTab(scroll, label)
        self._tabs.currentChanged.connect(lambda _: self.refresh())

    def set_initial_tab(self, kind: str) -> None:
        idx = {"word": 0, "sentence": 1, "knowledge": 2}.get(kind, 0)
        self._tabs.setCurrentIndex(idx)

    def refresh(self) -> None:
        q = self._search.text()
        self._render("word", elm.collect_all_word_cards(self._ws), q)
        self._render("sentence", elm.collect_all_sentence_cards(self._ws), q)
        self._render("knowledge", elm.collect_all_knowledge(self._ws), q)

    def _render(self, kind: str, items: List[Dict[str, Any]], query: str) -> None:
        body = self._bodies[kind]
        # 移除旧 section（保留末尾 stretch）
        while body.layout().count() > 1:
            it = body.layout().takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        # 搜索态下仅保留有命中条目的卡
        if query.strip():
            items = [it for it in items if _section_has_match(it["card"], kind, query)]
        if not items:
            tip = QLabel("（暂无卡片" + ("；或无匹配项" if query.strip() else "") + "：可在写作/口语文档或首页插入单词卡、句子卡、知识卡）")
            tip.setStyleSheet(f"color:{el_theme.TEXT_DIM}; padding:8px;")
            body.layout().insertWidget(0, tip)
            return
        width = max(360, self.width() - 40)
        for i, item in enumerate(items):
            sec = _CardSection(
                item["card"], item.get("source_label") or "", i, kind, query,
                str(item.get("source_kind") or ""), body)
            sec.word_double_clicked.connect(self.word_requested.emit)
            sec.reflow(width)
            body.layout().insertWidget(i, sec)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        width = max(360, self.width() - 40)
        for kind in self._bodies:
            body = self._bodies[kind]
            for i in range(body.layout().count()):
                w = body.layout().itemAt(i).widget()
                if isinstance(w, _CardSection):
                    w.reflow(width)
