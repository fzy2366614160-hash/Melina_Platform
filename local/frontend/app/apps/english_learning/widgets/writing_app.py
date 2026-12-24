# -*- coding: utf-8 -*-
"""写作应用：应用内部三 Tab —— 首页 / 文集 / 测试。

对应需求「七、写作」：
- 首页：写作场景大标题 + 主题卡片集群（一级节点入口）+ 写作词汇/句子/知识汇总入口
        + 自由文本区（可插入卡片）。
- 文集：左侧一级→二级树（两者都是文件）；右侧节点编辑器（无框文本区 + 插入卡片）。
        二级场景只在左侧列表里管理，不再在一级正文底部重复一块列表。
- 测试：考核（准备 → 预习 → 考试计时 → AI 评分 diff 评论）。

注：写作「主页」「口语主页」指写作/口语**应用内部**的首页 Tab，不是英语系统总首页。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
import datetime
import json
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, QThread, QTimer, Signal
from PySide2.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning.bank_merge import merge_writing_collections
from app.apps.english_learning.widgets.block_flow import BlockFlowEditor
from app.apps.english_learning.widgets.writing_styles import (
    BTN_GHOST as _BTN_GHOST,
    BTN_PRIMARY as _BTN,
    CSS_BORDERLESS as _CSS_BORDERLESS,
    CSS_FIELD as _CSS_FIELD,
    CSS_TITLE as _CSS_TITLE,
)
from app.common.http_client import BackendHttpClient
from app.apps.english_learning.widgets.cards import (
    CardBlock,
    KnowledgeCardWidget,
    SentenceCardWidget,
    WordCardWidget,
)


# 样式见 writing_styles.py（WritingApp 为写作 canonical 入口）
_BTN_INSERT = (
    "QPushButton { background:#0ea5e9; color:#ffffff; border:none; border-radius:6px; "
    "padding:7px 13px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
    "QPushButton:hover { background:#0284c7; }"
)
_CSS_CARD = (
    "QFrame#_TopCard { background:#0f172a; border:1px solid #334155; border-radius:12px; }"
    "QFrame#_TopCard:hover { border-color:#3b82f6; }"
)
_CSS_SECTION = "QLabel { color:#f1f5f9; font-size:" + str(FONT_H3) + "px; font-weight:800; }"


def _tree_css() -> str:
    """左侧两栏列表的统一样式（对齐短语库的 QListWidget 风格）。"""
    return (
        "QListWidget { background:#0f172a; border:1px solid #334155; "
        "border-radius:8px; font-size:" + str(FONT_XS) + "px; padding:4px; }"
        "QListWidget::item { padding:4px 6px; border-radius:6px; min-height:30px; }"
        "QListWidget::item:selected { background:#1e3a8a; color:#f8fafc; }"
        "QListWidget::item:hover { background:#1e293b; }"
    )


def _default_writing_app() -> Dict[str, Any]:
    return {
        "home": {
            "title": "写作",
            "free_title": "",
            "free_text": "",
            "blocks": [],
        },
        "collections": [],   # 一级节点（场景类）：每个含 title/category/body/blocks/children
        "exams": [],
    }


def _dedupe_collection_ids(w: Dict[str, Any]) -> None:
    """修复历史数据的 ID 碰撞：旧版 new_id 在 Windows 上批量生成会撞 ID，
    导致 _node_by_id 永远命中第一个节点（树看起来「卡住」）。重复/缺失的 ID 重新生成。"""
    seen: set = set()
    for node in w.get("collections") or []:
        if not isinstance(node, dict):
            continue
        nid = str(node.get("id") or "")
        if not nid or nid in seen:
            nid = elm.new_id("cn")
            node["id"] = nid
        seen.add(nid)
        for ch in node.get("children") or []:
            if not isinstance(ch, dict):
                continue
            cid = str(ch.get("id") or "")
            if not cid or cid in seen:
                cid = elm.new_id("cc")
                ch["id"] = cid
            seen.add(cid)


def locate_writing_node(collections: Any, node_id: str) -> Optional[tuple]:
    """返回题目在文集里的位置：(top, 一级 id, "") 或 (child, 一级 id, 二级 id)。"""
    target = str(node_id or "")
    if not target:
        return None
    for top in collections or []:
        if not isinstance(top, dict):
            continue
        top_id = str(top.get("id") or "")
        if top_id == target:
            return ("top", top_id, "")
        for child in top.get("children") or []:
            if isinstance(child, dict) and str(child.get("id") or "") == target:
                return ("child", top_id, target)
    return None


def _ensure(ws: Dict[str, Any]) -> Dict[str, Any]:
    ws.setdefault("writing", _default_writing_app())
    w = ws["writing"]
    w.setdefault("home", {"title": "写作", "free_title": "", "free_text": "", "blocks": []})
    w.setdefault("collections", [])
    w.setdefault("exams", [])
    _dedupe_collection_ids(w)
    return w


# ── 默认题库（IELTS 写作真题，英文原名分类，标题不带汉语）────────────────────
_DEFAULT_BANK_URL = "https://yanyihann.github.io/ielts-site/data.json"
_DEFAULT_MARK = " (Default)"   # 二级标题后缀，标识默认题库新增（区别于手动新增）


class _BankFetchThread(QThread):
    """后台抓取默认题库 JSON，避免阻塞 UI。"""
    ok = Signal(list)
    fail = Signal(str)

    def run(self) -> None:
        try:
            raw = BackendHttpClient.fetch_public_json(_DEFAULT_BANK_URL, timeout_sec=30.0)
            data = raw if isinstance(raw, list) else (raw.get("data") if isinstance(raw, dict) else None)
            if isinstance(data, list):
                self.ok.emit(data)
            else:
                self.fail.emit("返回的数据格式不是题目数组")
        except Exception as e:  # noqa: BLE001
            self.fail.emit(str(e))


# ─────────────────────────────────────────────────────────────────────────────
# 节点编辑器（一级 / 二级文件编辑：无框文本区 + 插入卡片 + 一级底部试题管理）
# ─────────────────────────────────────────────────────────────────────────────
class ElideListWidget(QListWidget):
    """左侧场景列表：文本超出列宽时用「…」省略，悬浮显示完整 tooltip。"""

    def addItem(self, item):  # noqa: N802
        if isinstance(item, str):
            it = QListWidgetItem(item)
        else:
            it = item
        full = it.text()
        it.setData(Qt.UserRole + 1, full)
        super().addItem(it)
        return it

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._elide_refresh()

    def _elide_refresh(self) -> None:
        fm = self.fontMetrics()
        w = max(20, self.viewport().width() - 18)
        for i in range(self.count()):
            it = self.item(i)
            if it is None:
                continue
            full = it.data(Qt.UserRole + 1) or it.text()
            it.setData(Qt.UserRole + 1, full)
            el = fm.elidedText(full, Qt.ElideRight, w)
            if el != it.text():
                it.setText(el)
            if it.toolTip() != full:
                it.setToolTip(full)


class NodeEditor(QWidget):
    changed = Signal()
    navigate_to_word = Signal(str)
    navigate_to_sentence = Signal(str)
    emphasize_child = Signal(str)   # 请求在树中高亮某个二级节点
    children_changed = Signal()     # 一级节点的二级节点增删后通知外部同步列表
    title_changed = Signal(str, str)  # (node_id, new_title) 标题被直接编辑时发出

    def __init__(self, workspace: Dict[str, Any],
                 on_save: Optional[Callable[[], None]] = None,
                 card_types: Optional[List[tuple]] = None,
                 child_label: str = "试题管理（一级节点管辖的二级节点）",
                 show_child_manager: bool = True,
                 card_ops_on_card: bool = False,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._on_save = on_save
        self._on_child_change = self._emit_change
        self._card_types = card_types
        self._child_label = child_label
        self._show_child_manager = show_child_manager
        self._node: Optional[Dict[str, Any]] = None
        self._is_top = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 10, 0, 10)
        root.setSpacing(8)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        self._flow = BlockFlowEditor(
            self._ws, on_change=self._on_child_change, card_types=self._card_types,
            card_ops_on_card=card_ops_on_card)
        self._flow.navigate_to_word.connect(self.navigate_to_word.emit)
        self._flow.navigate_to_sentence.connect(self.navigate_to_sentence.emit)
        self._flow.emphasize_child.connect(self.emphasize_child.emit)

        # 标题区：作为主内容区顶部的一个特殊区块（比正文大 4px），直接在此编辑，
        # 不再用顶部那个表单式文本框。修改即同步到 node["title"] 并通知外部列表。
        # 用可换行的 QTextEdit（而非 QLineEdit），长标题自动折行，绝不超出窗口。
        self._title_edit = QTextEdit()
        self._title_edit.setPlaceholderText("节点标题（直接在此输入）")
        self._title_edit.setStyleSheet(_CSS_TITLE)
        self._title_edit.setLineWrapMode(QTextEdit.WidgetWidth)
        self._title_edit.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._title_edit.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._title_edit.setMinimumHeight(int(FONT_PAGE * 1.6) + 8)
        self._title_edit.document().setDocumentMargin(0)
        self._title_edit.textChanged.connect(self._on_title_edited)

        root.addWidget(self._title_edit, 0)
        scroll.setWidget(self._flow)
        root.addWidget(scroll, 1)
        root.addWidget(self._flow.insert_bar(), 0)

        # 口语等仍可在一级正文底部管理子节点。写作的二级场景在左侧列表，
        # 底部再塞一块会把正文压成一条很矮的区域，因此写作侧关掉。
        self._child_box: Optional[QWidget] = None
        self._child_lay: Optional[QVBoxLayout] = None
        if show_child_manager:
            self._child_box = QWidget()
            cb = QVBoxLayout(self._child_box)
            cb.setContentsMargins(0, 4, 0, 4)
            cb.setSpacing(4)
            self._child_scroll = QScrollArea()
            self._child_scroll.setWidgetResizable(True)
            self._child_scroll.setFrameShape(QFrame.NoFrame)
            self._child_scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
            self._child_scroll.setMaximumHeight(220)
            _rows = QWidget()
            _rows.setStyleSheet("background:transparent;")
            self._child_lay = QVBoxLayout(_rows)
            self._child_lay.setContentsMargins(0, 0, 0, 0)
            self._child_lay.setSpacing(6)
            self._child_scroll.setWidget(_rows)
            cb.addWidget(self._child_scroll)
            root.addWidget(self._child_box)
            self._child_box.hide()

    def _fit_node_title(self) -> None:
        edit = self._title_edit
        edit.document().setDocumentMargin(0)
        width = edit.viewport().width()
        if width > 0:
            edit.document().setTextWidth(width)
        doc_h = int(edit.document().size().height())
        chrome = max(0, edit.height() - edit.viewport().height())
        floor = int(FONT_PAGE * 1.6) + 8
        edit.setFixedHeight(min(220, max(floor, doc_h + chrome + 6)))
        edit.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        edit.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def _on_title_edited(self) -> None:
        if self._title_edit is None:
            return
        self._fit_node_title()
        if self._node is None:
            return
        new_title = self._title_edit.toPlainText().strip() or "未命名"
        self._node["title"] = new_title
        self.title_changed.emit(str(self._node.get("id", "")), new_title)
        self._emit_change()

    def set_node(self, node: Dict[str, Any], is_top: bool) -> None:
        self._node = node
        self._is_top = is_top
        # 程序化设置标题时屏蔽 textChanged，避免触发 _on_title_edited → 误存 / 级联刷新死循环
        self._title_edit.blockSignals(True)
        self._title_edit.setPlainText(str(node.get("title", "") or "未命名"))
        self._title_edit.blockSignals(False)
        self._fit_node_title()
        self._flow.set_node(node, is_top)
        if self._child_box is None:
            return
        self._child_box.setVisible(is_top and self._show_child_manager)
        if is_top and self._show_child_manager:
            self._build_child_manager()

    def _build_child_manager(self) -> None:
        if self._child_lay is None or self._node is None:
            return
        while self._child_lay.count():
            it = self._child_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

        for ch in (self._node.get("children") or []):
            if not isinstance(ch, dict):
                continue
            row = QHBoxLayout()
            enter = QPushButton("进入")
            enter.setStyleSheet(_BTN_GHOST)
            enter.clicked.connect(lambda _=False, c=ch: self._enter_child(c))
            title = QLabel(str(ch.get("title", "") or "未命名"))
            title.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
            delb = QPushButton("删除")
            delb.setStyleSheet(_BTN_GHOST)
            delb.clicked.connect(lambda _=False, c=ch: self._del_child(c))
            row.addWidget(enter)
            row.addWidget(title, 1)
            row.addWidget(delb)
            wrap = QWidget()
            wrap.setLayout(row)
            self._child_lay.addWidget(wrap)

    def _add_child(self) -> None:
        if not self._node:
            return
        ch = {"id": elm.new_id("cc"), "title": "新试题", "body": "", "blocks": []}
        self._node.setdefault("children", []).insert(0, ch)
        self._build_child_manager()
        self.children_changed.emit()
        self._emit_change()
        self._enter_child(ch)

    def _enter_child(self, child: Dict[str, Any]) -> None:
        self.set_node(child, is_top=False)
        self.emphasize_child.emit(str(child.get("id", "")))

    def _del_child(self, child: Dict[str, Any]) -> None:
        if not self._node:
            return
        cid = str(child.get("id", ""))
        self._node["children"] = [
            c for c in (self._node.get("children") or []) if str(c.get("id")) != cid
        ]
        self._build_child_manager()
        self.children_changed.emit()
        self._emit_change()

    def flush(self) -> None:
        if self._node is not None:
            self._node["title"] = self._title_edit.toPlainText().strip() or "未命名"
            self._flow.flush(self._node)

    def _emit_change(self) -> None:
        self.flush()
        if callable(self._on_save):
            self._on_save()
        self.changed.emit()


# ─────────────────────────────────────────────────────────────────────────────
# 文集页（一级→二级树 + 节点编辑器）
# ─────────────────────────────────────────────────────────────────────────────
class WritingCollectionPage(QWidget):
    navigate_to_word = Signal(str)
    navigate_to_sentence = Signal(str)

    def __init__(self, workspace: Dict[str, Any], on_save: Optional[Callable[[], None]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._on_save = on_save

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)

        # 左：两栏列表（一级场景 | 二级场景），像短语库
        left = QWidget()
        # 关键：左栏「固定宽度」钉死为窄栏，彻底消除「左侧大片空白」。
        # 一级 / 二级场景宽度各扩大一倍（120→240、160→320），整体 340→600。
        # 用 setFixedWidth 而非仅 setMaximumWidth——后者在 QStackedWidget 嵌套下
        # 初次布局时仍可能被外层 QSplitter 拉伸（showEvent 未必可靠触发）。
        left.setFixedWidth(600)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(8, 8, 8, 8)
        ll.setSpacing(6)

        nav = QSplitter(Qt.Horizontal)
        nav.setChildrenCollapsible(False)

        # 一级栏
        c1 = QWidget()
        c1l = QVBoxLayout(c1)
        c1l.setContentsMargins(0, 0, 0, 0)
        c1l.setSpacing(4)
        h1 = QHBoxLayout()
        t1 = QLabel("一级场景")
        t1.setStyleSheet(_CSS_SECTION)
        h1.addWidget(t1)
        h1.addStretch(1)
        c1l.addLayout(h1)
        self._list1 = ElideListWidget()
        self._list1.setStyleSheet(_tree_css())
        self._list1.currentItemChanged.connect(self._on_top_sel)
        self._list1.setContextMenuPolicy(Qt.CustomContextMenu)
        self._list1.customContextMenuRequested.connect(
            lambda pos: self._node_menu(self._list1, pos, is_top=True))
        c1l.addWidget(self._list1, 1)
        nav.addWidget(c1)

        # 二级栏
        c2 = QWidget()
        c2l = QVBoxLayout(c2)
        c2l.setContentsMargins(0, 0, 0, 0)
        c2l.setSpacing(4)
        h2 = QHBoxLayout()
        t2 = QLabel("二级场景")
        t2.setStyleSheet(_CSS_SECTION)
        h2.addWidget(t2)
        h2.addStretch(1)
        c2l.addLayout(h2)
        self._list2 = ElideListWidget()
        self._list2.setStyleSheet(_tree_css())
        self._list2.currentItemChanged.connect(self._on_child_sel)
        self._list2.setContextMenuPolicy(Qt.CustomContextMenu)
        self._list2.customContextMenuRequested.connect(
            lambda pos: self._node_menu(self._list2, pos, is_top=False))
        c2l.addWidget(self._list2, 1)
        nav.addWidget(c2)

        nav.setSizes([240, 320])
        ll.addWidget(nav, 1)
        split.addWidget(left)

        # 右：编辑器
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 8, 8, 8)
        self._editor = NodeEditor(
            self._ws, self._on_editor_save,
            child_label="二级场景（一级节点管辖的二级节点）",
            show_child_manager=False)
        self._editor.navigate_to_word.connect(self.navigate_to_word.emit)
        self._editor.navigate_to_sentence.connect(self.navigate_to_sentence.emit)
        self._editor.emphasize_child.connect(self._emphasize)
        self._editor.children_changed.connect(self._on_children_changed)
        self._editor.title_changed.connect(self._on_editor_title_changed)
        self._editor.changed.connect(self._repaint_written)
        rl.addWidget(self._editor, 1)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        self._splitter = split
        self._splitter_inited = False

        # 底部固定操作栏：集中放置各种全局操作按钮
        bar = QFrame()
        bar.setStyleSheet("QFrame { background:#0f172a; border-top:1px solid #1f2937; }")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(10, 6, 10, 6)
        bl.setSpacing(8)
        add_top = QPushButton("+ 一级场景")
        add_top.setStyleSheet(_BTN)
        add_top.clicked.connect(self._add_top)
        bl.addWidget(add_top)
        self._bank_btn = QPushButton("获得默认题库")
        self._bank_btn.setStyleSheet(_BTN_GHOST)
        self._bank_btn.setToolTip("从 IELTS 真题题库抓取全部话题与题目（英文），增量合并，不影响现有目录")
        self._bank_btn.clicked.connect(self._fetch_default_bank)
        bl.addWidget(self._bank_btn)
        bl.addStretch(1)
        root.addWidget(bar, 0)

        self._refresh_lists()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # 兜底：首次显示时用 setSizes 强制「左栏窄、右栏占满」；左栏已 setFixedWidth(340)，
        # 这里把多余宽度全部给右栏（左栏固定 340，不被拉伸）。
        if not self._splitter_inited and self._splitter.width() > 0:
            self._splitter_inited = True
            total = self._splitter.width()
            self._splitter.setSizes([340, max(200, total - 340)])

    def _collections(self) -> List[Dict[str, Any]]:
        return _ensure(self._ws).setdefault("collections", [])

    def _refresh_lists(self) -> None:
        self._list1.blockSignals(True)
        self._list1.clear()
        self._items1: Dict[str, QListWidgetItem] = {}
        for node in self._collections():
            if not isinstance(node, dict):
                continue
            it = QListWidgetItem(str(node.get("title", "") or "未命名"))
            it.setData(Qt.UserRole, str(node.get("id", "")))
            self._paint_node(it, node, branch=True)
            self._list1.addItem(it)
            self._items1[str(node.get("id", ""))] = it
        self._list1.blockSignals(False)
        if self._list1.count():
            self._list1.setCurrentRow(0)
        else:
            self._list2.clear()
            self._editor.set_node({"title": "", "blocks": []}, False)

    def _refresh_child_list(self, top_node: Dict[str, Any]) -> None:
        self._list2.blockSignals(True)
        self._list2.clear()
        self._items2: Dict[str, QListWidgetItem] = {}
        for ch in (top_node.get("children") or []):
            if not isinstance(ch, dict):
                continue
            it = QListWidgetItem(str(ch.get("title", "") or "未命名"))
            it.setData(Qt.UserRole, str(ch.get("id", "")))
            self._paint_node(it, ch, branch=False)
            self._list2.addItem(it)
            self._items2[str(ch.get("id", ""))] = it
        self._list2.blockSignals(False)

    def _on_top_sel(self, current: Optional[QListWidgetItem], _prev) -> None:
        if not current:
            self._list2.clear()
            return
        nid = str(current.data(Qt.UserRole) or "")
        node = self._node_by_id(nid)
        if node is None:
            return
        self._refresh_child_list(node)
        self._editor.set_node(node, True)

    def _on_child_sel(self, current: Optional[QListWidgetItem], _prev) -> None:
        if not current:
            return
        cid = str(current.data(Qt.UserRole) or "")
        node = self._node_by_id(cid)
        if node is not None:
            self._editor.set_node(node, False)

    def _on_children_changed(self) -> None:
        top = self._selected_top_node()
        if top is not None:
            self._refresh_child_list(top)

    def _selected_top_node(self) -> Optional[Dict[str, Any]]:
        it = self._list1.currentItem()
        if it is None:
            return None
        return self._node_by_id(str(it.data(Qt.UserRole) or ""))

    def _node_by_id(self, nid: str) -> Optional[Dict[str, Any]]:
        for n in self._collections():
            if str(n.get("id")) == nid:
                return n
            for c in (n.get("children") or []):
                if str(c.get("id")) == nid:
                    return c
        return None

    def _fetch_default_bank(self) -> None:
        """点击「获得默认题库」：后台抓取 data.json 后增量合并进 collections。"""
        th = getattr(self, "_bank_thread", None)
        if th is not None and th.isRunning():
            return
        self._bank_btn.setEnabled(False)
        self._bank_btn.setText("获取中…")
        self._bank_thread = _BankFetchThread(self)
        self._bank_thread.ok.connect(self._merge_default_bank)
        self._bank_thread.fail.connect(self._on_bank_fail)
        self._bank_thread.finished.connect(self._on_bank_done)
        self._bank_thread.start()

    def _on_bank_done(self) -> None:
        self._bank_btn.setEnabled(True)
        self._bank_btn.setText("获得默认题库")

    def _on_bank_fail(self, msg: str) -> None:
        QMessageBox.warning(self, "默认题库", f"获取失败：{msg}\n请检查网络后重试。")

    def _merge_default_bank(self, data: List[Any]) -> None:
        """增量合并：同一主题取并集；没有主题名但题目原文已经存在的，算重复。"""
        stats = merge_writing_collections(
            self._collections(),
            data,
            new_id=elm.new_id,
            mark=_DEFAULT_MARK,
        )
        self._refresh_lists()
        if callable(self._on_save):
            self._on_save()
        QMessageBox.information(
            self, "默认题库",
            f"导入完成：\n新增一级分类 {stats['added_topics']} 个\n"
            f"新增题目 {stats['added_questions']} 道\n"
            f"跳过重复题目 {stats['duplicate_questions']} 道")

    def _add_top(self) -> None:
        node = {"id": elm.new_id("cn"), "title": "新场景", "category": "其他",
                "body": "", "blocks": [], "children": []}
        self._collections().append(node)
        self._refresh_lists()
        self._on_save and self._on_save()
        it = self._items1.get(str(node.get("id", "")))
        if it is not None:
            self._list1.setCurrentItem(it)

    def _add_child(self) -> None:
        top = self._selected_top_node()
        if top is None:
            QMessageBox.information(self, "新增二级场景", "请先在左侧选择一个一级场景。")
            return
        ch = {"id": elm.new_id("cc"), "title": "新场景", "body": "", "blocks": []}
        top.setdefault("children", []).insert(0, ch)
        self._refresh_child_list(top)
        self._on_save and self._on_save()
        it = self._items2.get(str(ch.get("id", "")))
        if it is not None:
            self._list2.setCurrentItem(it)

    # ── 左右两栏节点的右键菜单（重命名 / 删除）──────────────────────────────
    def _node_menu(self, lw: QListWidget, pos, is_top: bool) -> None:
        it = lw.itemAt(pos)
        if it is None:
            return
        lw.setCurrentItem(it)
        node = self._node_by_id(str(it.data(Qt.UserRole) or ""))
        if node is None:
            return
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background:#1e293b; color:#e2e8f0; border:1px solid #475569; }"
            "QMenu::item { padding:6px 24px; }"
            "QMenu::item:selected { background:#2563eb; }")
        act_ren = menu.addAction("重命名")
        act_del = menu.addAction("删除")
        act = menu.exec_(lw.viewport().mapToGlobal(pos))
        if act is act_ren:
            self._rename_node(node, is_top)
        elif act is act_del:
            self._delete_node(node, is_top)

    def _rename_node(self, node: Dict[str, Any], is_top: bool) -> None:
        cur = str(node.get("title", "") or "")
        name, ok = QInputDialog.getText(self, "重命名", "新名称：", text=cur)
        name = (name or "").strip()
        if not ok or not name or name == cur:
            return
        node["title"] = name
        self._refresh_lists()
        if callable(self._on_save):
            self._on_save()

    def _delete_node(self, node: Dict[str, Any], is_top: bool) -> None:
        title = str(node.get("title", "") or "未命名")
        extra = "（其下所有二级场景将一并删除）" if is_top else ""
        ans = QMessageBox.question(
            self, "删除", f"确定删除「{title}」{extra}？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ans != QMessageBox.Yes:
            return
        nid = str(node.get("id", ""))
        if is_top:
            data = _ensure(self._ws)
            data["collections"] = [
                n for n in data["collections"] if str(n.get("id")) != nid]
            self._refresh_lists()
        else:
            top = self._selected_top_node()
            if top is not None:
                top["children"] = [
                    c for c in (top.get("children") or []) if str(c.get("id")) != nid]
                self._refresh_child_list(top)
        if callable(self._on_save):
            self._on_save()

    def _paint_node(self, item: QListWidgetItem, node: Dict[str, Any], branch: bool) -> None:
        from app.apps.english_learning.widgets.my_essays import (
            branch_has_written_article,
            node_has_written_article,
            paint_written_item,
        )

        written = branch_has_written_article(node) if branch else node_has_written_article(node)
        paint_written_item(item, written)

    def _repaint_written(self) -> None:
        for lst, branch in ((self._list1, True), (self._list2, False)):
            for i in range(lst.count()):
                it = lst.item(i)
                if it is None:
                    continue
                node = self._node_by_id(str(it.data(Qt.UserRole) or ""))
                if isinstance(node, dict):
                    self._paint_node(it, node, branch)

    def _on_editor_title_changed(self, node_id: str, title: str) -> None:
        """标题被直接编辑后，实时同步左侧两栏列表项文字与 tooltip。"""
        for lst in (self._list1, self._list2):
            for i in range(lst.count()):
                it = lst.item(i)
                if it is None:
                    continue
                if str(it.data(Qt.UserRole)) == str(node_id):
                    it.setText(title)
                    it.setToolTip(title)
                    it.setData(Qt.UserRole + 1, title)
            if isinstance(lst, ElideListWidget):
                lst._elide_refresh()

    def _emphasize(self, node_id: str) -> None:
        """打开这篇所在的题目。二级题目要先选中它的一级场景，右侧列表里才有它。"""
        located = locate_writing_node(self._collections(), node_id)
        if located is None:
            return
        kind, top_id, child_id = located
        top_item = self._items1.get(top_id)
        if top_item is None:
            return
        self._list1.setCurrentItem(top_item)
        self._list1.scrollToItem(top_item)
        if self._list1.currentItem() is not top_item or child_id not in getattr(self, "_items2", {}):
            self._on_top_sel(top_item, None)
        if kind != "child":
            return
        child_item = self._items2.get(child_id)
        if child_item is None:
            return
        self._list2.setCurrentItem(child_item)
        self._list2.scrollToItem(child_item)
        if self._list2.currentItem() is not child_item:
            self._on_child_sel(child_item, None)

    def _on_editor_save(self) -> None:
        if callable(self._on_save):
            self._on_save()

    def refresh(self) -> None:
        self._refresh_lists()


# ─────────────────────────────────────────────────────────────────────────────
# 首页（主题卡片集群 + 汇总入口 + 自由文本区）
# ─────────────────────────────────────────────────────────────────────────────
class WritingHomePage(QWidget):
    navigate_to_word = Signal(str)
    navigate_to_sentence = Signal(str)

    def __init__(self, workspace: Dict[str, Any], on_save: Optional[Callable[[], None]] = None,
                 on_open_cards: Optional[Callable[[str], None]] = None,
                 on_jump_node: Optional[Callable[[str], None]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._on_save = on_save
        self._on_open_cards = on_open_cards
        self._on_jump_node = on_jump_node

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        host = QWidget()
        self._lay = QVBoxLayout(host)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(14)
        scroll.setWidget(host)
        root.addWidget(scroll, 1)

        title = QLabel("写作场景")
        title.setStyleSheet(label_css(FONT_PAGE, "#f8fafc", weight=800))
        self._lay.addWidget(title)

        self._cards_grid = QGridLayout()
        self._cards_grid.setSpacing(14)
        self._cards_wrap = QWidget()
        self._cards_wrap.setLayout(self._cards_grid)
        self._lay.addWidget(self._cards_wrap, 0)

        add_card = QPushButton("+ 新增主题卡片（一级场景）")
        add_card.setStyleSheet(_BTN)
        add_card.clicked.connect(self._add_top)
        self._lay.addWidget(add_card, 0)

        # 汇总入口
        summary = QLabel("汇总")
        summary.setStyleSheet(label_css(FONT_H3, "#f1f5f9", weight=800))
        self._lay.addWidget(summary, 0)
        sumrow = QHBoxLayout()
        for lab, kind in (("写作词汇汇总", "word"), ("写作句子汇总", "sentence"), ("写作知识汇总", "knowledge")):
            b = QPushButton(lab)
            b.setStyleSheet(_BTN_GHOST)
            b.clicked.connect(lambda _=False, k=kind: self._open_cards(k))
            sumrow.addWidget(b)
        sumrow.addStretch(1)
        self._lay.addLayout(sumrow, 0)
        essay_title = QLabel("写作记录")
        essay_title.setStyleSheet(label_css(FONT_H3, "#f1f5f9", weight=800))
        self._lay.addWidget(essay_title, 0)
        from app.apps.english_learning.widgets.my_essays import MyEssaysList
        self._essays = MyEssaysList(self._ws, max_height=320)
        self._essays.open_node.connect(self._jump_essay)
        self._lay.addWidget(self._essays, 0)

        # 自由文本区
        free = QLabel("自由文本区（可输入大标题、解释，并插入单词/句子/知识卡）")
        free.setStyleSheet(label_css(FONT_H3, "#f1f5f9", weight=800))
        self._lay.addWidget(free, 0)
        self._free_editor = NodeEditor(self._ws, self._on_save)
        self._free_editor.navigate_to_word.connect(self.navigate_to_word.emit)
        self._free_editor.navigate_to_sentence.connect(self.navigate_to_sentence.emit)
        self._lay.addWidget(self._free_editor, 0)

        self._lay.addStretch(1)
        self.refresh()

    def _collections(self) -> List[Dict[str, Any]]:
        return _ensure(self._ws).setdefault("collections", [])

    def _add_top(self) -> None:
        node = {"id": elm.new_id("cn"), "title": "新场景", "category": "其他",
                "body": "", "blocks": [], "children": []}
        self._collections().append(node)
        self.refresh()
        if callable(self._on_save):
            self._on_save()
        if self._on_jump_node:
            self._on_jump_node(str(node.get("id", "")))

    def _open_cards(self, kind: str) -> None:
        if self._on_open_cards:
            self._on_open_cards(kind)

    def refresh(self) -> None:
        # 重建卡片集群
        while self._cards_grid.count():
            it = self._cards_grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        cols = max(2, min(3, self.width() // 420)) if self.width() > 0 else 2
        for c in range(cols):
            self._cards_grid.setColumnStretch(c, 1)
        for idx, node in enumerate(self._collections()):
            if not isinstance(node, dict):
                continue
            self._cards_grid.addWidget(self._make_top_card(node), idx // cols, idx % cols)
        # 自由文本区绑定到 home
        home = _ensure(self._ws)["home"]
        if self._free_editor._node is not home:
            self._free_editor.set_node(home, is_top=False)
        if hasattr(self, "_essays"):
            self._essays.refresh()

    def _make_top_card(self, node: Dict[str, Any]) -> QFrame:
        fr = QFrame()
        fr.setObjectName("_TopCard")
        fr.setStyleSheet(_CSS_CARD)
        lay = QVBoxLayout(fr)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)
        # 头（QPushButton 文本中的 & 会被解析为快捷键标记，必须转义为 &&）
        head = QHBoxLayout()
        name = QPushButton((str(node.get("title", "") or "未命名")).replace("&", "&&"))
        name.setStyleSheet("QPushButton { background:transparent; color:#f8fafc; border:none; "
                           "font-size:" + str(FONT_XS) + "px; font-weight:800; text-align:left; }"
                           "QPushButton:hover { color:#93c5fd; }")
        name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        name.clicked.connect(lambda _=False, n=node: self._jump(n))
        head.addWidget(name, 1)
        delb = QPushButton("删除")
        delb.setStyleSheet(_BTN_GHOST)
        delb.clicked.connect(lambda _=False, n=node: self._del_top(n))
        head.addWidget(delb)
        lay.addLayout(head)
        # 内容：子节点列表（默认题库导入后可能上百条，首页只预览前 10 条）
        from app.apps.english_learning.widgets.my_essays import (
            branch_has_written_article,
            node_has_written_article,
        )

        if branch_has_written_article(node):
            name.setStyleSheet(
                "QPushButton { background:transparent; color:#facc15; border:none; "
                "font-size:" + str(FONT_XS) + "px; font-weight:800; text-align:left; }"
                "QPushButton:hover { color:#93c5fd; }"
            )
        children = [c for c in (node.get("children") or []) if isinstance(c, dict)]
        for ch in children[:10]:
            row = QPushButton()
            raw = str(ch.get("title", "") or "未命名")
            # Ignored 策略 + 省略号截断：长题目不再把卡片撑出滚动区右边界
            row.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            fm = row.fontMetrics()
            row.setText("• " + fm.elidedText(raw.replace("&", "&&"), Qt.ElideRight, 420))
            row.setToolTip(raw)
            tone = "#facc15" if node_has_written_article(ch) else "#cbd5e1"
            row.setStyleSheet(
                "QPushButton { background:transparent; color:" + tone + "; border:none; "
                "text-align:left; font-size:" + str(FONT_XS) + "px; padding:2px 4px; }"
                "QPushButton:hover { color:#93c5fd; }"
            )
            row.clicked.connect(lambda _=False, c=ch: self._jump(c))
            lay.addWidget(row)
        if len(children) > 10:
            more = QLabel(f"…共 {len(children)} 个二级场景，请到「文集」页查看全部")
            more.setStyleSheet(label_css(FONT_XS, "#64748b", extra="padding:2px 4px"))
            lay.addWidget(more)
        if not children:
            tip = QLabel("（暂无二级场景）")
            tip.setStyleSheet(label_css(FONT_XS, "#64748b", extra="padding:2px 4px"))
            lay.addWidget(tip)
        return fr

    def _jump(self, node: Dict[str, Any]) -> None:
        if self._on_jump_node:
            self._on_jump_node(str(node.get("id", "")))

    def _jump_essay(self, node_id: str) -> None:
        if self._on_jump_node and node_id:
            self._on_jump_node(node_id)

    def _add_child(self, node: Dict[str, Any]) -> None:
        node.setdefault("children", []).append(
            {"id": elm.new_id("cc"), "title": "新试题", "body": "", "blocks": []}
        )
        self.refresh()
        if callable(self._on_save):
            self._on_save()

    def _del_top(self, node: Dict[str, Any]) -> None:
        nid = str(node.get("id", ""))
        data = _ensure(self._ws)
        data["collections"] = [n for n in data["collections"] if str(n.get("id")) != nid]
        self.refresh()
        if callable(self._on_save):
            self._on_save()

    def _on_cols_changed(self) -> None:
        self.refresh()


# ─────────────────────────────────────────────────────────────────────────────
# 测试页（考核：准备 → 预习 → 考试 → AI 评分）
# ─────────────────────────────────────────────────────────────────────────────
class WritingExamPage(QWidget):
    def __init__(self, workspace: Dict[str, Any], on_save: Optional[Callable[[], None]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._on_save = on_save
        self._sec = None
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._secs = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # 准备区
        self._prep = QFrame()
        self._prep.setStyleSheet("QFrame { background:#0f172a; border:1px solid #334155; border-radius:10px; }")
        pl = QVBoxLayout(self._prep)
        pl.setContentsMargins(14, 12, 14, 12)
        pl.setSpacing(10)
        title = QLabel("写作考核 · 准备")
        title.setStyleSheet(label_css(FONT_H3, "#f8fafc", weight=800))
        pl.addWidget(title)
        rc = QHBoxLayout()
        rc.addWidget(QLabel("一级方向："))
        self._cat = QComboBox()
        self._cat.setStyleSheet(_CSS_FIELD)
        self._cat.addItems(["（随机方向）"] + [str(n.get("title", "")) for n in self._collections()])
        rc.addWidget(self._cat, 1)
        rc.addWidget(QLabel("二级具体场景："))
        self._exam_sel = QComboBox()
        self._exam_sel.setStyleSheet(_CSS_FIELD)
        self._exam_sel.addItem("（若该方向有场景，随机抽；否则自定义）", "")
        rc.addWidget(self._exam_sel, 1)
        pl.addLayout(rc)
        btn_row = QHBoxLayout()
        self._btn_start = QPushButton("开始考试")
        self._btn_start.setStyleSheet(_BTN)
        self._btn_start.clicked.connect(self._start)
        btn_row.addWidget(self._btn_start)
        btn_row.addStretch(1)
        pl.addLayout(btn_row)
        root.addWidget(self._prep, 0)

        # 考试区
        self._exam_widget = QWidget()
        el = QVBoxLayout(self._exam_widget)
        el.setContentsMargins(0, 0, 0, 0)
        el.setSpacing(10)
        self._topic = QLabel("")
        self._topic.setWordWrap(True)
        self._topic.setStyleSheet(label_css(FONT_EMPH, "#e2e8f0", weight=800))
        el.addWidget(self._topic)
        self._clock = QLabel("00:00")
        self._clock.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
        el.addWidget(self._clock)
        self._review = QLabel("")
        self._review.setWordWrap(True)
        self._review.setStyleSheet(label_css(FONT_XS, "#cbd5e1"))
        el.addWidget(self._review)
        self._essay = QTextEdit()
        self._essay.setPlaceholderText("在此输入作文（计时进行中）…")
        self._essay.setStyleSheet(_CSS_FIELD)
        self._essay.setMinimumHeight(280)
        el.addWidget(self._essay, 1)
        self._btn_submit = QPushButton("提交并 AI 评分（雅思严苛）")
        self._btn_submit.setStyleSheet(_BTN)
        self._btn_submit.clicked.connect(self._submit)
        el.addWidget(self._btn_submit)
        self._result = QLabel("")
        self._result.setWordWrap(True)
        self._result.setStyleSheet(label_css(FONT_XS, "#fbbf24"))
        el.addWidget(self._result)
        root.addWidget(self._exam_widget, 1)
        self._exam_widget.hide()

    def _collections(self) -> List[Dict[str, Any]]:
        return _ensure(self._ws).setdefault("collections", [])

    def _start(self) -> None:
        cat_idx = self._cat.currentIndex()
        node = None
        if cat_idx > 0 and cat_idx - 1 < len(self._collections()):
            node = self._collections()[cat_idx - 1]
        # 确定题目
        topic = ""
        if node and (node.get("children") or []):
            import random
            ch = random.choice(node["children"])
            topic = str(ch.get("title", ""))
            self._sec = ch
        else:
            topic = "（请在右侧「自定义题目」中粘贴 AI 生成的仿雅思题目，或直接输入）"
            self._sec = None
        self._topic.setText(f"题目：{topic}")
        # 预习：展示该方向/试题的词汇与知识
        review_bits = []
        if node:
            for blk in (node.get("blocks") or []):
                if isinstance(blk, dict) and blk.get("type") == "word_card":
                    ws = [str(e.get("word", "")) for e in (blk.get("entries") or []) if isinstance(e, dict)]
                    if ws:
                        review_bits.append("词汇：" + "、".join(ws[:12]))
        self._review.setText("预习（考试前自看）：\n" + ("\n".join(review_bits) if review_bits else "（该方向暂无卡片词汇）"))
        self._prep.hide()
        self._exam_widget.show()
        self._secs = 0
        self._clock.setText("00:00")
        self._timer.start(1000)
        self._essay.clear()
        self._result.clear()

    def _tick(self) -> None:
        self._secs += 1
        m, s = divmod(self._secs, 60)
        self._clock.setText(f"{m:02d}:{s:02d}")

    def _submit(self) -> None:
        content = self._essay.toPlainText().strip()
        if not content:
            QMessageBox.warning(self, "提交", "作文不能为空。")
            return
        self._timer.stop()
        self._result.setText("评分中…")
        from app.apps.english_learning.ai_analyzer import format_grade_plain, safe_grade_essay

        topic = str(self._sec.get("title", "")) if isinstance(self._sec, dict) else "IELTS Writing"
        result = safe_grade_essay(content, topic)
        if result.get("error"):
            msg = format_grade_plain(result)
            self._result.setText(msg)
            QMessageBox.warning(self, "写作评分", msg)
            return
        fb = format_grade_plain(result)
        self._result.setText(fb)
        band = result.get("band", "")
        self._ws.setdefault("writing", _default_writing_app())
        self._ws["writing"].setdefault("exams", []).append({
            "id": elm.new_id("wx"),
            "topic": topic,
            "content": content,
            "band": band,
            "feedback": fb,
            "grade": result,
            "at": datetime.datetime.now().isoformat(timespec="seconds"),
        })
        if callable(self._on_save):
            self._on_save()

    def refresh(self) -> None:
        # 刷新方向下拉
        cur = self._cat.currentText()
        self._cat.blockSignals(True)
        self._cat.clear()
        self._cat.addItems(["（随机方向）"] + [str(n.get("title", "")) for n in self._collections()])
        idx = self._cat.findText(cur)
        if idx >= 0:
            self._cat.setCurrentIndex(idx)
        self._cat.blockSignals(False)


# ─────────────────────────────────────────────────────────────────────────────
# 写作应用容器（三 Tab）
# ─────────────────────────────────────────────────────────────────────────────
class WritingApp(QWidget):
    navigate_to_word = Signal(str)
    navigate_to_sentence = Signal(str)

    def __init__(self, workspace: Dict[str, Any], on_save: Optional[Callable[[], None]] = None,
                 on_open_cards: Optional[Callable[[str], None]] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._on_save = on_save
        self._on_open_cards = on_open_cards
        _ensure(self._ws)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = QFrame()
        self._tab_bar = bar
        self._knowledge_page = None
        bar.setStyleSheet("QFrame { background:#0f172a; border-bottom:1px solid #1f2937; }")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(12, 6, 12, 6)
        bl.setSpacing(6)
        self._tab_btns: List[QPushButton] = []
        for i, lab in enumerate(("首页", "文集", "测试")):
            b = QPushButton(lab)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                "QPushButton { background:transparent; color:#94a3b8; border:none; "
                "border-radius:6px; padding:8px 18px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
                "QPushButton:hover { color:#e2e8f0; background:#1e293b; }"
                "QPushButton:checked { color:#fff; background:#2563eb; }"
            )
            b.clicked.connect(lambda _=False, idx=i: self._select_tab(idx))
            bl.addWidget(b)
            self._tab_btns.append(b)
        bl.addStretch(1)
        root.addWidget(bar)

        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)

        self._home = WritingHomePage(
            self._ws, on_save=self._save, on_open_cards=self._open_cards,
            on_jump_node=self._jump_node)
        self._collection = WritingCollectionPage(self._ws, on_save=self._save)
        self._exam = WritingExamPage(self._ws, on_save=self._save)
        self._home.navigate_to_word.connect(self.navigate_to_word.emit)
        self._home.navigate_to_sentence.connect(self.navigate_to_sentence.emit)
        self._collection.navigate_to_word.connect(self.navigate_to_word.emit)
        self._collection.navigate_to_sentence.connect(self.navigate_to_sentence.emit)
        self._stack.addWidget(self._home)
        self._stack.addWidget(self._collection)
        self._stack.addWidget(self._exam)
        self._select_tab(0)

    def flush_pending(self) -> None:
        for page in (
            getattr(self, "_home", None),
            getattr(self, "_collection", None),
            getattr(self, "_exam", None),
        ):
            if page is None:
                continue
            for name in ("_editor", "_free_editor"):
                editor = getattr(page, name, None)
                if editor is not None and hasattr(editor, "flush"):
                    editor.flush()

    def _select_tab(self, idx: int) -> None:
        for i, b in enumerate(self._tab_btns):
            b.blockSignals(True)
            b.setChecked(i == idx)
            b.blockSignals(False)
        self._stack.setCurrentIndex(idx)
        if idx == 0:
            self._home.refresh()
        elif idx == 1:
            self._collection.refresh()
        elif idx == 2:
            self._exam.refresh()

    def _open_cards(self, kind: str) -> None:
        if self._on_open_cards:
            self._on_open_cards(kind)

    def _jump_node(self, node_id: str) -> None:
        self._select_tab(1)
        self._collection._emphasize(node_id)  # type: ignore[attr-defined]

    def open_knowledge_fill(self, card: Dict[str, Any], on_done=None, on_change=None) -> None:
        """知识卡全屏：铺满写作页，不另开窗口。"""
        from app.apps.english_learning.widgets.cards import KnowledgeReadSurface

        if self._knowledge_page is not None:
            self._stack.removeWidget(self._knowledge_page)
            self._knowledge_page.deleteLater()
            self._knowledge_page = None
        page = KnowledgeReadSurface(card, on_change=on_change)
        back = self._stack.currentIndex()

        def _leave() -> None:
            self._stack.setCurrentIndex(back)
            for i, button in enumerate(self._tab_btns):
                button.setChecked(i == back)
            self._tab_bar.show()
            if callable(on_done):
                on_done()

        page.exit_requested.connect(_leave)
        self._stack.addWidget(page)
        self._knowledge_page = page
        self._tab_bar.hide()
        self._stack.setCurrentWidget(page)

    def open_topic(self, title: str) -> None:
        """打开与今日计划题目同名的作文。对不上就停在文集。"""
        wanted = (title or "").strip()
        self._select_tab(1)
        if not wanted:
            return
        page = self._collection
        for top in page._collections():
            if not isinstance(top, dict):
                continue
            for child in top.get("children") or []:
                if not isinstance(child, dict):
                    continue
                if str(child.get("title") or "").strip() != wanted:
                    continue
                top_item = page._items1.get(str(top.get("id") or ""))
                if top_item is not None:
                    page._list1.setCurrentItem(top_item)
                child_item = page._items2.get(str(child.get("id") or ""))
                if child_item is not None:
                    page._list2.setCurrentItem(child_item)
                return

    def set_workspace(self, ws: Dict[str, Any]) -> None:
        self._ws = ws
        _ensure(self._ws)
        self.refresh()

    def set_save_handler(self, handler: Callable[[], None]) -> None:
        self._on_save = handler

    def _save(self) -> None:
        if callable(self._on_save):
            self._on_save()

    def refresh(self) -> None:
        self._home.refresh()
        self._collection.refresh()
        self._exam.refresh()

    def save_position(self) -> Dict[str, Any]:
        """记录当前子 tab 与滚动位置，供跳转「单词表」后「返回」恢复。"""
        page = self._stack.currentWidget()
        scroll = page.findChild(QScrollArea) if page is not None else None
        val = scroll.verticalScrollBar().value() if scroll is not None else 0
        return {"tab": self._stack.currentIndex(), "scroll": val}

    def restore_position(self, pos: Dict[str, Any]) -> None:
        """恢复子 tab 与滚动位置（不触发 refresh，避免滚动被重置）。"""
        if not isinstance(pos, dict):
            return
        tab = int(pos.get("tab", self._stack.currentIndex()))
        self._stack.setCurrentIndex(tab)
        for i, b in enumerate(self._tab_btns):
            b.blockSignals(True)
            b.setChecked(i == tab)
            b.blockSignals(False)
        page = self._stack.currentWidget()
        scroll = page.findChild(QScrollArea) if page is not None else None
        if scroll is not None:
            scroll.verticalScrollBar().setValue(int(pos.get("scroll", 0)))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._home.refresh()
