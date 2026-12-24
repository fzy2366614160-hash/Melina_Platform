# -*- coding: utf-8 -*-
"""文章卡片右侧：写作助手、批改、提交记录，以及打开某次提交后的对话。"""

from __future__ import annotations

import html
import re
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

from PySide2.QtCore import Qt, QTimer, Signal
from PySide2.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm


def writing_snapshot(edit) -> Dict[str, Any]:
    """读出作文光标：这一句是已经开头，还是下一句还没写。"""
    text = edit.toPlainText() if edit is not None else ""
    pos = 0
    if edit is not None:
        pos = max(0, min(edit.textCursor().position(), len(text)))
    before, after = text[:pos], text[pos:]
    para_start = before.rfind("\n") + 1
    line_end = after.find("\n")
    paragraph = text[para_start: pos + (len(after) if line_end < 0 else line_end)]
    frag = before[para_start:]
    cuts = list(re.finditer(r"[.!?。！？][\"”']?\s*", frag))
    sentence_before = frag[cuts[-1].end():] if cuts else frag
    rest = after if line_end < 0 else after[:line_end]
    sent_end = re.match(r".*?[.!?。！？][\"”']?", rest)
    sentence_after = sent_end.group(0) if sent_end else rest
    started = bool(re.search(r"[A-Za-z]", sentence_before))
    chunks = re.split(r"\n\s*\n", before)
    filled = [chunk for chunk in chunks if chunk.strip()]
    if chunks and not chunks[-1].strip():
        para_no = len(filled) + 1
    else:
        para_no = max(1, len(filled))
    done = len(re.findall(r"[.!?。！？]", paragraph))
    sent_no = done + 1 if started or done == 0 else done + 1
    return {
        "before": before,
        "after": after,
        "paragraph": paragraph,
        "sentence_before": sentence_before,
        "sentence_after": sentence_after,
        "started": started,
        "para_no": para_no,
        "sent_no": sent_no,
    }
from app.apps.english_learning.widgets.essay_diff import (
    build_revised,
    comment_plain,
    grade_change_pairs,
)
from app.common.typography import FONT_BODY, FONT_EMPH, FONT_XS, font, label_css

_BTN = (
    "QPushButton { background:#2563eb; color:#ffffff; border:none; border-radius:8px; "
    "padding:6px 12px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
    "QPushButton:hover { background:#1d4ed8; }"
    "QPushButton:disabled { background:#475569; }"
)
_BTN_GHOST = (
    "QPushButton { background:transparent; color:#cbd5e1; border:1px solid #334155; "
    "border-radius:8px; padding:6px 12px; font-size:" + str(FONT_XS) + "px; }"
    "QPushButton:hover { border-color:#3b82f6; color:#fff; }"
)
_BTN_SUBMIT = (
    "QPushButton { background:#7c3aed; color:#ffffff; border:none; border-radius:8px; "
    "padding:6px 12px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
    "QPushButton:hover { background:#6d28d9; }"
    "QPushButton:disabled { background:#475569; }"
)
_BROWSER = (
    "QTextBrowser { background:#111827; border:none; border-radius:10px; "
    "color:#e2e8f0; font-size:" + str(FONT_EMPH) + "px; padding:8px; }"
)
_INPUT = (
    "QLineEdit { background:#111827; border:none; border-radius:8px; color:#e2e8f0; "
    "font-size:" + str(FONT_BODY) + "px; padding:8px 10px; }"
)
_TAB_BTN = (
    "QPushButton { background:#0f172a; color:#94a3b8; border:none; border-radius:6px; "
    "padding:6px 10px; font-size:" + str(FONT_XS) + "px; }"
    "QPushButton:hover { color:#e2e8f0; }"
    "QPushButton:checked { background:#1e293b; color:#f8fafc; }"
)


