"""小窗「知识收录」。单词卡、短语卡、知识卡和联系组都写在工作区顶层，不挂到文章节点。"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning.unified_lookup import QueryKind, classify_query
from app.apps.english_learning.word_links import all_groups
from app.common.typography import FONT_BODY, FONT_H3, FONT_XS, button_css, input_css, label_css


_KINDS = (
    ("word", "单词卡"),
    ("phrase", "短语卡"),
    ("knowledge", "知识卡"),
    ("group", "组"),
)
_LIST_KEY = {"word": "word_cards", "phrase": "sentence_cards", "knowledge": "knowledge_items"}


def _field() -> QLineEdit:
    edit = QLineEdit()
    edit.setStyleSheet(input_css(FONT_BODY, "#e2e8f0", "#0f172a", "#334155"))
    edit.setMinimumHeight(int(FONT_BODY * 1.6 + 16))
    return edit


def _primary(text: str) -> QPushButton:
    btn = QPushButton(text)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setStyleSheet(button_css(FONT_BODY, "#ffffff", bg="#2563eb"))
    return btn


def _ghost(text: str) -> QPushButton:
    btn = QPushButton(text)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setStyleSheet(button_css(FONT_BODY, "#e2e8f0", border="1px solid #334155"))
    return btn


class _Pick(QFrame):
    clicked = Signal()

    def __init__(self, title: str, preview: str) -> None:
        super().__init__()
        self.setObjectName("IntakePick")
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("#IntakePick { background:#1e293b; border:none; border-radius:8px; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(4)
        name = QLabel(title)
        name.setWordWrap(True)
        name.setStyleSheet(label_css(FONT_BODY, "#e2e8f0", weight=700))
        lay.addWidget(name)
        if preview:
            extra = QLabel(preview)
            extra.setWordWrap(True)
            extra.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
            lay.addWidget(extra)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class _CardDetail(QWidget):
    """编辑一张顶层卡片。返回后仍在知识收录里。"""

    def __init__(self, card: Dict[str, Any], kind: str, on_save, on_back) -> None:
        super().__init__()
        self._card = card
        self._kind = kind
        self._on_save = on_save
        self._on_back = on_back
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)
        head = QHBoxLayout()
        back = _ghost("返回")
        back.clicked.connect(on_back)
        head.addWidget(back, 0)
        title = QLabel({"word": "单词卡", "phrase": "短语卡"}.get(kind, "知识卡"))
        title.setStyleSheet(label_css(FONT_H3, "#f8fafc", weight=700))
        head.addWidget(title, 1)
        root.addLayout(head)

        self._title = _field()
        self._title.setText(str(card.get("title") or ""))
        self._title.setPlaceholderText("卡片标题")
        self._title.editingFinished.connect(self._save_title)
        root.addWidget(self._title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        host = QWidget()
        self._rows = QVBoxLayout(host)
        self._rows.setContentsMargins(0, 0, 0, 0)
        self._rows.setSpacing(8)
        scroll.setWidget(host)
        root.addWidget(scroll, 1)

        self._error = QLabel("")
        self._error.setWordWrap(True)
        self._error.setStyleSheet(label_css(FONT_XS, "#fca5a5"))
        root.addWidget(self._error)

        if kind == "knowledge":
            self._question = _field()
            self._question.setPlaceholderText("问题")
            self._answer = _field()
            self._answer.setPlaceholderText("回答")
            root.addWidget(self._question)
            root.addWidget(self._answer)
            add = _primary("添加问答")
            add.clicked.connect(self._add_qa)
        else:
            self._term = _field()
            self._term.setPlaceholderText("单词" if kind == "word" else "短语")
            self._meaning = _field()
            self._meaning.setPlaceholderText("释义")
            root.addWidget(self._term)
            root.addWidget(self._meaning)
            add = _primary("添加一条")
            add.clicked.connect(self._add_entry)
        root.addWidget(add)
        delete = _ghost("删除这张卡")
        delete.clicked.connect(self._delete)
        root.addWidget(delete)
        self._rebuild()

    def _save_title(self) -> None:
        self._card["title"] = self._title.text().strip() or "未命名"
        if callable(self._on_save):
            self._on_save()

    def _rebuild(self) -> None:
        while self._rows.count():
            item = self._rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        if self._kind == "knowledge":
            rows = [item for item in (self._card.get("qa") or []) if isinstance(item, dict)]
            if not rows:
                self._rows.addWidget(self._empty("还没有问答。"))
                return
            for item in rows:
                question = str(item.get("question") or "").strip() or "（没有问题）"
                answer = str(item.get("answer") or "").strip()
                self._rows.addWidget(self._line(question, answer, item.get("id"), qa=True))
            return
        rows = [item for item in (self._card.get("entries") or []) if isinstance(item, dict)]
        if not rows:
            self._rows.addWidget(self._empty("还没有条目。"))
            return
        for item in rows:
            self._rows.addWidget(
                self._line(str(item.get("word") or ""), str(item.get("definition") or ""), item.get("id"), qa=False)
            )

    def _empty(self, text: str) -> QLabel:
        lab = QLabel(text)
        lab.setWordWrap(True)
        lab.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        return lab

    def _line(self, primary: str, secondary: str, item_id: Any, *, qa: bool) -> QWidget:
        row = QWidget()
        lay = QVBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        name = QLabel(primary)
        name.setWordWrap(True)
        name.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        lay.addWidget(name)
        if secondary:
            extra = QLabel(secondary)
            extra.setWordWrap(True)
            extra.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
            lay.addWidget(extra)
        remove = _ghost("移除")
        remove.clicked.connect(lambda _=False, ident=item_id, is_qa=qa: self._remove(ident, is_qa))
        lay.addWidget(remove, 0, Qt.AlignLeft)
        return row

    def _remove(self, item_id: Any, qa: bool) -> None:
        key = "qa" if qa else "entries"
        ident = str(item_id or "")
        self._card[key] = [
            item for item in (self._card.get(key) or [])
            if not (isinstance(item, dict) and str(item.get("id") or "") == ident)
        ]
        if callable(self._on_save):
            self._on_save()
        self._rebuild()

    def _add_entry(self) -> None:
        term = self._term.text().strip()
        meaning = self._meaning.text().strip()
        if not term:
            self._error.setText("先写单词或短语。")
            return
        kind = classify_query(term)
        if self._kind == "word" and kind != QueryKind.WORD:
            self._error.setText("单词卡只放单词。")
            return
        if self._kind == "phrase" and kind == QueryKind.WORD:
            self._error.setText("短语卡放短语或句子。")
            return
        owned = {
            str(item.get("word") or "").strip().lower()
            for item in (self._card.get("entries") or [])
            if isinstance(item, dict)
        }
        if term.lower() in owned:
            self._error.setText(f"「{term}」已经在这张卡里。")
            return
        self._card.setdefault("entries", []).append({
            "id": elm.new_id("ce"),
            "word": term,
            "definition": meaning,
        })
        self._term.clear()
        self._meaning.clear()
        self._error.setText("")
        if callable(self._on_save):
            self._on_save()
        self._rebuild()

    def _add_qa(self) -> None:
        question = self._question.text().strip()
        answer = self._answer.text().strip()
        if not question and not answer:
            self._error.setText("先写问题或回答。")
            return
        self._card.setdefault("qa", []).append({
            "id": elm.new_id("kq"),
            "question": question,
            "answer": answer,
        })
        self._question.clear()
        self._answer.clear()
        self._error.setText("")
        if callable(self._on_save):
            self._on_save()
        self._rebuild()

    def _delete(self) -> None:
        self._on_back(remove=self._card)


class KnowledgeIntakePage(QWidget):
    """浏览和新增顶层单词卡、短语卡、知识卡、联系组。"""

    def __init__(self, ws: Dict[str, Any], on_save, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("KnowledgeIntakeRoot")
        self._ws = ws if isinstance(ws, dict) else {}
        self._on_save = on_save
        self._stack = QStackedWidget()
        self._list_page = QWidget()
        self._build_list()
        self._stack.addWidget(self._list_page)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self._stack, 1)

    def _build_list(self) -> None:
        lay = QVBoxLayout(self._list_page)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)
        title = QLabel("知识收录")
        title.setStyleSheet(label_css(FONT_H3, "#f8fafc", weight=700))
        lay.addWidget(title)
        note = QLabel("这些卡片和组都单独放着，不挂到文章上。")
        note.setWordWrap(True)
        note.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        lay.addWidget(note)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        host = QWidget()
        self._sections = QVBoxLayout(host)
        self._sections.setContentsMargins(0, 0, 0, 0)
        self._sections.setSpacing(12)
        scroll.setWidget(host)
        lay.addWidget(scroll, 1)
        self.reload()

    def reload(self) -> None:
        elm.ensure_cards(self._ws)
        while self._sections.count():
            item = self._sections.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._sections.addWidget(self._section("word", self._word_cards()))
        self._sections.addWidget(self._section("phrase", self._phrase_cards()))
        self._sections.addWidget(self._section("knowledge", self._knowledge_cards()))
        self._sections.addWidget(self._section("group", all_groups(self._ws)))
        self._sections.addStretch(1)

    def _word_cards(self) -> List[Dict[str, Any]]:
        return [
            card for card in (self._ws.get("word_cards") or [])
            if isinstance(card, dict) and card.get("type") in ("word", "word_card")
        ]

    def _phrase_cards(self) -> List[Dict[str, Any]]:
        return [
            card for card in (self._ws.get("sentence_cards") or [])
            if isinstance(card, dict) and card.get("type") in ("sentence", "sentence_card")
        ]

    def _knowledge_cards(self) -> List[Dict[str, Any]]:
        return [
            card for card in (self._ws.get("knowledge_items") or [])
            if isinstance(card, dict) and card.get("type") in ("knowledge", "knowledge_card")
        ]

    def _section(self, kind: str, items: List[Dict[str, Any]]) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        head = QHBoxLayout()
        label = QLabel(dict(_KINDS)[kind])
        label.setStyleSheet(label_css(FONT_H3, "#93c5fd", weight=700))
        head.addWidget(label, 1)
        create = _primary("新建")
        create.clicked.connect(lambda _=False, key=kind: self.create_card(key))
        head.addWidget(create, 0)
        lay.addLayout(head)
        if not items:
            empty = QLabel("还没有。")
            empty.setStyleSheet(label_css(FONT_XS, "#64748b"))
            lay.addWidget(empty)
            return box
        for item in items:
            title, preview = self._preview(kind, item)
            pick = _Pick(title, preview)
            pick.clicked.connect(lambda _=False, key=kind, target=item: self.open_item(key, target))
            lay.addWidget(pick)
        return box

    def _preview(self, kind: str, item: Dict[str, Any]) -> tuple:
        if kind == "group":
            title = str(item.get("summary") or "").strip() or "（这组还没有综述）"
            words = [
                str(member.get("lemma") or "").strip()
                for member in (item.get("members") or [])
                if isinstance(member, dict) and str(member.get("lemma") or "").strip()
            ]
            return title, " · ".join(words[:6])
        title = str(item.get("title") or "").strip() or "未命名"
        if kind == "knowledge":
            bits = [
                str(row.get("question") or "").strip()
                for row in (item.get("qa") or [])
                if isinstance(row, dict) and str(row.get("question") or "").strip()
            ]
        else:
            bits = [
                str(row.get("word") or "").strip()
                for row in (item.get("entries") or [])
                if isinstance(row, dict) and str(row.get("word") or "").strip()
            ]
        return title, " · ".join(bits[:6])

    def create_card(self, kind: str) -> None:
        elm.ensure_cards(self._ws)
        if kind == "group":
            self._open_group("")
            return
        if kind == "word":
            card = elm.default_word_card("新单词卡")
        elif kind == "phrase":
            card = elm.default_sentence_card("新短语卡")
        else:
            card = elm.default_knowledge_card("新知识卡")
        self._ws.setdefault(_LIST_KEY[kind], []).append(card)
        if callable(self._on_save):
            self._on_save()
        self.open_item(kind, card)

    def open_item(self, kind: str, item: Dict[str, Any]) -> None:
        if kind == "group":
            self._open_group(str(item.get("id") or ""))
            return
        page = _CardDetail(item, kind, self._on_save, self._leave_detail)
        self._show_page(page)

    def _open_group(self, group_id: str) -> None:
        from app.apps.english_learning.widgets.word_link_panel import WordLinkEditorPage

        if not hasattr(self, "_link_workers"):
            self._link_workers = []
        page = WordLinkEditorPage(
            self._ws, "", group_id, self._on_save, self._leave_detail, workers=self._link_workers,
        )
        self._show_page(page)

    def _show_page(self, page: QWidget) -> None:
        while self._stack.count() > 1:
            old = self._stack.widget(1)
            self._stack.removeWidget(old)
            old.deleteLater()
        self._stack.addWidget(page)
        self._stack.setCurrentWidget(page)

    def _leave_detail(self, remove: Optional[Dict[str, Any]] = None) -> None:
        if isinstance(remove, dict):
            ident = str(remove.get("id") or "")
            for key in _LIST_KEY.values():
                self._ws[key] = [
                    card for card in (self._ws.get(key) or [])
                    if not (isinstance(card, dict) and str(card.get("id") or "") == ident)
                ]
            if callable(self._on_save):
                self._on_save()
        self._stack.setCurrentIndex(0)
        self.reload()
