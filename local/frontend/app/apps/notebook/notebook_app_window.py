"""记事本：左侧树（幕布式 + 打开系统草稿纸）+ 右侧文稿与备忘录；草稿仅在独立置顶浮窗中编辑。"""

from __future__ import annotations

import os
from copy import deepcopy
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, QThread, QTimer, Signal
from PySide2.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
    QTextCharFormat,
    QTransform,
    QKeySequence,
)
from PySide2.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QProgressBar,
    QProxyStyle,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStyle,
    QStyleFactory,
    QShortcut,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.apps.notebook import model as nbm
from app.apps.notebook.document_edit_utils import editor_plain_text
from app.apps.notebook.document_inline_diff import DocumentInlineDiffController
from app.common.rich_html import html_to_plain_text
from app.common.storage import JsonStorage
from app.common.typography import FONT_BODY, FONT_LG, FONT_MD, FONT_PAGE, FONT_SM, FONT_XL, FONT_XS, font, label_css
from app.common.widgets.knowledge_content_edit import KnowledgeContentEdit
from app.apps.scratchpad.scratchpad_window import ensure_scratchpad, open_notebook_file_tab, show_scratchpad

NB_ROOT_MEMO = nbm.NB_ROOT_MEMO
NB_WENGao = nbm.NB_WENGao
NB_KNOWLEDGE = nbm.NB_KNOWLEDGE

ROLE_NB_ID = Qt.UserRole + 40
ROLE_NB_KIND = Qt.UserRole + 41


def _new_id(prefix: str) -> str:
    return f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"


class _ArrowBranchStyle(QProxyStyle):
    """使用 arrow.png：收起为向右箭头，展开顺时针转 90°（向下）。"""

    def __init__(self, base: QStyle, arrow: QPixmap) -> None:
        super().__init__(base)
        self._arrow = arrow

    def drawPrimitive(self, element, option, painter, widget=None):  # type: ignore[no-untyped-def]
        if element == QStyle.PE_IndicatorBranch:
            st = option.state
            if st & QStyle.State_Children:
                r = option.rect
                cx = r.center().x()
                cy = r.center().y()
                painter.save()
                painter.setRenderHint(QPainter.Antialiasing, True)
                if self._arrow.isNull():
                    painter.setPen(QPen(QColor("#94a3b8"), 1.5))
                    if st & QStyle.State_Open:
                        painter.drawLine(cx - 4, cy - 3, cx + 4, cy - 3)
                        painter.drawLine(cx - 4, cy - 3, cx, cy + 4)
                        painter.drawLine(cx + 4, cy - 3, cx, cy + 4)
                    else:
                        painter.drawLine(cx - 3, cy - 4, cx + 4, cy)
                        painter.drawLine(cx - 3, cy + 4, cx + 4, cy)
                        painter.drawLine(cx + 4, cy, cx - 3, cy)
                else:
                    painter.translate(cx, cy)
                    if st & QStyle.State_Open:
                        painter.rotate(90)
                    x = -self._arrow.width() // 2
                    y = -self._arrow.height() // 2
                    painter.drawPixmap(x, y, self._arrow)
                painter.restore()
                return
        return super().drawPrimitive(element, option, painter, widget)


