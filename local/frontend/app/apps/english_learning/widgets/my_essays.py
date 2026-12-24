# -*- coding: utf-8 -*-
"""写作记录：文章卡，以及题目里写下的文字。按最近一次改动排在最前。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List

from PySide2.QtCore import Qt, Signal
from PySide2.QtGui import QBrush, QColor
from PySide2.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.common.typography import FONT_BODY, FONT_XS, font, label_css


WRITTEN_COLOR = "#facc15"
PLAIN_COLOR = "#e2e8f0"


def _article_cards(blocks: Any) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    for block in blocks or []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "article_card":
            found.append(block)
        nested = block.get("cards")
        if isinstance(nested, list):
            found.extend(_article_cards(nested))
    return found


def _stamp_now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _sort_stamp(stamp: str) -> str:
    return str(stamp or "").replace("T", " ")[:16]


def note_essay_change(card: Dict[str, Any], previous: str, current: str) -> None:
    """正文有改动就记下时间。原先有字、现在被删光，这条记录不再显示。"""
    if not isinstance(card, dict):
        return
    prev = str(previous or "").strip()
    cur = str(current or "").strip()
    if cur:
        card["updated_at"] = _stamp_now()
        card["content_cleared"] = False
    elif prev:
        card["content_cleared"] = True


def note_topic_text(node: Dict[str, Any], previous: str, current: str) -> None:
    """题目正文有变化时记下时间。删光之后不再进入写作记录。"""
    if not isinstance(node, dict):
        return
    prev = str(previous or "").strip()
    cur = str(current or "").strip()
    if cur and cur != prev:
        node["text_updated_at"] = _stamp_now()


def essay_written(card: Dict[str, Any]) -> bool:
    return bool(str((card or {}).get("essay") or "").strip())


def essay_in_record(card: Dict[str, Any]) -> bool:
    """创建过的文章卡要有记录。写过又被删光的，不再留下。"""
    if not isinstance(card, dict):
        return False
    if essay_written(card):
        return True
    return not bool(card.get("content_cleared"))


def essay_finished(card: Dict[str, Any]) -> bool:
    return str((card or {}).get("status") or "") == "submitted"


def essay_updated_at(card: Dict[str, Any]) -> str:
    stamp = str((card or {}).get("updated_at") or "").strip()
    if stamp:
        return stamp
    times = [
        str(sub.get("at") or "")
        for sub in ((card or {}).get("submissions") or [])
        if isinstance(sub, dict) and str(sub.get("at") or "").strip()
    ]
    return max(times) if times else ""


def node_has_written_article(node: Dict[str, Any]) -> bool:
    """这个题目自己的文章卡片里已经有正文。"""
    if not isinstance(node, dict):
        return False
    return any(essay_written(card) for card in _article_cards(node.get("blocks")))


def branch_has_written_article(node: Dict[str, Any]) -> bool:
    """题目或它下面的子题目里，有一篇已经写了正文。"""
    if node_has_written_article(node):
        return True
    for child in (node.get("children") or []) if isinstance(node, dict) else []:
        if isinstance(child, dict) and branch_has_written_article(child):
            return True
    return False


def paint_written_item(item, written: bool) -> None:
    item.setForeground(QBrush(QColor(WRITTEN_COLOR if written else PLAIN_COLOR)))


def essays_submitted_on(ws: Dict[str, Any], day: str) -> int:
    """当天有过一次批改提交的文章卡片，一篇只计一次。正文后来被删掉也不影响这一天的计数。"""
    day = str(day or "")
    if not day:
        return 0
    from app.apps.english_learning.widgets.writing_app import _ensure

    writing = _ensure(ws)
    count = 0

    def take(node: Dict[str, Any]) -> None:
        nonlocal count
        for block in _article_cards(node.get("blocks")):
            subs = block.get("submissions") or []
            if any(isinstance(sub, dict) and str(sub.get("at") or "").startswith(day) for sub in subs):
                count += 1
        for child in node.get("children") or []:
            if isinstance(child, dict):
                take(child)

    for col in writing.get("collections") or []:
        if isinstance(col, dict):
            take(col)
    home = writing.get("home")
    if isinstance(home, dict):
        take(home)
    return count


def collect_essays(ws: Dict[str, Any]) -> List[Dict[str, Any]]:
    """写作记录。最新改动在前。文章卡，以及题目里另写的文字，各算一条。"""
    from app.apps.english_learning.widgets.writing_app import _ensure

    writing = _ensure(ws)
    found: List[Dict[str, Any]] = []

    def take(node: Dict[str, Any], scene: str) -> None:
        topic = str(node.get("title") or "未命名题目")
        where = scene or topic
        node_id = str(node.get("id") or "")
        for block in _article_cards(node.get("blocks")):
            if not essay_in_record(block):
                continue
            title = str(block.get("title") or "").strip() or topic
            found.append({
                "card": block,
                "topic": title,
                "scene": where,
                "node_id": node_id,
                "kind": "article",
                "text": str(block.get("essay") or ""),
                "updated_at": essay_updated_at(block),
                "finished": essay_finished(block),
            })
        body = str(node.get("body") or "").strip()
        if body:
            found.append({
                "card": None,
                "topic": topic,
                "scene": where,
                "node_id": node_id,
                "kind": "topic",
                "text": body,
                "updated_at": str(node.get("text_updated_at") or ""),
                "finished": False,
            })
        for child in node.get("children") or []:
            if isinstance(child, dict):
                take(child, where)

    for col in writing.get("collections") or []:
        if isinstance(col, dict):
            take(col, str(col.get("title") or "未命名场景"))
    home = writing.get("home")
    if isinstance(home, dict):
        take(home, "自由文本")
    found.sort(key=lambda item: _sort_stamp(item.get("updated_at") or ""), reverse=True)
    return found


class MyEssaysList(QWidget):
    """写作记录。点开可看全文，并可跳到所属题目。"""

    open_node = Signal(str)

    def __init__(self, ws: Dict[str, Any], parent=None, max_height: int = 0) -> None:
        super().__init__(parent)
        self._ws = ws
        self._which = "all"
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)
        filters = QHBoxLayout()
        filters.setSpacing(8)
        self._filter_btns: Dict[str, QPushButton] = {}
        for key, label in (("all", "全部"), ("open", "未写完"), ("done", "已写完")):
            btn = QPushButton(label)
            btn.setFont(font(FONT_XS))
            btn.setAutoDefault(False)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumHeight(int(round(FONT_XS * 1.6 + 8)))
            btn.clicked.connect(lambda _=False, k=key: self._set_filter(k))
            filters.addWidget(btn, 0)
            self._filter_btns[key] = btn
        filters.addStretch(1)
        root.addLayout(filters)
        self._paint_filters()
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        self._host = QWidget()
        self._lay = QVBoxLayout(self._host)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(8)
        self._scroll.setWidget(self._host)
        root.addWidget(self._scroll, 1)
        if max_height:
            self.setMaximumHeight(max_height)
        self.refresh()

    def _set_filter(self, key: str) -> None:
        self._which = key
        self._paint_filters()
        self.refresh()

    def _paint_filters(self) -> None:
        for key, btn in self._filter_btns.items():
            on = key == self._which
            bg = "#1d4ed8" if on else "transparent"
            color = "#f8fafc" if on else "#94a3b8"
            btn.setStyleSheet(
                "QPushButton { background:" + bg + "; color:" + color + "; border:none; "
                "border-radius:8px; padding:4px 12px; }"
                "QPushButton:hover { color:#e2e8f0; }"
            )

    def refresh(self) -> None:
        while self._lay.count():
            item = self._lay.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        items = collect_essays(self._ws)
        if self._which == "done":
            items = [item for item in items if item.get("finished")]
        elif self._which == "open":
            items = [item for item in items if not item.get("finished")]
        if not items:
            empty = QLabel("还没有写作记录。")
            empty.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
            self._lay.addWidget(empty)
            self._lay.addStretch(1)
            return
        for item in items:
            self._lay.addWidget(self._make_row(item))
        self._lay.addStretch(1)

    def _make_row(self, item: Dict[str, Any]) -> QFrame:
        frame = QFrame()
        frame.setCursor(Qt.PointingHandCursor)
        frame.setStyleSheet(
            "QFrame { background:#111c33; border:none; border-radius:10px; }"
            "QFrame:hover { background:#16233f; }"
        )
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(4)
        topic = QLabel(item["topic"])
        topic.setWordWrap(True)
        topic.setStyleSheet(label_css(FONT_BODY, "#f8fafc", weight=800))
        lay.addWidget(topic)
        state = "已写完" if item.get("finished") else "未写完"
        state_color = "#86efac" if item.get("finished") else "#facc15"
        meta = QLabel(item["scene"] + "  ·  " + state)
        meta.setStyleSheet(label_css(FONT_XS, state_color))
        lay.addWidget(meta)
        when = _sort_stamp(str(item.get("updated_at") or ""))
        changed = QLabel("上次改动 " + when if when else "还没有改动时间")
        changed.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        lay.addWidget(changed)
        essay = str(item.get("text") or "").strip()
        preview = essay if len(essay) <= 180 else essay[:180] + "…"
        if not preview:
            preview = "还没有正文"
        body = QLabel(preview)
        body.setWordWrap(True)
        body.setStyleSheet(label_css(FONT_XS, "#cbd5e1"))
        lay.addWidget(body)
        frame.mousePressEvent = lambda _e, it=item: self._open_item(it)  # type: ignore[assignment]
        return frame

    def _open_item(self, item: Dict[str, Any]) -> None:
        node_id = str(item.get("node_id") or "")
        if node_id:
            self.open_node.emit(node_id)
