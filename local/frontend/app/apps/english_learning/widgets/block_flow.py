# -*- coding: utf-8 -*-
"""文档内联块编辑器（钉钉文档式）。

写作 / 口语文档中的内容以「块」顺序混排：文本块与卡片块（单词卡 / 句子卡 /
知识卡 / 卡片容器）以 inline-block 形式依次排列。

插入方式（不影响周围上下文）：
- 光标位于空文本块时，按 Enter 或输入「/」弹出插入菜单；
- 每个块左侧悬浮工具条提供「后方插入卡片 / 删除」；
- 底部常驻插入条可追加卡片块。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
import copy
import os
import threading
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import QEvent, QTimer, Qt, Signal
from PySide2.QtGui import QCursor
from PySide2.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpacerItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning import theme as el_theme
from app.apps.english_learning.widgets.cards import (
    ArticleCardWidget,
    CardBlock,
    KnowledgeCardWidget,
    _FlowLayout,
    SentenceCardWidget,
    WordCardWidget,
)
from app.common.data_paths import normalize_media_ref, resolve_media_path
from app.common.recorder import Recorder, make_recording_path, play_stored_wav

_TEXT_CSS = (
    f"QTextEdit {{ background:transparent; color:{el_theme.TEXT}; border:none; "
    f"padding:4px 4px; font-size:" + str(FONT_H3) + "px; }}"
)
_TEXT_PAD_V = 8
_BTN_INSERT = (
    f"QPushButton {{ font-family:'{el_theme.FONT_FAMILY}'; font-size:{FONT_BODY}px; font-weight:700; "
    f"color:white; background:{el_theme.PRIMARY}; border:none; border-radius:6px; "
    f"padding:2px 12px; min-height:{int(FONT_BODY * 1.6) + 4}px; }}"
    f"QPushButton:hover {{ background:{el_theme.PRIMARY_HOVER}; }}"
)
_BTN_GHOST = el_theme.btn_ghost_qss()
_GUTTER_ADD = (
    f"QPushButton {{ background:transparent; color:{el_theme.ACCENT}; "
    f"border:1px solid {el_theme.BORDER}; border-radius:5px; "
    f"font-size:" + str(FONT_XS) + "px; font-weight:800; }}"
    f"QPushButton:hover {{ background:{el_theme.PRIMARY}; color:#fff; "
    f"border-color:{el_theme.PRIMARY}; }}"
)
_GUTTER_RM = (
    f"QPushButton {{ background:transparent; color:{el_theme.TEXT_SECONDARY}; "
    f"border:1px solid {el_theme.BORDER}; border-radius:5px; font-size:" + str(FONT_XS) + "px; }}"
    f"QPushButton:hover {{ background:{el_theme.DANGER}; color:#fff; "
    f"border-color:{el_theme.DANGER}; }}"
)

# 口语题卡专用样式
_Q_FIELD = (
    f"QTextEdit, QLineEdit, QComboBox {{ background:{el_theme.BG_INPUT}; color:{el_theme.TEXT}; "
    f"border:1px solid {el_theme.BORDER}; border-radius:6px; padding:8px 10px; font-size:" + str(FONT_BODY) + "px; }}"
)
_BTN_REC = (
    "QPushButton { background:#ef4444; color:#ffffff; border:none; border-radius:6px; "
    "padding:8px 14px; min-height:36px; font-size:" + str(FONT_BODY) + "px; font-weight:700; }"
    "QPushButton:hover { background:#dc2626; }"
)
_BTN_REC_ON = (
    "QPushButton { background:#0f172a; color:#fca5a5; border:1px solid #ef4444; "
    "border-radius:6px; padding:8px 14px; min-height:36px; font-size:" + str(FONT_BODY) + "px; font-weight:700; }"
)

# 卡片容器工具条按钮样式
_CSS_BTN = _BTN_INSERT
_CSS_BTN_GHOST = _BTN_GHOST


def _fit_text_height(edit: QTextEdit, font_px: int, pad_v: int) -> None:
    """把编辑框高度钳到正文高度，并留出一行的下限。

    高度短于正文时，即使关掉滚动条，滚轮仍能把这一行上下挪动。
    """
    edit.document().setDocumentMargin(0)
    doc_h = int(edit.document().size().height())
    floor = int(font_px * 1.6) + pad_v
    height = max(floor, doc_h + pad_v + 8)
    if edit.height() != height:
        edit.setFixedHeight(height)


def _clone_card(card: Dict[str, Any]) -> Dict[str, Any]:
    cloned = copy.deepcopy(card)
    kind = str(cloned.get("type") or "card")
    prefix = {
        "word_card": "wc",
        "word": "wc",
        "sentence_card": "sc",
        "sentence": "sc",
        "knowledge_card": "kc",
        "knowledge": "kc",
        "article_card": "ac",
        "card_block": "cb",
        "speak_question": "sq",
    }.get(kind, "cd")
    cloned["id"] = elm.new_id(prefix)
    for entry in cloned.get("entries") or []:
        if isinstance(entry, dict):
            entry["id"] = elm.new_id("ce")
    for qa in cloned.get("qa") or []:
        if isinstance(qa, dict):
            qa["id"] = elm.new_id("kq")
    nested = cloned.get("cards")
    if isinstance(nested, list):
        cloned["cards"] = [_clone_card(item) if isinstance(item, dict) else item for item in nested]
    return cloned


class _FlowTextEdit(QTextEdit):
    """自由文本块：自适应高度；输入「/」请求插入卡片。

    回车仅作普通换行，不拆分块（不新增 block）；只有「新增卡片」才新增 block。
    """

    insert_requested = Signal()
    focused = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._fitting = False
        self.setPlaceholderText("输入正文，或输入「/」插入卡片…")
        self.setStyleSheet(_TEXT_CSS)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setLineWrapMode(QTextEdit.WidgetWidth)
        self.document().setDocumentMargin(0)
        self.textChanged.connect(self._auto_grow)
        self._auto_grow()

    def _auto_grow(self) -> None:
        if self._fitting:
            return
        self._fitting = True
        try:
            _fit_text_height(self, FONT_H3, _TEXT_PAD_V)
        finally:
            self._fitting = False

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._auto_grow()

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.ignore()

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self.focused.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        # 回车只做普通换行（不拆分块、不弹菜单）；
        # 仅当空块输入「/」时弹出插入卡片菜单。
        if event.text() == "/" and not self.toPlainText().strip():
            self.insert_requested.emit()
            return
        super().keyPressEvent(event)


class _InsertPalette(QFrame):
    """弹出式插入菜单。"""

    chosen = Signal(str)

    def __init__(self, card_types, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent, Qt.Popup)
        self.setObjectName("_InsertPalette")
        self.setStyleSheet(
            f"QFrame#_InsertPalette {{ background:{el_theme.BG_PANEL}; "
            f"border:1px solid {el_theme.BORDER_MUTED}; border-radius:10px; }}"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)
        for lab, typ in card_types:
            b = QPushButton(lab)
            b.setStyleSheet(_BTN_GHOST)
            b.clicked.connect(lambda _=False, t=typ: self._pick(t))
            lay.addWidget(b)

    def _pick(self, typ: str) -> None:
        self.chosen.emit(typ)
        self.close()


class _BlockShell(QWidget):
    """块容器：纯包裹，无左侧工具条（删除由卡片组件内部的删除按钮负责）。"""

    insert_after = Signal()
    remove_requested = Signal()

    def __init__(self, content: QWidget, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        # 关键：块容器垂直方向「绝对不拉伸」——必须 Fixed（min==max==sizeHint）。
        # 之前用 Minimum 是错的：Minimum 含义是「可超过 sizeHint 增长」，QVBoxLayout 会
        # 把多余垂直空间全塞给它，于是文本块被撑到约 1/2 高（文字只占顶部，下方一大片空白），
        # 表现为「文字与卡片之间大量空白」「文本区高度≈1/2」。
        # Fixed 后块高度 = sizeHint = 内容（文字行数）自然高度，多余空间留在最底部，绝不撑高。
        # 水平方向用 Expanding：确保块在垂直布局里横向撑满父容器（100% 宽），
        # 否则会按内部最小内容宽度显示，窗口变窄时卡片反而超出窗口。
        self.setObjectName("BlockShell")
        self.setStyleSheet(
            "#BlockShell { background:transparent; }"
            "#BlockShell[selected=\"true\"] { background:#172554; border-radius:8px; }"
        )
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._content = content
        self._text: Optional[QTextEdit] = content if isinstance(content, _FlowTextEdit) else None
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(content, 1)

    def text_edit(self) -> Optional[QTextEdit]:
        return self._text


class BlockFlowEditor(QWidget):
    """顺序混排的文本 / 卡片块编辑器（钉钉文档式 inline-block）。"""

    changed = Signal()
    navigate_to_word = Signal(str)
    navigate_to_sentence = Signal(str)
    emphasize_child = Signal(str)

    def __init__(self, ws: Dict[str, Any], on_change: Optional[Callable[[], None]] = None,
                 card_types: Optional[List[tuple]] = None,
                 card_ops_on_card: bool = False,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ws = ws
        self._on_change = on_change
        self._card_ops_on_card = card_ops_on_card
        self._card_types = card_types or [
            ("单词卡", "word_card"), ("句子卡", "sentence_card"),
            ("知识卡", "knowledge_card"),
            ("文章卡片", "article_card"),
        ]
        self._node: Optional[Dict[str, Any]] = None
        self._shells: List[_BlockShell] = []
        self._tail_spacer: Optional[QSpacerItem] = None
        self._palette: Optional[_InsertPalette] = None
        self._pending_shell: Optional[_BlockShell] = None
        self._pending_text: Optional[QTextEdit] = None
        self._caret_edit: Optional[_FlowTextEdit] = None
        self._selected_shell: Optional[_BlockShell] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)
        self._host = QWidget()
        self._hl = QVBoxLayout(self._host)
        self._hl.setContentsMargins(0, 0, 0, 0)
        self._hl.setSpacing(6)
        root.addWidget(self._host, 1)
        self._bottom = self._make_insert_bar()

    def insert_bar(self) -> QWidget:
        """插入按钮条。由外层编辑器固定在可见区域底部，不跟正文一起滚走。"""
        return self._bottom

    # ── 底部插入条 ──
    def _make_insert_bar(self) -> QWidget:
        bar = QWidget()
        bl = _FlowLayout(bar, margin=0, spacing=8)
        for lab, typ in self._card_types:
            b = QPushButton(lab)
            b.setStyleSheet(_BTN_INSERT)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, t=typ: self._insert_card_at_caret(t))
            bl.addWidget(b)
        return bar

    # ── 块工厂 ──
    def _new_text_block(self, text: str = "") -> _BlockShell:
        te = _FlowTextEdit()
        if text:
            te.setPlainText(text)
        sh = _BlockShell(te)
        te.focused.connect(lambda ed=te: self._remember_caret(ed))
        te.insert_requested.connect(lambda: self._request_insert(sh))
        sh.insert_after.connect(lambda: self._request_insert_after(sh))
        sh.remove_requested.connect(lambda: self._remove_shell(sh))
        return sh

    def _new_card_block(self, card: Dict[str, Any]) -> _BlockShell:
        w = self._make_card_widget(card)
        sh = _BlockShell(w)
        # 卡片组件内部的删除按钮 → 删除该卡片（整个 block）
        if hasattr(w, "delete_requested"):
            w.delete_requested.connect(lambda: self._remove_shell(sh))
        self._watch_card(w)
        sh.installEventFilter(self)
        sh.insert_after.connect(lambda: self._request_insert_after(sh))
        sh.remove_requested.connect(lambda: self._remove_shell(sh))
        return sh

    def _make_card_widget(self, card: Dict[str, Any]) -> QWidget:
        t = card.get("type")
        w: Optional[QWidget] = None
        if t == "word_card":
            w = WordCardWidget(card, self._ws, self._on_change, None)
            w.navigate_to_word.connect(self.navigate_to_word.emit)
        elif t == "sentence_card":
            w = SentenceCardWidget(card, self._ws, self._on_change, None)
            w.navigate_to_sentence.connect(self.navigate_to_sentence.emit)
        elif t == "knowledge_card":
            w = KnowledgeCardWidget(card, self._on_change, None)
        elif t == "card_block":
            w = CardBlock(card, self._ws, self._on_change, None)
            w.add_card_requested.connect(lambda tp: w.add_card(tp))
            w.navigate_to_word.connect(self.navigate_to_word.emit)
            w.navigate_to_sentence.connect(self.navigate_to_sentence.emit)
        elif t == "speak_question":
            w = SpeakingQuestionBlock(card, self._on_change, None)
        elif t == "article_card":
            w = ArticleCardWidget(
                card, on_change=self._on_change,
                ctx={
                    "node": self._node,
                    "apply": self.apply_topic_actions,
                    "brief": self.topic_cards_brief,
                },
            )
        if w is None:
            w = QLabel("未知卡片类型")
        return w

    # ── 装载 ──
    def set_node(self, node: Dict[str, Any], is_top: bool = False) -> None:
        self._node = node
        self._clear()
        flow = node.get("flow")
        if isinstance(flow, list) and flow:
            for item in flow:
                if not isinstance(item, dict):
                    continue
                if item.get("t") == "text":
                    self._add_shell(self._new_text_block(str(item.get("text", ""))))
                elif item.get("t") == "card":
                    card = elm.find_card(node.get("blocks") or [], str(item.get("id", "")))
                    if card:
                        self._add_shell(self._new_card_block(card))
        else:
            body = str(node.get("body") or node.get("free_text") or "")
            if body:
                self._add_shell(self._new_text_block(body))
            else:
                self._add_shell(self._new_text_block(""))
            for b in (node.get("blocks") or []):
                if isinstance(b, dict):
                    self._add_shell(self._new_card_block(b))
        if not self._shells:
            self._add_shell(self._new_text_block(""))
        else:
            # 末尾若仍是卡片（非文本块），补一个可输入空文本块，
            # 确保"卡片下边还能输入文字"（图片式换行，卡片末端可继续输入/回车）。
            last = self._shells[-1]
            if not isinstance(last.text_edit(), _FlowTextEdit):
                self._add_shell(self._new_text_block(""))

    def _clear(self) -> None:
        while self._hl.count():
            it = self._hl.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        self._shells = []

    def _add_shell(self, shell: _BlockShell) -> None:
        # AlignTop 双保险：确保块停在顶部而非被布局居中/均摊。
        self._hl.addWidget(shell, 0, Qt.AlignTop)
        self._shells.append(shell)
        self._ensure_tail_stretch()

    def _insert_shell_at(self, shell: _BlockShell, idx: int) -> None:
        self._hl.insertWidget(idx, shell, 0, Qt.AlignTop)
        self._shells.insert(idx, shell)
        self._ensure_tail_stretch()

    def _ensure_tail_stretch(self) -> None:
        """末尾放一个垂直 Expanding 弹性项，吸收所有多余空间：

        各块紧凑堆在顶部（间隔仅 spacing），空白全部沉到最底部，
        不再被 QVBoxLayout 把空白「均摊成间隔」（表现为「单行文字垂直居中/在正中间」）。
        幂等：反复调用只保留一个尾部弹性项。
        """
        if self._tail_spacer is None:
            self._tail_spacer = QSpacerItem(0, 0, QSizePolicy.Minimum, QSizePolicy.Expanding)
        # 先移除（若已在布局中），再追加到末尾，保证唯一且始终在最后。
        self._hl.removeItem(self._tail_spacer)
        self._hl.addItem(self._tail_spacer)

    def _ensure_trailing_text(self, at_idx: int) -> None:
        """确保 at_idx 处是一个空文本块（卡片末端可继续输入文字，图片式换行）。"""
        if 0 <= at_idx < len(self._shells):
            te = self._shells[at_idx].text_edit()
            if isinstance(te, _FlowTextEdit) and not te.toPlainText().strip():
                return  # 已是空文本块，无需新增
        self._insert_shell_at(self._new_text_block(""), at_idx)

    # ── 插入 / 删除 ──
    def _request_insert(self, shell: _BlockShell) -> None:
        self._pending_shell = shell
        self._pending_text = shell.text_edit()
        self._open_palette()

    def _request_insert_after(self, shell: _BlockShell) -> None:
        self._pending_shell = shell
        self._pending_text = None
        self._open_palette()

    def _open_palette(self) -> None:
        if self._palette is not None:
            self._palette.close()
        self._palette = _InsertPalette(self._card_types, self)
        self._palette.chosen.connect(self._on_palette_chosen)
        self._palette.move(QCursor.pos())
        self._palette.show()
        self._palette.setFocus()

    def _on_palette_chosen(self, typ: str) -> None:
        node = self._node
        if node is None:
            return
        card = self._create_card(typ)
        if card is None:
            return
        node.setdefault("blocks", []).append(card)
        shell = self._new_card_block(card)
        src = self._pending_shell
        if src is not None and src in self._shells:
            idx = self._shells.index(src)
            te = src.text_edit()
            src_is_empty_text = isinstance(te, _FlowTextEdit) and not te.toPlainText().strip()
            if src_is_empty_text:
                # 空文本行 → 卡片顶替该行（头部正处用户所在行，该行不再可填写文字）
                self._insert_shell_at(shell, idx)
                self._remove_shell(src)
                insert_at = idx
            else:
                # 非空文本行 → 卡片插在其后（同一行无法同时容纳文字与卡片）
                self._insert_shell_at(shell, idx + 1)
                insert_at = idx + 1
            # 卡片末端（紧邻其后）保留一个可输入空文本块，确保"卡片下边还能输入文字"
            self._ensure_trailing_text(insert_at + 1)
        else:
            self._add_shell(shell)
            self._ensure_trailing_text(self._shells.index(shell) + 1)
        self._pending_shell = None
        self._pending_text = None
        self._emit_change()

    def _create_card(self, typ: str) -> Optional[Dict[str, Any]]:
        if typ == "word_card":
            c = elm.default_word_card()
            c["type"] = "word_card"
        elif typ == "sentence_card":
            c = elm.default_sentence_card()
            c["type"] = "sentence_card"
        elif typ == "knowledge_card":
            c = elm.default_knowledge_card()
            c["type"] = "knowledge_card"
        elif typ == "card_block":
            c = elm.default_card_block()
        elif typ == "speak_question":
            c = elm.default_speaking_question()
            c["type"] = "speak_question"
        elif typ == "article_card":
            from app.apps.english_learning.widgets.my_essays import _stamp_now
            c = {"id": elm.new_id("ac"), "type": "article_card", "essay": "", "grade": None,
                 "status": "draft", "history": [], "submissions": [],
                 "updated_at": _stamp_now(), "content_cleared": False}
        else:
            return None
        return c

    def _remember_caret(self, edit: _FlowTextEdit) -> None:
        self._caret_edit = edit

    def _focused_text(self) -> Optional[_FlowTextEdit]:
        from PySide2.QtWidgets import QApplication

        focused = QApplication.focusWidget()
        if isinstance(focused, _FlowTextEdit):
            return focused
        edit = self._caret_edit
        if isinstance(edit, _FlowTextEdit) and self._shell_for_text(edit) is not None:
            return edit
        return None

    def _shell_for_text(self, edit: QTextEdit) -> Optional[_BlockShell]:
        for shell in self._shells:
            if shell.text_edit() is edit:
                return shell
        return None

    def _shell_of(self, widget: QWidget) -> Optional[_BlockShell]:
        current: Optional[QWidget] = widget
        while current is not None:
            if isinstance(current, _BlockShell) and current in self._shells:
                return current
            current = current.parentWidget()
        return None

    def _watch_card(self, widget: QWidget) -> None:
        targets = [widget]
        targets.extend(widget.findChildren(QWidget))
        for item in targets:
            if bool(item.property("_flow_watched")):
                continue
            item.setProperty("_flow_watched", True)
            item.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.ChildAdded:
            child = event.child()
            if isinstance(child, QWidget):
                self._watch_card(child)
        elif event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            shell = self._shell_of(obj)
            if shell is not None and shell.text_edit() is None:
                self._select_shell(shell)
        return False

    def _select_shell(self, shell: Optional[_BlockShell]) -> None:
        self._selected_shell = shell if shell is not None and shell.text_edit() is None else None
        for item in self._shells:
            selected = item is self._selected_shell
            item.setProperty("selected", selected)
            item.style().unpolish(item)
            item.style().polish(item)

    def _card_of(self, shell: _BlockShell) -> Optional[Dict[str, Any]]:
        inner = shell._content
        card = getattr(inner, "_card", None) or getattr(inner, "_block", None)
        return card if isinstance(card, dict) else None

    def _insert_card_at_caret(self, typ: str, card: Optional[Dict[str, Any]] = None) -> None:
        node = self._node
        if node is None:
            return
        if card is None:
            card = self._create_card(typ)
        if card is None:
            return
        node.setdefault("blocks", []).append(card)
        shell = self._new_card_block(card)
        edit = self._focused_text()
        src = self._shell_for_text(edit) if edit is not None else None
        if src is None or src not in self._shells or edit is None:
            self._place_card_fallback(shell)
        else:
            cursor = edit.textCursor()
            pos = min(cursor.position(), cursor.anchor())
            full = edit.toPlainText()
            before, after = full[:pos], full[pos:]
            idx = self._shells.index(src)
            if before:
                edit.blockSignals(True)
                edit.setPlainText(before)
                edit.blockSignals(False)
                edit._auto_grow()
                self._insert_shell_at(shell, idx + 1)
                place = idx + 1
            else:
                self._insert_shell_at(shell, idx)
                self._detach_shell(src)
                place = self._shells.index(shell)
            if after:
                self._insert_shell_at(self._new_text_block(after), place + 1)
            else:
                self._ensure_trailing_text(place + 1)
        self._select_shell(shell)
        self._merge_adjacent_text_blocks()
        self._ensure_trailing()
        self._ensure_tail_stretch()
        self._emit_change()

    def _place_card_fallback(self, shell: _BlockShell) -> None:
        selected = self._selected_shell
        if selected in self._shells and selected.text_edit() is None:
            index = self._shells.index(selected) + 1
            self._insert_shell_at(shell, index)
            self._ensure_trailing_text(index + 1)
            return
        last = self._shells[-1] if self._shells else None
        if last is not None and isinstance(last.text_edit(), _FlowTextEdit) and not last.text_edit().toPlainText().strip():
            self._insert_shell_at(shell, len(self._shells) - 1)
        else:
            self._add_shell(shell)
        self._ensure_trailing_text(self._shells.index(shell) + 1)

    def _relayout_shells(self) -> None:
        for shell in self._shells:
            self._hl.removeWidget(shell)
        if self._tail_spacer is not None:
            self._hl.removeItem(self._tail_spacer)
        for shell in self._shells:
            self._hl.addWidget(shell, 0, Qt.AlignTop)
        self._ensure_tail_stretch()

    def _detach_shell(self, shell: _BlockShell) -> None:
        if self._caret_edit is shell.text_edit():
            self._caret_edit = None
        if self._selected_shell is shell:
            self._selected_shell = None
        if shell in self._shells:
            self._shells.remove(shell)
        index = self._hl.indexOf(shell)
        if index >= 0:
            self._hl.takeAt(index)
        shell.deleteLater()

    def _remove_shell(self, shell: _BlockShell) -> None:
        self._detach_shell(shell)
        self._merge_adjacent_text_blocks()
        self._ensure_trailing()
        self._ensure_tail_stretch()
        self._emit_change()

    def _merge_adjacent_text_blocks(self) -> None:
        """合并任意两个相邻的文本块（后一段并入前一段并删除后者），保持文字连续。"""
        i = 0
        while i + 1 < len(self._shells):
            a, b = self._shells[i], self._shells[i + 1]
            ta, tb = a.text_edit(), b.text_edit()
            if isinstance(ta, _FlowTextEdit) and isinstance(tb, _FlowTextEdit):
                a_txt = ta.toPlainText()
                b_txt = tb.toPlainText()
                ta.setPlainText((a_txt + "\n" + b_txt) if (a_txt and b_txt) else (a_txt or b_txt))
                j = self._hl.indexOf(b)
                if j >= 0:
                    self._hl.takeAt(j)
                b.deleteLater()
                self._shells.pop(i + 1)
                # 不前进 i，重新检查当前位置（可能连续多段待合并）
            else:
                i += 1

    def _ensure_trailing(self) -> None:
        """保证至少有一个可编辑文本块；且末尾若为卡片则补一个空文本块。"""
        if not self._shells:
            self._add_shell(self._new_text_block(""))
        elif not isinstance(self._shells[-1].text_edit(), _FlowTextEdit):
            self._add_shell(self._new_text_block(""))

    # ── 持久化 ──
    def flush(self, node: Optional[Dict[str, Any]] = None) -> None:
        node = node or self._node
        if node is None:
            return
        texts: List[str] = []
        flow: List[Dict[str, Any]] = []
        cards: List[Dict[str, Any]] = []
        for sh in self._shells:
            te = sh.text_edit()
            if isinstance(te, _FlowTextEdit):
                txt = te.toPlainText()
                texts.append(txt)
                if txt.strip():
                    flow.append({"t": "text", "text": txt})
            else:
                inner = sh._content
                card = getattr(inner, "_card", None) or getattr(inner, "_block", None)
                if isinstance(card, dict):
                    flow.append({"t": "card", "id": str(card.get("id", ""))})
                    if card not in cards:
                        cards.append(card)
        previous = str(node.get("body") or "")
        body = "\n".join(texts)
        from app.apps.english_learning.widgets.my_essays import note_topic_text
        note_topic_text(node, previous, body)
        node["body"] = body
        node["flow"] = flow
        node["blocks"] = cards

    def _emit_change(self) -> None:
        if self._node is not None:
            self.flush(self._node)
        if callable(self._on_change):
            self._on_change()

    def _iter_topic_cards(self):
        for shell in self._shells:
            widget = getattr(shell, "_content", None)
            if widget is None:
                continue
            block = getattr(widget, "_block", None)
            if isinstance(block, dict):
                for child in block.get("cards") or []:
                    if isinstance(child, dict):
                        yield child
                continue
            card = getattr(widget, "_card", None)
            if isinstance(card, dict):
                yield card

    def topic_cards_brief(self) -> str:
        lines = []
        for card in self._iter_topic_cards():
            kind = card.get("type")
            title = str(card.get("title") or "未命名")
            cid = str(card.get("id") or "")
            if kind in ("knowledge", "knowledge_card"):
                questions = [
                    str(item.get("question") or "").strip()
                    for item in (card.get("qa") or [])
                    if isinstance(item, dict) and str(item.get("question") or "").strip()
                ]
                lines.append(f"知识卡 id={cid} 标题={title} 已有问题：{'；'.join(questions[:8]) or '无'}")
            elif kind in ("word", "word_card"):
                words = [
                    str(item.get("word") or "").strip()
                    for item in (card.get("entries") or [])
                    if isinstance(item, dict) and str(item.get("word") or "").strip()
                ]
                lines.append(f"单词卡 id={cid} 标题={title} 词：{'、'.join(words[:12]) or '无'}")
            elif kind in ("sentence", "sentence_card"):
                phrases = [
                    str(item.get("word") or "").strip()
                    for item in (card.get("entries") or [])
                    if isinstance(item, dict) and str(item.get("word") or "").strip()
                ]
                lines.append(f"短语卡 id={cid} 标题={title} 条目：{'、'.join(phrases[:8]) or '无'}")
        return "\n".join(lines)

    def apply_topic_actions(self, article_card: Dict[str, Any], actions: List[Dict[str, Any]]) -> str:
        """把写作助手的卡片操作写进当前题目，并刷新已经打开的卡片。"""
        notes: List[str] = []
        touched: List[str] = []
        for action in actions or []:
            if not isinstance(action, dict):
                continue
            op = str(action.get("op") or "")
            if op == "add_knowledge":
                note, cid = self._op_add_knowledge(article_card, action)
            elif op == "add_word":
                note, cid = self._op_add_entry(article_card, action, phrase=False)
            elif op == "add_phrase":
                note, cid = self._op_add_entry(article_card, action, phrase=True)
            else:
                continue
            if note:
                notes.append(note)
            if cid:
                touched.append(cid)
        for cid in touched:
            self._refresh_topic_card(cid)
        if notes:
            self._ensure_trailing()
            self._emit_change()
        return "\n".join(notes)

    def _match_topic_card(self, kinds: tuple, card_id: str, title: str) -> Optional[Dict[str, Any]]:
        found = [card for card in self._iter_topic_cards() if card.get("type") in kinds]
        if card_id:
            for card in found:
                if str(card.get("id") or "") == card_id:
                    return card
        if title:
            for card in found:
                if str(card.get("title") or "").strip() == title:
                    return card
        return None

    def _insert_new_topic_card(self, article_card: Dict[str, Any], card: Dict[str, Any]) -> None:
        shell = self._new_card_block(card)
        index = len(self._shells)
        for i, existing in enumerate(self._shells):
            inner = getattr(existing, "_content", None)
            if getattr(inner, "_card", None) is article_card:
                index = i + 1
                break
        else:
            if self._shells and isinstance(self._shells[-1].text_edit(), _FlowTextEdit):
                if not self._shells[-1].text_edit().toPlainText().strip():
                    index = len(self._shells) - 1
        self._insert_shell_at(shell, index)

    def _op_add_knowledge(self, article_card: Dict[str, Any], action: Dict[str, Any]):
        question = str(action.get("question") or "").strip()
        answer = str(action.get("answer") or "").strip()
        if not question and not answer:
            return "", ""
        title = str(action.get("title") or "").strip()
        card_id = str(action.get("card_id") or "").strip()
        card = self._match_topic_card(("knowledge", "knowledge_card"), card_id, title)
        created = card is None
        if card is None:
            card = self._create_card("knowledge_card") or {}
            if title:
                card["title"] = title
            self._insert_new_topic_card(article_card, card)
        else:
            existing = {
                str(item.get("question") or "").strip()
                for item in (card.get("qa") or [])
                if isinstance(item, dict)
            }
            if question and question in existing:
                return f"知识卡「{card.get('title') or '未命名'}」里已经有这个问题。", str(card.get("id") or "")
        card.setdefault("qa", []).append({
            "id": elm._card_qa_id(),
            "question": question,
            "answer": answer,
        })
        name = str(card.get("title") or "未命名")
        if created:
            return f"已新建知识卡「{name}」，并写入：{question or answer}", str(card.get("id") or "")
        return f"已写入知识卡「{name}」：{question or answer}", str(card.get("id") or "")

    def _op_add_entry(self, article_card: Dict[str, Any], action: Dict[str, Any], phrase: bool):
        if phrase:
            word = str(action.get("phrase") or action.get("word") or "").strip()
            definition = str(action.get("meaning") or action.get("definition") or "").strip()
            kinds = ("sentence", "sentence_card")
            create_type = "sentence_card"
            label = "短语卡"
        else:
            word = str(action.get("word") or "").strip()
            definition = str(action.get("definition") or "").strip()
            kinds = ("word", "word_card")
            create_type = "word_card"
            label = "单词卡"
        if not word:
            return "", ""
        title = str(action.get("title") or "").strip()
        card_id = str(action.get("card_id") or "").strip()
        card = self._match_topic_card(kinds, card_id, title)
        created = card is None
        if card is None:
            card = self._create_card(create_type) or {}
            if title:
                card["title"] = title
            elif phrase:
                card["title"] = "短语"
            self._insert_new_topic_card(article_card, card)
        else:
            owned = {
                str(item.get("word") or "").strip().lower()
                for item in (card.get("entries") or [])
                if isinstance(item, dict)
            }
            if word.lower() in owned:
                return f"{label}「{card.get('title') or '未命名'}」里已经有「{word}」。", str(card.get("id") or "")
        card.setdefault("entries", []).append({
            "id": elm._card_entry_id(),
            "word": word,
            "definition": definition,
        })
        name = str(card.get("title") or "未命名")
        if created:
            return f"已新建{label}「{name}」，并写入：{word}", str(card.get("id") or "")
        return f"已写入{label}「{name}」：{word}", str(card.get("id") or "")

    def _refresh_topic_card(self, card_id: str) -> None:
        if not card_id:
            return
        for shell in self._shells:
            widget = getattr(shell, "_content", None)
            if widget is None:
                continue
            block = getattr(widget, "_block", None)
            if isinstance(block, dict):
                nested = [
                    str(item.get("id") or "")
                    for item in (block.get("cards") or [])
                    if isinstance(item, dict)
                ]
                if card_id in nested and hasattr(widget, "_apply_layout"):
                    widget._apply_layout()
                continue
            held = getattr(widget, "_card", None)
            if not isinstance(held, dict) or str(held.get("id") or "") != card_id:
                continue
            if hasattr(widget, "_rebuild"):
                widget._rebuild()
            elif hasattr(widget, "_rebuild_list"):
                widget._rebuild_list()


class SpeakingQuestionBlock(QFrame):
    """口语题卡：白色边框、整行、高度自适应的 inline-block。

    展示：试题名称 + 题型 + 录音按钮 + 往期录音列表（播放 / 转写 / 删除 / 新增）。
    由 block_flow 作为普通块插入到二级节点文章（见 BlockFlowEditor）。
    其 dict 存放于 node["blocks"]，flush 时由 BlockFlowEditor 读取并落盘。
    """

    changed = Signal()
    delete_requested = Signal()
    _asr_ready = Signal(object, str, str)

    def __init__(self, card: Dict[str, Any], on_change=None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._card = card
        self._on_change = on_change
        self._asr_ready.connect(self._apply_transcript)
        self._recorder = Recorder.instance()
        self.setObjectName("_SpQ")
        self.setStyleSheet(
            "QFrame#_SpQ { background:#0f172a; border:1px solid #e5e7eb; border-radius:10px; }"
        )
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # ── 头：标题 + 题型 + 录音 ──
        head = QHBoxLayout()
        self._title_lab = QLabel(str(card.get("title", "") or "未命口语题"))
        self._title_lab.setStyleSheet(label_css(FONT_BODY, "#f1f5f9", weight=800))
        self._title_lab.setCursor(Qt.PointingHandCursor)
        self._title_lab.mouseDoubleClickEvent = self._on_title_dbl  # type: ignore[assignment]
        head.addWidget(self._title_lab, 1)
        self._title_edit = QLineEdit(str(card.get("title", "") or ""))
        self._title_edit.setStyleSheet(_Q_FIELD)
        self._title_edit.setVisible(False)
        self._title_edit.returnPressed.connect(self._commit_title)
        self._title_edit.editingFinished.connect(self._commit_title)
        head.addWidget(self._title_edit)
        self._type_combo = QComboBox()
        self._type_combo.addItems([elm.SPOKEN_QUESTION_TYPES[k] for k in elm.SPOKEN_QUESTION_TYPES])
        cur = card.get("q_type", "basic")
        idx = list(elm.SPOKEN_QUESTION_TYPES).index(cur) if cur in elm.SPOKEN_QUESTION_TYPES else 0
        self._type_combo.setCurrentIndex(idx)
        self._type_combo.setStyleSheet(_Q_FIELD)
        self._type_combo.setMaximumWidth(300)
        self._type_combo.currentIndexChanged.connect(self._on_type)
        head.addWidget(self._type_combo)
        self._rec_btn = QPushButton("● 录音")
        self._rec_btn.setStyleSheet(_BTN_REC)
        self._rec_btn.clicked.connect(self._toggle_record)
        head.addWidget(self._rec_btn)
        self._del_btn = QPushButton("✕")
        self._del_btn.setFixedSize(36, 36)
        self._del_btn.setCursor(Qt.PointingHandCursor)
        self._del_btn.setToolTip("删除此题卡")
        self._del_btn.setStyleSheet(
            "QPushButton { background:transparent; color:#64748b; border:none; font-size:" + str(FONT_XS) + "px; }"
            "QPushButton:hover { color:#ef4444; }"
        )
        self._del_btn.clicked.connect(lambda _=False: self.delete_requested.emit())
        head.addWidget(self._del_btn)
        root.addLayout(head)

        # ── 录音计时 ──
        self._elapsed = QLabel("")
        self._elapsed.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        root.addWidget(self._elapsed)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._secs = 0

        # ── 题干 / 场景 / 关系 ──
        self._prompt = QTextEdit()
        self._prompt.setPlaceholderText("题干 / 题目文本（长回答类型可展示给考生；其他类型仅考官口述）")
        self._prompt.setStyleSheet(_Q_FIELD)
        self._prompt.setMaximumHeight(120)
        self._prompt.setLineWrapMode(QTextEdit.WidgetWidth)
        self._prompt.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._prompt.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._prompt.setPlainText(str(card.get("prompt", "") or ""))
        self._prompt.textChanged.connect(self._on_prompt)
        root.addWidget(self._prompt)

        self._scenario = QTextEdit()
        self._scenario.setPlaceholderText("场景描述（如：人工智能爆火；男女考完化学考试，男生差女生好）")
        self._scenario.setStyleSheet(_Q_FIELD)
        self._scenario.setMaximumHeight(120)
        self._scenario.setLineWrapMode(QTextEdit.WidgetWidth)
        self._scenario.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scenario.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scenario.setPlainText(str(card.get("scenario", "") or ""))
        self._scenario.textChanged.connect(self._on_scenario)
        root.addWidget(self._scenario)

        self._rel_combo = QComboBox()
        self._rel_combo.addItems(list(elm.SPOKEN_RELATIONSHIPS))
        rel = card.get("relationship", "一般朋友")
        if rel in elm.SPOKEN_RELATIONSHIPS:
            self._rel_combo.setCurrentText(rel)
        self._rel_combo.setStyleSheet(_Q_FIELD)
        self._rel_combo.setMaximumWidth(160)
        self._rel_combo.currentTextChanged.connect(self._on_rel)
        self._rel_row = QHBoxLayout()
        self._rel_row.addWidget(QLabel("角色关系"))
        self._rel_row.addWidget(self._rel_combo)
        self._rel_row.addStretch(1)
        root.addLayout(self._rel_row)

        self._apply_type_visibility()

        # ── 往期录音 ──
        rec_lab = QLabel("往期录音")
        rec_lab.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        root.addWidget(rec_lab)
        self._rec_host = QWidget()
        self._rec_lay = QVBoxLayout(self._rec_host)
        self._rec_lay.setContentsMargins(0, 0, 0, 0)
        self._rec_lay.setSpacing(4)
        root.addWidget(self._rec_host)
        self._rebuild_recordings()

    # ── 题型相关 ──
    def _apply_type_visibility(self) -> None:
        qt = self._card.get("q_type", "basic")
        self._prompt.setVisible(qt in ("basic", "long"))
        self._scenario.setVisible(qt in ("scene", "dialogue"))
        self._rel_row.setEnabled(qt == "dialogue")
        self._rel_combo.setVisible(qt == "dialogue")

    def _on_type(self, idx: int) -> None:
        qt = list(elm.SPOKEN_QUESTION_TYPES)[idx]
        self._card["q_type"] = qt
        self._apply_type_visibility()
        self._emit_change()

    def _on_prompt(self) -> None:
        self._card["prompt"] = self._prompt.toPlainText().strip()
        self._emit_change()

    def _on_scenario(self) -> None:
        self._card["scenario"] = self._scenario.toPlainText().strip()
        self._emit_change()

    def _on_rel(self, text: str) -> None:
        self._card["relationship"] = text
        self._emit_change()

    # ── 标题编辑 ──
    def _on_title_dbl(self, _e) -> None:
        self._title_edit.setText(self._title_lab.text())
        self._title_lab.hide()
        self._title_edit.show()
        self._title_edit.setFocus()
        self._title_edit.selectAll()

    def _commit_title(self) -> None:
        text = self._title_edit.text().strip() or "未命口语题"
        self._card["title"] = text
        self._title_lab.setText(text)
        self._title_edit.hide()
        self._title_lab.show()
        self._emit_change()

    # ── 录音 ──
    def _toggle_record(self) -> None:
        if self._recorder.is_recording:
            path = self._recorder.stop(make_recording_path())
            self._timer.stop()
            self._elapsed.setText("")
            self._rec_btn.setText("● 录音")
            self._rec_btn.setStyleSheet(_BTN_REC)
            if path:
                rec = elm.default_speaking_recording(normalize_media_ref(path), self._secs)
                self._card.setdefault("recordings", []).append(rec)
                self._rebuild_recordings()
                self._emit_change()
            return
        if not self._recorder.available:
            QMessageBox.warning(self, "录音", "当前环境无法录音：" + self._recorder.hint())
            return
        if self._recorder.start():
            self._secs = 0
            self._elapsed.setText("00:00")
            self._timer.start(1000)
            self._rec_btn.setText("■ 停止")
            self._rec_btn.setStyleSheet(_BTN_REC_ON)

    def _tick(self) -> None:
        self._secs += 1
        m, s = divmod(self._secs, 60)
        self._elapsed.setText(f"录音中 {m:02d}:{s:02d}")

    # ── 往期录音 ──
    def _rebuild_recordings(self) -> None:
        while self._rec_lay.count():
            it = self._rec_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        recs = [r for r in (self._card.get("recordings") or []) if isinstance(r, dict)]
        if not recs:
            tip = QLabel("（暂无录音，点击上方「● 录音」开始做题录音）")
            tip.setStyleSheet(label_css(FONT_XS, "#64748b", extra="padding:2px 4px"))
            self._rec_lay.addWidget(tip)
            return
        for rec in recs:
            self._rec_lay.addWidget(self._make_rec_row(rec))

    def _make_rec_row(self, rec: Dict[str, Any]) -> QWidget:
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(2, 2, 2, 2)
        rl.setSpacing(6)
        dur = int(rec.get("duration", 0) or 0)
        md = f"{dur // 60:02d}:{dur % 60:02d}"
        play = QPushButton("▶")
        play.setMinimumSize(36, 42)
        play.setStyleSheet(_BTN_GHOST)
        play.setToolTip("播放")
        play.clicked.connect(lambda _=False, p=rec.get("path", ""): self._play_rec(p))
        rl.addWidget(play)
        tr = QPushButton("转写")
        tr.setMinimumHeight(42)
        tr.setStyleSheet(_BTN_GHOST)
        tr_hint = asr_unavailable_hint()
        tr.setToolTip(tr_hint or "语音转文字（ASR）")
        tr.setEnabled(not tr_hint)
        if not tr_hint:
            tr.clicked.connect(lambda _=False, r=rec: self._transcribe(r))
        rl.addWidget(tr)
        delb = QPushButton("✕")
        delb.setFixedSize(36, 36)
        delb.setStyleSheet(_GUTTER_RM)
        delb.setToolTip("删除录音")
        delb.clicked.connect(lambda _=False, r=rec: self._delete_rec(r))
        rl.addWidget(delb)
        info = QLabel(f"{md} · {str(rec.get('created_at', ''))[:16]}")
        info.setStyleSheet(label_css(FONT_XS, "#cbd5e1"))
        rl.addWidget(info, 1)
        trans = str(rec.get("transcript", "") or "").strip()
        if trans:
            tl = QLabel(f"转写：{trans[:80]}")
            tl.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
            tl.setWordWrap(True)
            rl.addWidget(tl, 2)
        return row

    def _delete_rec(self, rec: Dict[str, Any]) -> None:
        rid = str(rec.get("id", ""))
        self._card["recordings"] = [
            r for r in (self._card.get("recordings") or [])
            if isinstance(r, dict) and str(r.get("id")) != rid
        ]
        self._rebuild_recordings()
        self._emit_change()

    def _play_rec(self, stored_path: str) -> None:
        ok, err = play_stored_wav(str(stored_path or ""))
        if not ok:
            QMessageBox.warning(self, "播放", err or "播放失败")

    def _transcribe(self, rec: Dict[str, Any]) -> None:
        hint = asr_unavailable_hint()
        if hint:
            QMessageBox.information(self, "转写", hint)
            return
        wav = resolve_media_path(str(rec.get("path", "") or ""))
        if not wav or not os.path.isfile(wav):
            QMessageBox.warning(self, "转写", f"录音文件不存在：{rec.get('path', '')}")
            return

        def _job() -> None:
            from app.common.asr import transcribe_wav

            result = transcribe_wav(wav)
            text = str(result.get("text", "") or "").strip()
            err = "" if result.get("ok") and text else str(result.get("error") or "转写失败")
            self._asr_ready.emit(rec, text, err)

        threading.Thread(target=_job, daemon=True).start()

    def _apply_transcript(self, rec: Dict[str, Any], text: str, err: str) -> None:
        if err or not text:
            QMessageBox.warning(self, "转写", err or "转写失败")
            return
        rec["transcript"] = text
        self._rebuild_recordings()
        self._emit_change()

    def _emit_change(self) -> None:
        if callable(self._on_change):
            self._on_change()
        self.changed.emit()


def asr_unavailable_hint() -> str:
    """ASR 不可用时返回说明；可用则返回空字符串。"""
    try:
        from app.common.asr import Recognizer
    except Exception as e:  # noqa: BLE001
        return f"ASR 模块不可用：{e}"
    eng = Recognizer.instance()
    if not eng.available:
        return eng.hint() or "ASR 不可用（模型管理 → 多模态）"
    return ""


def Recognizer_available() -> bool:
    """轻量探测：ASR 是否真正可用。"""
    return not asr_unavailable_hint()
