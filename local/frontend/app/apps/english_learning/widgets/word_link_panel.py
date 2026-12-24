"""单词联系的页面：首页总览、加入组、查看组、编辑组。都是页面，不是新窗口。"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import QEventLoop, Qt
from PySide2.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import theme as el_theme
from app.apps.english_learning.word_links import (
    all_groups,
    delete_group,
    groups_for_lemma,
    groups_matching_query,
    lemma_key,
    upsert_group,
)
from app.common.typography import FONT_BODY, FONT_H3, FONT_XS, button_css, font, label_css


def _compact_btn_qss(color: str, bg: str, border: str) -> str:
    """贴在单词和音标之间，高度只跟字号走，不再用整行大按钮。"""
    height = int(FONT_XS * 1.6)
    base = button_css(FONT_XS, color, bg=bg, border=border, padding="0px 8px")
    return base.replace("min-height:36px", f"min-height:{height}px; max-height:{height}px")


def _esc(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def find_link_host(widget: QWidget):
    parent = widget
    while parent is not None:
        if hasattr(parent, "open_word_link_page"):
            return parent
        parent = parent.parent()
    return None


def _split(groups: List[Dict[str, Any]], lemma: str):
    key = lemma_key(lemma)
    joined, other = [], []
    for group in groups:
        keys = {lemma_key(item.get("lemma")) for item in (group.get("members") or []) if isinstance(item, dict)}
        if key and key in keys:
            joined.append(group)
        else:
            other.append(group)
    return joined, other


def _member_line(group: Dict[str, Any]) -> str:
    parts = []
    for member in group.get("members") or []:
        if isinstance(member, dict) and str(member.get("lemma") or "").strip():
            parts.append(str(member.get("lemma")).strip())
    return " · ".join(parts)


class WordLinkButtons(QWidget):
    """一个词旁边的「查看组 / 加入组」。没有组时不显示查看。"""

    def __init__(
        self,
        ws: Optional[Dict[str, Any]] = None,
        lemma: str = "",
        *,
        ws_getter: Optional[Callable[[], Optional[Dict[str, Any]]]] = None,
        compact: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("WordLinkButtons")
        self._ws = ws if isinstance(ws, dict) else None
        self._ws_getter = ws_getter
        self._lemma = str(lemma or "").strip()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self._view = QPushButton("查看组")
        self._view.setObjectName("WordLinkView")
        self._view.setCursor(Qt.PointingHandCursor)
        self._join = QPushButton("加入组")
        self._join.setObjectName("WordLinkJoin")
        self._join.setCursor(Qt.PointingHandCursor)
        if compact:
            self._view.setStyleSheet(_compact_btn_qss("#e2e8f0", "transparent", "1px solid #334155"))
            self._join.setStyleSheet(_compact_btn_qss("#ffffff", "#2563eb", "none"))
            self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        else:
            self._view.setStyleSheet(el_theme.btn_ghost_qss())
            self._join.setStyleSheet(el_theme.btn_primary_qss())
            row.addStretch(1)
        self._view.clicked.connect(lambda: self._open("view"))
        self._join.clicked.connect(lambda: self._open("join"))
        row.addWidget(self._view, 0)
        row.addWidget(self._join, 0)
        self.reload()

    def set_store(self, ws: Optional[Dict[str, Any]]) -> None:
        self._ws = ws if isinstance(ws, dict) else None
        self.reload()

    def set_lemma(self, lemma: str) -> None:
        self._lemma = str(lemma or "").strip()
        show = bool(self._lemma) and " " not in self._lemma
        self.setVisible(show)
        self.reload()

    def lemma(self) -> str:
        return self._lemma

    def _store(self) -> Optional[Dict[str, Any]]:
        if isinstance(self._ws, dict):
            return self._ws
        if callable(self._ws_getter):
            found = self._ws_getter()
            if isinstance(found, dict):
                return found
        return None

    def reload(self) -> None:
        groups = groups_for_lemma(self._store(), self._lemma) if self._lemma else []
        self._view.setVisible(bool(groups))

    def _open(self, kind: str) -> None:
        if not self._lemma:
            return
        host = find_link_host(self)
        if host is not None:
            host.open_word_link_page(kind, self._lemma)


class _PageShell(QWidget):
    def __init__(self, title: str, on_back: Callable[[], None]) -> None:
        super().__init__()
        self.setObjectName("WordLinkPage")
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(16, 12, 16, 12)
        self._root.setSpacing(10)
        head = QHBoxLayout()
        back = QPushButton("← 返回")
        back.setCursor(Qt.PointingHandCursor)
        back.setStyleSheet(el_theme.btn_ghost_qss())
        back.clicked.connect(on_back)
        head.addWidget(back, 0)
        label = QLabel(title)
        label.setStyleSheet(label_css(FONT_H3, "#f8fafc", weight=800))
        head.addWidget(label, 1)
        self._root.addLayout(head)

    def finish(self, body: QWidget) -> None:
        self._root.addWidget(body, 1)


def _scroll(host: QWidget) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setWidget(host)
    return scroll


class WordLinkBrowserPage(_PageShell):
    """首页进入的全部联系组。可以新建，不依赖某篇文章。"""

    def __init__(self, ws: Dict[str, Any], on_save, on_back, on_open) -> None:
        super().__init__("联系组", on_back)
        self._ws = ws
        self._on_save = on_save
        self._on_open = on_open
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        create = QPushButton("新建组")
        create.setCursor(Qt.PointingHandCursor)
        create.setStyleSheet(el_theme.btn_primary_qss())
        create.clicked.connect(lambda: self._on_open("edit", "", ""))
        lay.addWidget(create, 0, Qt.AlignLeft)
        self._list = QVBoxLayout()
        self._list.setSpacing(8)
        lay.addLayout(self._list)
        lay.addStretch(1)
        self.finish(_scroll(body))
        self.reload()

    def reload(self) -> None:
        while self._list.count():
            item = self._list.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        groups = all_groups(self._ws)
        if not groups:
            empty = QLabel("还没有联系组。新建一组即可，不用从某篇文章里进来。")
            empty.setWordWrap(True)
            empty.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
            self._list.addWidget(empty)
            return
        for group in groups:
            self._list.addWidget(self._card(group))

    def _card(self, group: Dict[str, Any]) -> QFrame:
        card = QFrame()
        card.setObjectName("WordLinkCard")
        card.setStyleSheet("#WordLinkCard { background:#1e293b; border:none; border-radius:8px; }")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(4)
        summary = QLabel(str(group.get("summary") or "").strip() or "（这组还没有综述）")
        summary.setObjectName("WordLinkSummary")
        summary.setWordWrap(True)
        summary.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        lay.addWidget(summary)
        words = QLabel(_member_line(group))
        words.setWordWrap(True)
        words.setStyleSheet(label_css(FONT_XS, "#93c5fd"))
        lay.addWidget(words)
        edit = QPushButton("编辑")
        edit.setCursor(Qt.PointingHandCursor)
        edit.setStyleSheet(el_theme.btn_ghost_qss())
        gid = str(group.get("id") or "")
        edit.clicked.connect(lambda _=False, group_id=gid: self._on_open("edit", "", group_id))
        lay.addWidget(edit, 0, Qt.AlignLeft)
        return card


class WordLinkJoinPage(_PageShell):
    """把当前词加入已有组，或新建一组。上方搜索，下方分开已加入和未加入。"""

    def __init__(self, ws, lemma: str, on_save, on_back, on_open) -> None:
        super().__init__(f"把「{lemma}」加入组", on_back)
        self._ws = ws
        self._lemma = lemma
        self._on_open = on_open
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self._query = QLineEdit()
        self._query.setObjectName("WordLinkJoinQuery")
        self._query.setPlaceholderText("输入组里已经有的词，例如 section")
        self._query.setStyleSheet(el_theme.dialog_input_qss())
        self._query.setMinimumHeight(int(FONT_BODY * 1.6 + 20))
        self._query.textChanged.connect(lambda _text: self.reload())
        lay.addWidget(self._query)
        create = QPushButton("创建新组并加入")
        create.setCursor(Qt.PointingHandCursor)
        create.setStyleSheet(el_theme.btn_primary_qss())
        create.clicked.connect(lambda: self._on_open("edit", self._lemma, ""))
        lay.addWidget(create, 0, Qt.AlignLeft)
        self._joined = QVBoxLayout()
        self._other = QVBoxLayout()
        lay.addLayout(self._joined)
        lay.addLayout(self._other)
        lay.addStretch(1)
        self.finish(_scroll(body))
        self.reload()

    def reload(self) -> None:
        for box in (self._joined, self._other):
            while box.count():
                item = box.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.setParent(None)
                    widget.deleteLater()
        matched = groups_matching_query(self._ws, self._query.text())
        joined, other = _split(matched, self._lemma)
        self._joined.addWidget(self._heading("已经加入的组"))
        if joined:
            for group in joined:
                self._joined.addWidget(self._card(group, can_add=False))
        else:
            self._joined.addWidget(self._hint("这个词还没有进这些组。"))
        self._other.addWidget(self._heading("可以加入的组"))
        if other:
            for group in other:
                self._other.addWidget(self._card(group, can_add=True))
        else:
            self._other.addWidget(self._hint("没有可加入的组。可以创建新组。"))

    def _heading(self, text: str) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet(label_css(FONT_H3, "#93c5fd", weight=700))
        return lab

    def _hint(self, text: str) -> QLabel:
        lab = QLabel(text)
        lab.setWordWrap(True)
        lab.setStyleSheet(label_css(FONT_XS, "#64748b"))
        return lab

    def _card(self, group: Dict[str, Any], *, can_add: bool) -> QFrame:
        card = QFrame()
        card.setObjectName("WordLinkCard")
        card.setStyleSheet("#WordLinkCard { background:#1e293b; border:none; border-radius:8px; }")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(4)
        summary = QLabel(str(group.get("summary") or "").strip() or "（这组还没有综述）")
        summary.setObjectName("WordLinkSummary")
        summary.setWordWrap(True)
        summary.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        lay.addWidget(summary)
        words = QLabel(_member_line(group))
        words.setWordWrap(True)
        words.setStyleSheet(label_css(FONT_XS, "#93c5fd"))
        lay.addWidget(words)
        gid = str(group.get("id") or "")
        if can_add:
            btn = QPushButton("加入这组")
            btn.setObjectName("WordLinkAddBtn")
            btn.setStyleSheet(el_theme.btn_primary_qss())
            btn.clicked.connect(lambda _=False, group_id=gid: self._on_open("edit", self._lemma, group_id))
        else:
            btn = QPushButton("已在组内")
            btn.setObjectName("WordLinkAlreadyBtn")
            btn.setEnabled(False)
            btn.setStyleSheet(el_theme.btn_ghost_qss())
        btn.setCursor(Qt.PointingHandCursor)
        lay.addWidget(btn, 0, Qt.AlignLeft)
        return card


class WordLinkViewPage(_PageShell):
    """这个词已经加入的组，连同每个词的说明和综述。"""

    def __init__(self, ws, lemma: str, on_save, on_back, on_open) -> None:
        super().__init__(f"「{lemma}」的组", on_back)
        self._ws = ws
        self._lemma = lemma
        self._on_open = on_open
        body = QWidget()
        self._list = QVBoxLayout(body)
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setSpacing(8)
        self.finish(_scroll(body))
        self.reload()

    def reload(self) -> None:
        while self._list.count():
            item = self._list.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        groups = groups_for_lemma(self._ws, self._lemma)
        if not groups:
            empty = QLabel("这个词还没有加入任何组。")
            empty.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
            self._list.addWidget(empty)
            return
        current = lemma_key(self._lemma)
        for group in groups:
            card = QFrame()
            card.setObjectName("WordLinkCard")
            card.setStyleSheet("#WordLinkCard { background:#1e293b; border:none; border-radius:8px; }")
            lay = QVBoxLayout(card)
            lay.setContentsMargins(10, 8, 10, 8)
            lay.setSpacing(4)
            summary = QLabel(str(group.get("summary") or "").strip() or "（这组还没有综述）")
            summary.setObjectName("WordLinkSummary")
            summary.setWordWrap(True)
            summary.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
            lay.addWidget(summary)
            for member in group.get("members") or []:
                if not isinstance(member, dict):
                    continue
                word = str(member.get("lemma") or "").strip()
                note = str(member.get("note") or "").strip()
                color = "#93c5fd" if lemma_key(word) == current else "#e2e8f0"
                line = QLabel(f"<b style='color:{color}'>{_esc(word)}</b>" + (f"　{_esc(note)}" if note else ""))
                line.setTextFormat(Qt.RichText)
                line.setWordWrap(True)
                line.setFont(font(FONT_BODY))
                line.setStyleSheet("background:transparent; border:none;")
                lay.addWidget(line)
            edit = QPushButton("编辑")
            edit.setCursor(Qt.PointingHandCursor)
            edit.setStyleSheet(el_theme.btn_ghost_qss())
            gid = str(group.get("id") or "")
            edit.clicked.connect(lambda _=False, group_id=gid: self._on_open("edit", self._lemma, group_id))
            lay.addWidget(edit, 0, Qt.AlignLeft)
            self._list.addWidget(card)
        self._list.addStretch(1)


class WordLinkEditorPage(_PageShell):
    """第二步：给当前词写一句，也可以改组里其他词和综述。"""

    def __init__(self, ws, lemma: str, group_id: str, on_save, on_back, workers: Optional[List] = None) -> None:
        title = "新建联系组" if not group_id else "编辑联系组"
        super().__init__(title, on_back)
        self._ws = ws
        self._group_id = str(group_id or "")
        self._lemma = str(lemma or "").strip()
        self._on_save = on_save
        self._on_back = on_back
        self._workers = workers if workers is not None else []
        self._rows: List[QWidget] = []
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        tip = QLabel("给这个词写一句区别。也可以顺手改组里其他词，以及整组的那一句。这不会变成黄星或红星收藏。")
        tip.setWordWrap(True)
        tip.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        lay.addWidget(tip)
        ask = QHBoxLayout()
        ask.setSpacing(8)
        self._question = QLineEdit()
        self._question.setObjectName("WordLinkAiQuestion")
        self._question.setPlaceholderText("例如：这些词有什么区别，还有哪些近义词想不起来")
        self._question.setStyleSheet(el_theme.dialog_input_qss())
        self._question.setMinimumHeight(int(FONT_BODY * 1.6 + 20))
        self._question.returnPressed.connect(self._ask_ai)
        self._ai_btn = QPushButton("让 AI 补充")
        self._ai_btn.setObjectName("WordLinkAiFill")
        self._ai_btn.setCursor(Qt.PointingHandCursor)
        self._ai_btn.setStyleSheet(el_theme.btn_primary_qss())
        self._ai_btn.clicked.connect(self._ask_ai)
        ask.addWidget(self._question, 1)
        ask.addWidget(self._ai_btn, 0)
        lay.addLayout(ask)
        self._ai_status = QLabel("")
        self._ai_status.setWordWrap(True)
        self._ai_status.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        lay.addWidget(self._ai_status)
        self._row_lay = QVBoxLayout()
        self._row_lay.setSpacing(8)
        lay.addLayout(self._row_lay)
        add = QPushButton("添加单词")
        add.setCursor(Qt.PointingHandCursor)
        add.setStyleSheet(el_theme.btn_ghost_qss())
        add.clicked.connect(lambda: self._add_row())
        lay.addWidget(add, 0, Qt.AlignLeft)
        cap = QLabel("整组的一句话")
        cap.setStyleSheet(label_css(FONT_H3, "#93c5fd", weight=700))
        lay.addWidget(cap)
        self._summary = QLineEdit()
        self._summary.setPlaceholderText("例如：都能表示部门")
        self._summary.setStyleSheet(el_theme.dialog_input_qss())
        self._summary.setMinimumHeight(int(FONT_BODY * 1.6 + 20))
        lay.addWidget(self._summary)
        self._error = QLabel("")
        self._error.setWordWrap(True)
        self._error.setStyleSheet(label_css(FONT_XS, "#fca5a5"))
        lay.addWidget(self._error)
        actions = QHBoxLayout()
        if self._group_id:
            delete = QPushButton("删除这组")
            delete.setCursor(Qt.PointingHandCursor)
            delete.setStyleSheet(el_theme.btn_ghost_qss())
            delete.clicked.connect(self._delete)
            actions.addWidget(delete, 0)
        actions.addStretch(1)
        save = QPushButton("保存")
        save.setCursor(Qt.PointingHandCursor)
        save.setStyleSheet(el_theme.btn_primary_qss())
        save.clicked.connect(self._save)
        actions.addWidget(save, 0)
        lay.addLayout(actions)
        lay.addStretch(1)
        self.finish(_scroll(body))
        self._load()

    def _load(self) -> None:
        members: List[Dict[str, Any]] = []
        if self._group_id:
            for group in all_groups(self._ws):
                if str(group.get("id") or "") == self._group_id:
                    self._summary.setText(str(group.get("summary") or ""))
                    members = [item for item in (group.get("members") or []) if isinstance(item, dict)]
                    break
        present = {lemma_key(item.get("lemma")) for item in members}
        if self._lemma and lemma_key(self._lemma) not in present:
            self._add_row(self._lemma, "", focus=True)
        for member in members:
            self._add_row(str(member.get("lemma") or ""), str(member.get("note") or ""))
        if not self._rows:
            self._add_row(self._lemma, "")
            self._add_row("", "")
        elif len([row for row in self._rows if row._lemma_edit.text().strip()]) < 2:  # type: ignore[attr-defined]
            self._add_row("", "")

    def _add_row(self, lemma: str = "", note: str = "", focus: bool = False) -> None:
        row = QWidget()
        box = QHBoxLayout(row)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)
        word = QLineEdit(lemma)
        word.setPlaceholderText("单词")
        word.setStyleSheet(el_theme.dialog_input_qss())
        word.setMinimumHeight(int(FONT_BODY * 1.6 + 20))
        note_edit = QLineEdit(note)
        note_edit.setPlaceholderText("这个词单独的一句话" if not focus else "给这个词写一句")
        note_edit.setStyleSheet(el_theme.dialog_input_qss())
        note_edit.setMinimumHeight(int(FONT_BODY * 1.6 + 20))
        remove = QPushButton("移除")
        remove.setCursor(Qt.PointingHandCursor)
        remove.setStyleSheet(el_theme.btn_ghost_qss())
        remove.clicked.connect(lambda _=False, target=row: self._remove_row(target))
        box.addWidget(word, 1)
        box.addWidget(note_edit, 2)
        box.addWidget(remove, 0)
        row._lemma_edit = word  # type: ignore[attr-defined]
        row._note_edit = note_edit  # type: ignore[attr-defined]
        self._rows.append(row)
        self._row_lay.addWidget(row)
        if focus:
            note_edit.setFocus()

    def _remove_row(self, row: QWidget) -> None:
        if row in self._rows:
            self._rows.remove(row)
        row.setParent(None)
        row.deleteLater()

    def _ask_ai(self) -> None:
        from app.apps.english_learning.word_ai_service import suggest_link_draft
        from app.common.workers import CallThread, is_any_running, run_worker

        if is_any_running(self._workers):
            return
        self._error.setText("")
        self._ai_status.setText("正在补充…")
        self._ai_btn.setEnabled(False)
        self._ai_btn.setText("补充中…")
        QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)
        thread = CallThread(
            suggest_link_draft,
            (self._question.text(), self._summary.text(), self._collect()),
        )
        thread.ok.connect(self._apply_suggestion)
        thread.fail.connect(self._on_ai_fail)
        thread.finished.connect(self._on_ai_done)
        run_worker(self._workers, thread)

    def _on_ai_done(self) -> None:
        self._ai_btn.setEnabled(True)
        self._ai_btn.setText("让 AI 补充")

    def _on_ai_fail(self, message: str) -> None:
        self._ai_status.setText("")
        self._error.setText(message or "补充失败")

    def _apply_suggestion(self, suggestion: Dict[str, Any]) -> None:
        from app.apps.english_learning.word_ai_service import merge_link_draft

        previous = self._summary.text().strip()
        before = {(item["lemma"], item["note"]) for item in self._collect() if item["lemma"].strip()}
        merged = merge_link_draft(self._summary.text(), self._collect(), suggestion)
        self._summary.setText(merged["summary"])
        self._replace_rows(merged["members"])
        after = {(item["lemma"], item["note"]) for item in merged["members"]}
        if after == before and merged["summary"].strip() == previous:
            self._ai_status.setText("没有新的单词可以填")
            return
        self._ai_status.setText("已写进草稿，点保存才会记下")

    def _replace_rows(self, members: List[Dict[str, str]]) -> None:
        for row in list(self._rows):
            self._remove_row(row)
        for member in members:
            self._add_row(str(member.get("lemma") or ""), str(member.get("note") or ""))
        filled = [row for row in self._rows if row._lemma_edit.text().strip()]  # type: ignore[attr-defined]
        if len(filled) < 2:
            self._add_row("", "")

    def _collect(self) -> List[Dict[str, str]]:
        return [
            {"lemma": row._lemma_edit.text(), "note": row._note_edit.text()}  # type: ignore[attr-defined]
            for row in self._rows
        ]

    def _save(self) -> None:
        try:
            self._group_id = upsert_group(
                self._ws,
                group_id=self._group_id,
                summary=self._summary.text(),
                members=self._collect(),
            )
        except ValueError as exc:
            self._error.setText(str(exc))
            return
        if callable(self._on_save):
            self._on_save()
        self._on_back()

    def _delete(self) -> None:
        if self._group_id:
            delete_group(self._ws, self._group_id)
        if callable(self._on_save):
            self._on_save()
        self._on_back()


class WordLinkNavigator:
    """在现有页面堆栈上打开联系组页面，返回时回到原来的那一页。"""

    def __init__(self, stack, ws: Dict[str, Any], on_save, on_return=None) -> None:
        self._stack = stack
        self._ws = ws
        self._on_save = on_save
        self._on_return = on_return
        self._return = None
        self._workers: List = []
        self._trail: List[QWidget] = []

    def open(self, kind: str, lemma: str = "", group_id: str = "") -> None:
        if self._return is None:
            self._return = self._stack.currentWidget()
        page = self._make(kind, lemma, group_id)
        self._trail.append(page)
        self._stack.addWidget(page)
        self._stack.setCurrentWidget(page)

    def back(self) -> None:
        if not self._trail:
            return
        page = self._trail.pop()
        self._stack.removeWidget(page)
        page.deleteLater()
        if self._trail:
            target = self._trail[-1]
            if hasattr(target, "reload"):
                target.reload()
            self._stack.setCurrentWidget(target)
            return
        if self._return is not None:
            self._stack.setCurrentWidget(self._return)
            self._return = None
        if callable(self._on_return):
            self._on_return()

    def _make(self, kind: str, lemma: str, group_id: str) -> QWidget:
        if kind == "browse":
            return WordLinkBrowserPage(self._ws, self._on_save, self.back, self.open)
        if kind == "view":
            return WordLinkViewPage(self._ws, lemma, self._on_save, self.back, self.open)
        if kind == "edit":
            return WordLinkEditorPage(
                self._ws, lemma, group_id, self._on_save, self.back, workers=self._workers,
            )
        return WordLinkJoinPage(self._ws, lemma, self._on_save, self.back, self.open)
