"""口语用法工作室：一级分类 → 二级场景 + 无框文本 + 可插入单词/句子 Tab。"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning.widgets.cards import (
    CardBlock,
    KnowledgeCardWidget,
    SentenceCardWidget,
    WordCardWidget,
)
from app.apps.english_learning.widgets.writing_studio import (
    _DraftBlockWidget,
    _SentencesBlockWidget,
    _WordsBlockWidget,
)

_BORDERLESS = (
    "QTextEdit { background:transparent; color:#e2e8f0; border:none; "
    "padding:8px 4px; font-size:" + str(FONT_BODY) + "px; }"
)
_FIELD = (
    "QTextEdit, QLineEdit, QComboBox { background:#0f172a; color:#e2e8f0; "
    "border:1px solid #334155; border-radius:8px; padding:6px 8px; font-size:" + str(FONT_XS) + "px; }"
)
_BTN = (
    "QPushButton { background:#2563eb; color:white; border:none; border-radius:6px; "
    "padding:6px 12px; font-weight:700; }"
)
_BTN_GHOST = (
    "QPushButton { background:#1e293b; color:#e2e8f0; border:1px solid #475569; "
    "border-radius:6px; padding:6px 12px; }"
)


class SpokenSceneTree(QWidget):
    """左侧两级树：category → scene。"""

    scene_selected = Signal(str)  # scene_id
    add_scene_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addStretch(1)
        btn = QPushButton("+ 场景")
        btn.setStyleSheet(_BTN)
        btn.clicked.connect(self.add_scene_requested.emit)
        row.addWidget(btn)
        root.addLayout(row)
        self._tree = QTreeWidget()
        self._tree.setHeaderHidden(True)
        self._tree.setStyleSheet(
            "QTreeWidget { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; font-size:" + str(FONT_XS) + "px; }"
            "QTreeWidget::item { padding:6px; }"
            "QTreeWidget::item:selected { background:#1e3a8a; }"
        )
        self._tree.itemClicked.connect(self._on_click)
        root.addWidget(self._tree, 1)

    def _on_click(self, item: QTreeWidgetItem, _col: int) -> None:
        sid = str(item.data(0, Qt.UserRole) or "")
        if sid:
            self.scene_selected.emit(sid)

    def reload(self, scenes: List[Dict[str, Any]]) -> None:
        self._tree.clear()
        by_cat: Dict[str, List[Dict[str, Any]]] = {}
        for sc in scenes:
            if not isinstance(sc, dict):
                continue
            cat = str(sc.get("category", "") or "其他")
            by_cat.setdefault(cat, []).append(sc)
        for cat in elm.SPOKEN_CATEGORIES:
            kids = by_cat.get(cat) or []
            if not kids and cat not in by_cat:
                # still show empty categories lightly
                parent = QTreeWidgetItem([cat])
                parent.setFlags(parent.flags() & ~Qt.ItemIsSelectable)
                self._tree.addTopLevelItem(parent)
                continue
            parent = QTreeWidgetItem([f"{cat}（{len(kids)}）"])
            parent.setFlags(parent.flags() & ~Qt.ItemIsSelectable)
            self._tree.addTopLevelItem(parent)
            for sc in kids:
                child = QTreeWidgetItem([str(sc.get("title", "") or "未命名")])
                child.setData(0, Qt.UserRole, str(sc.get("id", "")))
                parent.addChild(child)
            parent.setExpanded(True)
        # leftover categories
        for cat, kids in by_cat.items():
            if cat in elm.SPOKEN_CATEGORIES:
                continue
            parent = QTreeWidgetItem([f"{cat}（{len(kids)}）"])
            parent.setFlags(parent.flags() & ~Qt.ItemIsSelectable)
            self._tree.addTopLevelItem(parent)
            for sc in kids:
                child = QTreeWidgetItem([str(sc.get("title", "") or "未命名")])
                child.setData(0, Qt.UserRole, str(sc.get("id", "")))
                parent.addChild(child)


class SpokenEditor(QWidget):
    """口语场景编辑：无框正文 + 插入块。"""

    navigate_to_word = Signal(str)
    navigate_to_sentence = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._item: Optional[Dict[str, Any]] = None
        self._ws: Dict[str, Any] = {}
        self._on_save: Optional[Callable[[Dict[str, Any]], None]] = None
        self._block_widgets: List[QWidget] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)

        head = QHBoxLayout()
        self._category = QComboBox()
        self._category.addItems(list(elm.SPOKEN_CATEGORIES))
        self._category.setStyleSheet(_FIELD)
        self._title = QLineEdit()
        self._title.setPlaceholderText("具体场景（如：难过 / 公园 / 人工智能）")
        self._title.setStyleSheet(_FIELD)
        head.addWidget(QLabel("分类"))
        head.addWidget(self._category)
        head.addWidget(self._title, 1)
        root.addLayout(head)

        tools = QHBoxLayout()
        for lab, typ in (("插入单词Tab", "words"), ("插入句子Tab", "sentences")):
            btn = QPushButton(lab)
            btn.setStyleSheet(_BTN_GHOST)
            btn.clicked.connect(lambda _=False, t=typ: self._insert_block(t))
            tools.addWidget(btn)
        for lab, typ in (
            ("插入单词卡", "word_card"),
            ("插入句子卡", "sentence_card"),
            ("插入知识卡", "knowledge_card"),
        ):
            btn = QPushButton(lab)
            btn.setStyleSheet(_BTN_GHOST)
            btn.clicked.connect(lambda _=False, t=typ: self._insert_block(t))
            tools.addWidget(btn)
        tools.addStretch(1)
        self._btn_save = QPushButton("保存")
        self._btn_save.setStyleSheet(_BTN)
        self._btn_save.clicked.connect(self._save)
        tools.addWidget(self._btn_save)
        root.addLayout(tools)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self._host = QWidget()
        self._lay = QVBoxLayout(self._host)
        self._body = QTextEdit()
        self._body.setPlaceholderText("口语要点、例句与用法说明（无边框）…")
        self._body.setStyleSheet(_BORDERLESS)
        self._body.setMinimumHeight(200)
        self._lay.addWidget(self._body)
        self._blocks_host = QVBoxLayout()
        self._lay.addLayout(self._blocks_host)
        self._lay.addStretch(1)
        scroll.setWidget(self._host)
        root.addWidget(scroll, 1)

        self._hint = QLabel("从左侧选择具体场景，或添加新场景。")
        self._hint.setStyleSheet("color:#64748b;")
        root.addWidget(self._hint)
        self._set_enabled(False)

    def set_workspace(self, ws: Dict[str, Any]) -> None:
        self._ws = ws

    def set_save_handler(self, handler: Callable[[Dict[str, Any]], None]) -> None:
        self._on_save = handler

    def _set_enabled(self, on: bool) -> None:
        for w in (self._category, self._title, self._body, self._btn_save):
            w.setEnabled(on)

    def clear_editor(self) -> None:
        self._item = None
        self._title.clear()
        self._body.clear()
        self._clear_blocks()
        self._hint.show()
        self._set_enabled(False)

    def _clear_blocks(self) -> None:
        while self._blocks_host.count():
            it = self._blocks_host.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        self._block_widgets = []

    def load_item(self, item: Dict[str, Any]) -> None:
        """兼容：既可加载 spoken_scene，也可加载旧 spoken_usage。"""
        if "title" in item or "usage_ids" in item or item.get("id", "").startswith("ss_"):
            elm.migrate_spoken_scene(item)
        else:
            # 旧用法包成临时编辑：映射到 scene 字段
            elm.migrate_spoken_usage(item)
            if "body" not in item or not item.get("body"):
                item["body"] = str(item.get("en", "") or "")
            item.setdefault("title", str(item.get("scenario", "") or "用法"))
            item.setdefault("category", item.get("category") or "其他")
            item.setdefault("blocks", item.get("blocks") or [])
        self._item = item
        self._hint.hide()
        self._set_enabled(True)
        cat = str(item.get("category", "") or "其他")
        idx = self._category.findText(cat)
        self._category.setCurrentIndex(idx if idx >= 0 else 0)
        self._title.setText(str(item.get("title", "") or item.get("scenario", "") or ""))
        self._body.setPlainText(str(item.get("body", "") or item.get("en", "") or ""))
        self._rebuild_blocks()

    def _rebuild_blocks(self) -> None:
        self._clear_blocks()
        if not self._item:
            return
        for b in self._item.get("blocks") or []:
            if not isinstance(b, dict):
                continue
            fr = QFrame()
            fr.setObjectName("_SB")
            fr.setStyleSheet(
                "QFrame#_SB { background:#111827; border:1px solid #334155; border-radius:8px; }"
            )
            lay = QVBoxLayout(fr)
            t = str(b.get("type", "") or "")
            label = {
                "words": "单词表", "sentences": "句子表", "draft": "文稿",
                "word_card": "单词卡", "sentence_card": "句子卡",
                "knowledge_card": "知识卡", "card_block": "卡片容器",
            }.get(t, t)
            lab = QLabel(label)
            lab.setAlignment(Qt.AlignCenter)
            lab.setStyleSheet("color:#93c5fd; font-weight:800;")
            head = QHBoxLayout()
            head.addStretch(1)
            head.addWidget(lab)
            head.addStretch(1)
            lay.addLayout(head)
            if t == "words":
                inner = _WordsBlockWidget(b, self._ws, fr)
            elif t == "sentences":
                inner = _SentencesBlockWidget(b, fr)
            elif t == "draft":
                inner = _DraftBlockWidget(b, fr)
            elif t == "word_card":
                inner = WordCardWidget(b, self._ws, self._on_save, fr)
                inner.navigate_to_word.connect(self.navigate_to_word.emit)
            elif t == "sentence_card":
                inner = SentenceCardWidget(b, self._ws, self._on_save, fr)
                inner.navigate_to_sentence.connect(self.navigate_to_sentence.emit)
            elif t == "knowledge_card":
                inner = KnowledgeCardWidget(b, self._on_save, fr)
            elif t == "card_block":
                inner = CardBlock(b, self._ws, self._on_save, fr)
                inner.add_card_requested.connect(lambda tp: inner.add_card(tp))
                inner.navigate_to_word.connect(self.navigate_to_word.emit)
                inner.navigate_to_sentence.connect(self.navigate_to_sentence.emit)
            else:
                inner = _DraftBlockWidget(b, fr)
            lay.addWidget(inner)
            fr._inner = inner  # type: ignore[attr-defined]
            bid = str(b.get("id", ""))
            if hasattr(inner, "delete_requested"):
                inner.delete_requested.connect(lambda _=False, i=bid: self._remove_block(i))
            else:
                btn_rm = QPushButton("移除")
                btn_rm.setStyleSheet(_BTN_GHOST)
                btn_rm.clicked.connect(lambda _=False, i=bid: self._remove_block(i))
                head.addWidget(btn_rm)
            self._blocks_host.addWidget(fr)
            self._block_widgets.append(fr)

    def _insert_block(self, typ: str) -> None:
        if not self._item:
            return
        if typ == "word_card":
            block = elm.default_word_card()
            block["type"] = "word_card"
        elif typ == "sentence_card":
            block = elm.default_sentence_card()
            block["type"] = "sentence_card"
        elif typ == "knowledge_card":
            block = elm.default_knowledge_card()
            block["type"] = "knowledge_card"
        elif typ == "card_block":
            block = elm.default_card_block()
        else:
            block = elm.default_writing_block(typ)
        block["order"] = len(self._item.get("blocks") or [])
        self._item.setdefault("blocks", []).append(block)
        self._rebuild_blocks()

    def _remove_block(self, block_id: str) -> None:
        if not self._item:
            return
        self._item["blocks"] = [
            b for b in (self._item.get("blocks") or []) if isinstance(b, dict) and str(b.get("id")) != block_id
        ]
        self._rebuild_blocks()

    def _save(self) -> None:
        if not self._item:
            return
        for fr in self._block_widgets:
            inner = getattr(fr, "_inner", None)
            if hasattr(inner, "flush"):
                inner.flush()
        title = self._title.text().strip() or "未命名场景"
        self._item["title"] = title
        self._item["category"] = self._category.currentText()
        self._item["body"] = self._body.toPlainText()
        # 兼容旧列表预览
        if "en" in self._item and not str(self._item.get("en") or "").strip():
            self._item["en"] = self._item["body"][:200]
        self._item["scenario"] = title
        if self._on_save:
            self._on_save(self._item)