class EssayAssistPanel(QWidget):
    """右侧栏。未打开记录时是页签；打开某次提交后换成该版本的对话，可返回。"""

    changed = Signal()
    view_changed = Signal(str)
    fill_toggled = Signal(bool)
    version_ready = Signal(str)
    grade_ready = Signal(object)
    turn_ready = Signal(object)

    def __init__(self, card: Dict[str, Any], topic: str, parent: Optional[QWidget] = None,
                 context: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(parent)
        self._card = card
        self._topic = topic or ""
        self._ctx = context or {}
        self._viewing: Optional[Dict[str, Any]] = None
        self._running = False
        self._records_added = False
        self._turns: List[Dict[str, Any]] = []
        self._index = -1
        self._history_on = False
        self._fill_open = False
        self._follow_turn_id = ""
        self._reflowing = False
        self.version_ready.connect(lambda reply: self._apply_chat(reply, True))
        self.grade_ready.connect(self._on_graded)
        self.turn_ready.connect(self._on_turn_ready)
        self._build()
        self.reload()

    def viewing(self) -> Optional[Dict[str, Any]]:
        return self._viewing

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)

        host = QWidget()
        host_lay = QVBoxLayout(host)
        host_lay.setContentsMargins(0, 0, 0, 0)
        host_lay.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(4)
        self._chat_tab = self._make_tab_button("写作助手", 0)
        self._grade_tab = self._make_tab_button("批改", 1)
        self._records_tab = self._make_tab_button("提交记录", 2)
        self._records_tab.hide()
        self._fill_btn = QPushButton("展开")
        self._fill_btn.setAutoDefault(False)
        self._fill_btn.setCheckable(True)
        self._fill_btn.setCursor(Qt.PointingHandCursor)
        self._fill_btn.setStyleSheet(_TAB_BTN)
        self._fill_btn.setMinimumHeight(40)
        self._fill_btn.setToolTip("展开后只保留对话，关闭后恢复左侧作文")
        self._fill_btn.toggled.connect(self._on_fill_toggled)
        bar.addWidget(self._chat_tab, 0)
        bar.addWidget(self._grade_tab, 0)
        bar.addWidget(self._fill_btn, 0)
        bar.addWidget(self._records_tab, 0)
        bar.addStretch(1)
        host_lay.addLayout(bar)
        self._pages = QStackedWidget()
        self._pages.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._pages.addWidget(self._build_chat_page())
        self._pages.addWidget(self._build_grade_page())
        self._records_page = self._build_records_page()
        self._pages.addWidget(self._records_page)
        host_lay.addWidget(self._pages, 1)
        self._stack.addWidget(host)
        self._stack.addWidget(self._build_version_page())
        self._select_page(0)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        # 第一次显示时内页往往还是 0 尺寸，子控件会叠在左上角。等这一轮布局结束再排一次。
        QTimer.singleShot(0, self.reflow)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if event.size().width() > 80 and event.size().height() > 80:
            self.reflow()

    def reflow(self) -> None:
        """让当前页按真实尺寸重排。展开/关闭会触发这个过程，所以那时看起来是好的。"""
        if self._reflowing or self.width() < 80 or self.height() < 80:
            return
        self._reflowing = True
        try:
            for stack in (self._stack, self._pages, self._chat_stack):
                inner = stack.layout()
                if inner is not None:
                    inner.activate()
                page = stack.currentWidget()
                if page is None:
                    continue
                lay = page.layout()
                if lay is None:
                    continue
                lay.invalidate()
                lay.activate()
        finally:
            self._reflowing = False

    def _make_tab_button(self, label: str, index: int) -> QPushButton:
        btn = QPushButton(label)
        btn.setAutoDefault(False)
        btn.setCheckable(True)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet(_TAB_BTN)
        btn.setMinimumHeight(40)
        btn.clicked.connect(lambda _=False, i=index: self._select_page(i))
        return btn

    def _select_page(self, index: int) -> None:
        self._pages.setCurrentIndex(index)
        for i, btn in enumerate((self._chat_tab, self._grade_tab, self._records_tab)):
            btn.blockSignals(True)
            btn.setChecked(i == index)
            btn.blockSignals(False)
        self._stack.setCurrentIndex(0)

    def _build_chat_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(8)
        self._q_title = QLabel("新对话")
        self._q_title.setWordWrap(True)
        self._q_title.setMinimumHeight(32)
        self._q_title.setStyleSheet(label_css(FONT_EMPH, "#f8fafc", weight=700))
        lay.addWidget(self._q_title, 0)
        self._chat_stack = QStackedWidget()
        self._chat = QTextBrowser()
        self._chat.setOpenExternalLinks(False)
        self._chat.setStyleSheet(_BROWSER)
        self._chat.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._chat.setMinimumHeight(int(FONT_EMPH * 1.6 * 6) + 16)
        self._chat_stack.addWidget(self._chat)
        history = QScrollArea()
        history.setWidgetResizable(True)
        history.setFrameShape(QScrollArea.NoFrame)
        history.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        history_host = QWidget()
        self._history_lay = QVBoxLayout(history_host)
        self._history_lay.setContentsMargins(0, 0, 0, 0)
        self._history_lay.setSpacing(6)
        history.setWidget(history_host)
        self._chat_stack.addWidget(history)
        self._chat_stack.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._chat_stack.setMinimumHeight(int(FONT_EMPH * 1.6 * 6) + 16)
        lay.addWidget(self._chat_stack, 1)
        self._after = QWidget()
        after = QHBoxLayout(self._after)
        after.setContentsMargins(0, 0, 0, 0)
        after.setSpacing(8)
        self._file_btn = QPushButton("整理到知识卡")
        self._follow_btn = QPushButton("继续提问")
        self._follow_btn.setCheckable(True)
        follow_qss = (
            _BTN_GHOST
            + "QPushButton:checked { background:#1e293b; color:#f8fafc; border-color:#3b82f6; }"
        )
        for btn in (self._file_btn, self._follow_btn):
            btn.setAutoDefault(False)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumHeight(40)
            after.addWidget(btn, 1)
        self._file_btn.setStyleSheet(_BTN_GHOST)
        self._follow_btn.setStyleSheet(follow_qss)
        self._file_btn.clicked.connect(self._on_file_knowledge)
        self._follow_btn.clicked.connect(self._on_follow_toggle)
        self._after.hide()
        lay.addWidget(self._after, 0)
        coach = QHBoxLayout()
        coach.setSpacing(8)
        self._next_btn_write = QPushButton("下一句思路")
        self._para_btn = QPushButton("本段评价")
        self._next_btn_write.clicked.connect(lambda _=False: self._start_turn("下一句思路", "next"))
        self._para_btn.clicked.connect(lambda _=False: self._start_turn("本段评价", "para"))
        for btn in (self._next_btn_write, self._para_btn):
            btn.setAutoDefault(False)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(_BTN_GHOST)
            btn.setMinimumHeight(40)
            coach.addWidget(btn, 1)
        lay.addLayout(coach)
        self._input = QLineEdit()
        self._input.setPlaceholderText("问写作问题，回车发送")
        self._input.setStyleSheet(_INPUT)
        self._input.setMinimumHeight(48)
        self._input.returnPressed.connect(self._on_send)
        lay.addWidget(self._input)
        nav = QHBoxLayout()
        nav.setSpacing(8)
        self._prev_btn = QPushButton("<")
        self._hist_btn = QPushButton("历史")
        self._next_btn = QPushButton(">")
        for btn in (self._prev_btn, self._hist_btn, self._next_btn):
            btn.setAutoDefault(False)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(_BTN_GHOST)
            btn.setMinimumHeight(40)
        self._prev_btn.setToolTip("上一个问题")
        self._next_btn.setToolTip("下一个问题")
        self._prev_btn.clicked.connect(lambda: self._step(-1))
        self._next_btn.clicked.connect(lambda: self._step(1))
        self._hist_btn.clicked.connect(self._toggle_history)
        nav.addWidget(self._prev_btn, 0)
        nav.addWidget(self._hist_btn, 1)
        nav.addWidget(self._next_btn, 0)
        lay.addLayout(nav)
        return page

    def _build_grade_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(8)
        self._grade = QTextBrowser()
        self._grade.setOpenExternalLinks(False)
        self._grade.setStyleSheet(_BROWSER)
        lay.addWidget(self._grade, 1)
        row = QHBoxLayout()
        self._submit_btn = QPushButton("提交文章")
        self._submit_btn.setAutoDefault(False)
        self._submit_btn.setStyleSheet(_BTN_SUBMIT)
        self._submit_btn.clicked.connect(self._on_submit)
        self._vocab_btn = QPushButton("用词表加入知识卡")
        self._vocab_btn.setAutoDefault(False)
        self._vocab_btn.setCursor(Qt.PointingHandCursor)
        self._vocab_btn.setStyleSheet(_BTN_GHOST)
        self._vocab_btn.setMinimumHeight(40)
        self._vocab_btn.clicked.connect(self._file_grade_vocab)
        row.addWidget(self._submit_btn)
        row.addWidget(self._vocab_btn)
        row.addStretch(1)
        lay.addLayout(row)
        return page

    def _build_records_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(8)
        tip = QLabel("选择一次提交，查看当时的文章和批改。最后一项始终是可继续编辑、可再次提交的版本。")
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#94a3b8; font-size:" + str(FONT_XS) + "px;")
        lay.addWidget(tip)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(scroll.NoFrame)
        scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        host = QWidget()
        self._records_lay = QVBoxLayout(host)
        self._records_lay.setContentsMargins(0, 0, 0, 0)
        self._records_lay.setSpacing(6)
        scroll.setWidget(host)
        lay.addWidget(scroll, 1)
        return page

    def _build_version_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        back = QPushButton("← 返回提交记录")
        back.setAutoDefault(False)
        back.setStyleSheet(_BTN_GHOST)
        back.clicked.connect(self._back_to_records)
        lay.addWidget(back, 0, Qt.AlignLeft)
        self._record_scroll = QScrollArea()
        self._record_scroll.setObjectName("GradeRecordScroll")
        self._record_scroll.setWidgetResizable(True)
        self._record_scroll.setFrameShape(QScrollArea.NoFrame)
        self._record_scroll.setStyleSheet(
            "#GradeRecordScroll { background:transparent; border:none; }"
        )
        record_host = QWidget()
        self._record_lay = QVBoxLayout(record_host)
        self._record_lay.setContentsMargins(0, 0, 0, 0)
        self._record_lay.setSpacing(8)
        self._record_scroll.setWidget(record_host)
        lay.addWidget(self._record_scroll, 1)
        self._vchat = QTextBrowser()
        self._vchat.setOpenExternalLinks(False)
        self._vchat.setStyleSheet(_BROWSER)
        self._vchat.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._vchat.setMinimumHeight(int(FONT_EMPH * 1.6 * 4) + 16)
        self._vchat.hide()
        lay.addWidget(self._vchat, 0)
        tools = QHBoxLayout()
        tools.setSpacing(8)
        self._lex_btn = QPushButton("用词优化")
        self._logic_btn = QPushButton("逻辑优化")
        for btn, mode in ((self._lex_btn, "lexical"), (self._logic_btn, "logic")):
            btn.setAutoDefault(False)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(_BTN_GHOST)
            btn.setMinimumHeight(40)
            btn.clicked.connect(lambda _=False, m=mode: self._on_optimize(m))
            tools.addWidget(btn, 1)
        lay.addLayout(tools)
        self._vinput = QLineEdit()
        self._vinput.setPlaceholderText("让 AI 继续修改这个版本…（此版本不能再提交）")
        self._vinput.setStyleSheet(_INPUT)
        self._vinput.setMinimumHeight(48)
        self._vinput.returnPressed.connect(self._on_version_send)
        lay.addWidget(self._vinput)
        return page

    def reload(self) -> None:
        self._turns = self._load_turns()
        self._index = len(self._turns) - 1
        self._history_on = False
        self._show_current()
        self._fill_grade_tab()
        subs = [s for s in (self._card.get("submissions") or []) if isinstance(s, dict)]
        if subs:
            self._ensure_records_tab()
            self._fill_records()
        self._viewing = None
        self._stack.setCurrentIndex(0)

    def _ensure_records_tab(self) -> None:
        if self._records_added:
            return
        self._records_tab.show()
        self._records_added = True

    def _fill_grade_tab(self) -> None:
        subs = [s for s in (self._card.get("submissions") or []) if isinstance(s, dict)]
        if not subs and not (self._card.get("grade") or {}):
            self._grade.setHtml("<p style='color:#94a3b8'>暂未有提交记录</p>")
            return
        grade = (subs[-1].get("grade") if subs else None) or self._card.get("grade") or {}
        if not isinstance(grade, dict) or grade.get("error"):
            self._grade.setHtml("<p style='color:#94a3b8'>暂未有提交记录</p>")
            return
        text = html.escape(comment_plain(grade)).replace("\n", "<br/>")
        self._grade.setHtml(
            text + "<p style='color:#94a3b8'>逐句差异在「提交记录」里打开该次提交查看。</p>"
        )

    def _clear_lay(self, lay) -> None:
        while lay.count():
            item = lay.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _fill_records(self) -> None:
        self._clear_lay(self._records_lay)
        subs = [s for s in (self._card.get("submissions") or []) if isinstance(s, dict)]
        if not subs:
            empty = QLabel("暂未有提交记录")
            empty.setStyleSheet("color:#94a3b8; font-size:" + str(FONT_XS) + "px;")
            self._records_lay.addWidget(empty)
        for index, sub in enumerate(subs, 1):
            band = (sub.get("grade") or {}).get("band", "")
            band_txt = f"  评分 {band}" if band != "" and band is not None else ""
            btn = QPushButton(f"第 {index} 次  {sub.get('at', '')}{band_txt}")
            btn.setAutoDefault(False)
            btn.setStyleSheet(_BTN_GHOST)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            btn.clicked.connect(lambda _=False, item=sub: self._open_record(item))
            self._records_lay.addWidget(btn)
        current = QPushButton("当前可编辑版本")
        current.setAutoDefault(False)
        current.setStyleSheet(_BTN)
        current.clicked.connect(self._open_work)
        self._records_lay.addWidget(current)
        self._records_lay.addStretch(1)

    def _append(self, browser: QTextBrowser, role: str, content: str) -> None:
        browser.show()
        prefix = "你：" if role == "user" else "AI："
        browser.append(prefix + content)

    def _busy(self, on: bool) -> None:
        self._running = on
        for btn in (
            self._submit_btn, self._vocab_btn, self._lex_btn, self._logic_btn,
            self._next_btn_write, self._para_btn,
            self._prev_btn, self._next_btn, self._hist_btn,
            self._file_btn, self._follow_btn,
        ):
            btn.setEnabled(not on)
        self._input.setEnabled(not on)
        self._vinput.setEnabled(not on)
        if not on:
            self._sync_nav()
            self._sync_after()

    def _on_fill_toggled(self, opened: bool) -> None:
        self._fill_open = opened
        self._fill_btn.setText("关闭" if opened else "展开")
        self.fill_toggled.emit(opened)

    def _load_turns(self) -> List[Dict[str, Any]]:
        raw = self._card.get("turns")
        if isinstance(raw, list) and raw:
            return [
                item for item in raw
                if isinstance(item, dict) and str(item.get("question") or "").strip()
            ]
        turns: List[Dict[str, Any]] = []
        question = ""
        for msg in self._card.get("history") or []:
            if not isinstance(msg, dict):
                continue
            if msg.get("role") == "user":
                question = str(msg.get("content") or "").strip()
            elif msg.get("role") == "assistant" and question:
                turns.append({
                    "id": elm.new_id("qa"),
                    "question": question,
                    "answer": str(msg.get("content") or ""),
                })
                question = ""
        if question:
            turns.append({"id": elm.new_id("qa"), "question": question, "answer": ""})
        return turns

    def _store_turns(self) -> None:
        self._card["turns"] = self._turns
        history: List[Dict[str, str]] = []
        for turn in self._turns:
            history.append({"role": "user", "content": str(turn.get("question") or "")})
            if str(turn.get("answer") or "").strip():
                history.append({"role": "assistant", "content": str(turn.get("answer") or "")})
            for extra in turn.get("extras") or []:
                if not isinstance(extra, dict):
                    continue
                q = str(extra.get("question") or "").strip()
                a = str(extra.get("answer") or "").strip()
                if q:
                    history.append({"role": "user", "content": q})
                if a:
                    history.append({"role": "assistant", "content": a})
        self._card["history"] = history

    def _dialogue_text(self, turn: Dict[str, Any]) -> str:
        parts = [str(turn.get("answer") or "").strip()]
        for extra in turn.get("extras") or []:
            if not isinstance(extra, dict):
                continue
            q = str(extra.get("question") or "").strip()
            a = str(extra.get("answer") or "").strip()
            if q or a:
                parts.append(f"Q：{q}\nA：{a}")
        return "\n\n".join(part for part in parts if part)

    def _turn_body(self, turn: Dict[str, Any]) -> str:
        parts = [str(turn.get("answer") or "").strip()]
        extras = [item for item in (turn.get("extras") or []) if isinstance(item, dict)]
        if extras:
            lines = ["额外对话"]
            for extra in extras:
                q = str(extra.get("question") or "").strip()
                a = str(extra.get("answer") or "").strip()
                if q:
                    lines.append("Q：" + q)
                lines.append("A：" + (a or "正在回答…"))
            parts.append("\n".join(lines))
        note = str(turn.get("knowledge_note") or "").strip()
        if note:
            parts.append(note)
        return "\n\n".join(part for part in parts if part)

    def _current_turn(self) -> Optional[Dict[str, Any]]:
        if not self._turns or self._index < 0 or self._index >= len(self._turns):
            return None
        return self._turns[self._index]

    def _sync_after(self) -> None:
        turn = self._current_turn()
        answer = str((turn or {}).get("answer") or "").strip()
        following = (
            turn is not None
            and self._follow_turn_id == str(turn.get("id") or "")
        )
        self._input.setPlaceholderText(
            "继续当前回答，回车发送" if following else "问写作问题，回车发送"
        )
        ready = (
            turn is not None
            and not self._history_on
            and bool(answer)
            and not answer.startswith("[调用失败]")
            and not answer.startswith("正在")
        )
        self._after.setVisible(ready)
        self.reflow()
        if not ready or turn is None:
            return
        filed = bool(turn.get("knowledge_filed"))
        self._file_btn.setEnabled(not self._running and not filed)
        self._file_btn.setText("已整理到知识卡" if filed else "整理到知识卡")
        self._follow_btn.blockSignals(True)
        self._follow_btn.setChecked(following)
        self._follow_btn.blockSignals(False)
        self._follow_btn.setEnabled(not self._running)

    def _show_current(self) -> None:
        self._history_on = False
        self._hist_btn.setText("历史")
        self._chat_stack.setCurrentIndex(0)
        if not self._turns or self._index < 0:
            self._q_title.setText("新对话")
            self._chat.clear()
            self._follow_turn_id = ""
            self._sync_nav()
            self._sync_after()
            return
        self._index = max(0, min(self._index, len(self._turns) - 1))
        turn = self._turns[self._index]
        if self._follow_turn_id and self._follow_turn_id != str(turn.get("id") or ""):
            self._follow_turn_id = ""
        self._q_title.setText(str(turn.get("question") or "未命名问题"))
        self._chat.setPlainText(self._turn_body(turn))
        self._sync_nav()
        self._sync_after()

    def _sync_nav(self) -> None:
        count = len(self._turns)
        self._prev_btn.setEnabled(count > 0 and self._index > 0)
        self._next_btn.setEnabled(count > 0 and self._index < count - 1)

    def _step(self, delta: int) -> None:
        if not self._turns:
            return
        self._index = max(0, min(len(self._turns) - 1, self._index + delta))
        self._show_current()

    def _toggle_history(self) -> None:
        if self._history_on:
            self._show_current()
            return
        self._history_on = True
        self._hist_btn.setText("返回")
        self._fill_history()
        self._chat_stack.setCurrentIndex(1)
        self._sync_after()

    def _fill_history(self) -> None:
        self._clear_lay(self._history_lay)
        if not self._turns:
            empty = QLabel("还没有对话。")
            empty.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
            self._history_lay.addWidget(empty)
            self._history_lay.addStretch(1)
            return
        for index, turn in enumerate(self._turns):
            question = str(turn.get("question") or "未命名问题")
            shown = question if len(question) <= 42 else question[:42] + "…"
            btn = QPushButton(shown)
            btn.setToolTip(question)
            btn.setAutoDefault(False)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(_BTN_GHOST)
            btn.setMinimumHeight(40)
            btn.clicked.connect(lambda _=False, i=index: self._open_turn(i))
            self._history_lay.addWidget(btn)
        self._history_lay.addStretch(1)

    def _open_turn(self, index: int) -> None:
        self._index = index
        self._show_current()

    def _cursor_snapshot(self) -> Dict[str, Any]:
        reader = self._ctx.get("cursor")
        if callable(reader):
            try:
                data = reader()
            except Exception:
                data = None
            if isinstance(data, dict):
                return data
        essay = self._card.get("essay") or ""
        return {
            "before": essay,
            "after": "",
            "paragraph": essay,
            "sentence_before": "",
            "sentence_after": "",
            "started": False,
        }

    def _cursor_block(self) -> str:
        snap = self._cursor_snapshot()
        state = "这一句已经开头" if snap.get("started") else "下一句还没开始写"
        return (
            f"作者光标：{state}\n"
            f"当前段落：\n{snap.get('paragraph') or '（空）'}\n"
            f"这一句已写下：{snap.get('sentence_before') or '（没有）'}\n"
            f"这一句光标后：{snap.get('sentence_after') or '（没有）'}"
        )

    def _latest_grade(self) -> Dict[str, Any]:
        subs = [s for s in (self._card.get("submissions") or []) if isinstance(s, dict)]
        grade = (subs[-1].get("grade") if subs else None) or self._card.get("grade") or {}
        return grade if isinstance(grade, dict) else {}

    def _file_grade_vocab(self) -> None:
        subs = [s for s in (self._card.get("submissions") or []) if isinstance(s, dict)]
        sub = subs[-1] if subs else {"grade": self._latest_grade()}
        pairs = grade_change_pairs(
            sub.get("grade") or {},
            str(sub.get("essay") or self._card.get("essay") or ""),
            str(sub.get("revised") or ""),
        )
        note = self._file_pairs(sub, pairs)
        self._grade.append("<p>" + html.escape(note or "这次批改没有可加入的修改对。").replace("\n", "<br/>") + "</p>")
        self.changed.emit()

    def _cards_brief(self) -> str:
        reader = self._ctx.get("brief")
        if not callable(reader):
            return ""
        try:
            return str(reader() or "")
        except Exception:
            return ""

    def _on_follow_toggle(self) -> None:
        turn = self._current_turn()
        if turn is None or self._running:
            return
        turn_id = str(turn.get("id") or "")
        if self._follow_turn_id == turn_id:
            self._follow_turn_id = ""
        else:
            self._follow_turn_id = turn_id
            self._input.setFocus()
        self._sync_after()

    def _on_file_knowledge(self) -> None:
        turn = self._current_turn()
        if turn is None or self._running or turn.get("knowledge_filed"):
            return
        self._follow_turn_id = ""
        self._sync_after()
        self._file_btn.setText("整理中…")
        self._busy(True)
        threading.Thread(
            target=self._run_file, args=(str(turn.get("id") or ""),), daemon=True,
        ).start()

    def _run_file(self, turn_id: str) -> None:
        turn = next((item for item in self._turns if str(item.get("id") or "") == turn_id), None)
        try:
            from app.apps.english_learning.ai_analyzer import file_knowledge_card

            filed = file_knowledge_card(
                self._topic,
                str((turn or {}).get("question") or ""),
                self._dialogue_text(turn or {}),
                self._cards_brief(),
            )
            result = {"id": turn_id, "kind": "file", "filed": filed}
        except Exception as exc:  # noqa: BLE001
            result = {"id": turn_id, "kind": "file", "answer": f"[调用失败] {exc}"}
        self.turn_ready.emit(result)

    def _on_send(self) -> None:
        if self._running:
            return
        text = self._input.text().strip()
        if not text:
            return
        self._input.clear()
        from app.apps.english_learning.ai_analyzer import classify_writing_ask

        kind = classify_writing_ask(text)
        if kind == "file":
            self._start_file_from_chat(text)
            return
        if kind == "lookup":
            self._follow_turn_id = ""
            self._start_turn(text, "lookup")
            return
        if kind == "next":
            self._follow_turn_id = ""
            self._start_turn(text, "next")
            return
        turn = self._current_turn()
        if (
            turn is not None
            and self._follow_turn_id
            and self._follow_turn_id == str(turn.get("id") or "")
        ):
            self._start_follow(turn, text)
            return
        self._follow_turn_id = ""
        self._start_turn(text, "ask")

    def _start_follow(self, turn: Dict[str, Any], question: str) -> None:
        extras = turn.setdefault("extras", [])
        if not isinstance(extras, list):
            extras = []
            turn["extras"] = extras
        extras.append({"question": question, "answer": ""})
        self._follow_turn_id = ""
        self._chat.setPlainText(self._turn_body(turn))
        self._store_turns()
        self._busy(True)
        prior = [
            item for item in extras[:-1]
            if isinstance(item, dict)
        ]
        threading.Thread(
            target=self._run_follow,
            args=(str(turn.get("id") or ""), question, prior),
            daemon=True,
        ).start()

    def _run_follow(self, turn_id: str, question: str, prior: List[Dict[str, Any]]) -> None:
        turn = next((item for item in self._turns if str(item.get("id") or "") == turn_id), None)
        try:
            from app.apps.english_learning.ai_analyzer import chat_essay_followup

            result = chat_essay_followup(
                self._topic,
                self._card.get("essay") or "",
                str((turn or {}).get("question") or ""),
                str((turn or {}).get("answer") or ""),
                prior,
                question,
                self._cards_brief(),
            )
        except Exception as exc:  # noqa: BLE001
            result = {"answer": f"[调用失败] {exc}", "actions": []}
        result["id"] = turn_id
        result["kind"] = "follow"
        result["follow_question"] = question
        self.turn_ready.emit(result)

    def _on_optimize(self, mode: str) -> None:
        if self._running:
            return
        sub = self._viewing if isinstance(self._viewing, dict) else None
        essay = str((sub or {}).get("essay") or "").strip()
        if sub is None or not essay:
            QMessageBox.information(self, "写作助手", "请先打开一次已批改的提交。")
            return
        label = "用词优化" if mode == "lexical" else "逻辑优化"
        sub.setdefault("chat", []).append({"role": "user", "content": label})
        self._append(self._vchat, "user", label)
        self._busy(True)
        threading.Thread(
            target=self._run_version_optimize, args=(sub, mode), daemon=True,
        ).start()

    def _run_version_optimize(self, sub: Dict[str, Any], mode: str) -> None:
        try:
            from app.apps.english_learning.ai_analyzer import optimize_essay

            reply = optimize_essay(mode, self._topic, str(sub.get("essay") or ""))
        except Exception as exc:  # noqa: BLE001
            reply = f"[调用失败] {exc}"
        self.version_ready.emit(reply)

    def _start_turn(self, question: str, kind: str) -> None:
        turn = {"id": elm.new_id("qa"), "question": question, "answer": ""}
        self._turns.append(turn)
        self._index = len(self._turns) - 1
        self._show_current()
        self._chat.setPlainText("正在回答…")
        self._store_turns()
        self._busy(True)
        brief = ""
        previous = ""
        if kind == "ask":
            brief = self._cards_brief()
            if len(self._turns) >= 2:
                earlier = self._turns[-2]
                previous = (
                    f"问：{earlier.get('question') or ''}\n"
                    f"答：{earlier.get('answer') or ''}"
                )
        threading.Thread(
            target=self._run_turn, args=(turn["id"], question, kind, brief, previous), daemon=True,
        ).start()

    def _run_turn(self, turn_id: str, question: str, kind: str, brief: str, previous: str = "") -> None:
        try:
            if kind == "lookup":
                from app.apps.english_learning.ai_analyzer import chat_lookup

                result = chat_lookup(question)
            elif kind == "ask":
                from app.apps.english_learning.ai_analyzer import chat_essay_turn

                result = chat_essay_turn(
                    self._topic,
                    self._card.get("essay") or "",
                    question,
                    brief,
                    previous,
                )
            elif kind in ("next", "para"):
                from app.apps.english_learning.ai_analyzer import coach_writing

                result = {
                    "answer": coach_writing(
                        kind, self._topic, self._card.get("essay") or "", self._cursor_snapshot(),
                    ),
                    "actions": [],
                }
            else:
                from app.apps.english_learning.ai_analyzer import optimize_essay

                result = {
                    "answer": optimize_essay(kind, self._topic, self._card.get("essay") or ""),
                    "actions": [],
                }
        except Exception as exc:  # noqa: BLE001
            result = {"answer": f"[调用失败] {exc}", "actions": []}
        result["id"] = turn_id
        result["kind"] = "ask" if kind in ("ask", "lookup", "next") else "optimize"
        self.turn_ready.emit(result)

    def _apply_actions(self, actions: List[Dict[str, Any]]) -> str:
        apply = self._ctx.get("apply")
        if not actions or not callable(apply):
            return ""
        try:
            return str(apply(self._card, actions) or "").strip()
        except Exception as exc:  # noqa: BLE001
            return f"写入题目失败：{exc}"

    def _on_turn_ready(self, payload: object) -> None:
        data = payload if isinstance(payload, dict) else {}
        turn_id = str(data.get("id") or "")
        kind = str(data.get("kind") or "ask")
        turn = next((item for item in self._turns if str(item.get("id") or "") == turn_id), None)
        if kind == "file":
            self._finish_file(turn, data)
        elif kind == "follow":
            self._finish_follow(turn, data)
        else:
            answer = str(data.get("answer") or "")
            if isinstance(turn, dict):
                turn["answer"] = answer
        self._store_turns()
        current = self._current_turn()
        if current is turn and turn is not None and not self._history_on:
            self._chat.setPlainText(self._turn_body(turn))
        self._busy(False)
        self.changed.emit()

    def _finish_file(self, turn: Optional[Dict[str, Any]], data: Dict[str, Any]) -> None:
        if not isinstance(turn, dict):
            return
        failed = str(data.get("answer") or "").strip()
        if failed.startswith("[调用失败]"):
            self._set_file_note(turn, failed)
            return
        filed = data.get("filed") if isinstance(data.get("filed"), dict) else {}
        items = filed.get("items") if isinstance(filed.get("items"), list) else None
        if not items and (filed.get("question") or filed.get("answer")):
            items = [filed]
        usable = [item for item in (items or []) if isinstance(item, dict)]
        if not usable:
            self._set_file_note(turn, "没有整理成知识卡条目。")
            return
        shared_id = ""
        shared_title = ""
        notes: List[str] = []
        for item in usable:
            question = str(item.get("question") or "").strip()
            answer = str(item.get("answer") or "").strip()
            if not question and not answer:
                continue
            if shared_title:
                card_id = shared_id
                title = shared_title
            else:
                card_id = str(item.get("card_id") or "").strip()
                title = str(item.get("title") or "").strip() or "用词升级"
                if title == "未命名":
                    title = "用词升级"
            note = self._apply_actions([{
                "op": "add_knowledge",
                "card_id": card_id,
                "title": title,
                "question": question,
                "answer": answer,
            }])
            if note:
                notes.append(note)
            if not shared_title:
                shared_title = title
            if card_id and not shared_id:
                shared_id = card_id
        if not notes:
            self._set_file_note(turn, "没有整理成知识卡条目。")
            return
        self._set_file_note(turn, "\n".join(notes), filed=True)

    def _set_file_note(self, turn: Dict[str, Any], text: str, filed: bool = False) -> None:
        if filed:
            turn["knowledge_filed"] = True
        if str(turn.get("answer") or "").strip():
            turn["knowledge_note"] = text
            return
        turn["answer"] = text
        turn["knowledge_note"] = ""

    def _start_file_from_chat(self, text: str) -> None:
        """把上一轮里的说法写进知识卡，不再生成一段新作文。"""
        source = self._current_turn() if self._follow_turn_id else None
        if source is None and self._turns:
            source = self._turns[-1]
        source_id = str((source or {}).get("id") or "")
        self._follow_turn_id = ""
        turn = {"id": elm.new_id("qa"), "question": text, "answer": ""}
        self._turns.append(turn)
        self._index = len(self._turns) - 1
        self._show_current()
        self._chat.setPlainText("正在整理到知识卡…")
        self._store_turns()
        self._busy(True)
        threading.Thread(
            target=self._run_file_from_chat,
            args=(str(turn["id"]), text, source_id),
            daemon=True,
        ).start()

    def _run_file_from_chat(self, turn_id: str, text: str, source_id: str) -> None:
        source = next(
            (item for item in self._turns if str(item.get("id") or "") == source_id),
            None,
        )
        material = self._dialogue_text(source) if isinstance(source, dict) else ""
        try:
            from app.apps.english_learning.ai_analyzer import file_knowledge_card

            filed = file_knowledge_card(
                self._topic,
                text,
                material or text,
                self._cards_brief(),
            )
            result = {"id": turn_id, "kind": "file", "filed": filed}
        except Exception as exc:  # noqa: BLE001
            result = {"id": turn_id, "kind": "file", "answer": f"[调用失败] {exc}"}
        self.turn_ready.emit(result)

    def _finish_follow(self, turn: Optional[Dict[str, Any]], data: Dict[str, Any]) -> None:
        if not isinstance(turn, dict):
            return
        answer = str(data.get("answer") or "")
        actions = data.get("actions") if isinstance(data.get("actions"), list) else []
        notes = self._apply_actions(actions)
        if notes:
            answer = (answer + "\n" + notes).strip()
        target = str(data.get("follow_question") or "").strip()
        extras = [item for item in (turn.get("extras") or []) if isinstance(item, dict)]
        for extra in reversed(extras):
            if str(extra.get("question") or "").strip() == target and not str(extra.get("answer") or "").strip():
                extra["answer"] = answer
                return
        if extras and not str(extras[-1].get("answer") or "").strip():
            extras[-1]["answer"] = answer

    def _on_version_send(self) -> None:
        sub = self._viewing
        if self._running or not isinstance(sub, dict):
            return
        text = self._vinput.text().strip()
        if not text:
            return
        self._vinput.clear()
        sub.setdefault("chat", []).append({"role": "user", "content": text})
        self._append(self._vchat, "user", text)
        self._busy(True)
        threading.Thread(target=self._run_chat, args=(sub, True), daemon=True).start()

    def _run_chat(self, store: Dict[str, Any], version: bool) -> None:
        try:
            from app.apps.english_learning.ai_analyzer import chat_essay

            essay = store.get("essay", "") if version else self._card.get("essay", "")
            history = store.get("chat", []) if version else self._card.get("history", [])
            reply = chat_essay(history, self._topic, essay)
        except Exception as exc:  # noqa: BLE001
            reply = f"[调用失败] {exc}"
        self.version_ready.emit(reply)

    def _apply_chat(self, reply: str, version: bool) -> None:
        if version and isinstance(self._viewing, dict):
            self._viewing.setdefault("chat", []).append({"role": "assistant", "content": reply})
            self._append(self._vchat, "assistant", reply)
        self._busy(False)
        self.changed.emit()

    def _on_submit(self) -> None:
        if self._running or self._viewing is not None:
            return
        essay = (self._card.get("essay") or "").strip()
        if not essay:
            QMessageBox.information(self, "提示", "请先输入作文内容再提交。")
            return
        self._busy(True)
        self._grade.setPlainText("正在批改中…")
        threading.Thread(target=self._run_grade, daemon=True).start()

    def _run_grade(self) -> None:
        from app.apps.english_learning.ai_analyzer import safe_grade_essay

        res = safe_grade_essay(self._card.get("essay", ""), self._topic)
        self.grade_ready.emit(res)

    def _on_graded(self, res: Dict[str, Any]) -> None:
        self._busy(False)
        if not isinstance(res, dict) or res.get("error"):
            err = str((res or {}).get("error") or "未知错误")
            self._grade.setHtml(f"<p style='color:#ef4444'>批改失败：{html.escape(err)}</p>")
            QMessageBox.warning(self, "作文批改", f"批改失败：{err}")
            return
        essay = self._card.get("essay") or ""
        sub = {
            "id": elm.new_id("es"),
            "at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "essay": essay,
            "revised": build_revised(essay, res),
            "grade": res,
            "chat": [],
        }
        self._card.setdefault("submissions", []).append(sub)
        self._card["status"] = "submitted"
        self._card["grade"] = res
        self._card["content_cleared"] = False
        from app.apps.english_learning.widgets.my_essays import _stamp_now
        self._card["updated_at"] = _stamp_now()
        from app.apps.english_learning.widgets.learning_events import WRITING_SUBMITTED, record

        record(WRITING_SUBMITTED, ref_id=str(sub.get("id") or ""), meta={"topic": self._topic})
        self._ensure_records_tab()
        self._fill_grade_tab()
        self._fill_records()
        self._select_page(2)
        self._viewing = None
        self.view_changed.emit("work")
        self.changed.emit()

    def _pair_key(self, pair: Dict[str, str]) -> str:
        return str(pair.get("original") or "") + "\n" + str(pair.get("revised") or "")

    def _file_pairs(
        self,
        sub: Dict[str, Any],
        pairs: List[Dict[str, str]],
        only: Optional[Dict[str, str]] = None,
    ) -> str:
        """修改对已经在批改结果里，写入知识卡不再调用模型。"""
        filed = {str(item) for item in (sub.get("filed_pairs") or [])}
        actions = []
        chosen = [only] if only is not None else list(pairs)
        for pair in chosen:
            key = self._pair_key(pair)
            if not key.strip() or key in filed:
                continue
            original = str(pair.get("original") or "").strip()
            revised = str(pair.get("revised") or "").strip()
            reason = str(pair.get("reason") or "").strip()
            actions.append({
                "op": "add_knowledge",
                "card_id": "",
                "title": "批改用词",
                "question": f"写作里为什么把 {original} 换成 {revised}",
                "answer": f"{original} → {revised}。" + (reason or ""),
            })
            filed.add(key)
        if not actions:
            return ""
        note = self._apply_actions(actions)
        if not note:
            return ""
        sub["filed_pairs"] = list(filed)
        return note

    def _fill_record_grade(self, sub: Dict[str, Any]) -> None:
        self._clear_lay(self._record_lay)
        grade = sub.get("grade") if isinstance(sub.get("grade"), dict) else {}
        report = QLabel(comment_plain(grade or {}))
        report.setWordWrap(True)
        report.setTextInteractionFlags(Qt.TextSelectableByMouse)
        report.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        report.setFont(font(FONT_BODY))
        report.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        self._record_lay.addWidget(report)
        pairs = grade_change_pairs(
            grade or {},
            str(sub.get("essay") or ""),
            str(sub.get("revised") or ""),
        )
        filed = {str(item) for item in (sub.get("filed_pairs") or [])}
        if pairs:
            all_btn = QPushButton("全部整理到知识卡")
            all_btn.setAutoDefault(False)
            all_btn.setCursor(Qt.PointingHandCursor)
            all_btn.setStyleSheet(_BTN_GHOST)
            all_btn.setMinimumHeight(int(FONT_BODY * 1.6) + 8)
            all_btn.clicked.connect(lambda _=False, item=sub, found=pairs: self._file_and_refresh(item, found))
            self._record_lay.addWidget(all_btn, 0)
        for pair in pairs:
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(8)
            text = f"{pair['original']} → {pair['revised']}"
            if pair.get("reason"):
                text += "\n" + pair["reason"]
            lab = QLabel(text)
            lab.setWordWrap(True)
            lab.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            lab.setFont(font(FONT_XS))
            lab.setStyleSheet(label_css(FONT_XS, "#f8fafc"))
            lay.addWidget(lab, 1)
            key = self._pair_key(pair)
            btn = QPushButton("已加入" if key in filed else "加入知识卡")
            btn.setAutoDefault(False)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(_BTN_GHOST)
            btn.setMinimumHeight(int(FONT_XS * 1.6) + 8)
            btn.setEnabled(key not in filed)
            btn.clicked.connect(
                lambda _=False, item=sub, found=pairs, one=pair: self._file_and_refresh(item, found, one)
            )
            lay.addWidget(btn, 0, Qt.AlignTop)
            self._record_lay.addWidget(row)
        self._record_lay.addStretch(1)

    def _file_and_refresh(
        self,
        sub: Dict[str, Any],
        pairs: List[Dict[str, str]],
        only: Optional[Dict[str, str]] = None,
    ) -> None:
        self._file_pairs(sub, pairs, only)
        self._fill_record_grade(sub)
        self.changed.emit()

    def _open_record(self, sub: Dict[str, Any]) -> None:
        self._viewing = sub
        self._fill_record_grade(sub)
        self._vchat.clear()
        shown = False
        for msg in (sub.get("chat") or []):
            if msg.get("role") in ("user", "assistant") and msg.get("content"):
                self._append(self._vchat, msg["role"], msg["content"])
                shown = True
        self._vchat.setVisible(shown)
        self._stack.setCurrentIndex(1)
        self.view_changed.emit("record")

    def _open_work(self) -> None:
        self._viewing = None
        self._select_page(0)
        self.view_changed.emit("work")

    def _back_to_records(self) -> None:
        self._viewing = None
        self._select_page(2 if self._records_added else 0)
        self.view_changed.emit("work")