class _TileFrame(QFrame):
    def __init__(self, on_click: Callable[[], None], node_id: str, parent_win, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._on_click = on_click
        self._node_id = node_id
        self._parent_win = parent_win
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self._on_click()
            event.accept()
            return
        super().mousePressEvent(event)

    def _show_context_menu(self, pos) -> None:
        from app.apps.notebook import model as nbm

        parent_win = self._parent_win
        nid = self._node_id
        node = nbm.find_node(parent_win._roots, nid)
        if not node:
            return
        nt = str(node.get("node_type", ""))
        if nt == "root":
            return
        menu = QMenu(self)
        if nid not in nbm.PROTECTED_NODE_IDS:
            a_rename = menu.addAction("重命名")
            a_rename.triggered.connect(lambda: self._rename_node(nid))
            a_del = menu.addAction("删除")
            a_del.triggered.connect(lambda: self._delete_node(nid))
        if menu.actions():
            menu.exec_(self.mapToGlobal(pos))

    def _rename_node(self, nid: str) -> None:
        from app.apps.notebook import model as nbm

        parent_win = self._parent_win
        node = nbm.find_node(parent_win._roots, nid)
        if not node:
            return
        old_title = str(node.get("title", "未命名"))
        title, ok = QInputDialog.getText(self, "重命名", "新名称：", text=old_title)
        if not ok or not str(title).strip():
            return
        new_title = str(title).strip()[:80]
        node["title"] = new_title
        self._refresh_after_rename(nid)

    def _delete_node(self, nid: str) -> None:
        from app.apps.notebook import model as nbm

        parent_win = self._parent_win
        if nid in nbm.PROTECTED_NODE_IDS:
            QMessageBox.warning(parent_win, "提示", "该节点不可删除。")
            return
        if QMessageBox.question(parent_win, "确认", "确定删除该节点？") != QMessageBox.Yes:
            return
        if not nbm.delete_from(parent_win._roots, nid):
            return
        parent_win._rebuild_tree()
        parent_win._ws["selected_node_id"] = ""
        parent_win._save_ws()
        parent_win._refresh_top()

    def _refresh_after_rename(self, nid: str) -> None:
        parent_win = self._parent_win
        parent_win._rebuild_tree()
        parent_win._save_ws()
        parent_win._refresh_top()
        parent_win._syncing = True
        it = parent_win._find_tree_item(nid)
        if it:
            parent_win._tree.setCurrentItem(it)
        parent_win._syncing = False
        from app.apps.notebook import model as nbm
        node = nbm.find_node(parent_win._roots, nid)
        if node and str(node.get("node_type")) == "file":
            parent_win._open_file_node(node)


class _MemoStrip(QFrame):
    def __init__(self, on_click: Callable[[], None], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._on_click = on_click

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self._on_click()
            event.accept()
            return
        super().mousePressEvent(event)


class _NotebookTreeWidget(QTreeWidget):
    def __init__(self, on_drop: Callable[[], None], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._on_drop = on_drop
        self._right_click_pos = None
        self._suppress_next_click = False

    def dropEvent(self, event) -> None:  # type: ignore[override]
        super().dropEvent(event)
        self._on_drop()

    def contextMenuEvent(self, event) -> None:  # type: ignore[override]
        self._right_click_pos = event.pos()
        item = self.itemAt(self._right_click_pos)
        if item:
            self.setCurrentItem(item)
        # 阻止下一次左键点击
        self._suppress_next_click = True
        # 调用原来的 customContextMenuRequested 信号
        self.customContextMenuRequested.emit(self._right_click_pos)
        event.accept()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton and self._suppress_next_click:
            self._suppress_next_click = False
            event.accept()
            return
        super().mousePressEvent(event)


class _NotebookSaveThread(QThread):
    """后台写入 notebook_workspace，避免主线程 json 写盘卡顿。"""

    done = Signal()
    failed = Signal(str)

    def __init__(
        self,
        storage: JsonStorage,
        workspace: Dict[str, Any],
        *,
        sync_remote: bool = False,
    ) -> None:
        super().__init__()
        self._storage = storage
        self._workspace = workspace
        self._sync_remote = sync_remote

    def run(self) -> None:  # type: ignore[override]
        try:
            snap = deepcopy(self._workspace)
            # 防抖路径默认只写本地，避免输入时反复经隧道 PUT 1MB+ 工作区
            self._storage.save_notebook_workspace(snap, sync_remote=self._sync_remote)
            self.done.emit()
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class NotebookAppWindow(QWidget):
    """内嵌于主页堆栈的记事本主界面。"""

    documentFocusChanged = Signal()

    def __init__(self, workspace: Dict[str, Any], storage: JsonStorage, parent=None, embedded: bool = True) -> None:
        super().__init__(parent)
        self._storage = storage
        self._ws = workspace
        self._roots: List[Dict[str, Any]] = self._ws.setdefault("roots", [])
        self._syncing = False
        self._editor_drafts: Dict[str, str] = {}
        self._ws_save_thread: Optional[_NotebookSaveThread] = None
        self._ws_save_timer = QTimer(self)
        self._ws_save_timer.setSingleShot(True)
        self._ws_save_timer.setInterval(600)
        self._ws_save_timer.timeout.connect(self._flush_ws_save)
        self._file_icon: Optional[str] = None
        self._dir_icon: Optional[str] = None
        self._init_icons()

        self.setWindowTitle("文档")
        if embedded:
            self.setWindowFlags(Qt.Widget)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        split = QSplitter(Qt.Horizontal)
        self._nb_split = split
        self._nb_split_inited = False
        self._tree = _NotebookTreeWidget(self._on_tree_reordered)
        self._tree.setHeaderLabel("结构（点此展开/收起全览）")
        self._tree.header().setSectionsClickable(True)
        self._tree.header().sectionClicked.connect(self._on_structure_header_clicked)
        self._tree.header().setStyleSheet(
            "QHeaderView::section { background:#1e293b; color:#e2e8f0; padding:6px; "
            "border:none; border-bottom:1px solid #334155; font-weight:700; }"
        )
        self._tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._tree_menu)
        self._tree.currentItemChanged.connect(self._on_tree_changed)
        self._tree.itemClicked.connect(self._on_tree_item_clicked)
        self._tree.setDragEnabled(True)
        self._tree.setAcceptDrops(True)
        self._tree.setDropIndicatorShown(True)
        self._tree.setDragDropMode(QTreeWidget.InternalMove)
        self._setup_tree_style()
        left_wrap = QWidget()
        ll = QVBoxLayout(left_wrap)
        ll.setContentsMargins(8, 8, 4, 8)
        ll.setSpacing(8)
        btn_pad = (
            f"QPushButton {{ background:#1e293b; color:#e2e8f0; border:1px solid #475569; border-radius:8px; "
            f"padding:8px 10px; font-size:{FONT_BODY}px; font-weight:800; }}"
            "QPushButton:hover { background:#334155; border-color:#64748b; }"
        )
        self._btn_open_scratch = QPushButton("打开草稿纸")
        self._btn_open_scratch.setStyleSheet(btn_pad)
        self._btn_open_scratch.setCursor(Qt.PointingHandCursor)
        self._btn_open_scratch.setToolTip("在主区域打开草稿纸内容")
        self._btn_open_scratch.clicked.connect(self._open_scratchpad_in_main)
        self._btn_open_scratch_small = QPushButton("打开小窗")
        self._btn_open_scratch_small.setStyleSheet(btn_pad)
        self._btn_open_scratch_small.setCursor(Qt.PointingHandCursor)
        self._btn_open_scratch_small.setToolTip("直接打开草稿纸小窗")
        self._btn_open_scratch_small.clicked.connect(self._open_scratchpad_small)
        row_scratch = QHBoxLayout()
        row_scratch.setContentsMargins(0, 0, 0, 0)
        row_scratch.setSpacing(6)
        row_scratch.addWidget(self._btn_open_scratch, 1)
        row_scratch.addWidget(self._btn_open_scratch_small, 1)
        ll.addLayout(row_scratch, 0)
        ll.addWidget(self._tree, 1)
        split.addWidget(left_wrap)

        self._stack_top = QWidget()
        self._top_lay = QVBoxLayout(self._stack_top)
        self._top_lay.setContentsMargins(8, 8, 8, 8)
        self._browse_scroll = QScrollArea()
        self._browse_scroll.setWidgetResizable(True)
        self._browse_inner = QWidget()
        self._browse_layout = QVBoxLayout(self._browse_inner)
        self._browse_layout.setContentsMargins(4, 4, 4, 4)
        self._browse_scroll.setWidget(self._browse_inner)

        self._file_page = QWidget()
        fp = QVBoxLayout(self._file_page)
        fp.setContentsMargins(8, 2, 8, 8)
        self._file_header = QLabel("")
        self._file_header.setStyleSheet(label_css(FONT_XL, "#f8fafc", weight=700))
        from app.common.widgets.inline_title import attach_title_double_click

        attach_title_double_click(self._file_header, self._begin_header_title_edit)
        self._btn_back = QPushButton("返回浏览")
        self._btn_back.setStyleSheet(
            "QPushButton { background:#334155; color:#e2e8f0; border:1px solid #475569; border-radius:8px; "
            "padding:6px 14px; font-weight:700; }"
            "QPushButton:hover { background:#475569; }"
        )
        self._btn_back.clicked.connect(self._exit_file_view)
        self._lbl_save_state = QLabel("未修改")
        self._lbl_save_state.setStyleSheet(label_css(FONT_SM, "#94a3b8"))
        hb = QHBoxLayout()
        hb.addWidget(self._file_header, 0)
        hb.addWidget(self._lbl_save_state, 0)
        hb.addStretch(1)
        hb.addWidget(self._btn_back, 0)
        fp.addLayout(hb)
        self._file_editor = KnowledgeContentEdit()
        self._file_editor.setAcceptRichText(True)
        self._file_editor.setProperty("preserve_rich_paste", True)
        self._file_editor.setProperty("tab_indent_ascii", KnowledgeContentEdit.DEFAULT_TAB_ASCII)
        self._file_editor.setProperty("tab_indent_cjk", KnowledgeContentEdit.DEFAULT_TAB_CJK)
        self._file_editor.setProperty("tab_continue_on_enter", True)
        self._file_editor.setProperty("indent_mode", "block")
        self._file_editor.treeModeChanged.connect(self._sync_nb_tree_mode_button)
        self._file_editor.setFont(font(FONT_BODY))
        self._file_editor.setStyleSheet(
            f"QTextEdit {{ font-size:{FONT_BODY}px; line-height:1.6; padding:12px; "
            "background:#111827; color:#e2e8f0; border:1px solid #334155; border-radius:10px; }"
        )
        self._file_editor.textChanged.connect(self._on_file_editor_text_changed)
        self._file_editor.cursorContextChanged.connect(self._nb_pull_format_from_cursor)
        self._nb_font_spin_guard = False
        self._save_feedback_timer = QTimer(self)
        self._save_feedback_timer.setSingleShot(True)
        self._save_feedback_timer.timeout.connect(self._clear_save_hint)
        self._scratchpad_sync_timer = QTimer(self)
        self._scratchpad_sync_timer.setSingleShot(True)
        self._scratchpad_sync_timer.setInterval(450)
        self._scratchpad_sync_timer.timeout.connect(self._push_to_scratchpad_after_save)
        self._lbl_save_hint = QLabel("")
        self._lbl_save_hint.setStyleSheet(label_css(FONT_SM, "#86efac", weight=700, extra="min-width:120px;"))
        self._btn_open_small = QPushButton("小窗打开")
        self._btn_open_small.setStyleSheet(
            "QPushButton { background:#334155; color:#e2e8f0; border:1px solid #64748b; border-radius:8px; padding:8px 16px; font-weight:700; }"
            "QPushButton:hover { background:#475569; }"
        )
        self._btn_open_small.clicked.connect(self._open_current_file_in_small_window)
        edit_tool = QHBoxLayout()
        tbs = (
            f"QPushButton {{ background:#334155; color:#e2e8f0; border:1px solid #64748b; border-radius:6px; "
            f"padding:6px 12px; font-size:{FONT_BODY}px; font-weight:800; min-height:36px; }} "
            "QPushButton:hover { background:#475569; }"
        )
        self._btn_nb_color = QPushButton("文字颜色")
        self._btn_nb_color.setStyleSheet(tbs)
        self._btn_nb_color.clicked.connect(self._nb_apply_text_color)
        self._spin_nb_font = QSpinBox()
        self._spin_nb_font.setRange(FONT_XS, FONT_PAGE)
        self._spin_nb_font.setValue(FONT_BODY)
        self._spin_nb_font.setStyleSheet(
            f"QSpinBox {{ min-height:36px; font-size:{FONT_BODY}px; padding:2px 8px; }}"
        )
        self._btn_nb_font = QPushButton("选中字号")
        self._btn_nb_font.setStyleSheet(tbs)
        self._btn_nb_font.clicked.connect(self._nb_apply_font_size)
        self._spin_nb_font.valueChanged.connect(self._nb_on_font_spin_changed)
        edit_tool.addWidget(self._btn_nb_color)
        edit_tool.addWidget(self._spin_nb_font)
        edit_tool.addWidget(self._btn_nb_font)
        self._btn_paste_mode = QPushButton("粘贴保留格式")
        self._btn_paste_mode.setCheckable(True)
        self._btn_paste_mode.setChecked(True)
        self._btn_paste_mode.setStyleSheet(tbs)
        self._btn_paste_mode.toggled.connect(self._toggle_paste_mode)
        self._btn_tree_mode = QPushButton("树模式")
        self._btn_tree_mode.setCheckable(True)
        self._btn_tree_mode.setToolTip("树模式：转为 ● 列表（无 │）；层级靠 Tab；1 Tab≈4 字母宽")
        self._btn_tree_mode.setStyleSheet(tbs)
        self._btn_tree_mode.toggled.connect(self._nb_on_tree_mode_toggled)
        edit_tool.addWidget(self._btn_paste_mode)
        edit_tool.addWidget(self._btn_tree_mode)
        edit_tool.addStretch(1)
        fp.addLayout(edit_tool)
        fp.addWidget(self._file_editor, 1)
        self._inline_diff = DocumentInlineDiffController(self._file_editor)
        self._inline_diff.accepted.connect(self._on_document_diff_accepted)
        self._inline_diff.rejected.connect(lambda *_: None)
        row_file_actions = QHBoxLayout()
        row_file_actions.addWidget(QLabel("Ctrl+S 保存"), 0)
        row_file_actions.addStretch(1)
        row_file_actions.addWidget(self._lbl_save_hint, 0)
        row_file_actions.addWidget(self._btn_open_small, 0)
        fp.addLayout(row_file_actions)

        self._structure_page = QWidget()
        sp_l = QVBoxLayout(self._structure_page)
        sp_l.setContentsMargins(4, 8, 4, 8)
        sp_l.addWidget(QLabel("全部文稿一览（按目录展开）"))
        self._structure_scroll = QScrollArea()
        self._structure_scroll.setWidgetResizable(True)
        self._structure_inner = QWidget()
        self._structure_layout = QVBoxLayout(self._structure_inner)
        self._structure_layout.setContentsMargins(0, 0, 0, 0)
        self._structure_layout.setSpacing(8)
        self._structure_scroll.setWidget(self._structure_inner)
        sp_l.addWidget(self._structure_scroll, 1)

        self._right_stack = QStackedWidget()
        self._right_stack.addWidget(self._browse_scroll)
        self._right_stack.addWidget(self._structure_page)
        self._right_stack.addWidget(self._file_page)
        self._right_stack.setCurrentIndex(0)

        self._top_lay.addWidget(self._right_stack, 1)

        right_wrap = QWidget()
        rw_l = QVBoxLayout(right_wrap)
        rw_l.setContentsMargins(0, 0, 0, 0)
        rw_l.addWidget(self._stack_top, 1)
        split.addWidget(right_wrap)
        split.setChildrenCollapsible(False)
        from app.common.widgets.left_panel_guard import configure_protected_left_splitter

        configure_protected_left_splitter(split, left_index=0)
        self._locked_left_w: Optional[int] = None
        split.splitterMoved.connect(self._on_nb_splitter_moved)
        root.addWidget(split)
        self._bind_scratchpad_events()
        self._shortcut_save = QShortcut(QKeySequence.Save, self)
        self._shortcut_save.setContext(Qt.WidgetWithChildrenShortcut)
        self._shortcut_save.activated.connect(lambda: self._save_current_file_node(silent=False))

        self._phased_tree_queue: List[tuple] = []
        self._begin_phased_tree_rebuild()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._nb_sync_split_initial()
        if self._right_stack.currentIndex() == 2:
            try:
                from app.apps.scratchpad.scratchpad_window import ensure_scratchpad

                pad = ensure_scratchpad(self._storage, self)
                pad._attach_notebook_sync(self)
                if pad.isVisible():
                    self._push_to_scratchpad_after_save()
            except Exception:
                pass

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._nb_sync_split_initial()

    def _nb_sync_split_initial(self) -> None:
        """首次获得有效宽度时按窗口比例设置左右分栏，之后由 QSplitter 与 stretch 维持比例感。"""
        if self._nb_split_inited or self.width() < 420:
            return
        w = self.width()
        left = max(220, min(int(round(w * 0.24)), 400))
        right = max(280, w - left - 20)
        self._nb_split.setSizes([left, right])
        self._locked_left_w = left
        self._nb_split_inited = True

    def _on_nb_splitter_moved(self, *_args) -> None:
        sizes = self._nb_split.sizes()
        if sizes and sizes[0] >= 160:
            self._locked_left_w = int(sizes[0])

    def on_shell_right_panel_changed(self, collapsed: bool = False) -> None:
        """Shell 右栏开闭时保持文档左树宽度（关右栏也不自动撑开左栏）。"""
        del collapsed
        from app.common.widgets.left_panel_guard import reapply_splitter_left_width

        if self._locked_left_w is None:
            sizes = self._nb_split.sizes()
            if sizes and sizes[0] >= 160:
                self._locked_left_w = int(sizes[0])
        reapply_splitter_left_width(self._nb_split, self._locked_left_w)
    def _init_icons(self) -> None:
        from app.common.project_paths import app_icons_dir
        base = app_icons_dir()
        for name, attr in (("file.png", "_file_icon"), ("dir.png", "_dir_icon")):
            p = os.path.join(base, name)
            setattr(self, attr, p if os.path.isfile(p) else None)

    def _setup_tree_style(self) -> None:
        from app.common.project_paths import app_icons_dir
        base = None
        for key in ("windowsvista", "Windows", "Fusion"):
            base = QStyleFactory.create(key)
            if base is not None:
                break
        ap = os.path.join(app_icons_dir(), "arrow.png")
        arr = QPixmap()
        if os.path.isfile(ap):
            arr = QPixmap(ap).scaled(14, 14, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        if base is not None:
            self._tree.setStyle(_ArrowBranchStyle(base, arr))
        fm = QFontMetrics(self._tree.font())
        two_ch = max(14, fm.horizontalAdvance("字") * 2)
        self._tree.setIndentation(two_ch + 4)
        self._tree.setIconSize(QPixmap(20, 20).size())
        self._tree.setStyleSheet(
            f"QTreeWidget {{ font-size:{FONT_BODY}px; }}"
            "QTreeWidget::item { min-height:44px; padding:4px 2px; }"
        )
        pal = self._tree.palette()
        pal.setColor(QPalette.Base, QColor("#111827"))
        pal.setColor(QPalette.Text, QColor("#e2e8f0"))
        pal.setColor(QPalette.Highlight, QColor("#1e3a8a"))
        pal.setColor(QPalette.HighlightedText, QColor("#f8fafc"))
        self._tree.setPalette(pal)
        self._tree.setAutoFillBackground(True)

    def _rebuild_tree(self) -> None:
        self._tree.clear()
        for node in self._roots:
            self._add_item(None, node)
        self._tree.expandToDepth(2)

    def _begin_phased_tree_rebuild(self) -> None:
        """首次加载分帧建树，避免大 workspace 阻塞导航过渡动画。"""
        self._tree.clear()
        ph = QTreeWidgetItem(self._tree)
        ph.setText(0, "加载文档结构…")
        self._phased_tree_queue = [(None, node) for node in self._roots]
        QTimer.singleShot(0, self._phased_tree_step)

    def _phased_tree_step(self) -> None:
        batch = 60
        if not self._phased_tree_queue:
            self._finish_tree_rebuild()
            return
        if self._tree.topLevelItemCount() == 1 and self._tree.topLevelItem(0).text(0) == "加载文档结构…":
            self._tree.clear()
        processed = 0
        while self._phased_tree_queue and processed < batch:
            parent_item, node = self._phased_tree_queue.pop(0)
            it = self._create_tree_item(parent_item, node)
            for ch in node.get("children") or []:
                if isinstance(ch, dict):
                    self._phased_tree_queue.append((it, ch))
            processed += 1
        if self._phased_tree_queue:
            QTimer.singleShot(0, self._phased_tree_step)
        else:
            self._finish_tree_rebuild()

    def _finish_tree_rebuild(self) -> None:
        self._tree.expandToDepth(2)
        self._apply_startup_selection()
        cur = self._tree.currentItem()
        if cur is not None:
            self._on_tree_changed(cur, None)
        else:
            self._ws.setdefault("current_folder_id", NB_WENGao)
            self._refresh_top()

    def _add_item(self, parent: Optional[QTreeWidgetItem], node: Dict[str, Any]) -> None:
        it = self._create_tree_item(parent, node)
        for ch in node.get("children") or []:
            if isinstance(ch, dict):
                self._add_item(it, ch)

    def _create_tree_item(
        self, parent: Optional[QTreeWidgetItem], node: Dict[str, Any]
    ) -> QTreeWidgetItem:
        it = QTreeWidgetItem(parent or self._tree)
        it.setText(0, str(node.get("title", "未命名")))
        it.setData(0, ROLE_NB_ID, str(node.get("id", "")))
        it.setData(0, ROLE_NB_KIND, str(node.get("node_type", "")))
        nt = str(node.get("node_type", ""))
        if nt == "file" or nt == "memo":
            if self._file_icon and os.path.isfile(self._file_icon):
                it.setIcon(0, QIcon(self._file_icon))
        elif nt in ("folder", "root"):
            if self._dir_icon and os.path.isfile(self._dir_icon):
                it.setIcon(0, QIcon(self._dir_icon))
        nid = str(node.get("id", ""))
        if nid in (NB_WENGao, NB_KNOWLEDGE, NB_ROOT_MEMO):
            it.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
        return it

    def _find_tree_item(self, node_id: str) -> Optional[QTreeWidgetItem]:

        def walk(item: QTreeWidgetItem) -> Optional[QTreeWidgetItem]:
            if item.data(0, ROLE_NB_ID) == node_id:
                return item
            for i in range(item.childCount()):
                got = walk(item.child(i))
                if got:
                    return got
            return None

        for i in range(self._tree.topLevelItemCount()):
            got = walk(self._tree.topLevelItem(i))
            if got:
                return got
        return None

    def _apply_startup_selection(self) -> None:
        sel = str(self._ws.get("selected_node_id") or "")
        it = self._find_tree_item(sel) if sel else None
        if it is None:
            it = self._find_tree_item(NB_WENGao)
        if it:
            self._tree.setCurrentItem(it)

    def _save_ws(self) -> None:
        self._ws_save_timer.start()

    def _flush_ws_save(self) -> None:
        if self._ws_save_thread is not None and self._ws_save_thread.isRunning():
            self._ws_save_timer.start()
            return
        self._ws_save_thread = _NotebookSaveThread(self._storage, self._ws)
        self._ws_save_thread.start()

    def flush_workspace_now(self, *, sync_remote: bool = True) -> None:
        """关闭应用/切换前同步落盘，避免 600ms 防抖未触发导致新建/拖拽丢失。"""
        if self._ws_save_timer.isActive():
            self._ws_save_timer.stop()
        if self._ws_save_thread is not None and self._ws_save_thread.isRunning():
            self._ws_save_thread.wait(8000)
        try:
            self._storage.save_notebook_workspace(deepcopy(self._ws), sync_remote=sync_remote)
        except Exception:
            pass

    def _on_structure_header_clicked(self, section: int) -> None:
        if section != 0:
            return
        if self._right_stack.currentIndex() == 1:
            self._right_stack.setCurrentIndex(0)
            self._refresh_top()
            return
        self._rebuild_structure_overview()
        self._right_stack.setCurrentIndex(1)

    def _rebuild_structure_overview(self) -> None:
        while self._structure_layout.count():
            w = self._structure_layout.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        groups = self._collect_file_groups(self._roots, "")
        for g in groups:
            title = QLabel(str(g.get("path") or "未命名目录"))
            title.setStyleSheet(label_css(FONT_SM, "#e2e8f0", weight=700, extra="padding:6px 2px;"))
            self._structure_layout.addWidget(title)
            row = QWidget()
            rl = QGridLayout(row)
            rl.setContentsMargins(8, 0, 8, 8)
            rl.setHorizontalSpacing(16)
            rl.setVerticalSpacing(12)
            col_count = 6
            idx = 0
            for file_item in g.get("files") or []:
                bid = str(file_item.get("id") or "")
                btn = QToolButton()
                btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
                if self._file_icon and os.path.isfile(self._file_icon):
                    btn.setIcon(QIcon(self._file_icon))
                btn.setIconSize(QPixmap(52, 52).size())
                btn.setText(str(file_item.get("title") or "未命名文稿"))
                btn.setCursor(Qt.PointingHandCursor)
                btn.setFixedSize(128, 128)
                btn.setAutoRaise(True)
                btn.setStyleSheet(
                    f"QToolButton {{ color:#cbd5e1; font-size:{FONT_XS}px; font-weight:700; border:none; padding:4px; }}"
                    "QToolButton:hover { background:rgba(51,65,85,0.45); border-radius:8px; }"
                )
                btn.clicked.connect(lambda _=False, nid=bid: self._open_file_from_structure(nid))
                btn.setContextMenuPolicy(Qt.CustomContextMenu)
                btn.customContextMenuRequested.connect(lambda pos, nid=bid: self._structure_file_menu(pos, nid, btn))
                r, c = divmod(idx, col_count)
                rl.addWidget(btn, r, c, Qt.AlignLeft | Qt.AlignTop)
                idx += 1
            self._structure_layout.addWidget(row)
        self._structure_layout.addStretch(1)

    def _structure_file_menu(self, pos, nid: str, btn: QToolButton) -> None:
        from app.apps.notebook import model as nbm

        node = nbm.find_node(self._roots, nid)
        if not node:
            return
        nt = str(node.get("node_type", ""))
        if nt == "root":
            return
        menu = QMenu(self)
        if nid not in nbm.PROTECTED_NODE_IDS:
            a_rename = menu.addAction("重命名")
            a_rename.triggered.connect(lambda: self._structure_rename(nid))
            a_del = menu.addAction("删除")
            a_del.triggered.connect(lambda: self._structure_delete(nid))
        if menu.actions():
            menu.exec_(btn.mapToGlobal(pos))

    def _structure_rename(self, nid: str) -> None:
        from app.apps.notebook import model as nbm

        node = nbm.find_node(self._roots, nid)
        if not node:
            return
        old_title = str(node.get("title", "未命名"))
        title, ok = QInputDialog.getText(self, "重命名", "新名称：", text=old_title)
        if not ok or not str(title).strip():
            return
        new_title = str(title).strip()[:80]
        node["title"] = new_title
        self._rebuild_structure_overview()
        self._rebuild_tree()
        self._save_ws()
        self._sync_editor_header_after_rename(nid, new_title)

    def _structure_delete(self, nid: str) -> None:
        from app.apps.notebook import model as nbm

        if nid in nbm.PROTECTED_NODE_IDS:
            QMessageBox.warning(self, "提示", "该节点不可删除。")
            return
        if QMessageBox.question(self, "确认", "确定删除该节点？") != QMessageBox.Yes:
            return
        if not nbm.delete_from(self._roots, nid):
            return
        self._rebuild_structure_overview()
        self._rebuild_tree()
        self._ws["selected_node_id"] = ""
        self._save_ws()
        self._refresh_top()

    def _collect_file_groups(self, nodes: List[Dict[str, Any]], parent_path: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for node in nodes:
            if not isinstance(node, dict):
                continue
            nt = str(node.get("node_type", ""))
            title = str(node.get("title", "未命名"))
            if nt not in ("folder", "root"):
                continue
            path = f"{parent_path} / {title}" if parent_path else title
            files: List[Dict[str, Any]] = []
            for ch in node.get("children") or []:
                if isinstance(ch, dict) and str(ch.get("node_type", "")) == "file":
                    files.append({"id": str(ch.get("id", "")), "title": str(ch.get("title", "未命名文稿"))})
            if files:
                out.append({"path": path, "files": files})
            out.extend(self._collect_file_groups(node.get("children") or [], path))
        return out

    def _open_file_from_structure(self, node_id: str) -> None:
        it = self._find_tree_item(node_id)
        if it is not None:
            self._tree.setCurrentItem(it)

    def _on_tree_item_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        if self._syncing:
            return
        nid = str(item.data(0, ROLE_NB_ID) or "")
        node = nbm.find_node(self._roots, nid)
        if not node:
            return
        if str(node.get("node_type", "")) == "file":
            self._open_file_node(node)

    def _on_file_editor_text_changed(self) -> None:
        if self._syncing:
            return
        if self._right_stack.currentIndex() != 2:
            return
        self._update_save_state_label()
        self._scratchpad_sync_timer.stop()
        self._scratchpad_sync_timer.start()

    def _mark_file_editor_baseline(self) -> None:
        self._file_editor.setProperty("nb_baseline_html", self._file_editor.export_html_for_storage())
        self._file_editor.document().setModified(False)
        self._update_save_state_label()

    def _is_file_editor_dirty(self) -> bool:
        base = str(self._file_editor.property("nb_baseline_html") or "")
        return self._file_editor.export_html_for_storage() != base

    def _update_save_state_label(self) -> None:
        if not hasattr(self, "_lbl_save_state"):
            return
        if self._right_stack.currentIndex() != 2:
            self._lbl_save_state.setText("")
            return
        if self._is_file_editor_dirty():
            self._lbl_save_state.setText("未保存")
            self._lbl_save_state.setStyleSheet(label_css(FONT_BODY, "#FCA5A5", weight=600))
        else:
            self._lbl_save_state.setText("未修改")
            self._lbl_save_state.setStyleSheet(label_css(FONT_SM, "#94a3b8"))

    def _nb_pull_format_from_cursor(self) -> None:
        if self._right_stack.currentIndex() != 2:
            return
        ps = self._file_editor.currentFont().pixelSize()
        if ps <= 0:
            ps = self._file_editor.font().pixelSize() or FONT_PAGE
        self._nb_font_spin_guard = True
        self._spin_nb_font.setValue(max(FONT_XS, min(FONT_PAGE, ps)))
        self._nb_font_spin_guard = False

    def _nb_on_font_spin_changed(self, _v: int) -> None:
        if self._nb_font_spin_guard or self._syncing:
            return
        cur = self._file_editor.textCursor()
        if not cur.hasSelection():
            return
        fmt = QTextCharFormat()
        fmt.setFontPixelSize(self._spin_nb_font.value())
        cur.mergeCharFormat(fmt)
        self._file_editor.mergeCurrentCharFormat(fmt)

    def _nb_apply_text_color(self) -> None:
        cur = self._file_editor.textCursor()
        base = cur.charFormat().foreground().color()
        if not base.isValid():
            base = QColor("#e2e8f0")
        c = QColorDialog.getColor(base, self, "选择文字颜色")
        if not c.isValid():
            return
        fmt = QTextCharFormat()
        fmt.setForeground(c)
        cur.mergeCharFormat(fmt)
        self._file_editor.mergeCurrentCharFormat(fmt)

    def _nb_apply_font_size(self) -> None:
        cur = self._file_editor.textCursor()
        fmt = QTextCharFormat()
        fmt.setFontPixelSize(self._spin_nb_font.value())
        cur.mergeCharFormat(fmt)
        self._file_editor.mergeCurrentCharFormat(fmt)

    def _toggle_paste_mode(self, checked: bool) -> None:
        self._file_editor.setProperty("preserve_rich_paste", bool(checked))
        self._btn_paste_mode.setText("粘贴保留格式" if checked else "粘贴纯文本")

    def _sync_nb_tree_mode_button(self, _on: Optional[bool] = None) -> None:
        if not hasattr(self, "_btn_tree_mode"):
            return
        self._btn_tree_mode.blockSignals(True)
        self._btn_tree_mode.setChecked(self._file_editor.is_tree_mode_enabled())
        self._btn_tree_mode.blockSignals(False)

    def _nb_on_tree_mode_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        if checked:
            self._file_editor.apply_tree_format_to_selection()
            self._file_editor.set_tree_mode(True)
        else:
            self._file_editor.set_tree_mode(False)

    def _stash_editor_to_memory(self) -> None:
        """切换页面前把编辑器内容写入内存节点（防丢失）。"""
        if bool(self._file_editor.property("editing_scratchpad")):
            return
        nid = str(self._file_editor.property("nb_file_node_id") or "")
        if not nid:
            return
        html = self._file_editor.export_html_for_storage()
        self._editor_drafts[nid] = html
        node = nbm.find_node(self._roots, nid)
        if node is not None:
            node["content"] = html

    def _on_tree_changed(self, current: QTreeWidgetItem, _prev: QTreeWidgetItem) -> None:
        if self._syncing or not current:
            return
        nid = str(current.data(0, ROLE_NB_ID) or "")
        self._ws["selected_node_id"] = nid
        node = nbm.find_node(self._roots, nid)
        if not node:
            return
        nt = str(node.get("node_type", ""))
        if nt == "file":
            self._stash_editor_to_memory()
            self._open_file_node(node)
            return
        if self._right_stack.currentIndex() == 2:
            self._stash_editor_to_memory()
        self._exit_file_view(silent=True)
        if nt == "memo":
            self._ws["current_folder_id"] = NB_ROOT_MEMO
        elif nid == NB_ROOT_MEMO:
            self._ws["current_folder_id"] = NB_ROOT_MEMO
        elif nid == NB_KNOWLEDGE:
            self._ws["current_folder_id"] = NB_KNOWLEDGE
        elif nt in ("folder", "root"):
            self._ws["current_folder_id"] = nid
        self._refresh_top()
        self._save_ws()
        self._emit_document_focus_changed()

    def hideEvent(self, event) -> None:  # type: ignore[override]
        if self._right_stack.currentIndex() == 2:
            self._stash_editor_to_memory()
        super().hideEvent(event)

    def _open_file_node(self, node: Dict[str, Any]) -> None:
        nid = str(node.get("id", ""))
        pid = nbm.parent_id_of(self._roots, nid)
        if pid:
            self._ws["current_folder_id"] = pid
        self._right_stack.setCurrentIndex(2)
        self._file_header.setText(str(node.get("title", "未命名")))
        self._file_editor.setProperty("editing_scratchpad", False)
        nid = str(node.get("id", ""))
        raw = str(self._editor_drafts.get(nid) or node.get("content", "") or "")
        self._file_editor.blockSignals(True)
        if raw.strip() and ("<" in raw and ">" in raw):
            self._file_editor.load_html_from_storage(raw)
        else:
            self._file_editor.setPlainText(raw)
        self._file_editor.blockSignals(False)
        self._file_editor.setProperty("nb_file_node_id", str(node.get("id", "")))
        self._btn_open_small.setVisible(True)
        self._lbl_save_hint.setText("")
        self._mark_file_editor_baseline()
        self._nb_pull_format_from_cursor()
        self._emit_document_focus_changed()

    def open_folder(self, folder_id: str) -> None:
        """打开指定文件夹。英语学习的「英语文档」入口走这里，和文档应用是同一棵树。"""
        if nbm.find_node(self._roots, folder_id) is None:
            return
        if self._right_stack.currentIndex() == 2:
            self._stash_editor_to_memory()
        self._exit_file_view(silent=True)
        self._ws["current_folder_id"] = folder_id
        self._ws["selected_node_id"] = folder_id
        self._syncing = True
        item = self._find_tree_item(folder_id)
        if item is not None:
            self._tree.setCurrentItem(item)
        self._syncing = False
        self._refresh_top()
        self._save_ws()
        self._emit_document_focus_changed()

    def scope_folder_id(self) -> str:
        """当前 Agent 作用域文件夹（选中文件时为其父文件夹）。"""
        # 浏览模式：以 current_folder_id 为准，避免树选中项与浏览区不一致导致分区错判
        if self._right_stack.currentIndex() != 2:
            cf = str(self._ws.get("current_folder_id") or "")
            if cf:
                return cf
        sel = str(self._ws.get("selected_node_id") or "")
        node = nbm.find_node(self._roots, sel) if sel else None
        if node:
            nt = str(node.get("node_type", ""))
            if nt == "file":
                pid = nbm.parent_id_of(self._roots, sel)
                return pid or str(self._ws.get("current_folder_id") or NB_WENGao)
            if nt == "memo":
                return NB_ROOT_MEMO
            if nt in ("folder", "root"):
                return sel
        cf = str(self._ws.get("current_folder_id") or "")
        return cf or NB_WENGao

    def agent_chat_key(self) -> str:
        """Agent 会话键：打开文稿时为 nb:*，否则为 folder:*。"""
        doc = self.document_chat_key()
        if doc:
            return doc
        fid = self.scope_folder_id()
        return f"folder:{fid}" if fid else ""

    def document_chat_key(self) -> str:
        """当前文稿在 Agent 会话中的唯一键（空表示无打开文稿）。"""
        if self._right_stack.currentIndex() != 2:
            return ""
        if bool(self._file_editor.property("editing_scratchpad")):
            lk = str(self._file_editor.property("scratch_link_key") or "").strip()
            if lk:
                return lk
            tid = str(self._file_editor.property("scratch_tab_id") or "").strip()
            return f"scratch:{tid}" if tid else ""
        nid = str(self._file_editor.property("nb_file_node_id") or "").strip()
        return f"nb:{nid}" if nid else ""

    def document_context_for_agent(self) -> Dict[str, str]:
        """供写作 Agent 读取的当前文档摘要。"""
        key = self.document_chat_key()
        if not key:
            return {}
        title = str(self._file_header.text() or "").strip() or "未命名"
        html = self._file_editor.export_html_for_storage()
        plain = editor_plain_text(self._file_editor)
        if len(plain) > 4000:
            plain = plain[:3999] + "…"
        return {"chat_key": key, "title": title, "plain_text": plain, "html": html}

    def agent_context_for_agent(self) -> Dict[str, Any]:
        """文件夹级 Agent 上下文（含作用域树快照与可选当前文稿）。"""
        import json

        scope_id = self.scope_folder_id()
        scope_node = nbm.find_node(self._roots, scope_id)
        if nbm.is_under_knowledge(self._roots, scope_id):
            partition = "knowledge"
        elif nbm.is_under_memo(self._roots, scope_id):
            partition = "memo"
        elif nbm.is_under_english(self._roots, scope_id):
            partition = "english"
        else:
            partition = "wengao"
        ctx: Dict[str, Any] = {
            "chat_key": self.agent_chat_key(),
            "scope_folder_id": scope_id,
            "scope_folder_title": str(scope_node.get("title", "")) if scope_node else "",
            "notebook_partition": partition,
            "workspace_roots": deepcopy(self._roots),
        }
        if scope_node:
            tree = nbm.summarize_tree(scope_node, max_depth=2)
            ctx["scope_tree_json"] = json.dumps(tree, ensure_ascii=False)
        doc = self.document_context_for_agent()
        if doc:
            ctx.update(doc)
        return ctx

    def propose_document_edit(self, action: Dict[str, Any]) -> None:
        if not isinstance(action, dict) or action.get("action") != "propose_edit":
            return
        if self._right_stack.currentIndex() != 2:
            return
        key = str(action.get("chat_key") or "").strip()
        if key and key != self.document_chat_key():
            return
        self._inline_diff.show_proposal(self._file_editor, action)

    def _on_document_diff_accepted(self, action: object) -> None:
        if not isinstance(action, dict):
            return
        self._file_editor.document().setModified(True)
        self._on_file_editor_text_changed()

    def apply_workspace_actions(self, actions: List[Dict[str, Any]]) -> None:
        """应用 Agent 返回的工作区变更（建文件夹/文档、改写、重命名、删除）。"""
        if not actions:
            return
        changed = False
        last_created_file = ""
        for act in actions:
            if not isinstance(act, dict) or not act.get("ok"):
                continue
            kind = str(act.get("action", "") or "")
            if kind == "create_folder":
                parent_id = str(act.get("parent_id", "") or "")
                folder_id = str(act.get("folder_id", "") or "")
                title = str(act.get("title", "") or "未命名")
                if parent_id and folder_id:
                    node = {"id": folder_id, "title": title, "node_type": "folder", "children": []}
                    if nbm.insert_folder_under(self._roots, parent_id, node):
                        changed = True
            elif kind == "create_document":
                parent_id = str(act.get("parent_id", "") or "")
                file_id = str(act.get("file_id", "") or "")
                title = str(act.get("title", "") or "未命名")
                content = str(act.get("content", "") or "")
                if parent_id and file_id:
                    node = {"id": file_id, "title": title, "node_type": "file", "content": content, "children": []}
                    if nbm.insert_file_under_folder(self._roots, parent_id, node):
                        changed = True
                        last_created_file = file_id
            elif kind == "write_document":
                node_id = str(act.get("node_id", "") or "")
                content = str(act.get("content", "") or "")
                node = nbm.find_node(self._roots, node_id)
                if node is not None and str(node.get("node_type", "")) == "file":
                    node["content"] = content
                    self._editor_drafts.pop(node_id, None)
                    nid = str(self._file_editor.property("nb_file_node_id") or "")
                    if nid == node_id and self._right_stack.currentIndex() == 2:
                        self._open_file_node(node)
                    changed = True
            elif kind == "rename_node":
                node_id = str(act.get("node_id", "") or "")
                title = str(act.get("title", "") or "")
                node = nbm.find_node(self._roots, node_id)
                if node is not None:
                    node["title"] = title
                    if self._right_stack.currentIndex() == 2:
                        nid = str(self._file_editor.property("nb_file_node_id") or "")
                        if nid == node_id:
                            self._file_header.setText(title)
                    changed = True
            elif kind == "delete_node":
                node_id = str(act.get("node_id", "") or "")
                if nbm.delete_from(self._roots, node_id):
                    self._editor_drafts.pop(node_id, None)
                    if str(self._file_editor.property("nb_file_node_id") or "") == node_id:
                        self._exit_file_view(silent=True)
                    changed = True
        if not changed:
            return
        self._rebuild_tree()
        self._refresh_top()
        self._save_ws()
        if last_created_file:
            it = self._find_tree_item(last_created_file)
            if it is not None:
                self._syncing = True
                try:
                    self._tree.setCurrentItem(it)
                finally:
                    self._syncing = False

    def reload_workspace_from_storage(self) -> None:
        """从磁盘重载工作区（后端 Agent 写盘后同步 UI）。"""
        self._reload_workspace_tree()

    def agent_refresh(self) -> None:
        """Agent refresh_apps 回调：从磁盘刷新树与浏览区。"""
        self.reload_workspace_from_storage()

    def _emit_document_focus_changed(self) -> None:
        self.documentFocusChanged.emit()

    def _exit_file_view(self, silent: bool = False) -> None:
        self._right_stack.setCurrentIndex(0)
        if not silent:
            self._refresh_top()
        self._emit_document_focus_changed()

    def _save_current_file_node(self, *, silent: bool = False) -> None:
        if bool(self._file_editor.property("editing_scratchpad")):
            self._flush_scratchpad_from_editor(silent=True)
            if not silent:
                self._mark_file_editor_baseline()
                self._play_save_feedback()
                self._push_to_scratchpad_after_save()
            return
        nid = str(self._file_editor.property("nb_file_node_id") or "")
        node = nbm.find_node(self._roots, nid)
        if not node:
            return
        node["content"] = self._file_editor.export_html_for_storage()
        self._save_ws()
        if not silent:
            self._mark_file_editor_baseline()
            self._play_save_feedback()
            self._push_to_scratchpad_after_save()

    def _play_save_feedback(self) -> None:
        self._lbl_save_hint.setText("已保存")
        self._save_feedback_timer.start(1400)

    def _clear_save_hint(self) -> None:
        self._lbl_save_hint.setText("")

    def _load_scratchpad_data(self) -> Dict[str, Any]:
        data = self._storage.load_scratchpad()
        tabs = data.get("tabs")
        if not isinstance(tabs, list) or not tabs:
            tabs = [{"id": "scratch_default", "title": "草稿纸", "content": ""}]
            data["tabs"] = tabs
        return data

    def _active_scratch_tab(self, data: Dict[str, Any]) -> Dict[str, Any]:
        tabs = data.get("tabs") or []
        active = str(data.get("active_tab") or "")
        if active:
            for t in tabs:
                if isinstance(t, dict) and str(t.get("id") or "") == active:
                    return t
        for t in tabs:
            if isinstance(t, dict):
                return t
        return {"id": "scratch_default", "title": "草稿纸", "content": ""}

    def _open_scratchpad_in_main(self) -> None:
        data = self._load_scratchpad_data()
        tab = self._active_scratch_tab(data)
        self._right_stack.setCurrentIndex(2)
        self._file_header.setText(str(tab.get("title") or "草稿纸"))
        self._file_editor.blockSignals(True)
        raw = str(tab.get("content", "") or "")
        if raw.strip() and ("<" in raw and ">" in raw):
            self._file_editor.load_html_from_storage(raw)
        else:
            self._file_editor.setPlainText(raw)
        self._file_editor.blockSignals(False)
        self._file_editor.setProperty("editing_scratchpad", True)
        tid = str(tab.get("id") or "")
        self._file_editor.setProperty("scratch_tab_id", tid)
        lk = str(tab.get("link_key") or "").strip()
        self._file_editor.setProperty("scratch_link_key", lk or f"scratch:{tid}")
        self._file_editor.setProperty("nb_file_node_id", "")
        self._btn_open_small.setVisible(True)
        self._lbl_save_hint.setText("")
        self._mark_file_editor_baseline()
        self._nb_pull_format_from_cursor()
        self._emit_document_focus_changed()

    def _flush_scratchpad_from_editor(self, silent: bool = True) -> None:
        """把主区草稿纸编辑内容写回 scratchpad.json（与小窗、磁盘一致）。"""
        if not bool(self._file_editor.property("editing_scratchpad")):
            return
        data = self._load_scratchpad_data()
        tabs = data.get("tabs") or []
        tab_id = str(self._file_editor.property("scratch_tab_id") or "")
        lk = str(self._file_editor.property("scratch_link_key") or "").strip() or f"scratch:{tab_id}"
        html = self._file_editor.export_html_for_storage()
        found = False
        for t in tabs:
            if not isinstance(t, dict):
                continue
            if str(t.get("id") or "") == tab_id:
                t["content"] = html
                t["title"] = str(self._file_header.text() or t.get("title") or "草稿纸")[:32]
                t["link_key"] = lk
                found = True
                break
        if not found:
            tabs.append(
                {
                    "id": tab_id or "scratch_default",
                    "title": str(self._file_header.text() or "草稿纸")[:32],
                    "content": html,
                    "link_key": lk,
                }
            )
        data["active_tab"] = tab_id or str(data.get("active_tab") or "")
        data["tabs"] = tabs
        self._storage.save_scratchpad(data)
        _ = silent

    def _open_current_file_in_small_window(self) -> None:
        if self._right_stack.currentIndex() == 2:
            self._stash_editor_to_memory()
        if bool(self._file_editor.property("editing_scratchpad")):
            tab_id = str(self._file_editor.property("scratch_tab_id") or "scratch_default")
            link_key = str(self._file_editor.property("scratch_link_key") or "") or f"scratch:{tab_id}"
            title = str(self._file_header.text() or "草稿纸")
            html = self._file_editor.export_html_for_storage()
            w = show_scratchpad(self._storage, self)
            w.open_linked_tab(link_key=link_key, title=title, initial_html=html)
            return
        nid = str(self._file_editor.property("nb_file_node_id") or "")
        if not nid:
            return
        title = str(self._file_header.text() or "未命名文稿")
        html = self._file_editor.export_html_for_storage()
        open_notebook_file_tab(self._storage, self, nid, title, html)

    def _open_scratchpad_small(self) -> None:
        if self._right_stack.currentIndex() == 2:
            self._stash_editor_to_memory()
        # 主区草稿纸用内存 HTML 同步到小窗，避免 flush 把磁盘里已关闭的页签写回来
        if bool(self._file_editor.property("editing_scratchpad")) and self._right_stack.currentIndex() == 2:
            tab_id = str(self._file_editor.property("scratch_tab_id") or "")
            link_key = str(self._file_editor.property("scratch_link_key") or "").strip() or f"scratch:{tab_id}"
            title = str(self._file_header.text() or "草稿纸")
            html = self._file_editor.export_html_for_storage()
            w = show_scratchpad(self._storage, self)
            w.open_linked_tab(link_key=link_key, title=title, initial_html=html)
            return
        data = self._load_scratchpad_data()
        tab = self._active_scratch_tab(data)
        tab_id = str(tab.get("id") or "scratch_default")
        link_key = str(tab.get("link_key") or "").strip() or f"scratch:{tab_id}"
        title = str(tab.get("title") or "草稿纸")
        html = str(tab.get("content") or "")
        w = show_scratchpad(self._storage, self)
        w.open_linked_tab(link_key=link_key, title=title, initial_html=html)

    def _bind_scratchpad_events(self) -> None:
        try:
            w = ensure_scratchpad(self._storage, self)
            w._attach_notebook_sync(self)
        except Exception:
            pass

    def _push_to_scratchpad_after_save(self) -> None:
        """主应用 Ctrl+S 后，把小窗对应页签内容立刻更新为当前编辑器内容。"""
        if self._right_stack.currentIndex() != 2:
            return
        try:
            from app.apps.scratchpad.scratchpad_window import ensure_scratchpad

            w = ensure_scratchpad(self._storage, self)
            w._attach_notebook_sync(self)
            html = self._file_editor.export_html_for_storage()
            title = str(self._file_header.text() or "")
            if bool(self._file_editor.property("editing_scratchpad")):
                tid = str(self._file_editor.property("scratch_tab_id") or "")
                lk = str(self._file_editor.property("scratch_link_key") or "").strip() or f"scratch:{tid}"
                w.sync_tab_from_external(link_key=lk, html=html, title=title)
                return
            nid = str(self._file_editor.property("nb_file_node_id") or "")
            if nid:
                w.sync_tab_from_external(
                    notebook_file_id=nid,
                    link_key=f"nb:{nid}",
                    html=html,
                    title=title,
                )
        except Exception:
            pass

    def _apply_editor_html(self, html: str, title: str = "") -> None:
        raw = str(html or "")
        self._syncing = True
        try:
            self._file_editor.blockSignals(True)
            if raw.strip() and ("<" in raw and ">" in raw):
                self._file_editor.load_html_from_storage(raw)
            else:
                self._file_editor.setPlainText(raw)
            self._file_editor.blockSignals(False)
            if title.strip():
                self._file_header.setText(title.strip())
            self._mark_file_editor_baseline()
        finally:
            self._syncing = False

    def apply_scratchpad_content(
        self,
        file_id: str,
        html: str,
        *,
        title: str = "",
        rename: bool = False,
    ) -> bool:
        """小窗写入关联文稿正文：只改内存树并落盘，不整树 reload。"""
        fid = str(file_id or "").strip()
        if not fid:
            return False
        node = nbm.find_node(self._roots, fid)
        if not node or str(node.get("node_type")) != "file":
            return False
        node["content"] = str(html or "")
        if rename and str(title or "").strip():
            node["title"] = str(title).strip()[:80]
            self._rebuild_tree()
            self._syncing = True
            try:
                it = self._find_tree_item(fid)
                if it:
                    self._tree.setCurrentItem(it)
                    self._ws["selected_node_id"] = fid
            finally:
                self._syncing = False
        self._editor_drafts.pop(fid, None)
        self.flush_workspace_now()
        if self._right_stack.currentIndex() == 2:
            cur = str(self._file_editor.property("nb_file_node_id") or "")
            if cur == fid and not bool(self._file_editor.property("editing_scratchpad")):
                shown = str(node.get("title") or title or "未命名")
                self._apply_editor_html(str(html or ""), shown)
        return True

    def apply_scratchpad_save_as(
        self,
        target_id: str,
        title: str,
        html: str,
        *,
        existing_file_id: str = "",
    ) -> str:
        """小窗「另存为」：在主窗口内存树上插入/更新，避免小窗从磁盘 RMW 覆盖未落盘节点。"""
        tid = str(target_id or "").strip()
        name = str(title or "").strip()[:80] or "未命名文稿"
        body = str(html or "")
        exist = str(existing_file_id or "").strip()
        if exist:
            node = nbm.find_node(self._roots, exist)
            if node and str(node.get("node_type")) == "file":
                node["content"] = body
                node["title"] = name
                self._editor_drafts.pop(exist, None)
                self._rebuild_tree()
                self._syncing = True
                try:
                    it = self._find_tree_item(exist)
                    if it:
                        self._tree.setCurrentItem(it)
                        self._ws["selected_node_id"] = exist
                finally:
                    self._syncing = False
                self.flush_workspace_now()
                if self._right_stack.currentIndex() == 2:
                    cur = str(self._file_editor.property("nb_file_node_id") or "")
                    if cur == exist:
                        self._apply_editor_html(body, name)
                return exist
        file_id = nbm.new_file_id()
        file_node: Dict[str, Any] = {
            "id": file_id,
            "title": name,
            "node_type": "file",
            "content": body,
            "children": [],
        }
        if not nbm.insert_file_under_target(self._roots, tid, file_node):
            return ""
        self._rebuild_tree()
        self._syncing = True
        try:
            it = self._find_tree_item(file_id)
            if it:
                self._tree.setCurrentItem(it)
                self._ws["selected_node_id"] = file_id
        finally:
            self._syncing = False
        self.flush_workspace_now()
        return file_id

    def _on_scratchpad_document_pushed(
        self,
        file_id: str,
        link_key: str,
        title: str,
        html: str,
    ) -> None:
        """小窗保存后，主区对应文稿/草稿纸立刻更新（不依赖读盘）。"""
        # 不停止 _ws_save_timer——改名/拖动的待保存不能被取消
        fid = str(file_id or "").strip()
        lk = str(link_key or "").strip()
        # 关联文稿：无论主区是否正在看该文件，都要把正文写回内存树，
        # 否则小窗停写 workspace 后内容会丢。
        if fid:
            node = nbm.find_node(self._roots, fid)
            if node is not None and str(node.get("node_type")) == "file":
                node["content"] = str(html or "")
                self._editor_drafts.pop(fid, None)
                self._save_ws()
        if self._right_stack.currentIndex() != 2:
            return
        if bool(self._file_editor.property("editing_scratchpad")):
            main_lk = str(self._file_editor.property("scratch_link_key") or "").strip()
            main_tid = str(self._file_editor.property("scratch_tab_id") or "")
            scratch_suffix = lk.split(":", 1)[1] if lk.startswith("scratch:") and ":" in lk else ""
            if lk and (main_lk == lk or (scratch_suffix and main_tid == scratch_suffix)):
                self._apply_editor_html(html, title)
            return
        nid = str(self._file_editor.property("nb_file_node_id") or "")
        if not nid:
            return
        if not fid or fid != nid:
            return
        node = nbm.find_node(self._roots, nid)
        shown = str((node or {}).get("title") or title or "未命名")
        self._apply_editor_html(html, shown)

    def _reload_workspace_tree(self, saved_file_id: str = "") -> None:
        """结构变更后刷新左侧树。正文由 documentPushed / apply_* 直推，此处不跳转选中。"""
        _ = saved_file_id
        # 记住当前 UI 选中，避免磁盘上的旧 selected_node_id 抢走焦点
        keep_sel = ""
        cur_it = self._tree.currentItem()
        if cur_it is not None:
            keep_sel = str(cur_it.data(0, ROLE_NB_ID) or "")
        if not keep_sel:
            keep_sel = str(self._file_editor.property("nb_file_node_id") or "").strip()
        if not keep_sel:
            keep_sel = str(self._ws.get("selected_node_id") or "")
        # 内存树是权威源：先把待写改动刷盘，再只重建 UI，不从磁盘整树替换
        # （小窗曾会用过期磁盘树覆盖，导致刚建节点消失并跳转到固定文稿）
        if self._ws_save_timer.isActive():
            self._ws_save_timer.stop()
            self._storage.save_notebook_workspace(deepcopy(self._ws))
        if self._ws_save_thread is not None and self._ws_save_thread.isRunning():
            self._ws_save_thread.wait(5000)
        self._syncing = True
        try:
            self._rebuild_tree()
            if keep_sel:
                it = self._find_tree_item(keep_sel)
                if it:
                    self._tree.setCurrentItem(it)
                    self._ws["selected_node_id"] = keep_sel
        finally:
            self._syncing = False
        self._refresh_top()

    def _reload_from_disk_and_refresh(self, saved_file_id: str = "") -> None:
        """兼容旧槽：刷新树 + 必要时从磁盘重载当前编辑器。"""
        fid = str(saved_file_id or "").strip()
        self._reload_workspace_tree(fid)
        if self._right_stack.currentIndex() != 2:
            return
        if bool(self._file_editor.property("editing_scratchpad")):
            if not fid:
                self._open_scratchpad_in_main()
            return
        nid = str(self._file_editor.property("nb_file_node_id") or "")
        if not nid:
            return
        if not fid or fid != nid:
            return
        self._editor_drafts.pop(nid, None)
        node = nbm.find_node(self._roots, nid)
        if node is not None:
            self._syncing = True
            try:
                self._open_file_node(node)
            finally:
                self._syncing = False

    def _refresh_top(self) -> None:
        if self._right_stack.currentIndex() != 0:
            return
        while self._browse_layout.count():
            w = self._browse_layout.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        cf = str(self._ws.get("current_folder_id") or NB_WENGao)
        sel = str(self._ws.get("selected_node_id") or "")

        if cf == NB_WENGao:
            self._build_dashboard(sel)
        elif cf == NB_KNOWLEDGE:
            folder = nbm.find_node(self._roots, NB_KNOWLEDGE)
            self._append_section_title("知识库")
            if folder:
                self._append_folder_grid(folder.get("children") or [], sel, False)
        else:
            folder = nbm.find_node(self._roots, cf)
            title = folder.get("title", "") if folder else ""
            self._append_section_title(f"「{title}」")
            if folder:
                self._append_folder_grid(folder.get("children") or [], sel, cf == NB_ROOT_MEMO)

        self._browse_inner.adjustSize()

    def _append_section_title(self, text: str) -> None:
        lab = QLabel(text)
        lab.setStyleSheet(label_css(FONT_LG, "#f8fafc", weight=700, extra="padding:8px 4px 12px 4px;"))
        self._browse_layout.addWidget(lab)

    def _build_dashboard(self, selected_id: str) -> None:
        """首页：虚拟合并「文稿」「备忘录」两个根下的一级条目，不分区标题。"""
        merged: List[Dict[str, Any]] = []
        wg = nbm.find_node(self._roots, NB_WENGao)
        for ch in (wg.get("children") if wg else []) or []:
            if isinstance(ch, dict):
                merged.append(ch)
        memo_root = nbm.find_node(self._roots, NB_ROOT_MEMO)
        for m in (memo_root.get("children") if memo_root else []) or []:
            if isinstance(m, dict) and str(m.get("node_type")) == "memo":
                merged.append(m)
        self._append_node_grid(merged, selected_id)
        self._browse_layout.addStretch(1)

    def _append_folder_grid(self, children: List[Dict[str, Any]], selected_id: str, memo_only: bool) -> None:
        if memo_only:
            for m in children:
                if isinstance(m, dict) and str(m.get("node_type")) == "memo":
                    self._browse_layout.addWidget(self._memo_row(m, selected_id))
            self._browse_layout.addStretch(1)
            return
        row: List[Dict[str, Any]] = []
        for ch in children:
            if not isinstance(ch, dict):
                continue
            if str(ch.get("node_type", "")) == "memo":
                continue
            row.append(ch)
        self._append_node_grid(row, selected_id)
        self._browse_layout.addStretch(1)

    def _append_node_grid(self, children: List[Dict[str, Any]], selected_id: str) -> None:
        """图标从左到右紧挨排列，单元格内 padding 10px。"""
        items = nbm._sort_nodes_by_title([c for c in children if isinstance(c, dict)])  # noqa: SLF001
        if not items:
            return
        grid_wrap = QWidget()
        grid_wrap.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        grid = QGridLayout(grid_wrap)
        grid.setContentsMargins(10, 10, 10, 10)
        grid.setHorizontalSpacing(0)
        grid.setVerticalSpacing(0)
        grid.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        tile_outer = 108
        avail = max(tile_outer, self._browse_scroll.viewport().width() - 20)
        cols = max(1, avail // tile_outer)
        idx = 0
        for ch in items:
            tile = self._make_tile(ch, selected_id)
            r, c = divmod(idx, cols)
            grid.addWidget(tile, r, c, Qt.AlignTop | Qt.AlignLeft)
            idx += 1
        self._browse_layout.addWidget(grid_wrap, 0, Qt.AlignLeft | Qt.AlignTop)

    def _pixmap_for_node(self, node: Dict[str, Any]) -> QPixmap:
        nt = str(node.get("node_type", ""))
        path = self._dir_icon if nt == "folder" else self._file_icon
        if path and os.path.isfile(path):
            pm = QPixmap(path)
            if not pm.isNull():
                return pm.scaled(56, 56, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pm = QPixmap(56, 56)
        pm.fill(QColor("#334155"))
        return pm

    def _make_tile(self, node: Dict[str, Any], selected_id: str) -> QFrame:
        nid = str(node.get("id", ""))
        is_sel = nid == selected_id

        def _go() -> None:
            self._on_tile_clicked(nid)

        fr = _TileFrame(_go, nid, self)
        fr.setObjectName("nbTile")
        # 无边框：仅图标 + 下方居中标题；选中时轻微底色区分
        bg = "rgba(30,41,59,0.55)" if is_sel else "transparent"
        fr.setStyleSheet(f"#nbTile {{ background: {bg}; border: none; border-radius: 8px; padding: 10px; margin: 0; }}")
        fr.setCursor(Qt.PointingHandCursor)
        fr.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        tile_w = 96
        fr.setFixedSize(tile_w, tile_w + 56)
        v = QVBoxLayout(fr)
        v.setContentsMargins(2, 2, 2, 2)
        v.setSpacing(8)
        v.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        pm = self._pixmap_for_node(node)
        ic = QLabel()
        ic.setPixmap(pm)
        ic.setAlignment(Qt.AlignCenter)
        v.addWidget(ic, 0, Qt.AlignHCenter)
        cap = QLabel(str(node.get("title", "未命名")))
        cap.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        cap.setWordWrap(True)
        cap.setStyleSheet(label_css(FONT_XS, "#cbd5e1", weight=700))
        cap.setFixedWidth(tile_w - 8)
        cap.setMinimumHeight(64)
        v.addWidget(cap, 0, Qt.AlignHCenter)
        return fr

    def _on_tile_clicked(self, nid: str) -> None:
        node = nbm.find_node(self._roots, nid)
        if not node:
            return
        nt = str(node.get("node_type", ""))
        self._ws["selected_node_id"] = nid
        if nt == "memo":
            self._ws["current_folder_id"] = NB_ROOT_MEMO
            self._exit_file_view(silent=True)
            self._syncing = True
            it = self._find_tree_item(nid)
            if it:
                self._tree.setCurrentItem(it)
            self._syncing = False
            self._refresh_top()
            self._save_ws()
            self._emit_document_focus_changed()
            return
        if nt == "file":
            self._syncing = True
            it = self._find_tree_item(nid)
            if it:
                self._tree.setCurrentItem(it)
            self._syncing = False
            self._open_file_node(node)
            return
        if nt == "folder":
            self._ws["current_folder_id"] = nid
            self._exit_file_view(silent=True)
            self._syncing = True
            it = self._find_tree_item(nid)
            if it:
                self._tree.setCurrentItem(it)
            self._syncing = False
            self._refresh_top()
        self._save_ws()
        self._emit_document_focus_changed()

    def _memo_row(self, node: Dict[str, Any], selected_id: str) -> QWidget:
        nid = str(node.get("id", ""))
        is_sel = nid == selected_id

        def _click() -> None:
            self._ws["selected_node_id"] = nid
            self._ws["current_folder_id"] = NB_ROOT_MEMO
            self._syncing = True
            it = self._find_tree_item(nid)
            if it:
                self._tree.setCurrentItem(it)
            self._syncing = False
            self._refresh_top()
            self._save_ws()
            self._emit_document_focus_changed()

        row = _MemoStrip(_click)
        row.setStyleSheet(
            "QFrame { background: %s; border: 1px solid %s; border-radius: 10px; }"
            % ("#1e293b" if is_sel else "#111827", "#64748b" if is_sel else "#334155")
        )
        row.setFixedHeight(76)
        lay = QHBoxLayout(row)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(12)
        ck = QCheckBox()
        ck.setEnabled(False)
        ck.setFixedWidth(22)
        lay.addWidget(ck, 0, Qt.AlignVCenter)
        title = QLabel(str(node.get("title", "未命名")))
        title.setStyleSheet(label_css(FONT_SM, "#f8fafc", weight=700))
        lay.addWidget(title, 1, Qt.AlignVCenter)
        tm = QLabel(str(node.get("execute_time", "") or "备忘录"))
        tm.setFixedWidth(200)
        tm.setStyleSheet(label_css(FONT_SM, "#94a3b8"))
        lay.addWidget(tm, 0, Qt.AlignVCenter)
        pct = 35
        pt = QLabel(f"{pct}%")
        pt.setFixedWidth(48)
        pt.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        pt.setStyleSheet(label_css(FONT_SM, "#cbd5e1", weight=700))
        lay.addWidget(pt, 0, Qt.AlignVCenter)
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(pct)
        bar.setTextVisible(False)
        bar.setFixedSize(120, 10)
        bar.setStyleSheet(
            "QProgressBar { background:#1e293b; border:none; border-radius:5px; }"
            "QProgressBar::chunk { background:#38bdf8; border-radius:5px; }"
        )
        br = QHBoxLayout()
        br.addStretch(1)
        br.addWidget(bar)
        pc = QVBoxLayout()
        pc.setSpacing(6)
        pc.addWidget(pt)
        pc.addLayout(br)
        pw = QWidget()
        pw.setLayout(pc)
        pw.setFixedWidth(140)
        lay.addWidget(pw, 0, Qt.AlignVCenter)
        return row

    def _tree_menu(self, pos) -> None:
        # 如果是从 contextMenuEvent 调用，使用保存的位置
        if hasattr(self._tree, '_right_click_pos') and self._tree._right_click_pos is not None:
            pos = self._tree._right_click_pos
        it = self._tree.itemAt(pos)
        if not it:
            return
        nid = str(it.data(0, ROLE_NB_ID) or "")
        node = nbm.find_node(self._roots, nid)
        menu = QMenu(self)
        if node and str(node.get("node_type")) in ("folder", "root"):
            if (
                nbm.is_under_wengao(self._roots, nid)
                or nbm.is_under_knowledge(self._roots, nid)
                or nbm.is_under_english(self._roots, nid)
            ):
                a_f = menu.addAction("新建文件夹")
                a_d = menu.addAction("新建文稿")
                a_f.triggered.connect(lambda: self._new_child(nid, "folder"))
                a_d.triggered.connect(lambda: self._new_child(nid, "file"))
            if nid == NB_ROOT_MEMO or nbm.is_under_memo(self._roots, nid):
                a_m = menu.addAction("新建备忘录")
                a_m.triggered.connect(lambda: self._new_child(NB_ROOT_MEMO, "memo"))
        if nid not in nbm.PROTECTED_NODE_IDS:
            a_rename = menu.addAction("重命名")
            a_rename.triggered.connect(lambda: self._tree_rename(nid))
            a_del = menu.addAction("删除节点")
            a_del.triggered.connect(lambda: self._try_delete(nid))
        if menu.actions():
            menu.exec_(self._tree.mapToGlobal(pos))

    def _tree_rename(self, nid: str) -> None:
        node = nbm.find_node(self._roots, nid)
        if not node:
            return
        old_title = str(node.get("title", "未命名"))
        title, ok = QInputDialog.getText(self, "重命名", "新名称：", text=old_title)
        if not ok or not str(title).strip():
            return
        new_title = str(title).strip()[:80]
        node["title"] = new_title
        self._rebuild_tree()
        self._save_ws()
        self._refresh_top()
        self._sync_editor_header_after_rename(nid, new_title)

    def _begin_header_title_edit(self) -> None:
        if self._right_stack.currentIndex() != 2:
            return
        from app.common.typography import FONT_PAGE
        from app.common.widgets.inline_title import begin_inline_title_edit

        begin_inline_title_edit(
            self._file_header,
            self._commit_header_title,
            font_px=FONT_PAGE,
            max_len=80,
        )

    def _commit_header_title(self, title: str) -> None:
        """改标题不要求正文已经保存。未落盘的文稿和草稿纸都可以先命名。"""
        title = str(title or "").strip()[:80]
        if not title:
            return
        self._file_header.setText(title)
        if bool(self._file_editor.property("editing_scratchpad")):
            self._rename_open_scratch_title(title)
            return
        nid = str(self._file_editor.property("nb_file_node_id") or "")
        if not nid:
            return
        node = nbm.find_node(self._roots, nid)
        if node is None:
            return
        node["title"] = title
        self._rebuild_tree()
        self._save_ws()
        from app.apps.scratchpad.scratchpad_window import current_scratchpad

        pad = current_scratchpad()
        if pad is not None:
            pad.rename_linked_title(notebook_file_id=nid, link_key=f"nb:{nid}", title=title, notify_notebook=False)

    def apply_external_title(self, file_id: str, link_key: str, title: str) -> None:
        """小窗改了标题。只改名称，不把未保存的正文写盘。"""
        title = str(title or "").strip()[:80]
        if not title:
            return
        fid = str(file_id or "").strip()
        if fid:
            node = nbm.find_node(self._roots, fid)
            if node is not None:
                node["title"] = title
                self._rebuild_tree()
                self._save_ws()
            if (
                self._right_stack.currentIndex() == 2
                and str(self._file_editor.property("nb_file_node_id") or "") == fid
            ):
                self._file_header.setText(title)
            return
        lk = str(link_key or "").strip()
        if self._right_stack.currentIndex() != 2 or not bool(self._file_editor.property("editing_scratchpad")):
            return
        main_lk = str(self._file_editor.property("scratch_link_key") or "").strip()
        main_tid = str(self._file_editor.property("scratch_tab_id") or "")
        suffix = lk.split(":", 1)[1] if lk.startswith("scratch:") and ":" in lk else ""
        if lk and (main_lk == lk or (suffix and main_tid == suffix)):
            self._file_header.setText(title)

    def _rename_open_scratch_title(self, title: str) -> None:
        tab_id = str(self._file_editor.property("scratch_tab_id") or "")
        lk = str(self._file_editor.property("scratch_link_key") or "").strip() or (f"scratch:{tab_id}" if tab_id else "")
        from app.apps.scratchpad.scratchpad_window import current_scratchpad

        pad = current_scratchpad()
        if pad is not None and pad.rename_linked_title(link_key=lk, title=title, notify_notebook=False):
            return
        data = self._load_scratchpad_data()
        for tab in data.get("tabs") or []:
            if not isinstance(tab, dict):
                continue
            if tab_id and str(tab.get("id") or "") == tab_id:
                tab["title"] = title
            elif lk and str(tab.get("link_key") or "") == lk:
                tab["title"] = title
        self._storage.save_scratchpad(data)

    def _sync_editor_header_after_rename(self, nid: str, new_title: str) -> None:
        """改名后同步编辑器标题栏与草稿纸小窗页签标题。"""
        if self._right_stack.currentIndex() != 2:
            return
        open_nid = str(self._file_editor.property("nb_file_node_id") or "")
        if open_nid != nid:
            return
        self._file_header.setText(new_title)
        # 同步草稿纸小窗页签标题
        try:
            from app.apps.scratchpad.scratchpad_window import ensure_scratchpad

            w = ensure_scratchpad(self._storage, self)
            w._attach_notebook_sync(self)
            html = self._file_editor.export_html_for_storage()
            w.sync_tab_from_external(
                notebook_file_id=nid,
                link_key=f"nb:{nid}",
                html=html,
                title=new_title,
            )
        except Exception:
            pass

    def _new_child(self, parent_id: str, kind: str) -> None:
        parent = nbm.find_node(self._roots, parent_id)
        if not parent:
            return
        if kind == "memo" and parent_id != NB_ROOT_MEMO:
            parent = nbm.find_node(self._roots, NB_ROOT_MEMO)
        if not parent:
            return
        ch = parent.setdefault("children", [])
        if not isinstance(ch, list):
            parent["children"] = []
            ch = parent["children"]
        if kind == "file":
            node = {"id": _new_id("nbf"), "title": "未命名", "node_type": "file", "content": "", "children": []}
            ch.append(node)
            self._rebuild_tree()
            self.flush_workspace_now()
            self._refresh_top()
            self._open_file_node(node)
            QTimer.singleShot(0, self._begin_header_title_edit)
            return
        title, ok = QInputDialog.getText(self, "新建", "名称：")
        if not ok or not str(title).strip():
            return
        title = str(title).strip()[:80]
        if kind == "folder":
            ch.append({"id": _new_id("nbd"), "title": title, "node_type": "folder", "children": []})
        else:
            ch.append(
                {
                    "id": _new_id("nbm"),
                    "title": title,
                    "node_type": "memo",
                    "content": "",
                    "execute_time": "",
                }
            )
        self._rebuild_tree()
        self.flush_workspace_now()
        self._refresh_top()

    def _try_delete(self, nid: str) -> None:
        if nid in nbm.PROTECTED_NODE_IDS:
            QMessageBox.warning(self, "提示", "该节点不可删除。")
            return
        if QMessageBox.question(self, "确认", "确定删除该节点？") != QMessageBox.Yes:
            return
        if not nbm.delete_from(self._roots, nid):
            return
        self._rebuild_tree()
        self._ws["selected_node_id"] = ""
        self.flush_workspace_now()
        self._refresh_top()

    def _on_tree_reordered(self) -> None:
        self._roots = self._rebuild_roots_from_tree()
        self._ws["roots"] = self._roots
        # 拖拽改结构：立即落盘，避免只改了树 UI、关闭后被旧远程数据盖回
        self.flush_workspace_now()
        self._refresh_top()
        if self._right_stack.currentIndex() == 1:
            self._rebuild_structure_overview()

    def _rebuild_roots_from_tree(self) -> List[Dict[str, Any]]:
        def build(item: QTreeWidgetItem) -> Dict[str, Any]:
            nid = str(item.data(0, ROLE_NB_ID) or "")
            src = nbm.find_node(self._ws.get("roots") or [], nid)
            # 浅拷贝源节点所有字段，避免丢失 execute_time 等属性
            node: Dict[str, Any] = dict(src) if isinstance(src, dict) and src else {}
            node["id"] = nid
            node["title"] = str(item.text(0) or node.get("title") or "未命名")
            node["node_type"] = str(item.data(0, ROLE_NB_KIND) or node.get("node_type") or "folder")
            children: List[Dict[str, Any]] = []
            for i in range(item.childCount()):
                children.append(build(item.child(i)))
            if children or node.get("node_type") in ("folder", "root"):
                node["children"] = children
            return node

        out: List[Dict[str, Any]] = []
        for i in range(self._tree.topLevelItemCount()):
            out.append(build(self._tree.topLevelItem(i)))
        return out

