"""知识库应用主窗口。"""

from __future__ import annotations

import html
from typing import Any, Dict, List, Optional, Tuple

from PySide2.QtCore import QSize, Qt, QTimer
from PySide2.QtGui import QColor, QFont, QIcon, QPalette
from PySide2.QtWidgets import (
    QDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QMessageBox,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QStyleFactory,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.common.storage import JsonStorage
from app.common.widgets.knowledge_content_edit import KnowledgeContentEdit
from app.common.widgets.knowledge_tree_branch_style import KnowledgeTreeBranchStyle
from app.apps.knowledge.tree_helpers import (
    ROLE_KNOWLEDGE_ID,
    ROLE_KNOWLEDGE_TYPE,
    breadcrumb_titles,
    delete_knowledge_node,
    ensure_kb_png_icons,
    filter_tree_item_visible,
    find_knowledge_node,
    kb_icon_paths,
    new_knowledge_id,
)

class KnowledgeAppWindow(QWidget):
    """左侧组织树 + 右侧：卡片层级展示 / 卡片内容编辑。"""

    def __init__(
        self,
        knowledge_data: Dict[str, Any],
        parent=None,
        embedded: bool = False,
        storage: Optional[JsonStorage] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("知识库")
        self.resize(1280, 780)
        if embedded:
            self.setWindowFlags(Qt.Widget)
        self.knowledge_data = knowledge_data
        self._storage = storage
        self.roots: List[Dict[str, Any]] = knowledge_data.setdefault("roots", [])
        self._selected_id: Optional[str] = None
        self._paper_context_node_id: Optional[str] = None
        self._overview_collapsed = False
        self._first_show_inited = False
        ensure_kb_png_icons()
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.timeout.connect(self._apply_tree_filter_from_edit)
        self._build_ui()
        self._rebuild_tree()
        if self.tree.topLevelItemCount() > 0:
            self.tree.setCurrentItem(self.tree.topLevelItem(0))

    def _build_ui(self) -> None:
        self.setStyleSheet(
            "KnowledgeAppWindow { background-color: #0d1117; }"
            "QLabel { color: #e6edf3; }"
            "QLineEdit { background: #161b22; color: #f0f6fc; border: 1px solid rgba(255,255,255,0.12); "
            "border-radius: 8px; padding: 8px 12px; font-size: 14px; }"
            "QScrollArea { border: none; background: transparent; }"
        )
        main = QHBoxLayout(self)
        main.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(1)

        left_wrap = QWidget()
        left_wrap.setMinimumWidth(260)
        left_wrap.setStyleSheet("background:#0d1117; border-right:1px solid rgba(255,255,255,0.08);")
        left_layout = QVBoxLayout(left_wrap)
        left_layout.setContentsMargins(12, 12, 10, 12)
        left_layout.setSpacing(10)

        self.btn_overview = QPushButton("结构（点此展开/收起全览）")
        self.btn_overview.setCursor(Qt.PointingHandCursor)
        self.btn_overview.setStyleSheet(
            "QPushButton { text-align:left; background:#1e293b; color:#e2e8f0; border:none; "
            "border-bottom:1px solid #334155; padding:8px 10px; font-weight:800; font-size:14px; }"
            "QPushButton:hover { background:#334155; }"
        )
        self.btn_overview.clicked.connect(self._toggle_tree_overview)
        left_layout.addWidget(self.btn_overview)

        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.left_search_edit = QLineEdit()
        self.left_search_edit.setPlaceholderText("搜索…")
        self.left_search_edit.textChanged.connect(self._on_search_text_changed)
        self.btn_tree_filter = QToolButton()
        self.btn_tree_filter.setText("▾")
        self.btn_tree_filter.setToolTip("筛选（与搜索联动）")
        self.btn_tree_filter.setFixedSize(36, 36)
        self.btn_tree_filter.setStyleSheet(
            "QToolButton { background:#161b22; color:#8b949e; border:1px solid rgba(255,255,255,0.12); border-radius:8px; }"
            "QToolButton:hover { color:#58a6ff; border-color:rgba(56,139,253,0.5); }"
        )
        self.btn_tree_filter.clicked.connect(lambda: self.left_search_edit.setFocus(Qt.OtherFocusReason))
        self.btn_tree_add = QToolButton()
        self.btn_tree_add.setText("+")
        self.btn_tree_add.setToolTip("新建节点或卡片")
        self.btn_tree_add.setFixedSize(36, 36)
        self.btn_tree_add.setStyleSheet(
            "QToolButton { background:#1f6feb; color:#ffffff; font-weight:800; font-size:18px; "
            "border:none; border-radius:8px; }"
            "QToolButton:hover { background:#388bfd; }"
        )
        self.btn_tree_add.clicked.connect(self._open_plus_menu)
        search_row.addWidget(self.left_search_edit, 1)
        search_row.addWidget(self.btn_tree_filter, 0)
        search_row.addWidget(self.btn_tree_add, 0)
        left_layout.addLayout(search_row)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_context_menu)
        self.tree.currentItemChanged.connect(self._on_tree_selection_changed)
        self._setup_knowledge_tree_appearance()
        left_layout.addWidget(self.tree, 1)

        splitter.addWidget(left_wrap)

        right_wrap = QWidget()
        right_wrap.setStyleSheet("background:#0d1117;")
        right_layout = QVBoxLayout(right_wrap)
        right_layout.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()

        self.page_paper = QWidget()
        paper_layout = QVBoxLayout(self.page_paper)
        paper_layout.setSpacing(0)
        paper_layout.setContentsMargins(20, 16, 20, 12)
        self.breadcrumb_label = QLabel("")
        self.breadcrumb_label.setStyleSheet(
            "font-size:13px; color:#8b949e; padding:0px 4px 10px 4px; font-weight:500;"
        )
        self.breadcrumb_label.setWordWrap(True)
        self.paper_header_label = QLabel("")
        self.paper_header_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.paper_header_label.setStyleSheet(
            "font-size:28px; font-weight:800; color:#f0f6fc; padding:0px 4px 14px 4px;"
        )
        self.paper_header_line = QFrame()
        self.paper_header_line.setFrameShape(QFrame.HLine)
        self.paper_header_line.setFrameShadow(QFrame.Sunken)
        self.paper_header_line.setStyleSheet("background:rgba(255,255,255,0.1); max-height:1px;")
        self.scroll_paper = QScrollArea()
        self.scroll_paper.setWidgetResizable(True)
        self.scroll_paper.setFrameShape(QFrame.NoFrame)
        self.scroll_paper.setMinimumHeight(400)
        self.scroll_paper.setStyleSheet("QScrollArea > QWidget > QWidget { background: #0d1117; }")
        paper_layout.addWidget(self.breadcrumb_label)
        paper_layout.addWidget(self.paper_header_label)
        paper_layout.addWidget(self.paper_header_line)
        paper_layout.addWidget(self.scroll_paper, 1)
        self.stack.addWidget(self.page_paper)

        self.page_card = QWidget()
        card_form = QVBoxLayout(self.page_card)
        self.card_header_label = QLabel("")
        self.card_header_label.setStyleSheet(
            "font-size:24px; font-weight:700; color:#f8fafc; padding:12px 10px 8px 10px;"
        )
        self.card_header_line = QFrame()
        self.card_header_line.setFrameShape(QFrame.HLine)
        self.card_header_line.setFrameShadow(QFrame.Sunken)
        self.card_header_line.setStyleSheet("background:#334155; max-height:1px;")
        card_form.addWidget(self.card_header_label)
        card_form.addWidget(self.card_header_line)
        self.card_title_edit = QLineEdit()
        self.card_title_edit.setStyleSheet("font-size:16px; padding:8px;")
        self.card_title_edit.textChanged.connect(lambda t: self.card_header_label.setText(t))
        self.card_content_edit = KnowledgeContentEdit()
        self.card_content_edit.setAcceptRichText(True)
        self.card_content_edit.setPlaceholderText("支持富文本、粘贴图片；选中文字后点「代码排版」可转为代码样式。")
        base_font = QFont("Microsoft YaHei UI", 15)
        self.card_content_edit.setFont(base_font)
        self.card_content_edit.setStyleSheet(
            "QTextEdit { font-size:15px; line-height:1.6; padding:10px; "
            "background-color:#111827; color:#e2e8f0; border:1px solid #334155; border-radius:10px; }"
        )
        self.card_content_edit.setMinimumHeight(320)
        card_form.addWidget(QLabel("知识卡片标题"))
        card_form.addWidget(self.card_title_edit)
        tool_row = QHBoxLayout()
        tool_row.addWidget(QLabel("内容"))
        tool_row.addStretch(1)
        self.btn_code_format = QPushButton("代码排版")
        self.btn_code_format.setToolTip("选中一段文本后点击，将变为浅绿色圆角代码块样式")
        self.btn_code_format.clicked.connect(self._format_selection_as_code)
        tool_row.addWidget(self.btn_code_format)
        card_form.addLayout(tool_row)
        card_form.addWidget(self.card_content_edit)
        save_row = QHBoxLayout()
        self.btn_save_card = QPushButton("保存")
        self.btn_back_paper = QPushButton("返回层级视图")
        self.btn_open_small_edit = QPushButton("小窗编辑")
        self.btn_save_card.clicked.connect(self._save_current_card)
        self.btn_back_paper.clicked.connect(self._back_to_paper)
        self.btn_open_small_edit.clicked.connect(self._open_card_in_small_window)
        save_row.addWidget(self.btn_save_card)
        save_row.addWidget(self.btn_open_small_edit)
        save_row.addWidget(self.btn_back_paper)
        card_form.addLayout(save_row)
        self.stack.addWidget(self.page_card)

        right_layout.addWidget(self.stack)
        splitter.addWidget(right_wrap)
        splitter.setSizes([320, 640])
        from app.common.widgets.left_panel_guard import configure_protected_left_splitter

        configure_protected_left_splitter(splitter, left_index=0)
        self._knowledge_split = splitter
        self._locked_left_w = 320
        splitter.splitterMoved.connect(self._on_knowledge_splitter_moved)
        main.addWidget(splitter)

    def _on_knowledge_splitter_moved(self, *_args) -> None:
        sizes = self._knowledge_split.sizes()
        if sizes and sizes[0] >= 160:
            self._locked_left_w = int(sizes[0])

    def on_shell_right_panel_changed(self, collapsed: bool = False) -> None:
        del collapsed
        from app.common.widgets.left_panel_guard import reapply_splitter_left_width

        reapply_splitter_left_width(self._knowledge_split, self._locked_left_w)

    def _setup_knowledge_tree_appearance(self) -> None:
        base = None
        for key in ("windowsvista", "Windows", "Fusion"):
            base = QStyleFactory.create(key)
            if base is not None:
                break
        if base is not None:
            self.tree.setStyle(KnowledgeTreeBranchStyle(base))
        self.tree.setIndentation(20)
        self.tree.setIconSize(QSize(20, 20))
        self.tree.setUniformRowHeights(True)
        self.tree.setAnimated(False)
        self.tree.setStyleSheet(
            "QTreeWidget { background: #0d1117; color: #e6edf3; border: none; font-size: 14px; outline: 0; }"
            "QTreeWidget::item { padding: 6px 4px; min-height: 22px; border-radius: 6px; }"
            "QTreeWidget::item:hover { background: rgba(56,139,253,0.12); }"
            "QTreeWidget::item:selected { background: rgba(31,111,235,0.35); color: #f0f6fc; }"
        )
        pal = self.tree.palette()
        pal.setColor(QPalette.Base, QColor("#0d1117"))
        pal.setColor(QPalette.AlternateBase, QColor("#0d1117"))
        pal.setColor(QPalette.Text, QColor("#e6edf3"))
        pal.setColor(QPalette.Highlight, QColor("#1f6feb"))
        pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
        self.tree.setPalette(pal)
        self.tree.setAutoFillBackground(True)

    def _kb_qicons(self) -> Tuple[QIcon, QIcon]:
        if not hasattr(self, "_cached_dir_icon"):
            pdir, pfile = kb_icon_paths()
            self._cached_dir_icon = QIcon(pdir)
            self._cached_file_icon = QIcon(pfile)
        return self._cached_dir_icon, self._cached_file_icon

    def _on_search_text_changed(self, _t: str) -> None:
        self._filter_timer.stop()
        self._filter_timer.start(180)

    def _apply_tree_filter_from_edit(self) -> None:
        q = self.left_search_edit.text() if hasattr(self, "left_search_edit") else ""
        for i in range(self.tree.topLevelItemCount()):
            filter_tree_item_visible(self.tree.topLevelItem(i), q)

    def _resolve_parent_id_for_create(self) -> Optional[str]:
        """解析「+」新建时应挂到哪个目录节点（选中卡片时回到其父目录）。"""
        # 卡片编辑页：始终挂到当前卡片所在目录
        if self.stack.currentIndex() == 1 and self._selected_id:
            card = find_knowledge_node(self.roots, self._selected_id)
            if card and card.get("type") == "card":
                pid = self._parent_of(self._selected_id)
                if pid:
                    return pid

        # 层级浏览页：以右侧正在浏览的目录为准（避免树选中项与右侧不一致）
        if self.stack.currentIndex() == 0 and self._paper_context_node_id:
            node = find_knowledge_node(self.roots, self._paper_context_node_id)
            if node and node.get("type") == "node":
                return self._paper_context_node_id

        ntype = self._current_tree_node_type()
        nid = self._current_tree_node_id()
        if nid and ntype == "node":
            return str(nid)
        if nid and ntype == "card":
            return self._parent_of(str(nid))
        if self._selected_id:
            node = find_knowledge_node(self.roots, self._selected_id)
            if isinstance(node, dict):
                if node.get("type") == "node":
                    return self._selected_id
                if node.get("type") == "card":
                    return self._parent_of(self._selected_id)
        if self.roots:
            return str(self.roots[0].get("id", "") or "")
        return None

    def _persist_tree(self) -> None:
        if self._storage is not None:
            self._storage.save_knowledge_tree(self.knowledge_data)

    def _open_plus_menu(self) -> None:
        menu = QMenu(self)
        parent_id = self._resolve_parent_id_for_create()
        parent = find_knowledge_node(self.roots, parent_id) if parent_id else None
        if parent and parent.get("type") == "node":
            title = str(parent.get("title", "当前目录"))
            menu.addAction(f"在「{title}」下新建目录", lambda: self._add_under(str(parent_id), "node"))
            menu.addAction(f"在「{title}」下新建卡片", lambda: self._add_under(str(parent_id), "card"))
        menu.addSeparator()
        menu.addAction("刷新树", self._rebuild_tree)
        menu.exec_(self.btn_tree_add.mapToGlobal(self.btn_tree_add.rect().bottomLeft()))

    def _rebuild_tree(self) -> None:
        self.tree.clear()
        for node in self.roots:
            if isinstance(node, dict) and str(node.get("type", "")) == "node" and str(node.get("title", "")) == "知识库":
                for ch in node.get("children") or []:
                    if isinstance(ch, dict):
                        self._add_tree_item(None, ch)
                continue
            self._add_tree_item(None, node)
        self.tree.expandAll()
        self._apply_tree_filter_from_edit()

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        if self._first_show_inited:
            return
        self._first_show_inited = True
        self.tree.setUpdatesEnabled(False)
        self.stack.setUpdatesEnabled(False)
        try:
            self.tree.expandAll()
            root_node = next(
                (
                    n
                    for n in self.roots
                    if isinstance(n, dict) and str(n.get("type", "")) == "node" and str(n.get("title", "")) == "知识库"
                ),
                None,
            )
            if isinstance(root_node, dict):
                rid = str(root_node.get("id", ""))
                if rid:
                    self._show_paper_mode(rid, sync_tree=False)
        finally:
            self.stack.setUpdatesEnabled(True)
            self.tree.setUpdatesEnabled(True)

    def _toggle_tree_overview(self) -> None:
        self._overview_collapsed = not self._overview_collapsed
        self.tree.setUpdatesEnabled(False)
        self.stack.setUpdatesEnabled(False)
        try:
            if self._overview_collapsed:
                self.tree.collapseAll()
            else:
                self.tree.expandAll()
            root_node = next(
                (
                    n
                    for n in self.roots
                    if isinstance(n, dict) and str(n.get("type", "")) == "node" and str(n.get("title", "")) == "知识库"
                ),
                None,
            )
            if isinstance(root_node, dict):
                rid = str(root_node.get("id", ""))
                if rid:
                    self._show_paper_mode(rid, sync_tree=False)
        finally:
            self.stack.setUpdatesEnabled(True)
            self.tree.setUpdatesEnabled(True)

    def _add_tree_item(self, parent_item: Optional[QTreeWidgetItem], node: Dict[str, Any]) -> None:
        item = QTreeWidgetItem(parent_item or self.tree)
        item.setText(0, str(node.get("title", "未命名")))
        item.setData(0, ROLE_KNOWLEDGE_ID, node.get("id", ""))
        item.setData(0, ROLE_KNOWLEDGE_TYPE, node.get("type", "node"))
        ic_dir, ic_file = self._kb_qicons()
        if node.get("type") == "card":
            item.setIcon(0, ic_file)
            item.setForeground(0, QColor("#c9d1d9"))
        else:
            item.setIcon(0, ic_dir)
            item.setForeground(0, QColor("#f0f6fc"))
        for ch in node.get("children") or []:
            self._add_tree_item(item, ch)

    def _current_tree_node_id(self) -> Optional[str]:
        it = self.tree.currentItem()
        if not it:
            return None
        return it.data(0, ROLE_KNOWLEDGE_ID)

    def _current_tree_node_type(self) -> Optional[str]:
        it = self.tree.currentItem()
        if not it:
            return None
        return it.data(0, ROLE_KNOWLEDGE_TYPE)

    def _on_tree_selection_changed(self, current: QTreeWidgetItem, _previous: QTreeWidgetItem) -> None:
        if not current:
            return
        nid = current.data(0, ROLE_KNOWLEDGE_ID)
        ntype = current.data(0, ROLE_KNOWLEDGE_TYPE)
        self._selected_id = nid
        if ntype == "node":
            self._show_paper_mode(nid, sync_tree=False)
        elif ntype == "card":
            self._show_card_mode(nid, sync_tree=False)

    def _select_tree_item_silent(self, node_id: str) -> None:
        self.tree.blockSignals(True)
        self._select_item_by_id(node_id)
        self.tree.blockSignals(False)

    def _show_paper_mode(self, node_id: str, sync_tree: bool = True) -> None:
        node = find_knowledge_node(self.roots, node_id)
        if not node or node.get("type") != "node":
            return
        self._paper_context_node_id = node_id
        trail = breadcrumb_titles(self.roots, node_id)
        self.breadcrumb_label.setText(" / ".join(trail) if trail else "")
        self.paper_header_label.setText(str(node.get("title", "未命名")))
        self.stack.setCurrentIndex(0)
        inner = self._build_hierarchical_right_panel(node)
        self.scroll_paper.takeWidget()
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(inner)
        lay.addStretch(1)
        self.scroll_paper.setWidget(wrap)
        if sync_tree:
            self._select_tree_item_silent(node_id)

    def _collapsible_block(self, title: str, inner: QWidget) -> QFrame:
        box = QFrame()
        box.setObjectName("KbCollapsible")
        box.setStyleSheet(
            "#KbCollapsible { background: #161b22; border: 1px solid rgba(255,255,255,0.08); border-radius: 12px; }"
        )
        outer = QVBoxLayout(box)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        ic_dir, _ = self._kb_qicons()
        head = QPushButton()
        head.setFlat(True)
        head.setCursor(Qt.PointingHandCursor)
        head.setIcon(ic_dir)
        head.setIconSize(QSize(22, 22))
        state = {"open": True}

        def _sync_label() -> None:
            head.setText(("▼  " if state["open"] else "▶  ") + title)

        def _flip() -> None:
            state["open"] = not state["open"]
            inner.setVisible(state["open"])
            _sync_label()

        head.setStyleSheet(
            "QPushButton { text-align: left; color: #f0f6fc; font-size: 16px; font-weight: 700; "
            "padding: 12px 14px; background: transparent; border: none; border-top-left-radius: 12px; "
            "border-top-right-radius: 12px; }"
            "QPushButton:hover { background: rgba(56,139,253,0.12); }"
        )
        head.clicked.connect(_flip)
        _sync_label()
        outer.addWidget(head)
        inner.setVisible(True)
        outer.addWidget(inner)
        return box

    def _grid_of_cards(self, cards: List[Dict[str, Any]]) -> QWidget:
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(4, 8, 4, 12)
        g.setHorizontalSpacing(16)
        g.setVerticalSpacing(14)
        _, ic_file = self._kb_qicons()
        cols = 6
        ui_idx = 0
        for i, card in enumerate(cards):
            if not isinstance(card, dict) or card.get("type") != "card":
                continue
            cid = str(card.get("id", ""))
            ctitle = str(card.get("title", "未命名"))
            btn = QToolButton()
            btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            btn.setIcon(ic_file)
            btn.setIconSize(QSize(52, 52))
            btn.setText(ctitle)
            btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            btn.setFixedSize(118, 106)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setAutoRaise(True)
            btn.setStyleSheet(
                "QToolButton { background: transparent; color: #f0f6fc; font-size: 13px; font-weight: 700; "
                "border: none; padding: 4px; }"
                "QToolButton:hover { background: rgba(56,139,253,0.16); border-radius: 8px; }"
            )
            btn.clicked.connect(lambda _=False, i=cid: self._show_card_mode(i, sync_tree=True))
            r, c = divmod(ui_idx, cols)
            g.addWidget(btn, r, c, Qt.AlignLeft | Qt.AlignTop)
            ui_idx += 1
        return w

    def _populate_node_folder(self, layout: QVBoxLayout, folder: Dict[str, Any], depth: int) -> None:
        kids = folder.get("children") or []
        cards = [c for c in kids if isinstance(c, dict) and c.get("type") == "card"]
        nodes = [c for c in kids if isinstance(c, dict) and c.get("type") == "node"]
        if cards:
            layout.addWidget(self._grid_of_cards(cards))
        for sn in nodes:
            body = QWidget()
            bl = QVBoxLayout(body)
            bl.setContentsMargins(6, 4, 6, 6)
            bl.setSpacing(8)
            self._populate_node_folder(bl, sn, depth + 1)
            layout.addWidget(self._collapsible_block(str(sn.get("title", "未命名")), body))

    def _build_hierarchical_right_panel(self, node: Dict[str, Any]) -> QWidget:
        outer = QWidget()
        ml = QVBoxLayout(outer)
        ml.setContentsMargins(0, 4, 0, 8)
        ml.setSpacing(14)
        kids = node.get("children") or []
        cards_root = [c for c in kids if isinstance(c, dict) and c.get("type") == "card"]
        nodes_root = [c for c in kids if isinstance(c, dict) and c.get("type") == "node"]
        if cards_root:
            ml.addWidget(self._collapsible_block("本目录下的笔记", self._grid_of_cards(cards_root)))
        for sub in nodes_root:
            body = QWidget()
            bl = QVBoxLayout(body)
            bl.setContentsMargins(4, 2, 4, 4)
            bl.setSpacing(8)
            self._populate_node_folder(bl, sub, 0)
            ml.addWidget(self._collapsible_block(str(sub.get("title", "未命名")), body))
        ml.addStretch(1)
        return outer

    @staticmethod
    def _content_looks_like_html(s: str) -> bool:
        if not s or not str(s).strip():
            return False
        t = str(s).strip()[:400].lower()
        return any(
            x in t
            for x in (
                "<html",
                "<!doctype",
                "<body",
                "<head",
                "<p ",
                "<p>",
                "<div",
                "<img",
                "<br",
                "<span",
                "<pre",
                "<h1",
                "<h2",
            )
        )

    def _show_card_mode(self, card_id: str, sync_tree: bool = True) -> None:
        card = find_knowledge_node(self.roots, card_id)
        if not card or card.get("type") != "card":
            return
        parent_id = self._parent_of(card_id)
        if parent_id:
            self._paper_context_node_id = parent_id
        self.stack.setCurrentIndex(1)
        self.card_header_label.setText(card.get("title", "未命名卡片"))
        self.card_title_edit.setText(card.get("title", ""))
        from app.apps.notebook.model import plain_to_storage_html

        raw = card.get("content", "") or ""
        if self._content_looks_like_html(raw):
            self.card_content_edit.load_html_from_storage(raw)
        else:
            self.card_content_edit.load_html_from_storage(plain_to_storage_html(str(raw)))
        self._selected_id = card_id
        if sync_tree:
            self._select_tree_item_silent(card_id)

    def _format_selection_as_code(self) -> None:
        cursor = self.card_content_edit.textCursor()
        if not cursor.hasSelection():
            QMessageBox.information(self, "提示", "请先选中要设为代码样式的文本。")
            return
        text = cursor.selectedText()
        text = text.replace("\u2029", "\n").replace("\u2028", "\n")
        escaped = html.escape(text)
        html_block = (
            f'<pre style="display:block;background:#d1fae5;color:#064e3b;border-radius:10px;'
            f'padding:14px 18px;margin:10px 0;border:1px solid #6ee7b7;'
            f"font-family:Consolas,'Cascadia Code','Microsoft YaHei Mono',monospace;font-size:13px;"
            f'line-height:1.45;white-space:pre-wrap;">{escaped}</pre>'
        )
        cursor.beginEditBlock()
        cursor.removeSelectedText()
        cursor.insertHtml(html_block)
        cursor.endEditBlock()

    def _save_current_card(self) -> None:
        if not self._selected_id:
            return
        card = find_knowledge_node(self.roots, self._selected_id)
        if not card or card.get("type") != "card":
            return
        card["title"] = self.card_title_edit.text().strip()
        card["content"] = self.card_content_edit.export_html_for_storage()
        self.card_header_label.setText(card.get("title", ""))
        self._rebuild_tree()
        self._select_tree_item_silent(self._selected_id)
        self._persist_tree()

    def _open_card_in_small_window(self) -> None:
        if not self._storage or not self._selected_id:
            return
        card = find_knowledge_node(self.roots, self._selected_id)
        if not card or card.get("type") != "card":
            return
        from app.apps.scratchpad.scratchpad_window import open_knowledge_card_tab

        title = str(self.card_title_edit.text().strip() or card.get("title", "知识卡片"))
        html = self.card_content_edit.export_html_for_storage()
        open_knowledge_card_tab(
            storage=self._storage,
            parent=self,
            card_id=str(card.get("id", "")),
            title=title,
            html=html,
        )

    def _back_to_paper(self) -> None:
        pid = self._parent_of(self._selected_id or "")
        if pid:
            self._show_paper_mode(pid, sync_tree=True)
        elif self.roots:
            rid = self.roots[0].get("id", "")
            self._show_paper_mode(rid, sync_tree=True)
        else:
            self.stack.setCurrentIndex(0)

    def _parent_of(self, child_id: str) -> Optional[str]:
        target = str(child_id or "").strip()
        if not target:
            return None

        def walk(nodes: List[Dict[str, Any]]) -> Optional[str]:
            for n in nodes:
                for ch in n.get("children") or []:
                    if str(ch.get("id", "")) == target:
                        return str(n.get("id", ""))
                    found = walk([ch])
                    if found:
                        return found
            return None

        return walk(self.roots)

    def _select_item_by_id(self, node_id: str) -> None:
        def walk(item: QTreeWidgetItem) -> bool:
            if item.data(0, ROLE_KNOWLEDGE_ID) == node_id:
                self.tree.setCurrentItem(item)
                return True
            for i in range(item.childCount()):
                if walk(item.child(i)):
                    return True
            return False

        for i in range(self.tree.topLevelItemCount()):
            if walk(self.tree.topLevelItem(i)):
                return

    def _tree_context_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        if not item:
            return
        nid = item.data(0, ROLE_KNOWLEDGE_ID)
        ntype = item.data(0, ROLE_KNOWLEDGE_TYPE)
        menu = QMenu(self)
        if ntype == "node":
            menu.addAction("删除该分支", lambda: self._delete_branch(nid))
            menu.addAction("在此下新建节点", lambda: self._add_under(nid, "node"))
            menu.addAction("在此下新建卡片", lambda: self._add_under(nid, "card"))
        else:
            menu.addAction("删除该卡片", lambda: self._delete_branch(nid))
        menu.exec_(self.tree.mapToGlobal(pos))

    def _delete_branch(self, node_id: str) -> None:
        ok = QMessageBox.question(self, "确认", "确定删除吗？子项将一并删除。")
        if ok != QMessageBox.Yes:
            return
        if not delete_knowledge_node(self.roots, node_id):
            return
        self._persist_tree()
        self._rebuild_tree()
        if self.tree.topLevelItemCount() > 0:
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
        else:
            self.stack.setCurrentIndex(0)
            self.scroll_paper.takeWidget()
            self.scroll_paper.setWidget(QWidget())
            self.breadcrumb_label.clear()
            self.paper_header_label.clear()

    def _dialog_new_node_name(self) -> Optional[str]:
        d = QDialog(self)
        d.setWindowTitle("新建分支节点")
        d.resize(640, 280)
        d.setMinimumSize(600, 240)
        lay = QVBoxLayout(d)
        hint = QLabel("请输入节点名称（将作为该分支在树与正文中的显示名称）")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#94a3b8; padding:4px;")
        lay.addWidget(hint)
        edit = QLineEdit()
        edit.setPlaceholderText("例如：安环系统、样式设计技巧…")
        edit.setMinimumHeight(36)
        lay.addWidget(edit)
        row = QHBoxLayout()
        row.addStretch(1)
        ok_btn = QPushButton("确认")
        cancel_btn = QPushButton("取消")
        ok_btn.setMinimumWidth(100)
        cancel_btn.setMinimumWidth(100)
        row.addWidget(ok_btn)
        row.addWidget(cancel_btn)
        lay.addLayout(row)
        ok_btn.clicked.connect(d.accept)
        cancel_btn.clicked.connect(d.reject)
        if d.exec_() != QDialog.Accepted:
            return None
        name = edit.text().strip()
        return name if name else None

    def _dialog_new_card(self) -> Optional[Tuple[str, str]]:
        d = QDialog(self)
        d.setWindowTitle("新建知识卡片")
        d.resize(720, 520)
        d.setMinimumSize(640, 420)
        form = QFormLayout()
        t = QLineEdit()
        t.setPlaceholderText("知识卡片标题")
        c = QPlainTextEdit()
        c.setPlaceholderText("正文内容…")
        form.addRow("标题", t)
        form.addRow("内容", c)
        outer = QVBoxLayout(d)
        outer.addLayout(form)
        row = QHBoxLayout()
        row.addStretch(1)
        ok_btn = QPushButton("确认")
        cancel_btn = QPushButton("取消")
        ok_btn.setMinimumWidth(100)
        cancel_btn.setMinimumWidth(100)
        row.addWidget(ok_btn)
        row.addWidget(cancel_btn)
        outer.addLayout(row)
        ok_btn.clicked.connect(d.accept)
        cancel_btn.clicked.connect(d.reject)
        if d.exec_() != QDialog.Accepted:
            return None
        title = t.text().strip()
        if not title:
            return None
        return (title, c.toPlainText())

    def _add_under(self, parent_id: str, kind: str) -> None:
        parent = find_knowledge_node(self.roots, parent_id)
        if not parent or parent.get("type") != "node":
            QMessageBox.warning(self, "提示", "无法确定要创建在哪个目录，请先在左侧选中目标文件夹。")
            return
        parent.setdefault("children", [])
        new_card_id: Optional[str] = None
        if kind == "node":
            title = self._dialog_new_node_name()
            if not title:
                return
            parent["children"].append(
                {"id": new_knowledge_id("node"), "type": "node", "title": title, "children": []}
            )
        else:
            pair = self._dialog_new_card()
            if not pair:
                return
            title, content = pair
            new_card_id = new_knowledge_id("card")
            parent["children"].append(
                {
                    "id": new_card_id,
                    "type": "card",
                    "title": title,
                    "content": content,
                    "children": [],
                }
            )
        self._persist_tree()
        self._rebuild_tree()
        if new_card_id:
            self._show_card_mode(new_card_id, sync_tree=True)
        else:
            self._show_paper_mode(parent_id, sync_tree=True)

    def agent_refresh(self) -> None:
        """Agent 写入知识库后刷新树与当前视图。"""
        if self._storage is None:
            return
        paper_ctx = self._paper_context_node_id
        selected = self._selected_id
        in_card = self.stack.currentIndex() == 1
        fresh = self._storage.load_knowledge_tree()
        self.knowledge_data.clear()
        self.knowledge_data.update(fresh)
        self.roots[:] = self.knowledge_data.setdefault("roots", [])
        self._rebuild_tree()
        if in_card and selected and find_knowledge_node(self.roots, selected):
            self._show_card_mode(str(selected), sync_tree=True)
        elif paper_ctx and find_knowledge_node(self.roots, paper_ctx):
            self._show_paper_mode(str(paper_ctx), sync_tree=True)
        elif self.roots:
            rid = str(self.roots[0].get("id", "") or "")
            if rid:
                self._show_paper_mode(rid, sync_tree=False)
