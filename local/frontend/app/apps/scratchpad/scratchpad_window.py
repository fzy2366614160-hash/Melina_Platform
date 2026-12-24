"""草稿纸：独立置顶浮窗，支持富文本（文字 / 粘贴图片 / 代码块）。多 Tab 结构供后续「任务专注」接入。"""

from __future__ import annotations

import sys
from datetime import datetime
from typing import Any, Dict, List, Optional

from PySide2.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QThread, QTimer, Signal
from PySide2.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QKeySequence,
    QPainterPath,
    QRegion,
    QTextCharFormat,
)
from PySide2.QtWidgets import (
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QShortcut,
    QSizeGrip,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from app.apps.notebook import model as nbm
from app.apps.notebook.document_agent_chat import DocumentAgentChatPanel
from app.apps.notebook.document_edit_utils import editor_plain_text
from app.apps.notebook.document_inline_diff import DocumentInlineDiffController
from app.apps.scratchpad.notebook_dialogs import (
    OpenFromNotebookDialog,
    SaveToNotebookDialog,
    dark_confirm_discard,
    dark_information,
    dark_warning,
)
from app.common.rich_html import html_to_plain_text
from app.common.storage import JsonStorage
from app.common.typography import FONT_BODY, FONT_LG, FONT_MD, FONT_PAGE, FONT_SM, FONT_XS, font, label_css
from app.common.task_backend_client import TaskBackendClient
from app.common.widgets.insight_style_loading import InsightStyleLoadingCenter
from app.common.widgets.knowledge_content_edit import KnowledgeContentEdit

_SP_PAGE = "#0F141C"
_SP_CARD = "#151B26"
_SP_INPUT = "#1E2633"
_SP_BORDER = "#2A3446"
_SP_PRIMARY = "#3B82F6"
_SP_TEXT = "#E2E8F0"
_SP_MUTED = "#94A3B8"
_SP_RADIUS = 5
_WM_EXITSIZEMOVE = 0x0232


def fit_rect_inside(rect: QRect, bounds: QRect, min_w: int = 200, min_h: int = 160) -> QRect:
    """把窗口收进目标屏幕的工作区。大屏尺寸拖到小屏时，缩小并挪进来，避免右边被裁掉。"""
    if bounds.width() <= 0 or bounds.height() <= 0:
        return QRect(rect)
    floor_w = max(1, min(int(min_w), int(bounds.width())))
    floor_h = max(1, min(int(min_h), int(bounds.height())))
    width = max(floor_w, min(int(rect.width()), int(bounds.width())))
    height = max(floor_h, min(int(rect.height()), int(bounds.height())))
    x = int(rect.x())
    y = int(rect.y())
    if x < bounds.left():
        x = bounds.left()
    if y < bounds.top():
        y = bounds.top()
    right_limit = bounds.right() - width + 1
    bottom_limit = bounds.bottom() - height + 1
    if x > right_limit:
        x = right_limit
    if y > bottom_limit:
        y = bottom_limit
    return QRect(x, y, width, height)


def settle_window_rect(rect: QRect, screens: List[QRect], min_w: int = 200, min_h: int = 160) -> QRect:
    """整窗只落在一块屏幕里、并且比这块屏幕大时，才缩进去。

    窗口跨过两块屏的交界时保持原位，允许贴着交界，也允许横跨。
    """
    if rect.width() <= 0 or rect.height() <= 0:
        return QRect(rect)
    areas = [QRect(screen) for screen in screens if screen.width() > 0 and screen.height() > 0]
    if not areas:
        return QRect(rect)
    touched = [screen for screen in areas if rect.intersects(screen)]
    if len(touched) > 1:
        return QRect(rect)
    if len(touched) == 1:
        return fit_rect_inside(rect, touched[0], min_w, min_h)
    center = rect.center()
    nearest = min(
        areas,
        key=lambda screen: (screen.center().x() - center.x()) ** 2 + (screen.center().y() - center.y()) ** 2,
    )
    return fit_rect_inside(rect, nearest, min_w, min_h)


def clamp_resize_rect(
    x: int,
    y: int,
    w: int,
    h: int,
    screens: List[QRect],
    min_w: int = 200,
    min_h: int = 160,
) -> QRect:
    """拖边时不按单屏弹回。完全离开所有屏幕才拉回来。"""
    floor_w = max(1, int(min_w))
    floor_h = max(1, int(min_h))
    rect = QRect(int(x), int(y), max(int(w), floor_w), max(int(h), floor_h)).normalized()
    areas = [QRect(screen) for screen in screens if screen.width() > 0 and screen.height() > 0]
    if not areas or any(rect.intersects(screen) for screen in areas):
        return rect
    return settle_window_rect(rect, areas, floor_w, floor_h)


# 左侧/右侧竖向页签：固定尺寸，自顶向下堆叠（类似 Edge 横向页签的竖向版）
_SP_MIN_W = 520
_SP_MIN_H = 380
_SP_SIDE_TAB_W = 34
_SP_SIDE_TAB_H = 148
_SP_SIDE_TAB_MAX_CHARS = 7
_SP_AGENT_BOTTOM_H = 220

# 供其他模块（如任务管理专注模式）复用同一浮窗实例
_pad_instance: Optional["ScratchpadWindow"] = None


def current_scratchpad() -> Optional["ScratchpadWindow"]:
    """已经打开的小窗。没有打开时不创建。"""
    return _pad_instance


def ensure_scratchpad(storage: JsonStorage, parent: Optional[QWidget] = None,
                      shared_ws: Optional[Dict[str, Any]] = None) -> "ScratchpadWindow":
    """获取或创建草稿纸窗口（单例）。"""
    global _pad_instance
    if _pad_instance is None:
        # 必须是独立顶层窗口，不能挂在主窗口下面；否则点击输入时会把主窗口一起激活到前台。
        _pad_instance = ScratchpadWindow(storage, None, shared_ws=shared_ws)
    elif shared_ws is not None:
        _pad_instance._set_english_ws(shared_ws)
    if parent is not None:
        _pad_instance._attach_notebook_sync(parent)
    return _pad_instance


def flush_open_english() -> None:
    """退出前把小窗里还没写回节点的作文收进 workspace。"""
    pad = _pad_instance
    if pad is None:
        return
    panel = getattr(pad, "_english_panel", None)
    if panel is not None and hasattr(panel, "flush_pending"):
        panel.flush_pending()


def show_scratchpad(storage: JsonStorage, parent: Optional[QWidget] = None,
                    shared_ws: Optional[Dict[str, Any]] = None) -> "ScratchpadWindow":
    """打开并置顶草稿纸。"""
    w = ensure_scratchpad(storage, parent, shared_ws=shared_ws)
    if w.isMinimized():
        w.setWindowState((w.windowState() & ~Qt.WindowMinimized) | Qt.WindowActive)
    w.show()
    w.raise_()
    w.activateWindow()
    return w


def add_task_focus_tab(
    storage: JsonStorage,
    parent: Optional[QWidget],
    task_id: str,
    title: str,
    initial_html: str = "",
) -> None:
    """供任务管理「专注」调用：在草稿纸中新增分页并显示。"""
    w = show_scratchpad(storage, parent)
    w.add_task_tab(task_id, title, initial_html)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"


_RSZ_LEFT = 1
_RSZ_RIGHT = 2
_RSZ_TOP = 4
_RSZ_BOTTOM = 8


class _ScratchpadPersistThread(QThread):
    finished_ok = Signal()
    failed = Signal(str)

    def __init__(
        self,
        storage: JsonStorage,
        scratch_payload: Dict[str, Any],
        notebook_merges: List[Dict[str, Any]],
        *,
        force: bool = False,
    ) -> None:
        super().__init__()
        self._storage = storage
        self._scratch_payload = scratch_payload
        self._notebook_merges = notebook_merges
        self._force = force

    def run(self) -> None:
        try:
            ws_changed = False
            if self._notebook_merges:
                ws = self._storage.load_notebook_workspace()
                ws_changed = _merge_notebook_items_into_workspace(ws, self._notebook_merges, force=self._force)
                if ws_changed:
                    self._storage.save_notebook_workspace(ws)
            self._storage.save_scratchpad(self._scratch_payload)
            self.finished_ok.emit()
        except Exception as e:
            self.failed.emit(str(e))


class _ScratchpadGeometryPersistThread(QThread):
    """仅写回窗口位置/大小，避免 resize 时导出全部页签 HTML。"""

    def __init__(self, storage: JsonStorage, geometry: List[int]) -> None:
        super().__init__()
        self._storage = storage
        self._geometry = geometry

    def run(self) -> None:
        try:
            data = self._storage.load_scratchpad()
            data["window_geometry"] = self._geometry
            self._storage.save_scratchpad(data)
        except Exception:
            pass


class _ScratchpadLoadThread(QThread):
    """后台 load_scratchpad（含远端 HTTP），避免双击草稿纸冻结 GUI。"""

    loaded = Signal(dict)
    failed = Signal(str)

    def __init__(self, storage: JsonStorage) -> None:
        super().__init__()
        self._storage = storage

    def run(self) -> None:
        try:
            self.loaded.emit(self._storage.load_scratchpad())
        except Exception as e:
            self.failed.emit(str(e))


def _merge_notebook_items_into_workspace(
    ws: Dict[str, Any],
    items: List[Dict[str, Any]],
    *,
    force: bool = False,
) -> bool:
    nbm.migrate_workspace_flatten(ws)
    roots = ws.setdefault("roots", [])
    changed = False
    for item in items:
        nf = str(item.get("notebook_file_id") or "").strip()
        if not nf:
            continue
        node = nbm.find_node(roots, nf)
        if not node or str(node.get("node_type")) != "file":
            continue
        html = str(item.get("html") or "")
        # 仅更新正文内容，不覆盖标题——标题由记事本改名操作管理
        dirty = str(node.get("content") or "") != html
        if dirty or force:
            node["content"] = html
            changed = True
    return changed


ROLE_NB_SAVE_TARGET = Qt.UserRole + 71


class _SideTabButton(QPushButton):
    doubleClicked = Signal()

    def mouseDoubleClickEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self.doubleClicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class _SideTabSeparator(QFrame):
    """非激活页签之间的短横线分隔（竖向栏中的 —）。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(_SP_SIDE_TAB_W - 4, 28)
        self.setFrameShape(QFrame.NoFrame)
        self.setStyleSheet(f"background: transparent; color: {_SP_BORDER};")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        line = QLabel("—")
        line.setAlignment(Qt.AlignCenter)
        lay.addWidget(line)
        self._line = line
        self.set_gap_shown(True)

    def set_gap_shown(self, shown: bool) -> None:
        """只改颜色，不收起占位，避免左侧列表滚动位置被顶回顶部。"""
        color = _SP_BORDER if shown else "transparent"
        self._line.setStyleSheet(label_css(FONT_XS, color))


# Word 风格主题色（常用格点）
_WORD_THEME_HEX: List[str] = [
    "#000000",
    "#ffffff",
    "#e7e6e6",
    "#44546a",
    "#5b9bd5",
    "#ed7d31",
    "#a5a5a5",
    "#ffc000",
    "#4472c4",
    "#70ad47",
    "#264478",
    "#9e480e",
    "#636363",
    "#997300",
    "#255e91",
    "#43682b",
    "#c00000",
    "#ff0000",
    "#ffc7ce",
    "#f4b084",
    "#c6efce",
    "#bdd7ee",
    "#e2efda",
    "#fce4d6",
    "#fff2cc",
    "#d9e1f2",
    "#e2f0d9",
    "#f8cbad",
    "#f4cccc",
    "#d9d2e9",
    "#e4dfec",
    "#d0cece",
    "#aeaaaa",
    "#767171",
    "#525252",
    "#375623",
    "#974706",
    "#833c0c",
    "#833c0b",
    "#002060",
]


class _ScratchColorPicker(QWidget):
    """左侧色块 + 右侧下拉，菜单内格点色 +「其他颜色…」。"""

    colorChosen = Signal(object)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._color = QColor("#e2e8f0")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self._swatch = QFrame()
        self._swatch.setFixedSize(32, 36)
        self._swatch.setFrameShape(QFrame.Box)
        self._swatch.setLineWidth(1)
        self._swatch.setStyleSheet("background-color:#e2e8f0; border:1px solid #64748b; border-top-left-radius:4px; border-bottom-left-radius:4px;")
        self._drop = QToolButton()
        self._drop.setText("▼")
        self._drop.setFixedSize(28, 36)
        self._drop.setStyleSheet(
            "QToolButton { background:#1e293b; color:#e2e8f0; border:1px solid #64748b; "
            "border-left:none; border-top-right-radius:4px; border-bottom-right-radius:4px; font-size:"
            + str(FONT_XS) + "px; }"
            "QToolButton:hover { background:#334155; }"
        )
        self._drop.setCursor(Qt.PointingHandCursor)
        self._drop.clicked.connect(self._show_palette)
        row.addWidget(self._swatch, 0)
        row.addWidget(self._drop, 0)
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton and self._swatch.geometry().contains(event.pos()):
            self.colorChosen.emit(QColor(self._color))
            event.accept()
            return
        super().mousePressEvent(event)

    def set_preview_color(self, c: QColor) -> None:
        if isinstance(c, QColor) and c.isValid():
            self._color = QColor(c)
            self._swatch.setStyleSheet(
                f"background-color:{c.name()}; border:1px solid #64748b; "
                "border-top-left-radius:4px; border-bottom-left-radius:4px;"
            )

    def _show_palette(self) -> None:
        menu = QMenu(self)
        grid_w = QWidget()
        gl = QGridLayout(grid_w)
        gl.setContentsMargins(6, 6, 6, 6)
        gl.setSpacing(3)
        cols = 8
        for i, hx in enumerate(_WORD_THEME_HEX):
            b = QPushButton()
            b.setFixedSize(18, 18)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(f"QPushButton {{ background:{hx}; border:1px solid #94a3b8; border-radius:2px; }}")

            def make_slot(color_hex: str):
                def on() -> None:
                    self.colorChosen.emit(QColor(color_hex))
                    self.set_preview_color(QColor(color_hex))

                return on

            b.clicked.connect(make_slot(hx))
            b.clicked.connect(menu.close)
            gl.addWidget(b, i // cols, i % cols)
        wa = QWidgetAction(menu)
        wa.setDefaultWidget(grid_w)
        menu.addAction(wa)
        menu.addSeparator()
        more = menu.addAction("其他颜色…")

        def _more() -> None:
            base = self._color if self._color.isValid() else QColor("#e2e8f0")
            c = QColorDialog.getColor(base, self.window(), "选择颜色")
            if c.isValid():
                self.colorChosen.emit(c)
                self.set_preview_color(c)

        more.triggered.connect(lambda *args: _more())
        menu.exec_(self._drop.mapToGlobal(self._drop.rect().bottomLeft()))


class ScratchpadWindow(QDialog):
    notebookSaved = Signal(str)
    """小窗保存后通知主应用（参数为 notebook_file_id，可为空）。"""
    documentPushed = Signal(str, str, str, str)
    """小窗保存后推送正文：file_id, link_key, title, html。"""
    english_data_changed = Signal()
    """英语助手数据（收藏 / 过滤 / 学习）写回后，通知主应用刷新界面。"""
    english_open_section = Signal(str)
    """小窗没有的英语分区（目前是口语），请主应用打开。"""

    """
    独立置顶窗口，与主内容区堆栈无关。
    - 使用 KnowledgeContentEdit：支持富文本、粘贴图片、IDE 粘贴代码保留格式。
    - `add_task_tab(task_id, title, html)`：为后续任务专注模式预留。
    - `open_linked_tab(link_key, title, html)`：外部模块按业务键复用/打开分页。
    """

    def __init__(self, storage: JsonStorage, parent: Optional[QWidget] = None,
                 shared_ws: Optional[Dict[str, Any]] = None) -> None:
        # 强制脱离父子关系，保持真正独立窗口行为。
        super().__init__(None)
        self._storage = storage
        self._shared_ws = shared_ws
        self._loading = False
        self._tab_btns: List[QPushButton] = []
        self._tab_seps: List[Optional[QWidget]] = []
        self._dragging = False
        self._system_moving = False
        self._drag_size_lock: Optional[QSize] = None
        self._restoring_drag_size = False
        self._screen_changed_connected = False
        self._drag_offset = QPoint()
        self._allow_real_close = False
        self._drag_start_global = QPoint()
        self._left_bar: Optional[QWidget] = None
        self._tab_bar_wrap: Optional[QWidget] = None
        self._tab_items_wrap: Optional[QWidget] = None
        self._tab_scroll: Optional[QScrollArea] = None
        # 禁止自动保存：仅 Ctrl+S / 关闭确认 / 显式「保存」写盘
        self._persist_timer = QTimer(self)
        self._persist_timer.setSingleShot(True)
        self._char_count_timer = QTimer(self)
        self._char_count_timer.setSingleShot(True)
        self._char_count_timer.timeout.connect(self._update_char_count)
        self._format_pull_timer = QTimer(self)
        self._format_pull_timer.setSingleShot(True)
        self._format_pull_timer.timeout.connect(self._pull_format_from_editor)
        self._persist_thread: Optional[_ScratchpadPersistThread] = None
        self._persist_pending = False
        self._persist_pending_force = False
        self._persist_pending_done: Optional[Any] = None
        self._persist_pending_fail: Optional[Any] = None
        self._geom_persist_thread: Optional[_ScratchpadGeometryPersistThread] = None
        self._tab_content_cache: Dict[str, str] = {}
        self._tab_undo_snapshots: Dict[str, List[str]] = {}
        self._mask_timer = QTimer(self)
        self._mask_timer.setSingleShot(True)
        self._mask_timer.setInterval(48)
        self._mask_timer.timeout.connect(self._apply_round_mask)
        self._geom_persist_timer = QTimer(self)
        self._geom_persist_timer.setSingleShot(True)
        self._geom_persist_timer.setInterval(900)
        self._geom_persist_timer.timeout.connect(self._flush_geometry_persist)
        self._doc_push_timer = QTimer(self)
        self._doc_push_timer.setSingleShot(True)
        self._doc_push_timer.setInterval(450)
        self._doc_push_timer.timeout.connect(self._debounced_push_document_to_main)
        self._drag_handle: Optional[QLabel] = None
        self._top_nav_bar: Optional[QWidget] = None

        self.setWindowTitle("草稿纸")
        self.resize(920, 580)
        self.setMinimumSize(_SP_MIN_W, _SP_MIN_H)
        self.setMouseTracking(True)
        self._resize_margin = 7
        self._edge_resize_active = False
        self._resize_edges_mask = 0
        self._edge_resize_last_global = QPoint()
        self.setWindowModality(Qt.NonModal)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.Window
            | Qt.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            f"QDialog {{ background:{_SP_PAGE}; border:1px solid {_SP_BORDER}; border-radius:{_SP_RADIUS}px; }}"
        )

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        left_bar = QWidget()
        self._left_bar = left_bar
        left_bar.setFixedWidth(44)
        left_bar.setStyleSheet(f"background:{_SP_PAGE}; border:none;")
        left_bar.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        left_layout = QVBoxLayout(left_bar)
        left_layout.setContentsMargins(0, 6, 0, 6)
        left_layout.setSpacing(2)
        self._btn_close = QPushButton("✕")
        self._btn_hide = QPushButton("—")
        for btn in (self._btn_close, self._btn_hide):
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedSize(36, 36)
            btn.setStyleSheet(
                f"QPushButton {{ background:transparent; color:{_SP_TEXT}; border:none; font-size:{FONT_XS}px; font-weight:700; }}"
                f"QPushButton:hover {{ color:{_SP_PRIMARY}; }}"
            )
        self._tab_bar_wrap = QWidget()
        self._tab_bar_wrap.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self._tab_bar_layout = QVBoxLayout(self._tab_bar_wrap)
        self._tab_bar_layout.setContentsMargins(0, 0, 0, 0)
        self._tab_bar_layout.setSpacing(2)
        self._tab_bar_layout.addWidget(self._btn_close, 0, Qt.AlignRight)
        self._tab_bar_layout.addWidget(self._btn_hide, 0, Qt.AlignRight)
        self._tab_items_wrap = QWidget()
        self._tab_items_wrap.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Minimum)
        self._tab_items_layout = QVBoxLayout(self._tab_items_wrap)
        self._tab_items_layout.setContentsMargins(0, 0, 0, 0)
        self._tab_items_layout.setSpacing(0)
        self._tab_items_layout.setAlignment(Qt.AlignTop | Qt.AlignRight)
        self._tab_scroll = QScrollArea()
        self._tab_scroll.setWidgetResizable(True)
        self._tab_scroll.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        self._tab_scroll.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self._tab_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._tab_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._tab_scroll.setFrameShape(QFrame.NoFrame)
        self._tab_scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollBar:vertical { width: 4px; background: transparent; }"
            "QScrollBar::handle:vertical { background: #475569; border-radius: 2px; min-height: 24px; }"
        )
        self._tab_scroll.setWidget(self._tab_items_wrap)
        self._tab_bar_layout.addWidget(self._tab_scroll, 1)
        left_layout.addWidget(self._tab_bar_wrap, 1)

        right_wrap = QWidget()
        self._right_wrap = right_wrap
        right_wrap.setStyleSheet(f"background:{_SP_PAGE}; border-left:1px solid {_SP_BORDER};")
        right = QVBoxLayout(right_wrap)
        right.setContentsMargins(12, 8, 8, 8)
        right.setSpacing(8)

        self._top_nav_bar = QWidget()
        self._top_nav_bar.setCursor(Qt.SizeAllCursor)
        self._top_nav_bar.setToolTip("按住此处拖动窗口")
        top_nav = QHBoxLayout(self._top_nav_bar)
        top_nav.setContentsMargins(0, 0, 0, 0)
        top_nav.setSpacing(12)
        # 顶栏拖动条已经显示页签名，这里不再放第二行标题。
        self._lbl_top_title = QLabel("全部笔记", self)
        self._lbl_top_title.hide()
        self._lbl_save_state = QLabel("未修改")
        self._lbl_save_state.setStyleSheet(label_css(FONT_SM, _SP_MUTED))
        top_nav.addWidget(self._lbl_save_state, 0)
        top_nav.addStretch(1)
        btn_open = QPushButton("打开")
        self._btn_open = btn_open
        btn_open.setCursor(Qt.PointingHandCursor)
        nav_btn_css = (
            f"QPushButton {{ background:transparent; color:{_SP_PRIMARY}; border:none; "
            f"font-size:{FONT_MD}px; font-weight:600; padding:0 6px; min-width:0; }}"
            f"QPushButton:hover {{ color:#93C5FD; }}"
        )
        btn_open.setStyleSheet(nav_btn_css)
        btn_open.clicked.connect(self._open_from_notebook)
        btn_add_tab = QPushButton("新建")
        self._btn_add_tab = btn_add_tab
        btn_add_tab.setCursor(Qt.PointingHandCursor)
        btn_add_tab.setStyleSheet(nav_btn_css)
        btn_add_tab.clicked.connect(self._add_blank_tab)
        btn_save = QPushButton("保存")
        self._btn_save = btn_save
        btn_save.setCursor(Qt.PointingHandCursor)
        btn_save.setStyleSheet(nav_btn_css)
        btn_save.clicked.connect(self._flush_persist_and_toast)
        btn_save_as = QPushButton("另存为")
        self._btn_save_as = btn_save_as
        btn_save_as.setCursor(Qt.PointingHandCursor)
        btn_save_as.setStyleSheet(nav_btn_css)
        btn_save_as.clicked.connect(self._save_to_notebook)
        btn_agent = QPushButton("模型对话")
        self._btn_agent_dialog = btn_agent
        btn_agent.setCheckable(True)
        btn_agent.setCursor(Qt.PointingHandCursor)
        btn_agent.setStyleSheet(nav_btn_css)
        btn_agent.clicked.connect(self._toggle_agent_bottom_panel)
        top_nav.addWidget(btn_open, 0)
        top_nav.addWidget(btn_add_tab, 0)
        top_nav.addWidget(btn_save, 0)
        top_nav.addWidget(btn_save_as, 0)
        top_nav.addWidget(btn_agent, 0)
        right.addWidget(self._top_nav_bar, 0)
        self._edge_filter_widgets: List[QWidget] = [
            self._top_nav_bar,
            self._lbl_save_state,
            btn_open,
            btn_add_tab,
            btn_save,
            btn_save_as,
            btn_agent,
            right_wrap,
        ]

        self._drag_handle = QLabel("⠿")
        self._drag_handle.setCursor(Qt.SizeAllCursor)
        self._drag_handle.setFixedWidth(32)
        self._drag_handle.setAlignment(Qt.AlignCenter)
        self._drag_handle.setStyleSheet(label_css(FONT_XS, _SP_MUTED, extra="padding:4px 2px;"))
        self._drag_handle.setToolTip("拖动工具栏移动窗口")
        self._edge_filter_widgets.append(self._drag_handle)
        self._color_picker = _ScratchColorPicker(self)
        self._color_picker.colorChosen.connect(self._apply_chosen_color)
        self._btn_bold = QPushButton("B")
        self._btn_italic = QPushButton("I")
        self._btn_under = QPushButton("U")
        self._btn_tree_mode = QPushButton("树")
        self._btn_tree_mode.setCheckable(True)
        self._btn_tree_mode.setToolTip("树模式：转为 ● 列表（无 │）；层级靠 Tab；1 Tab≈4 字母宽")
        self._btn_tree_mode.setCursor(Qt.PointingHandCursor)
        self._btn_tree_mode.setFixedWidth(34)
        self._btn_paste_mode = QPushButton("粘贴保留格式")
        self._btn_paste_mode.setCheckable(True)
        self._btn_paste_mode.setChecked(True)
        self._btn_paste_mode.setCursor(Qt.PointingHandCursor)
        self._btn_paste_mode.setToolTip("开启后粘贴网页/Word 等富文本；关闭则仅纯文本")
        for b in (self._btn_bold, self._btn_italic, self._btn_under, self._btn_tree_mode, self._btn_paste_mode):
            b.setFixedHeight(36)
        for b in (self._btn_bold, self._btn_italic, self._btn_under):
            b.setCheckable(True)
            b.setFixedWidth(34)
            b.setCursor(Qt.PointingHandCursor)
        _tb = (
            f"QPushButton {{ background:{_SP_INPUT}; color:{_SP_TEXT}; border:1px solid {_SP_BORDER}; "
            f"border-radius:6px; padding:0px 8px; min-height:36px; max-height:36px; font-size:{FONT_SM}px; }}"
            f"QPushButton:hover {{ background:#273449; }}"
            f"QPushButton:checked {{ background:{_SP_PRIMARY}; color:#fff; border-color:{_SP_PRIMARY}; }}"
        )
        self._btn_bold.setStyleSheet(_tb + " font-weight:800;")
        self._btn_italic.setStyleSheet(_tb + " font-style:italic;")
        self._btn_under.setStyleSheet(_tb + " text-decoration:underline;")
        self._btn_tree_mode.setStyleSheet(_tb)
        self._font_size = QSpinBox()
        self._font_size.setRange(FONT_XS, FONT_PAGE)
        self._font_size.setValue(FONT_BODY)
        self._font_size.setFixedWidth(72)
        self._font_size.setFixedHeight(36)
        self._font_size.setButtonSymbols(QSpinBox.NoButtons)
        self._lbl_font_size = QLabel("字号")
        self._font_size.setStyleSheet(
            f"QSpinBox {{ background:{_SP_INPUT}; color:{_SP_TEXT}; border:1px solid {_SP_BORDER}; "
            f"border-radius:6px; padding:0px 4px; font-size:{FONT_BODY}px; min-height:36px; max-height:36px; }}"
        )
        self._lbl_font_size.setStyleSheet(label_css(FONT_SM, _SP_MUTED))
        self._doc_toolbar_wrap = QWidget()
        tool = QHBoxLayout(self._doc_toolbar_wrap)
        tool.setContentsMargins(0, 0, 0, 0)
        tool.addWidget(self._drag_handle, 0)
        tool.addWidget(self._color_picker, 0)
        tool.addWidget(self._btn_bold, 0)
        tool.addWidget(self._btn_italic, 0)
        tool.addWidget(self._btn_under, 0)
        tool.addWidget(self._btn_tree_mode, 0)
        tool.addWidget(self._btn_paste_mode, 0)
        self._btn_paste_mode.setStyleSheet(_tb)
        self._btn_paste_mode.toggled.connect(self._toggle_paste_mode)
        tool.addWidget(self._lbl_font_size)
        tool.addWidget(self._font_size)
        tool.addStretch(1)
        right.addWidget(self._doc_toolbar_wrap, 0)

        self._tabs = QTabWidget()
        self._tabs.tabBar().hide()
        self._tabs.currentChanged.connect(self._on_tab_changed)
        self._tabs.setStyleSheet(f"QTabWidget::pane {{ border:none; background:{_SP_PAGE}; }}")

        self._agent_bottom_open = False
        self._agent_chat_panel = DocumentAgentChatPanel(self._storage, self, layout_mode="horizontal")
        self._agent_chat_panel.documentEditProposed.connect(self._on_agent_document_edit_proposed)
        self._agent_chat_panel.setStyleSheet(f"background:{_SP_CARD}; border:none;")
        self._agent_bottom_wrap = QWidget()
        self._agent_bottom_wrap.setVisible(False)
        self._agent_bottom_wrap.setFixedHeight(0)
        agent_bottom_layout = QVBoxLayout(self._agent_bottom_wrap)
        agent_bottom_layout.setContentsMargins(0, 6, 0, 0)
        agent_bottom_layout.setSpacing(0)
        self._agent_bottom_wrap.setStyleSheet(
            f"background:{_SP_PAGE}; border-top:1px solid {_SP_BORDER};"
        )
        agent_bottom_layout.addWidget(self._agent_chat_panel, 1)

        self._doc_editor_column = QWidget()
        doc_editor_layout = QVBoxLayout(self._doc_editor_column)
        doc_editor_layout.setContentsMargins(0, 0, 0, 0)
        doc_editor_layout.setSpacing(0)
        doc_editor_layout.addWidget(self._tabs, 1)
        doc_editor_layout.addWidget(self._agent_bottom_wrap, 0)
        right.addWidget(self._doc_editor_column, 1)

        self._inline_diff = DocumentInlineDiffController()
        self._inline_diff.accepted.connect(self._on_document_diff_accepted)
        self._inline_diff.rejected.connect(lambda *_: None)

        self._doc_bottom_wrap = QWidget()
        bottom_row = QHBoxLayout(self._doc_bottom_wrap)
        bottom_row.setContentsMargins(0, 0, 0, 0)
        self._lbl_chars_bottom = QLabel("共计 0 字")
        self._lbl_chars_bottom.setStyleSheet(label_css(FONT_SM, _SP_MUTED))
        bottom_row.addWidget(self._lbl_chars_bottom, 0)
        bottom_row.addStretch(1)
        bottom_row.addWidget(QSizeGrip(self), 0, Qt.AlignBottom | Qt.AlignRight)
        right.addWidget(self._doc_bottom_wrap, 0)

        # 持久拖拽条：必须在 QStackedWidget 之外，任务/英语模式切换后仍可拖动窗口。
        self._persistent_drag_bar = QWidget()
        self._persistent_drag_bar.setObjectName("ScratchpadDragBar")
        self._persistent_drag_bar.setCursor(Qt.SizeAllCursor)
        self._persistent_drag_bar.setToolTip("按住此处拖动窗口")
        drag_bar_layout = QHBoxLayout(self._persistent_drag_bar)
        drag_bar_layout.setContentsMargins(12, 4, 8, 4)
        drag_bar_layout.setSpacing(8)
        self._drag_bar_grip = QLabel("⠿")
        self._drag_bar_grip.setCursor(Qt.SizeAllCursor)
        self._drag_bar_grip.setFixedWidth(18)
        self._drag_bar_grip.setAlignment(Qt.AlignCenter)
        self._drag_bar_grip.setStyleSheet(label_css(FONT_XS, _SP_MUTED))
        self._drag_bar_title = QLabel("全部笔记")
        self._drag_bar_title.setCursor(Qt.PointingHandCursor)
        self._drag_bar_title.setToolTip("双击修改标题")
        self._drag_bar_title.setStyleSheet(label_css(FONT_LG, _SP_TEXT, weight=700))
        drag_bar_layout.addWidget(self._drag_bar_grip, 0)
        drag_bar_layout.addWidget(self._drag_bar_title, 0)
        drag_bar_layout.addStretch(1)
        self._persistent_drag_bar.setStyleSheet(
            f"QWidget#ScratchpadDragBar {{ background:{_SP_PAGE}; border-bottom:1px solid {_SP_BORDER}; }}"
        )

        self._center_stack = QStackedWidget()
        self._center_stack.setStyleSheet(f"background:{_SP_PAGE};")
        self._center_stack.addWidget(self._right_wrap)
        self._task_panel = None
        self._task_panel_placeholder = QWidget()
        self._task_panel_placeholder.setObjectName("ScratchpadTaskPlaceholder")
        self._center_stack.addWidget(self._task_panel_placeholder)
        self._english_panel = None
        self._english_panel_placeholder = QWidget()
        self._english_panel_placeholder.setObjectName("ScratchpadEnglishPlaceholder")
        self._center_stack.addWidget(self._english_panel_placeholder)
        self._code_camp_panel = None
        self._code_camp_placeholder = QWidget()
        self._code_camp_placeholder.setObjectName("ScratchpadCodeCampPlaceholder")
        self._center_stack.addWidget(self._code_camp_placeholder)
        self._routine_panel = None
        self._routine_placeholder = QWidget()
        self._routine_placeholder.setObjectName("ScratchpadRoutinePlaceholder")
        self._center_stack.addWidget(self._routine_placeholder)
        self._load_thread: Optional[_ScratchpadLoadThread] = None
        self._restore_tab_queue: List[Dict[str, Any]] = []
        self._restore_scratchpad_data: Optional[Dict[str, Any]] = None

        self._right_side_mode = "none"

        right_bar = QWidget()
        self._right_bar = right_bar
        right_bar.setFixedWidth(44)
        right_bar.setStyleSheet(f"background:{_SP_PAGE}; border:none;")
        right_bar.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        right_layout = QVBoxLayout(right_bar)
        right_layout.setContentsMargins(0, 6, 0, 6)
        right_layout.setSpacing(0)
        right_layout.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        task_label = "任\n务\n系\n统"
        self._btn_task_tab = _SideTabButton(task_label)
        self._btn_task_tab.setToolTip("任务系统")
        self._btn_task_tab.setCursor(Qt.PointingHandCursor)
        self._btn_task_tab.setFixedSize(_SP_SIDE_TAB_W, _SP_SIDE_TAB_H)
        self._btn_task_tab.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._btn_task_tab.setCheckable(True)
        self._btn_task_tab.clicked.connect(self._select_task_mode)
        right_layout.addWidget(self._btn_task_tab, 0, Qt.AlignLeft | Qt.AlignTop)
        routine_label = "作\n息"
        self._btn_routine_tab = _SideTabButton(routine_label)
        self._btn_routine_tab.setToolTip("作息日历")
        self._btn_routine_tab.setCursor(Qt.PointingHandCursor)
        self._btn_routine_tab.setFixedSize(_SP_SIDE_TAB_W, int(_SP_SIDE_TAB_H * 0.62))
        self._btn_routine_tab.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._btn_routine_tab.setCheckable(True)
        self._btn_routine_tab.clicked.connect(self._select_routine_mode)
        right_layout.addWidget(self._btn_routine_tab, 0, Qt.AlignLeft | Qt.AlignTop)
        english_label = "英\n语\n助\n手"
        self._btn_english_tab = _SideTabButton(english_label)
        self._btn_english_tab.setToolTip("英语助手：听说读写 / 查词 / 划词 / 截图翻译 / 录音录屏")
        self._btn_english_tab.setCursor(Qt.PointingHandCursor)
        self._btn_english_tab.setFixedSize(_SP_SIDE_TAB_W, _SP_SIDE_TAB_H)
        self._btn_english_tab.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._btn_english_tab.setCheckable(True)
        self._btn_english_tab.clicked.connect(self._select_english_mode)
        right_layout.addWidget(self._btn_english_tab, 0, Qt.AlignLeft | Qt.AlignTop)
        camp_label = "代\n码\n训\n练\n营"
        self._btn_code_camp_tab = _SideTabButton(camp_label)
        self._btn_code_camp_tab.setToolTip("代码训练营：先选题，再进入题目")
        self._btn_code_camp_tab.setCursor(Qt.PointingHandCursor)
        self._btn_code_camp_tab.setFixedSize(_SP_SIDE_TAB_W, _SP_SIDE_TAB_H + 22)
        self._btn_code_camp_tab.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._btn_code_camp_tab.setCheckable(True)
        self._btn_code_camp_tab.clicked.connect(self._select_code_camp_mode)
        right_layout.addWidget(self._btn_code_camp_tab, 0, Qt.AlignLeft | Qt.AlignTop)
        right_layout.addStretch(1)

        center_outer = QWidget()
        center_outer.setStyleSheet(f"background:{_SP_PAGE};")
        center_outer_layout = QVBoxLayout(center_outer)
        center_outer_layout.setContentsMargins(0, 0, 0, 0)
        center_outer_layout.setSpacing(0)
        center_outer_layout.addWidget(self._persistent_drag_bar, 0)
        center_outer_layout.addWidget(self._center_stack, 1)
        self._center_outer = center_outer
        self._load_overlay = QFrame(center_outer)
        self._load_overlay.setObjectName("ScratchpadLoadOverlay")
        self._load_overlay.setStyleSheet(
            f"QFrame#ScratchpadLoadOverlay {{ background:rgba(15,20,28,0.88); border:none; }}"
        )
        overlay_lay = QVBoxLayout(self._load_overlay)
        overlay_lay.setContentsMargins(0, 0, 0, 0)
        overlay_lay.addStretch(1)
        self._load_center = InsightStyleLoadingCenter(self._load_overlay)
        self._load_center.set_text("正在加载草稿…")
        overlay_lay.addWidget(self._load_center, 0, Qt.AlignCenter)
        overlay_lay.addStretch(1)
        self._load_overlay.hide()
        self._load_overlay.raise_()

        root.addWidget(left_bar, 0)
        root.addWidget(center_outer, 1)
        root.addWidget(right_bar, 0)

        self._btn_close.clicked.connect(self.close)
        self._btn_hide.clicked.connect(self._hide_window_keep_instance)
        self._btn_bold.toggled.connect(self._toggle_bold)
        self._btn_italic.toggled.connect(self._toggle_italic)
        self._btn_under.toggled.connect(self._toggle_underline)
        self._btn_tree_mode.toggled.connect(self._on_tree_mode_toggled)
        self._font_size.editingFinished.connect(self._apply_font_size_from_spin)
        _fle = self._font_size.lineEdit()
        if _fle is not None:
            _fle.returnPressed.connect(self._apply_font_size_from_spin)

        self._shortcut_save = QShortcut(QKeySequence.Save, self)
        self._shortcut_save.setContext(Qt.WidgetWithChildrenShortcut)
        self._shortcut_save.activated.connect(self._flush_persist_and_toast)
        self._shortcut_undo = QShortcut(QKeySequence.Undo, self)
        self._shortcut_undo.setContext(Qt.WidgetWithChildrenShortcut)
        self._shortcut_undo.activated.connect(self._undo_current_tab)

        for w in self._edge_filter_widgets:
            if w is not None:
                self._watch_for_edge_resize(w)
        for w in (
            self._persistent_drag_bar,
            self._drag_bar_grip,
            self._drag_bar_title,
            self._left_bar,
            self._tab_bar_wrap,
            self._tab_scroll,
            self._tab_items_wrap,
            self._right_bar,
            self._task_panel_placeholder,
            self._english_panel_placeholder,
            self._code_camp_placeholder,
            self._routine_placeholder,
        ):
            if w is not None:
                self._watch_for_edge_resize(w)
        if self._task_panel is not None:
            self._watch_for_edge_resize(self._task_panel)
        if self._english_panel is not None:
            self._watch_for_edge_resize(self._english_panel)
        if self._code_camp_panel is not None:
            self._watch_for_edge_resize(self._code_camp_panel)
        for w in (
            self._left_bar,
            self._tab_bar_wrap,
            self._tab_scroll,
            self._tab_items_wrap,
            self._right_bar,
            self._doc_editor_column,
            self._agent_bottom_wrap,
            self._agent_chat_panel,
            self._tabs,
            self._color_picker,
            self._btn_bold,
            self._btn_italic,
            self._btn_under,
            self._font_size,
            self._lbl_font_size,
            self._lbl_chars_bottom,
        ):
            if w is not None:
                self._watch_for_edge_resize(w)

        self._sync_right_side_tabs()
        self._update_main_view_chrome()
        QTimer.singleShot(0, self._schedule_round_mask)
        # 首帧先显示空壳，再异步恢复 tabs（避免双击弹窗长时间冻结）
        QTimer.singleShot(0, self._restore_from_storage)

    def _is_task_mode(self) -> bool:
        return hasattr(self, "_center_stack") and self._center_stack.currentIndex() == 1

    def _is_english_mode(self) -> bool:
        return hasattr(self, "_center_stack") and self._center_stack.currentIndex() == 2

    def _is_code_camp_mode(self) -> bool:
        return hasattr(self, "_center_stack") and self._center_stack.currentIndex() == 3

    def _is_routine_mode(self) -> bool:
        return hasattr(self, "_center_stack") and self._center_stack.currentIndex() == 4

    def _hides_document(self) -> bool:
        return (
            self._is_task_mode()
            or self._is_english_mode()
            or self._is_code_camp_mode()
            or self._is_routine_mode()
        )

    def _should_start_window_drag(self, watched: QWidget, event: QEvent) -> bool:
        if not hasattr(event, "button") or event.button() != Qt.LeftButton:
            return False
        if not hasattr(event, "pos") or not hasattr(watched, "childAt"):
            return True
        child = watched.childAt(event.pos())
        while child is not None and child is not watched:
            if isinstance(child, (QPushButton, _SideTabButton, _SideTabSeparator)):
                return False
            child = child.parent()
        return True

    def _select_doc_tab(self, idx: int) -> None:
        if idx < 0 or idx >= self._tabs.count():
            return
        was_special = self._hides_document()
        self._center_stack.setCurrentIndex(0)
        if was_special:
            self._right_side_mode = "none"
        if self._tabs.currentIndex() != idx:
            self._tabs.setCurrentIndex(idx)
        elif was_special:
            self._on_tab_changed(idx)
        self._sync_tab_buttons()
        self._sync_right_side_tabs()
        self._update_main_view_chrome()
        if self._agent_bottom_open:
            self._refresh_agent_chat_panel()

    def _ensure_task_panel(self) -> None:
        if self._task_panel is not None:
            return
        from app.apps.tasks.task_side_panel import TaskSidePanel

        try:
            backend = TaskBackendClient()
        except Exception:
            backend = None
        panel = TaskSidePanel(self._storage, self, task_backend=backend)
        panel.set_open_scratchpad_callback(self._open_task_from_panel)
        idx = self._center_stack.indexOf(self._task_panel_placeholder)
        if idx < 0:
            idx = 1
        self._center_stack.removeWidget(self._task_panel_placeholder)
        self._center_stack.insertWidget(idx, panel)
        self._task_panel = panel
        self._watch_for_edge_resize(panel)

    def _ensure_english_panel(self) -> None:
        if self._english_panel is not None:
            return
        idx = self._center_stack.indexOf(self._english_panel_placeholder)
        if idx < 0:
            idx = 2
        self._center_stack.removeWidget(self._english_panel_placeholder)
        try:
            from app.apps.english_learning.widgets.english_assistant_panel import EnglishAssistantPanel

            panel = EnglishAssistantPanel(self._storage, self, ws=self._shared_ws)
            self._bind_english_panel(panel)
            self._center_stack.insertWidget(idx, panel)
            self._english_panel = panel
        except Exception as e:  # noqa: BLE001
            err = QLabel(f"英语助手加载失败：{e}")
            err.setStyleSheet("color:#ef4444; padding:16px;")
            self._center_stack.insertWidget(idx, err)
            self._english_panel = err
        self._watch_for_edge_resize(self._english_panel)
        self._watch_english_edges(self._english_panel)

    def agent_refresh(self) -> None:
        if self._task_panel is not None:
            self._task_panel.reload_tasks()
        if getattr(self, "_routine_panel", None) is not None and hasattr(self._routine_panel, "reload"):
            self._routine_panel.reload()

    def _ensure_routine_panel(self) -> None:
        if self._routine_panel is not None:
            return
        idx = self._center_stack.indexOf(self._routine_placeholder)
        if idx < 0:
            idx = 4
        self._center_stack.removeWidget(self._routine_placeholder)
        try:
            from app.apps.tasks.routine_panel import RoutinePanel

            try:
                backend = TaskBackendClient()
            except Exception:
                backend = None
            panel = RoutinePanel(self._storage, parent=self, task_backend=backend)
            self._center_stack.insertWidget(idx, panel)
            self._routine_panel = panel
        except Exception as e:  # noqa: BLE001
            err = QLabel(f"作息日历加载失败：{e}")
            err.setWordWrap(True)
            err.setStyleSheet("color:#ef4444; padding:16px;")
            self._center_stack.insertWidget(idx, err)
            self._routine_panel = err
        self._watch_for_edge_resize(self._routine_panel)

    def _select_routine_mode(self) -> None:
        self._close_agent_bottom_panel()
        self._right_side_mode = "routine"
        self._ensure_routine_panel()
        if hasattr(self._routine_panel, "reload"):
            self._routine_panel.reload()
        self._center_stack.setCurrentIndex(4)
        self._sync_tab_buttons()
        self._sync_right_side_tabs()
        self._update_main_view_chrome()

    def _select_task_mode(self) -> None:
        self._close_agent_bottom_panel()
        self._right_side_mode = "task"
        self._ensure_task_panel()
        self._center_stack.setCurrentIndex(1)
        self._task_panel.reload_tasks()
        self._sync_tab_buttons()
        self._sync_right_side_tabs()
        self._update_main_view_chrome()

    def _select_english_mode(self) -> None:
        """切换到英语助手面板（听说读写 + 查词/划词/截图/录音录屏）。"""
        self._close_agent_bottom_panel()
        self._right_side_mode = "english"
        self._ensure_english_panel()
        if hasattr(self._english_panel, "reload_data"):
            self._english_panel.reload_data()
        self._center_stack.setCurrentIndex(2)
        self._sync_tab_buttons()
        self._sync_right_side_tabs()
        self._update_main_view_chrome()
        if hasattr(self, "_lbl_top_title"):
            self._lbl_top_title.setText("英语助手")

    def _ensure_code_camp_panel(self) -> None:
        if self._code_camp_panel is not None:
            return
        idx = self._center_stack.indexOf(self._code_camp_placeholder)
        if idx < 0:
            idx = 3
        self._center_stack.removeWidget(self._code_camp_placeholder)
        try:
            from app.apps.code_camp.mini_panel import CodeCampMiniPanel

            panel = CodeCampMiniPanel(self._storage, self)
            self._center_stack.insertWidget(idx, panel)
            self._code_camp_panel = panel
        except Exception as e:  # noqa: BLE001
            err = QLabel(f"代码训练营加载失败：{e}")
            err.setStyleSheet("color:#ef4444; padding:16px;")
            self._center_stack.insertWidget(idx, err)
            self._code_camp_panel = err
        self._watch_for_edge_resize(self._code_camp_panel)

    def _select_code_camp_mode(self) -> None:
        self._close_agent_bottom_panel()
        self._right_side_mode = "code_camp"
        self._ensure_code_camp_panel()
        if hasattr(self._code_camp_panel, "ensure_loaded"):
            self._code_camp_panel.ensure_loaded()
        self._center_stack.setCurrentIndex(3)
        self._sync_tab_buttons()
        self._sync_right_side_tabs()
        self._update_main_view_chrome()

    def _bind_english_panel(self, panel) -> None:
        panel.word_added.connect(self._on_english_word_added)
        if hasattr(panel, "main_section_requested"):
            panel.main_section_requested.connect(self._request_main_english_section)

    def _request_main_english_section(self, section: str) -> None:
        """口语不在小窗里。先让出置顶，再请主应用打开对应页。"""
        self._yield_topmost()
        self.english_open_section.emit(str(section or ""))

    def _yield_topmost(self) -> None:
        flags = self.windowFlags()
        if not (flags & Qt.WindowStaysOnTopHint):
            return
        self._restore_stay_on_top = True
        self._suppress_topmost_restore = True
        self.setWindowFlags(flags & ~Qt.WindowStaysOnTopHint)
        self.show()
        self._suppress_topmost_restore = False

    def _on_english_word_added(self, word: dict) -> None:
        """英语助手数据写回 → 通知主应用（与主应用共享 ws 引用，内存已同步，这里只触发 UI 刷新）。"""
        self.english_data_changed.emit()

    def _set_english_ws(self, shared_ws: Dict[str, Any]) -> None:
        """将英语助手面板的 workspace 切换为与主应用共享的引用（保证完全同步）。

        仅在尚未共享时重建面板一次；已共享且为同一引用则跳过。
        """
        panel = self._english_panel
        if panel is not None and getattr(panel, "_shared", False) and panel._ws is shared_ws:
            return
        old = getattr(panel, "_ws", None) if panel is not None else None
        if isinstance(old, dict) and isinstance(shared_ws, dict) and old is not shared_ws:
            from app.common.shared_modules import load as load_shared

            if load_shared("english_workspace").would_wipe(old, shared_ws):
                return
        if panel is not None and hasattr(panel, "flush_pending"):
            panel.flush_pending()
        if panel is None:
            self._shared_ws = shared_ws
            return
        try:
            from app.apps.english_learning.widgets.english_assistant_panel import EnglishAssistantPanel

            new_panel = EnglishAssistantPanel(self._storage, self, ws=shared_ws)
            self._bind_english_panel(new_panel)
            idx = self._center_stack.indexOf(panel) if panel is not None else 2
            if idx < 0:
                idx = 2
            if panel is not None:
                self._center_stack.removeWidget(panel)
                panel.deleteLater()
            self._center_stack.insertWidget(idx, new_panel)
            self._english_panel = new_panel
            self._watch_for_edge_resize(new_panel)
            self._watch_english_edges(new_panel)
        except Exception:  # noqa: BLE001
            pass

    def document_chat_key(self) -> str:
        if self._hides_document():
            return ""
        ed = self._current_editor()
        if ed is None:
            return ""
        nf = str(ed.property("notebook_file_id") or "").strip()
        if nf:
            return f"nb:{nf}"
        lk = str(ed.property("scratch_link_key") or "").strip()
        if lk:
            return lk
        tid = self._tab_id_for_editor(ed)
        return f"scratch:{tid}" if tid else ""

    def document_context_for_agent(self) -> Dict[str, Any]:
        ed = self._current_editor()
        if ed is None:
            return {}
        key = self.document_chat_key()
        idx = self._tabs.currentIndex()
        title = self._tabs.tabText(idx) if idx >= 0 else "未命名"
        html = ed.export_html_for_storage()
        plain = editor_plain_text(ed)
        if len(plain) > 4000:
            plain = plain[:3999] + "…"
        return {"chat_key": key, "title": title, "plain_text": plain, "html": html}

    def propose_document_edit(self, action: Dict[str, Any]) -> None:
        if not isinstance(action, dict) or action.get("action") != "propose_edit":
            return
        key = str(action.get("chat_key") or "").strip()
        if key and key != self.document_chat_key():
            return
        ed = self._current_editor()
        if ed is None:
            return
        self._inline_diff.show_proposal(ed, action)

    def _on_agent_document_edit_proposed(self, action: object) -> None:
        if isinstance(action, dict):
            self.propose_document_edit(action)

    def _on_document_diff_accepted(self, action: object) -> None:
        if not isinstance(action, dict):
            return
        ed = self._current_editor()
        if ed is None:
            return
        ed.document().setModified(True)
        self._on_editor_changed()

    def _notebook_role_and_model(self) -> tuple:
        from app.common.model_resolve import resolve_model_for_role

        roles = self._storage.load_system_roles()
        role_cfg = next((r for r in roles if str(r.get("id", "")) == "sys_notebook_master"), None)
        if not isinstance(role_cfg, dict):
            return {}, {}
        config = self._storage.load_config()
        models = self._storage.load_models()
        resolved = resolve_model_for_role(role_cfg, models, config, require_api_key=True)
        if isinstance(resolved, dict) and resolved:
            model_cfg = {str(k): str(v) for k, v in resolved.items()}
            return role_cfg, model_cfg
        return role_cfg, {}

    def _refresh_agent_chat_panel(self) -> None:
        role_cfg, model_cfg = self._notebook_role_and_model()
        if not role_cfg:
            return
        ctx = self.document_context_for_agent()
        dk = str(ctx.get("chat_key") or "").strip() or "scratch:pending"
        self._agent_chat_panel.configure(
            role_cfg=role_cfg,
            model_cfg=model_cfg,
            document_chat_key=dk,
            document_context=ctx,
            app_id="scratchpad",
        )

    def _open_agent_bottom_panel(self) -> None:
        if self._agent_bottom_open:
            return
        if self._hides_document():
            self._center_stack.setCurrentIndex(0)
            self._right_side_mode = "none"
            self._sync_tab_buttons()
            self._sync_right_side_tabs()
        self._agent_bottom_open = True
        self._agent_bottom_wrap.setFixedHeight(_SP_AGENT_BOTTOM_H)
        self._agent_bottom_wrap.setVisible(True)
        self._refresh_agent_chat_panel()
        self._sync_agent_dialog_button()

    def _close_agent_bottom_panel(self) -> None:
        if not self._agent_bottom_open:
            return
        self._agent_bottom_open = False
        self._agent_bottom_wrap.setFixedHeight(0)
        self._agent_bottom_wrap.setVisible(False)
        self._sync_agent_dialog_button()

    def _toggle_agent_bottom_panel(self) -> None:
        if self._agent_bottom_open:
            self._close_agent_bottom_panel()
            return
        self._open_agent_bottom_panel()

    def _sync_agent_dialog_button(self) -> None:
        if not hasattr(self, "_btn_agent_dialog"):
            return
        open_ = self._agent_bottom_open and not self._is_task_mode()
        self._btn_agent_dialog.blockSignals(True)
        self._btn_agent_dialog.setChecked(open_)
        self._btn_agent_dialog.blockSignals(False)
        accent = "#93C5FD" if open_ else _SP_PRIMARY
        self._btn_agent_dialog.setStyleSheet(
            f"QPushButton {{ background:transparent; color:{accent}; border:none; "
            f"font-size:{FONT_MD}px; font-weight:{'800' if open_ else '600'}; padding:0 6px; min-width:0; }}"
            f"QPushButton:hover {{ color:#BFDBFE; }}"
        )

    def _update_main_view_chrome(self) -> None:
        task = self._is_task_mode()
        english = self._is_english_mode()
        code_camp = self._is_code_camp_mode()
        routine = self._is_routine_mode()
        hide_doc = task or english or code_camp or routine
        for w in (
            self._btn_open,
            self._btn_add_tab,
            self._btn_save,
            self._btn_save_as,
            self._btn_agent_dialog,
            self._lbl_save_state,
            self._doc_toolbar_wrap,
            self._doc_bottom_wrap,
            self._doc_editor_column,
        ):
            if w is not None:
                w.setVisible(not hide_doc)
        if task or routine:
            self._close_agent_bottom_panel()
        self._sync_agent_dialog_button()
        title = "全部笔记"
        if task:
            title = "任务系统"
        elif routine:
            title = "作息"
        elif english:
            title = "英语助手"
        elif code_camp:
            title = "代码训练营"
        else:
            idx = self._tabs.currentIndex()
            title = self._tabs.tabText(idx) if idx >= 0 else "全部笔记"
        if hasattr(self, "_drag_bar_title") and not bool(self._drag_bar_title.property("_title_editing")):
            self._drag_bar_title.setText(title)
        if not hasattr(self, "_lbl_top_title"):
            return
        self._lbl_top_title.setText(title)

    def _begin_document_title_edit(self) -> None:
        if self._hides_document():
            return
        if not hasattr(self, "_drag_bar_title"):
            return
        from app.common.typography import FONT_H2
        from app.common.widgets.inline_title import begin_inline_title_edit

        begin_inline_title_edit(
            self._drag_bar_title,
            self._commit_document_title,
            font_px=FONT_H2,
            max_len=80,
        )

    def _commit_document_title(self, title: str) -> None:
        idx = self._tabs.currentIndex()
        if idx < 0:
            return
        self.rename_tab_at(idx, title, notify_notebook=True)

    def rename_linked_title(
        self,
        *,
        link_key: str = "",
        notebook_file_id: str = "",
        title: str = "",
        notify_notebook: bool = False,
    ) -> bool:
        key = str(link_key or "").strip()
        nf = str(notebook_file_id or "").strip()
        for i in range(self._tabs.count()):
            widget = self._tabs.widget(i)
            if isinstance(widget, KnowledgeContentEdit) and self._tab_link_matches(widget, key, nf):
                self.rename_tab_at(i, title, notify_notebook=notify_notebook)
                return True
        return False

    def rename_tab_at(self, index: int, title: str, *, notify_notebook: bool) -> None:
        if index < 0 or index >= self._tabs.count():
            return
        cleaned = str(title or "").strip()[:80] or "未命名"
        self._tabs.setTabText(index, cleaned)
        self._sync_tab_buttons()
        self._update_main_view_chrome()
        self._persist_layout_snapshot()
        if not notify_notebook:
            return
        widget = self._tabs.widget(index)
        if not isinstance(widget, KnowledgeContentEdit):
            return
        nf = str(widget.property("notebook_file_id") or "").strip()
        lk = str(widget.property("scratch_link_key") or "").strip()
        if not lk and nf:
            lk = f"nb:{nf}"
        notebook = self._find_notebook_window()
        if notebook is not None and (nf or lk):
            notebook.apply_external_title(nf, lk, cleaned)

    def _sync_right_side_tabs(self) -> None:
        tab_pad = "padding:2px 1px;"
        tab_font = f"font-size:{FONT_XS}px;"
        active_right_css = (
            f"QPushButton {{ background:{_SP_CARD}; color:{_SP_TEXT}; border:1px solid {_SP_BORDER}; "
            f"border-left:none; border-top-right-radius:6px; border-bottom-right-radius:6px; "
            f"{tab_pad} {tab_font} font-weight:700; }}"
        )
        idle_css = (
            f"QPushButton {{ background:transparent; color:{_SP_MUTED}; border:none; "
            f"{tab_pad} {tab_font} font-weight:600; }}"
            f"QPushButton:hover {{ color:{_SP_TEXT}; }}"
        )
        if hasattr(self, "_btn_task_tab"):
            task_active = self._right_side_mode == "task"
            self._btn_task_tab.setChecked(task_active)
            self._btn_task_tab.setStyleSheet(active_right_css if task_active else idle_css)
        if hasattr(self, "_btn_english_tab"):
            english_active = self._right_side_mode == "english"
            self._btn_english_tab.blockSignals(True)
            self._btn_english_tab.setChecked(english_active)
            self._btn_english_tab.blockSignals(False)
            self._btn_english_tab.setStyleSheet(active_right_css if english_active else idle_css)
        if hasattr(self, "_btn_code_camp_tab"):
            camp_active = self._right_side_mode == "code_camp"
            self._btn_code_camp_tab.blockSignals(True)
            self._btn_code_camp_tab.setChecked(camp_active)
            self._btn_code_camp_tab.blockSignals(False)
            self._btn_code_camp_tab.setStyleSheet(active_right_css if camp_active else idle_css)
        if hasattr(self, "_btn_routine_tab"):
            routine_active = self._right_side_mode == "routine"
            self._btn_routine_tab.blockSignals(True)
            self._btn_routine_tab.setChecked(routine_active)
            self._btn_routine_tab.blockSignals(False)
            self._btn_routine_tab.setStyleSheet(active_right_css if routine_active else idle_css)

    def _sync_right_task_tab(self) -> None:
        self._sync_right_side_tabs()

    def _watch_for_edge_resize(self, widget: QWidget) -> None:
        widget.setMouseTracking(True)
        widget.installEventFilter(self)

    def _watch_edge_only(self, widget: QWidget) -> None:
        """英语面板内部控件盖住窗口边缘时，仍能拖边改宽度。不改内部光标。"""
        if widget is None or bool(widget.property("_sp_edge_only")):
            return
        widget.setProperty("_sp_edge_only", True)
        widget.setMouseTracking(True)
        widget.installEventFilter(self)
        view = getattr(widget, "viewport", None)
        if callable(view):
            vp = view()
            if isinstance(vp, QWidget) and not bool(vp.property("_sp_edge_only")):
                vp.setProperty("_sp_edge_only", True)
                vp.setMouseTracking(True)
                vp.installEventFilter(self)

    def _watch_english_edges(self, root: QWidget) -> None:
        if root is None:
            return
        for child in root.findChildren(QWidget):
            self._watch_edge_only(child)

    def _schedule_round_mask(self) -> None:
        if self._edge_resize_active or self._dragging:
            return
        self._mask_timer.start()

    def _apply_round_mask(self) -> None:
        if self._edge_resize_active or self._dragging:
            return
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), _SP_RADIUS, _SP_RADIUS)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def _schedule_geometry_persist(self) -> None:
        if self._loading:
            return
        self._geom_persist_timer.stop()
        self._geom_persist_timer.start()

    def _flush_geometry_persist(self) -> None:
        self._persist_layout_snapshot()

    def _tab_id_for_editor(self, ed: KnowledgeContentEdit) -> str:
        return str(ed.property("scratch_tab_id") or "")

    def _tab_html_for_persist(self, ed: KnowledgeContentEdit) -> str:
        tid = self._tab_id_for_editor(ed)
        html = ed.export_html_for_storage()
        if tid:
            self._tab_content_cache[tid] = html
        return html

    def _find_notebook_window(self) -> Optional[Any]:
        # 单例小窗 parent 常为 None，从顶层窗口里找内嵌记事本
        try:
            from PySide2.QtWidgets import QApplication

            for w in QApplication.topLevelWidgets():
                found = self._find_notebook_in_widget(w)
                if found is not None:
                    return found
        except Exception:
            pass
        return None

    @staticmethod
    def _find_notebook_in_widget(root: QWidget) -> Optional[Any]:
        from app.apps.notebook.notebook_app_window import NotebookAppWindow

        if isinstance(root, NotebookAppWindow):
            return root
        for child in root.findChildren(NotebookAppWindow):
            return child
        return None

    def _has_notebook_sync(self) -> bool:
        return self._find_notebook_window() is not None

    def _attach_notebook_sync(self, parent: QWidget) -> None:
        """绑定文稿主界面：小窗保存 → 主区即时更新；主区保存 → 小窗即时更新。"""
        from app.apps.notebook.notebook_app_window import NotebookAppWindow

        p: Optional[QWidget] = parent
        while p is not None:
            if isinstance(p, NotebookAppWindow):
                flag = f"nb_sync_{id(p)}"
                if not bool(self.property(flag)):
                    self.notebookSaved.connect(p._reload_workspace_tree)
                    self.documentPushed.connect(p._on_scratchpad_document_pushed)
                    self.setProperty(flag, True)
                return
            p = p.parent()
        # parent 不是 NotebookAppWindow 时（例如 MainWindow），仍尝试挂到内嵌页
        found = self._find_notebook_in_widget(parent) if parent is not None else self._find_notebook_window()
        if found is not None:
            flag = f"nb_sync_{id(found)}"
            if not bool(self.property(flag)):
                self.notebookSaved.connect(found._reload_workspace_tree)
                self.documentPushed.connect(found._on_scratchpad_document_pushed)
                self.setProperty(flag, True)

    @staticmethod
    def _tab_link_matches(
        w: KnowledgeContentEdit,
        link_key: str,
        notebook_file_id: str,
    ) -> bool:
        key = (link_key or "").strip()
        nf = (notebook_file_id or "").strip()
        wk = str(w.property("scratch_link_key") or "").strip()
        tid = str(w.property("scratch_tab_id") or "")
        w_nf = str(w.property("notebook_file_id") or "").strip()
        scratch_suffix = ""
        if key.startswith("scratch:") and ":" in key:
            scratch_suffix = key.split(":", 1)[1]
        nb_suffix = ""
        if key.startswith("nb:") and ":" in key:
            nb_suffix = key.split(":", 1)[1].strip()
        if not key and nf:
            key = f"nb:{nf}"
            nb_suffix = nf
        return bool(
            key
            and (
                wk == key
                or (scratch_suffix and tid == scratch_suffix)
                or (nb_suffix and w_nf == nb_suffix)
                or (nf and w_nf == nf)
            )
        )

    def sync_tab_from_external(
        self,
        *,
        link_key: str = "",
        notebook_file_id: str = "",
        html: str = "",
        title: str = "",
    ) -> None:
        """主应用保存后，刷新小窗对应页签；小窗有未保存修改时不覆盖。"""
        if self._loading:
            return
        key = (link_key or "").strip()
        nf = (notebook_file_id or "").strip()
        if not key and nf:
            key = f"nb:{nf}"
        if not key and not nf:
            return
        display_title = (title or "").strip()[:32] or "未命名"
        incoming = str(html or "")
        for i in range(self._tabs.count()):
            w = self._tabs.widget(i)
            if not isinstance(w, KnowledgeContentEdit):
                continue
            if not self._tab_link_matches(w, key, nf):
                continue
            if self._is_editor_dirty(w):
                current = w.export_html_for_storage()
                if current != incoming:
                    return
            self._record_tab_undo_snapshot(w)
            self._apply_html_to_editor(w, incoming)
            if nf:
                w.setProperty("notebook_file_id", nf)
            if key:
                w.setProperty("scratch_link_key", key)
            if display_title:
                self._tabs.setTabText(i, display_title)
            if i == self._tabs.currentIndex() and not self._hides_document() and hasattr(self, "_lbl_top_title"):
                self._lbl_top_title.setText(display_title)
            self._mark_editor_baseline(w)
            self._update_save_state_label()
            self._sync_tab_buttons()
            return
        if html.strip():
            self.open_linked_tab(
                link_key=key,
                title=display_title,
                initial_html=html,
                notebook_file_id=nf,
            )

    def _record_tab_undo_snapshot(self, ed: KnowledgeContentEdit) -> None:
        tid = self._tab_id_for_editor(ed)
        if not tid:
            return
        stack = self._tab_undo_snapshots.setdefault(tid, [])
        stack.append(ed.export_html_for_storage())
        if len(stack) > 40:
            stack.pop(0)

    def _undo_current_tab(self) -> None:
        ed = self._current_editor()
        if ed is None:
            return
        if ed.document().isUndoAvailable():
            ed.undo()
            return
        tid = self._tab_id_for_editor(ed)
        stack = self._tab_undo_snapshots.get(tid) or []
        if not stack:
            return
        html = stack.pop()
        self._apply_html_to_editor(ed, html)

    def _toggle_paste_mode(self, checked: bool) -> None:
        ed = self._current_editor()
        if ed is not None:
            ed.setProperty("preserve_rich_paste", bool(checked))
        self._btn_paste_mode.setText("粘贴保留格式" if checked else "粘贴纯文本")

    @staticmethod
    def _apply_html_to_editor(ed: KnowledgeContentEdit, html: str) -> None:
        raw = str(html or "")
        ed.blockSignals(True)
        try:
            if raw.strip() and ("<" in raw and ">" in raw):
                ed.load_html_from_storage(raw)
            else:
                ed.setPlainText(raw)
                if ed.uses_block_indent():
                    ed.migrate_leading_tabs_to_block_indent()
        finally:
            ed.blockSignals(False)

    def _notify_main_document_pushed(self) -> None:
        ed = self._current_editor()
        if ed is None:
            return
        idx = self._tabs.currentIndex()
        title = self._tabs.tabText(idx) if idx >= 0 else ""
        nf = str(ed.property("notebook_file_id") or "").strip()
        lk = str(ed.property("scratch_link_key") or "").strip()
        if not nf and not lk:
            return
        html = ed.export_html_for_storage()
        self.documentPushed.emit(nf, lk, title, html)

    def _editor_is_notebook_linked(self, ed: Optional[KnowledgeContentEdit]) -> bool:
        if ed is None:
            return False
        return bool(str(ed.property("notebook_file_id") or "").strip())

    def _should_notify_main_on_push(self, ed: Optional[KnowledgeContentEdit]) -> bool:
        if ed is None:
            return False
        if self._editor_is_notebook_linked(ed):
            return True
        return bool(str(ed.property("scratch_link_key") or "").strip())

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        self._connect_screen_changed()

    def _connect_screen_changed(self) -> None:
        if self._screen_changed_connected:
            return
        handle = self.windowHandle()
        if handle is None:
            QTimer.singleShot(0, self._connect_screen_changed)
            return
        handle.screenChanged.connect(self._on_window_screen_changed)
        self._screen_changed_connected = True

    def _on_window_screen_changed(self, *_args) -> None:
        self.clearMask()
        if self._dragging or self._system_moving or self._edge_resize_active or self._drag_size_lock is not None:
            return
        QTimer.singleShot(0, self._settle_on_screen)

    def _screen_work_rects(self) -> List[QRect]:
        rects: List[QRect] = []
        for screen in QGuiApplication.screens():
            bounds = screen.availableGeometry()
            if bounds.width() > 0 and bounds.height() > 0:
                rects.append(QRect(bounds))
        return rects

    def _settle_on_screen(self) -> None:
        """松手后：横跨两屏的保持原位；整窗落在更小的那块屏上时，才缩到这块屏里。"""
        if self._restoring_drag_size or self._edge_resize_active or self._dragging or self._system_moving:
            return
        screens = self._screen_work_rects()
        if not screens:
            return
        current = QRect(self.geometry())
        touched = [screen for screen in screens if current.intersects(screen)]
        floor_w = _SP_MIN_W
        floor_h = _SP_MIN_H
        if len(touched) == 1:
            floor_w = min(_SP_MIN_W, touched[0].width())
            floor_h = min(_SP_MIN_H, touched[0].height())
            if self.minimumWidth() != floor_w or self.minimumHeight() != floor_h:
                self.setMinimumSize(floor_w, floor_h)
        fitted = settle_window_rect(current, screens, max(self.minimumWidth(), 200), max(self.minimumHeight(), 160))
        if fitted == self.geometry():
            self._schedule_round_mask()
            return
        self._restoring_drag_size = True
        try:
            self.clearMask()
            self.setGeometry(fitted)
        finally:
            self._restoring_drag_size = False
        self._schedule_round_mask()

    def _clamp_window_geometry(self, x: int, y: int, w: int, h: int) -> QRect:
        """恢复上次位置时使用。跨屏的矩形留在原处，只有整窗超出单屏时才收进去。"""
        min_w = max(self.minimumWidth(), 200)
        min_h = max(self.minimumHeight(), 160)
        return settle_window_rect(
            QRect(int(x), int(y), max(int(w), min_w), max(int(h), min_h)),
            self._screen_work_rects(),
            min_w,
            min_h,
        )

    def _hit_resize_edges(self, pos: QPoint) -> int:
        m = self._resize_margin
        ww, hh = self.width(), self.height()
        edges = 0
        if pos.x() <= m:
            edges |= _RSZ_LEFT
        if pos.x() >= ww - m:
            edges |= _RSZ_RIGHT
        if pos.y() <= m:
            edges |= _RSZ_TOP
        if pos.y() >= hh - m:
            edges |= _RSZ_BOTTOM
        return edges

    def _edges_at_global(self, global_pos: QPoint) -> int:
        return self._hit_resize_edges(self.mapFromGlobal(global_pos))

    def _sync_chrome_cursor_at(self, watched: QWidget, global_pos: QPoint) -> None:
        """侧栏等区域：贴窗口边缘时显示缩放光标，否则恢复默认箭头。"""
        if self._edge_resize_active or self._dragging:
            return
        edges = self._edges_at_global(global_pos)
        if edges:
            cursor = self._cursor_for_resize_edges(edges)
            self.setCursor(cursor)
            if watched is not self:
                watched.setCursor(cursor)
        else:
            if isinstance(watched, KnowledgeContentEdit):
                watched.setCursor(Qt.IBeamCursor)
                watched.viewport().setCursor(Qt.IBeamCursor)
            elif watched is not self:
                watched.unsetCursor()
            self.unsetCursor()

    def _begin_edge_resize(self, global_pos: QPoint) -> bool:
        edges = self._edges_at_global(global_pos)
        if not edges:
            return False
        self._edge_resize_active = True
        self._dragging = False
        self._resize_edges_mask = edges
        self._edge_resize_last_global = global_pos
        self.clearMask()
        return True

    def _finish_edge_resize(self, global_pos: QPoint) -> None:
        self._edge_resize_active = False
        self.setCursor(self._cursor_for_resize_edges(self._edges_at_global(global_pos)))
        self._settle_on_screen()
        self._schedule_geometry_persist()

    @staticmethod
    def _cursor_for_resize_edges(edges: int):
        if edges == 0:
            return Qt.ArrowCursor
        hor = bool(edges & (_RSZ_RIGHT | _RSZ_LEFT))
        ver = bool(edges & (_RSZ_TOP | _RSZ_BOTTOM))
        if hor and ver:
            if (edges & _RSZ_TOP) and (edges & _RSZ_RIGHT):
                return Qt.SizeBDiagCursor
            if (edges & _RSZ_TOP) and (edges & _RSZ_LEFT):
                return Qt.SizeFDiagCursor
            if (edges & _RSZ_BOTTOM) and (edges & _RSZ_RIGHT):
                return Qt.SizeFDiagCursor
            if (edges & _RSZ_BOTTOM) and (edges & _RSZ_LEFT):
                return Qt.SizeBDiagCursor
        if hor:
            return Qt.SizeHorCursor
        if ver:
            return Qt.SizeVerCursor
        return Qt.ArrowCursor

    def _apply_edge_resize_step(self, global_pos: QPoint) -> None:
        d = global_pos - self._edge_resize_last_global
        self._edge_resize_last_global = global_pos
        if abs(d.x()) > 240 or abs(d.y()) > 240:
            return
        g = self.geometry()
        x, y, w, h = g.x(), g.y(), g.width(), g.height()
        e = self._resize_edges_mask
        if e & _RSZ_LEFT:
            x += d.x()
            w -= d.x()
        if e & _RSZ_RIGHT:
            w += d.x()
        if e & _RSZ_TOP:
            y += d.y()
            h -= d.y()
        if e & _RSZ_BOTTOM:
            h += d.y()
        cr = clamp_resize_rect(
            x,
            y,
            w,
            h,
            self._screen_work_rects(),
            max(self.minimumWidth(), 200),
            max(self.minimumHeight(), 160),
        )
        self.setGeometry(cr)

    def _create_editor(self) -> KnowledgeContentEdit:
        ed = KnowledgeContentEdit()
        ed.setAcceptRichText(True)
        ed.setProperty("preserve_rich_paste", True)
        ed.setProperty("tab_indent_ascii", KnowledgeContentEdit.DEFAULT_TAB_ASCII)
        ed.setProperty("tab_indent_cjk", KnowledgeContentEdit.DEFAULT_TAB_CJK)
        ed.setProperty("tab_continue_on_enter", True)
        ed.setProperty("indent_mode", "block")
        ed.treeModeChanged.connect(self._sync_tree_mode_button_from_editor)
        ed.setPlaceholderText("支持文字、粘贴图片；Ctrl+S 保存；双击图片预览。")
        ed.setFont(font(FONT_BODY))
        ed.setStyleSheet(
            f"QTextEdit {{ font-size:{FONT_BODY}px; line-height:1.6; padding:12px; "
            f"background:{_SP_INPUT}; color:{_SP_TEXT}; border:none; border-radius:8px; }}"
        )
        ed.textChanged.connect(self._on_editor_changed)
        ed.cursorContextChanged.connect(self._on_editor_cursor_context)
        ed.compositionCommitted.connect(self._on_editor_composition_committed)
        self._watch_for_edge_resize(ed)
        return ed

    def _mark_editor_baseline(self, ed: KnowledgeContentEdit) -> None:
        tid = self._tab_id_for_editor(ed)
        if tid:
            self._tab_content_cache[tid] = ed.export_html_for_storage()
        ed.document().setModified(False)
        self._update_save_state_label()

    def _is_editor_dirty(self, ed: Optional[KnowledgeContentEdit]) -> bool:
        if ed is None:
            return False
        # 不要在每次按键时导出 HTML。导出会改写图片地址，又触发 textChanged，粘贴的图会变成破损图标。
        return ed.document().isModified()

    def _set_save_label(self, text: str, color: str, *, tip: str = "") -> None:
        if not hasattr(self, "_lbl_save_state"):
            return
        self._lbl_save_state.setText(text)
        self._lbl_save_state.setToolTip(tip)
        self._lbl_save_state.setStyleSheet(label_css(FONT_XS, color, weight=600))

    def _update_save_state_label(self) -> None:
        if not hasattr(self, "_lbl_save_state"):
            return
        ed = self._current_editor()
        if ed is None:
            self._lbl_save_state.setText("")
            self._lbl_save_state.setToolTip("")
            return
        if self._is_editor_dirty(ed):
            self._set_save_label(
                "未保存",
                "#FCA5A5",
                tip="Ctrl+S 写入草稿纸。已关联文稿会同时同步到记事本。",
            )
        else:
            self._set_save_label(
                "未修改",
                _SP_MUTED,
                tip="Ctrl+S 保存。未关联文稿只存在草稿纸，写入记事本请用「另存为」。",
            )

    def _confirm_discard_dirty(self, *, what: str = "关闭") -> bool:
        """有未保存修改时询问；返回 True 表示可继续（放弃或已保存）。"""
        dirty_tabs: List[str] = []
        for i in range(self._tabs.count()):
            w = self._tabs.widget(i)
            if isinstance(w, KnowledgeContentEdit) and self._is_editor_dirty(w):
                dirty_tabs.append(self._tabs.tabText(i) or f"页签{i + 1}")
        if not dirty_tabs:
            return True
        names = "、".join(dirty_tabs[:5])
        if len(dirty_tabs) > 5:
            names += "…"
        r = dark_confirm_discard(
            self,
            "未保存的内容",
            f"页签「{names}」有未保存的修改，确定要{what}吗？\n选择「保存并继续」将写入草稿纸记录。",
        )
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.Save:
            self._flush_persist()
            for i in range(self._tabs.count()):
                w = self._tabs.widget(i)
                if isinstance(w, KnowledgeContentEdit):
                    self._mark_editor_baseline(w)
        return True

    def _open_from_notebook(self) -> None:
        dlg = OpenFromNotebookDialog(self._storage, self)
        if dlg.exec_() != QDialog.Accepted:
            return
        fid = dlg.selected_file_id
        if not fid:
            return
        title = dlg.selected_title or "未命名"
        html = dlg.selected_html or ""
        self.open_linked_tab(
            link_key=f"nb:{fid}",
            title=title[:32],
            initial_html=html,
            notebook_file_id=fid,
        )

    def _on_editor_cursor_context(self) -> None:
        ed = self._current_editor()
        if ed is not None and ed.is_preedit_active():
            return
        self._format_pull_timer.stop()
        self._format_pull_timer.start(420)

    def _on_editor_composition_committed(self) -> None:
        self._apply_editor_side_effects()

    def _apply_editor_side_effects(self) -> None:
        self._update_save_state_label()
        self._char_count_timer.stop()
        self._char_count_timer.start(400)
        self._schedule_push_document_to_main()

    def _schedule_push_document_to_main(self) -> None:
        if self._loading:
            return
        ed = self._current_editor()
        if ed is None or not self._should_notify_main_on_push(ed):
            return
        self._doc_push_timer.stop()
        self._doc_push_timer.start()

    def _debounced_push_document_to_main(self) -> None:
        if self._loading:
            return
        ed = self._current_editor()
        if ed is None or not self._should_notify_main_on_push(ed):
            return
        self._notify_main_document_pushed()

    def _on_editor_changed(self) -> None:
        if self._loading:
            return
        ed = self._current_editor()
        if ed is not None and ed.is_preedit_active():
            return
        self._apply_editor_side_effects()

    def _merge_editors_into_workspace(self, ws: Dict[str, Any], *, force: bool = False) -> bool:
        """将带 notebook_file_id 的页签内容合并进工作区副本，不写盘。"""
        return _merge_notebook_items_into_workspace(ws, self._notebook_merge_items(force=force), force=force)

    def _notebook_merge_items(self, *, force: bool = False) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        for i in range(self._tabs.count()):
            w = self._tabs.widget(i)
            if not isinstance(w, KnowledgeContentEdit):
                continue
            nf = str(w.property("notebook_file_id") or "").strip()
            if not nf:
                continue
            items.append(
                {
                    "notebook_file_id": nf,
                    "html": self._tab_html_for_persist(w),
                    "title": (self._tabs.tabText(i) or "").strip()[:80] or "未命名",
                }
            )
        _ = force
        return items

    def _sync_notebook_workspace_from_editors(self, *, force: bool = False) -> List[str]:
        """将带 notebook_file_id 的页签内容写回记事本工作区；返回已更新的文稿 id。"""
        updated: List[str] = []
        ws = self._storage.load_notebook_workspace()
        if not self._merge_editors_into_workspace(ws, force=force):
            return updated
        self._storage.save_notebook_workspace(ws)
        for i in range(self._tabs.count()):
            w = self._tabs.widget(i)
            if isinstance(w, KnowledgeContentEdit):
                nf = str(w.property("notebook_file_id") or "").strip()
                if nf:
                    updated.append(nf)
        return updated

    def _emit_notebook_saved_for_current_tab(self) -> None:
        """仅在结构可能变化时调用；普通内容保存不要触发主树整树 reload。"""
        ed = self._current_editor()
        fid = str(ed.property("notebook_file_id") or "").strip() if ed is not None else ""
        self.notebookSaved.emit(fid)

    def _prepare_persist_payload(self, *, force: bool = False) -> tuple:
        merges = self._notebook_merge_items(force=force)
        # 已绑定主记事本时，工作区由主窗口内存树权威写入；
        # 小窗再从磁盘 RMW 整树会覆盖尚未落盘的新建节点。
        if self._has_notebook_sync():
            merges = []
        return self._collect_tabs(), merges

    def _kick_pending_persist(self) -> None:
        if not self._persist_pending:
            return
        force = bool(self._persist_pending_force)
        done = self._persist_pending_done
        fail = self._persist_pending_fail
        self._persist_pending = False
        self._persist_pending_force = False
        self._persist_pending_done = None
        self._persist_pending_fail = None
        QTimer.singleShot(0, lambda: self._start_persist_thread(force=force, on_done=done, on_fail=fail))

    def _start_persist_thread(
        self,
        *,
        force: bool = False,
        on_done: Optional[Any] = None,
        on_fail: Optional[Any] = None,
    ) -> None:
        if self._loading:
            return
        if self._persist_thread is not None and self._persist_thread.isRunning():
            self._persist_pending = True
            if force:
                self._persist_pending_force = True
            if on_done is not None:
                self._persist_pending_done = on_done
            if on_fail is not None:
                self._persist_pending_fail = on_fail
            return
        scratch_payload, notebook_merges = self._prepare_persist_payload(force=force)
        thread = _ScratchpadPersistThread(self._storage, scratch_payload, notebook_merges, force=force)
        self._persist_thread = thread

        def _finish() -> None:
            if on_done is not None:
                on_done()
            self._kick_pending_persist()

        def _fail(msg: str) -> None:
            print(f"[Scratchpad] 保存失败: {msg}")
            if on_fail is not None:
                on_fail(msg)
            self._kick_pending_persist()

        thread.finished_ok.connect(_finish)
        thread.failed.connect(_fail)
        thread.start()

    def _flush_persist(self) -> None:
        self._start_persist_thread(force=False)

    def _collect_tabs_layout_snapshot(self) -> Dict[str, Any]:
        """页签列表/几何快照：正文用上次基线缓存，避免几何或关页签时把未保存改动写盘。"""
        items: List[Dict[str, Any]] = []
        for i in range(self._tabs.count()):
            w = self._tabs.widget(i)
            if not isinstance(w, KnowledgeContentEdit):
                continue
            tid = str(w.property("scratch_tab_id") or _new_id("tab"))
            task_id = str(w.property("scratch_task_id") or "")
            if tid in self._tab_content_cache:
                content = self._tab_content_cache[tid]
            else:
                content = self._tab_html_for_persist(w)
            items.append(
                {
                    "id": tid,
                    "title": self._tabs.tabText(i),
                    "content": content,
                    "task_id": task_id,
                    "notebook_file_id": str(w.property("notebook_file_id") or ""),
                    "link_key": str(w.property("scratch_link_key") or ""),
                    "pinned": bool(w.property("scratch_pinned")),
                }
            )
        active = ""
        cur = self._tabs.currentWidget()
        if isinstance(cur, KnowledgeContentEdit):
            active = str(cur.property("scratch_tab_id") or "")
        g = self.geometry()
        return {
            "version": 1,
            "tabs": items,
            "active_tab": active,
            "window_geometry": [g.x(), g.y(), g.width(), g.height()],
        }

    def _persist_layout_snapshot(self) -> None:
        if self._loading:
            return
        if self._persist_thread is not None and self._persist_thread.isRunning():
            self._persist_pending = True
            return
        payload = self._collect_tabs_layout_snapshot()
        thread = _ScratchpadPersistThread(self._storage, payload, [], force=False)
        self._persist_thread = thread

        def _finish() -> None:
            if self._persist_pending:
                self._persist_pending = False
                QTimer.singleShot(0, self._persist_layout_snapshot)

        thread.finished_ok.connect(_finish)
        thread.failed.connect(lambda msg: print(f"[Scratchpad] 布局保存失败: {msg}"))
        thread.start()

    def _flush_persist_and_toast(self) -> None:
        if self._loading or self._hides_document():
            return
        self._set_save_label("保存中…", _SP_PRIMARY, tip="正在写入草稿纸")
        QTimer.singleShot(0, self._flush_persist_and_toast_now)

    def _flush_persist_and_toast_now(self) -> None:
        if self._loading or self._hides_document():
            self._update_save_state_label()
            return
        ed = self._current_editor()
        linked = self._editor_is_notebook_linked(ed)

        def _done() -> None:
            if ed is not None:
                self._mark_editor_baseline(ed)
            if self._should_notify_main_on_push(ed):
                self._notify_main_document_pushed()
            # 关联文稿：推动主窗口立即落盘，避免仅改内存、关闭后被旧远程数据盖掉
            if linked:
                nb = self._find_notebook_window()
                if nb is not None and hasattr(nb, "flush_workspace_now"):
                    try:
                        nb.flush_workspace_now()
                    except Exception:
                        pass
            if linked:
                self._set_save_label("已保存", "#86EFAC", tip="已写入记事本文稿，并同步草稿纸。")
            else:
                self._set_save_label(
                    "草稿已存",
                    _SP_MUTED,
                    tip="只写了草稿纸。要放进记事本文稿，请点「另存为」。",
                )

        def _fail(message: str) -> None:
            self._set_save_label("保存失败", "#FCA5A5", tip=message or "保存失败，请再按一次 Ctrl+S。")

        self._start_persist_thread(force=linked, on_done=_done, on_fail=_fail)

    def _pull_format_from_editor(self) -> None:
        ed = self._current_editor()
        if ed is None:
            return
        ps = ed.currentFont().pixelSize()
        if ps <= 0:
            ps = FONT_BODY
        self._font_size.blockSignals(True)
        self._font_size.setValue(max(FONT_XS, min(FONT_PAGE, ps)))
        self._font_size.blockSignals(False)

        cf = ed.textCursor().charFormat()
        fg = cf.foreground()
        qc = fg.color()
        if not qc.isValid():
            qc = QColor("#e2e8f0")
        self._color_picker.set_preview_color(qc)

        self._btn_bold.blockSignals(True)
        self._btn_bold.setChecked(cf.fontWeight() >= QFont.Bold)
        self._btn_bold.blockSignals(False)
        self._btn_italic.blockSignals(True)
        self._btn_italic.setChecked(cf.fontItalic())
        self._btn_italic.blockSignals(False)
        self._btn_under.blockSignals(True)
        self._btn_under.setChecked(bool(cf.fontUnderline()))
        self._btn_under.blockSignals(False)

    def _apply_chosen_color(self, color: object) -> None:
        if not isinstance(color, QColor) or not color.isValid():
            return
        ed = self._current_editor()
        if ed is None:
            return
        cur = ed.textCursor()
        fmt = QTextCharFormat()
        fmt.setForeground(color)
        cur.mergeCharFormat(fmt)
        ed.mergeCurrentCharFormat(fmt)
        self._color_picker.set_preview_color(color)

    def _sync_tree_mode_button_from_editor(self, _on: Optional[bool] = None) -> None:
        if not hasattr(self, "_btn_tree_mode"):
            return
        ed = self._current_editor()
        checked = ed.is_tree_mode_enabled() if ed is not None else False
        self._btn_tree_mode.blockSignals(True)
        self._btn_tree_mode.setChecked(checked)
        self._btn_tree_mode.blockSignals(False)

    def _on_tree_mode_toggled(self, checked: bool) -> None:
        if self._loading:
            return
        ed = self._current_editor()
        if ed is None:
            return
        if checked:
            ed.apply_tree_format_to_selection()
            ed.set_tree_mode(True)
        else:
            ed.set_tree_mode(False)

    def _toggle_bold(self, checked: bool) -> None:
        if self._loading:
            return
        ed = self._current_editor()
        if ed is None:
            return
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Bold if checked else QFont.Normal)
        cur = ed.textCursor()
        cur.mergeCharFormat(fmt)
        ed.mergeCurrentCharFormat(fmt)

    def _toggle_italic(self, checked: bool) -> None:
        if self._loading:
            return
        ed = self._current_editor()
        if ed is None:
            return
        fmt = QTextCharFormat()
        fmt.setFontItalic(checked)
        cur = ed.textCursor()
        cur.mergeCharFormat(fmt)
        ed.mergeCurrentCharFormat(fmt)

    def _toggle_underline(self, checked: bool) -> None:
        if self._loading:
            return
        ed = self._current_editor()
        if ed is None:
            return
        fmt = QTextCharFormat()
        fmt.setFontUnderline(checked)
        cur = ed.textCursor()
        cur.mergeCharFormat(fmt)
        ed.mergeCurrentCharFormat(fmt)

    def _apply_font_size_from_spin(self) -> None:
        if self._loading:
            return
        ed = self._current_editor()
        if ed is None:
            return
        cur = ed.textCursor()
        fmt = QTextCharFormat()
        fmt.setFontPixelSize(self._font_size.value())
        cur.mergeCharFormat(fmt)
        ed.mergeCurrentCharFormat(fmt)

    def _update_char_count(self) -> None:
        ed = self._current_editor()
        if ed is None:
            if hasattr(self, "_lbl_chars_bottom"):
                self._lbl_chars_bottom.setText("共计 0 字")
            return
        cur = ed.textCursor()
        if cur.hasSelection():
            raw = cur.selectedText()
            raw = raw.replace("\u2029", "").replace("\n", "")
            n = len(raw)
        else:
            n = max(0, ed.document().characterCount() - 1)
        if hasattr(self, "_lbl_chars_bottom"):
            self._lbl_chars_bottom.setText(f"共计 {n} 字")

    def _open_task_from_panel(self, task: Dict[str, Any]) -> None:
        self.add_task_tab(
            str(task.get("id", "") or ""),
            str(task.get("title", "任务") or "任务"),
            str(task.get("content", "") or ""),
        )

    def _add_blank_tab(self) -> None:
        ed = self._create_editor()
        ed.setProperty("scratch_tab_id", _new_id("tab"))
        ed.setProperty("scratch_task_id", "")
        ed.setProperty("notebook_file_id", "")
        ed.setProperty("scratch_link_key", "")
        self._tabs.addTab(ed, "未命名")
        self._select_doc_tab(self._tabs.count() - 1)
        self._sync_tab_buttons()

    def _on_tab_changed(self, _index: int) -> None:
        if self._hides_document():
            return
        self._sync_tab_buttons()
        idx = self._tabs.currentIndex()
        tab_title = self._tabs.tabText(idx) if idx >= 0 else "草稿纸"
        if hasattr(self, "_lbl_top_title"):
            self._lbl_top_title.setText(tab_title or "全部笔记")
        self._on_editor_cursor_context()
        self._update_char_count()
        self._update_main_view_chrome()
        self._sync_tree_mode_button_from_editor()
        if self._agent_bottom_open:
            self._refresh_agent_chat_panel()

    def _current_editor(self) -> Optional[KnowledgeContentEdit]:
        w = self._tabs.currentWidget()
        return w if isinstance(w, KnowledgeContentEdit) else None

    def _on_tab_button_menu(self, index: int, pos) -> None:
        w = self._tabs.widget(index)
        pinned = bool(isinstance(w, KnowledgeContentEdit) and w.property("scratch_pinned"))
        menu = QMenu(self)
        if pinned:
            act = menu.addAction("取消固定在左侧")
        else:
            act = menu.addAction("固定在左侧")
        chosen = menu.exec_(self._tab_btns[index].mapToGlobal(pos))
        if chosen is None:
            return
        if not isinstance(w, KnowledgeContentEdit):
            return
        w.setProperty("scratch_pinned", not pinned)

    def _side_tab_label_text(self, title: str) -> tuple[str, str]:
        """返回 (竖排显示文本, 完整标题用于 tooltip)。"""
        full = (title or "").strip() or "未命名"
        max_chars = _SP_SIDE_TAB_MAX_CHARS
        if len(full) <= max_chars:
            show_chars = full
        elif max_chars <= 1:
            show_chars = "…"
        else:
            show_chars = full[: max_chars - 1] + "…"
        show = "\n".join(show_chars)
        return show, full

    @staticmethod
    def _widget_alive(w: Optional[QWidget]) -> bool:
        if w is None:
            return False
        try:
            w.objectName()
        except RuntimeError:
            return False
        return True

    def _tab_buttons_reusable(self) -> bool:
        n = self._tabs.count()
        if len(self._tab_btns) != n or len(self._tab_seps) != n:
            return False
        for i, btn in enumerate(self._tab_btns):
            if not self._widget_alive(btn):
                return False
            sep = self._tab_seps[i]
            if i == 0:
                if sep is not None:
                    return False
            elif not self._widget_alive(sep):
                return False
        return True

    def _side_tab_styles(self) -> tuple:
        tab_pad = "padding:2px 1px;"
        tab_font = f"font-size:{FONT_XS}px;"
        active_css = (
            f"QPushButton {{ background:{_SP_CARD}; color:{_SP_TEXT}; border:1px solid {_SP_BORDER}; "
            f"border-right:none; border-top-left-radius:6px; border-bottom-left-radius:6px; "
            f"{tab_pad} {tab_font} font-weight:700; }}"
        )
        idle_css = (
            f"QPushButton {{ background:transparent; color:{_SP_MUTED}; border:none; "
            f"{tab_pad} {tab_font} font-weight:600; }}"
            f"QPushButton:hover {{ color:{_SP_TEXT}; }}"
        )
        return active_css, idle_css

    def _paint_side_tab(
        self,
        index: int,
        btn: QPushButton,
        sep: Optional[QWidget],
        active_css: str,
        idle_css: str,
        current: int,
        doc_mode: bool,
    ) -> None:
        raw_title = self._tabs.tabText(index)
        label_text, tip_title = self._side_tab_label_text(raw_title)
        btn.setText(label_text)
        btn.setToolTip(tip_title)
        is_active = doc_mode and (index == current)
        btn.setChecked(is_active)
        btn.setStyleSheet(active_css if is_active else idle_css)
        if isinstance(sep, _SideTabSeparator):
            sep.set_gap_shown((index - 1) != current and index != current)

    def _restore_tab_scroll(self, value: int) -> None:
        if self._tab_scroll is None:
            return
        bar = self._tab_scroll.verticalScrollBar()

        def _apply() -> None:
            bar.setValue(min(max(0, value), bar.maximum()))

        _apply()
        QTimer.singleShot(0, _apply)

    def _sync_tab_buttons(self) -> None:
        active_css, idle_css = self._side_tab_styles()
        current = self._tabs.currentIndex()
        doc_mode = not self._hides_document()
        # 只改选中样式，不拆掉按钮。拆掉会把滚动条打回顶部，双击关不掉底部页签。
        if self._tab_buttons_reusable():
            for i, btn in enumerate(self._tab_btns):
                self._paint_side_tab(i, btn, self._tab_seps[i], active_css, idle_css, current, doc_mode)
            return
        scroll_value = 0
        if self._tab_scroll is not None:
            scroll_value = self._tab_scroll.verticalScrollBar().value()
        while self._tab_items_layout.count():
            item = self._tab_items_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._tab_btns = []
        self._tab_seps = []
        for i in range(self._tabs.count()):
            sep: Optional[QWidget] = None
            if i > 0:
                sep = _SideTabSeparator()
                self._tab_items_layout.addWidget(sep, 0, Qt.AlignRight | Qt.AlignTop)
            raw_title = self._tabs.tabText(i)
            label_text, _tip = self._side_tab_label_text(raw_title)
            btn = _SideTabButton(label_text)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedSize(_SP_SIDE_TAB_W, _SP_SIDE_TAB_H)
            btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            btn.setCheckable(True)
            btn.setContextMenuPolicy(Qt.CustomContextMenu)
            btn.customContextMenuRequested.connect(lambda p, idx=i: self._on_tab_button_menu(idx, p))
            btn.clicked.connect(lambda _=False, idx=i: self._select_doc_tab(idx))
            if i != 0:
                btn.doubleClicked.connect(lambda idx=i: self._close_tab_if_unpinned(idx))
            self._paint_side_tab(i, btn, sep, active_css, idle_css, current, doc_mode)
            self._tab_seps.append(sep)
            self._tab_btns.append(btn)
            self._tab_items_layout.addWidget(btn, 0, Qt.AlignRight | Qt.AlignTop)
        self._tab_items_layout.addStretch(1)
        self._refresh_tab_sidebar()
        self._restore_tab_scroll(scroll_value)

    def _refresh_tab_sidebar(self) -> None:
        if not hasattr(self, "_tab_items_wrap"):
            return
        self._tab_items_wrap.adjustSize()
        if hasattr(self, "_tab_scroll"):
            self._tab_scroll.updateGeometry()

    def _ensure_default_tab(self) -> None:
        if self._tabs.count() == 0:
            ed = self._create_editor()
            tab_id = _new_id("tab")
            ed.setProperty("scratch_tab_id", tab_id)
            ed.setProperty("scratch_task_id", "")
            ed.setProperty("notebook_file_id", "")
            ed.setProperty("scratch_link_key", "")
            self._tabs.addTab(ed, "草稿纸")
            self._tabs.setCurrentIndex(0)
            return
        if not (self._tabs.tabText(0) or "").strip():
            self._tabs.setTabText(0, "草稿纸")
        base = self._tabs.widget(0)
        if isinstance(base, KnowledgeContentEdit):
            base.setProperty("scratch_link_key", "")
            base.setProperty("scratch_task_id", "")
            base.setProperty("notebook_file_id", "")

    def _close_tab_if_unpinned(self, idx: int) -> None:
        w = self._tabs.widget(idx)
        if isinstance(w, KnowledgeContentEdit) and bool(w.property("scratch_pinned")):
            dark_information(self, "提示", "该页已固定在左侧，双击不会关闭。右键可取消固定。")
            return
        self._close_tab(idx)

    def _close_tab(self, idx: int) -> None:
        if idx < 0 or idx >= self._tabs.count():
            return
        if idx == 0:
            dark_information(self, "提示", "草稿纸页签固定为第一位，不能关闭。")
            return
        w = self._tabs.widget(idx)
        if isinstance(w, KnowledgeContentEdit) and self._is_editor_dirty(w):
            if not self._confirm_discard_dirty(what="关闭该页签"):
                return
        if isinstance(w, KnowledgeContentEdit):
            tid = self._tab_id_for_editor(w)
            if tid:
                self._tab_content_cache.pop(tid, None)
        self._tabs.removeTab(idx)
        if isinstance(w, QWidget):
            w.deleteLater()
        self._ensure_default_tab()
        self._sync_tab_buttons()
        self._persist_layout_snapshot()

    def _sync_load_overlay_geometry(self) -> None:
        if not hasattr(self, "_load_overlay") or not hasattr(self, "_center_outer"):
            return
        self._load_overlay.setGeometry(self._center_outer.rect())
        self._load_overlay.raise_()

    def _show_load_overlay(self, message: str = "正在加载草稿…") -> None:
        self._load_center.set_text(message)
        self._sync_load_overlay_geometry()
        self._load_overlay.show()
        self._load_overlay.raise_()

    def _hide_load_overlay(self) -> None:
        if hasattr(self, "_load_overlay"):
            self._load_overlay.hide()

    def _restore_from_storage(self) -> None:
        if self._load_thread is not None and self._load_thread.isRunning():
            return
        self._loading = True
        self._show_load_overlay("正在加载草稿…")
        self._load_thread = _ScratchpadLoadThread(self._storage)
        self._load_thread.loaded.connect(self._on_scratchpad_data_loaded)
        self._load_thread.failed.connect(self._on_scratchpad_load_failed)
        self._load_thread.start()

    def _on_scratchpad_load_failed(self, _message: str) -> None:
        self._hide_load_overlay()
        self._loading = False
        self._tabs.blockSignals(True)
        try:
            self._ensure_default_tab()
            self._sync_tab_buttons()
        finally:
            self._tabs.blockSignals(False)

    def _on_scratchpad_data_loaded(self, data: Dict[str, Any]) -> None:
        self._restore_scratchpad_data = data
        tabs: List[Dict[str, Any]] = data.get("tabs") or []
        if not tabs:
            tabs = [{"id": _new_id("tab"), "title": "草稿纸", "content": "", "task_id": "", "notebook_file_id": ""}]
        self._restore_tab_queue = [t for t in tabs if isinstance(t, dict)]
        self._tabs.blockSignals(True)
        QTimer.singleShot(0, self._apply_next_restore_tab)

    def _apply_next_restore_tab(self) -> None:
        if not self._restore_tab_queue:
            self._finish_restore_from_storage()
            return
        t = self._restore_tab_queue.pop(0)
        ed = self._create_editor()
        raw = str(t.get("content", "") or "")
        if raw.strip() and ("<" in raw and ">" in raw):
            ed.load_html_from_storage(raw)
        else:
            ed.setPlainText(raw)
        tid = str(t.get("id", _new_id("tab")))
        ed.setProperty("scratch_tab_id", tid)
        ed.setProperty("scratch_task_id", str(t.get("task_id", "") or ""))
        nf = str(t.get("notebook_file_id", "") or "").strip()
        ed.setProperty("notebook_file_id", nf)
        lk = str(t.get("link_key", "") or "").strip()
        if not lk and nf:
            lk = f"nb:{nf}"
        ed.setProperty("scratch_link_key", lk)
        ed.setProperty("scratch_pinned", bool(t.get("pinned", False)))
        title = str(t.get("title", "未命名"))[:32]
        self._tabs.addTab(ed, title)
        if tid:
            self._tab_content_cache[tid] = raw
        if ed.uses_block_indent():
            ed.migrate_leading_tabs_to_block_indent()
            if tid:
                self._tab_content_cache[tid] = ed.export_html_for_storage()
        remaining = len(self._restore_tab_queue)
        if remaining:
            self._load_center.set_text(f"正在加载草稿… ({remaining} 页剩余)")
            QTimer.singleShot(0, self._apply_next_restore_tab)
        else:
            self._finish_restore_from_storage()

    def _finish_restore_from_storage(self) -> None:
        data = self._restore_scratchpad_data or {}
        try:
            if self._tabs.count() > 1:
                for i in range(self._tabs.count()):
                    w = self._tabs.widget(i)
                    if not isinstance(w, KnowledgeContentEdit):
                        continue
                    if str(w.property("scratch_link_key") or "") == "":
                        if i != 0:
                            self._tabs.removeTab(i)
                            self._tabs.insertTab(0, w, "草稿纸")
                            if self._tabs.currentIndex() == -1:
                                self._tabs.setCurrentIndex(0)
                        break
            self._ensure_default_tab()
            active = str(data.get("active_tab", "") or "")
            if active:
                for i in range(self._tabs.count()):
                    w = self._tabs.widget(i)
                    if isinstance(w, KnowledgeContentEdit) and w.property("scratch_tab_id") == active:
                        self._tabs.setCurrentIndex(i)
                        break
            self._sync_tab_buttons()
            geom = data.get("window_geometry")
            if isinstance(geom, (list, tuple)) and len(geom) == 4:
                x, y, w, h = (int(geom[0]), int(geom[1]), int(geom[2]), int(geom[3]))
                if w >= self.minimumWidth() and h >= self.minimumHeight():
                    cr = self._clamp_window_geometry(x, y, w, h)
                    self.setGeometry(cr)
        finally:
            self._tabs.blockSignals(False)
            self._loading = False
            self._restore_scratchpad_data = None
            self._restore_tab_queue = []
            self._hide_load_overlay()
        self._on_editor_cursor_context()
        ed0 = self._current_editor()
        if ed0 is not None:
            ed0.setProperty("preserve_rich_paste", True)
        self._update_char_count()
        for i in range(self._tabs.count()):
            w = self._tabs.widget(i)
            if isinstance(w, KnowledgeContentEdit):
                self._mark_editor_baseline(w)

    def _collect_tabs(self) -> Dict[str, Any]:
        items: List[Dict[str, Any]] = []
        for i in range(self._tabs.count()):
            w = self._tabs.widget(i)
            if not isinstance(w, KnowledgeContentEdit):
                continue
            tid = str(w.property("scratch_tab_id") or _new_id("tab"))
            task_id = str(w.property("scratch_task_id") or "")
            items.append(
                {
                    "id": tid,
                    "title": self._tabs.tabText(i),
                    "content": self._tab_html_for_persist(w),
                    "task_id": task_id,
                    "notebook_file_id": str(w.property("notebook_file_id") or ""),
                    "link_key": str(w.property("scratch_link_key") or ""),
                    "pinned": bool(w.property("scratch_pinned")),
                }
            )
        active = ""
        cur = self._tabs.currentWidget()
        if isinstance(cur, KnowledgeContentEdit):
            active = str(cur.property("scratch_tab_id") or "")
        g = self.geometry()
        return {
            "version": 1,
            "tabs": items,
            "active_tab": active,
            "window_geometry": [g.x(), g.y(), g.width(), g.height()],
        }

    def _is_scratchpad_tab(self, idx: int) -> bool:
        """左侧第一页固定是草稿纸，另存为不能把它改成文稿页签。"""
        return idx == 0

    def _clear_scratchpad_editor(self, ed: KnowledgeContentEdit) -> None:
        ed.setPlainText("")
        ed.setProperty("notebook_file_id", "")
        ed.setProperty("scratch_task_id", "")
        ed.setProperty("scratch_link_key", "")
        if self._tabs.count() > 0:
            self._tabs.setTabText(0, "草稿纸")
        self._mark_editor_baseline(ed)

    def _open_saved_document_tab(self, file_id: str, title: str, html: str) -> None:
        self.open_linked_tab(
            f"nb:{file_id}",
            title,
            html,
            notebook_file_id=file_id,
        )

    def _save_to_notebook(self) -> None:
        ed = self._current_editor()
        if ed is None:
            return
        idx = self._tabs.currentIndex()
        if idx < 0:
            return
        from_scratch = self._is_scratchpad_tab(idx)
        html = ed.export_html_for_storage()
        default_title = "未命名文稿" if from_scratch else ((self._tabs.tabText(idx) or "").strip() or "未命名文稿")
        dlg = SaveToNotebookDialog(self._storage, default_title, self)
        if dlg.exec_() != QDialog.Accepted:
            return
        title = dlg.chosen_title().strip()
        target_id = dlg.chosen_target_id()
        if not title or not target_id:
            return
        nf = "" if from_scratch else str(ed.property("notebook_file_id") or "")
        nb = self._find_notebook_window()
        if nb is not None:
            file_id = nb.apply_scratchpad_save_as(
                target_id,
                title,
                html,
                existing_file_id=nf,
            )
            if not file_id:
                dark_warning(self, "提示", "无法保存到所选位置。")
                return
            if from_scratch:
                self._clear_scratchpad_editor(ed)
                self._open_saved_document_tab(file_id, title, html)
                self._notify_main_document_pushed()
                self._flush_persist()
                dark_information(self, "提示", f"已另存为文稿「{title[:40]}」。草稿纸已清空。")
                return
            ed.setProperty("notebook_file_id", file_id)
            ed.setProperty("scratch_task_id", "")
            ed.setProperty("scratch_link_key", f"nb:{file_id}")
            self._tabs.setTabText(idx, title[:32])
            self._sync_tab_buttons()
            self._mark_editor_baseline(ed)
            self._notify_main_document_pushed()
            self._flush_persist()
            if nf and file_id == nf:
                dark_information(self, "提示", f"已更新已关联文稿「{title[:40]}」。")
            else:
                dark_information(self, "提示", f"已另存为文稿「{title[:40]}」。")
            return
        # 无主记事本实例时退回磁盘路径（独立场景）
        ws = self._storage.load_notebook_workspace()
        nbm.migrate_workspace_flatten(ws)
        roots = ws.setdefault("roots", [])
        existing = nbm.find_node(roots, nf) if nf else None
        if existing and str(existing.get("node_type")) == "file":
            existing["content"] = html
            existing["title"] = title[:80]
            ed.setProperty("scratch_task_id", "")
            ed.setProperty("scratch_link_key", f"nb:{nf}")
            self._tabs.setTabText(idx, title[:32])
            self._sync_tab_buttons()
            self._storage.save_notebook_workspace(ws)
            self._mark_editor_baseline(ed)
            self._flush_persist()
            dark_information(self, "提示", f"已更新已关联文稿「{title[:40]}」。")
            return
        file_id = nbm.new_file_id()
        file_node: Dict[str, Any] = {
            "id": file_id,
            "title": title[:80],
            "node_type": "file",
            "content": html,
            "children": [],
        }
        if not nbm.insert_file_under_target(roots, target_id, file_node):
            dark_warning(self, "提示", "无法保存到所选位置。")
            return
        self._storage.save_notebook_workspace(ws)
        if from_scratch:
            self._clear_scratchpad_editor(ed)
            self._open_saved_document_tab(file_id, title, html)
            self._flush_persist()
            dark_information(self, "提示", f"已另存为文稿「{title[:40]}」。草稿纸已清空。")
            return
        ed.setProperty("notebook_file_id", file_id)
        ed.setProperty("scratch_task_id", "")
        ed.setProperty("scratch_link_key", f"nb:{file_id}")
        self._tabs.setTabText(idx, title[:32])
        self._sync_tab_buttons()
        self._mark_editor_baseline(ed)
        self._flush_persist()
        dark_information(self, "提示", f"已另存为文稿「{title[:40]}」。")

    def add_task_tab(self, task_id: str, title: str, initial_html: str = "") -> None:
        """新增与任务关联的一页，并切换到该页。task_id 用于去重：同一任务重复调用会先移除旧页。"""
        self.open_linked_tab(f"task:{task_id}", title or "任务", initial_html, task_id=task_id)

    def open_linked_tab(
        self,
        link_key: str,
        title: str,
        initial_html: str = "",
        task_id: str = "",
        notebook_file_id: str = "",
    ) -> None:
        key = (link_key or "").strip()
        nf_arg = str(notebook_file_id or "").strip()
        if not key and nf_arg:
            key = f"nb:{nf_arg}"
        display_title = (title or "未命名").strip()[:32] or "未命名"
        scratch_suffix = ""
        if key.startswith("scratch:") and ":" in key:
            scratch_suffix = key.split(":", 1)[1]
        nb_suffix = ""
        if key.startswith("nb:") and ":" in key:
            nb_suffix = key.split(":", 1)[1].strip()
        for i in range(self._tabs.count()):
            w = self._tabs.widget(i)
            if not isinstance(w, KnowledgeContentEdit):
                continue
            wk = str(w.property("scratch_link_key") or "").strip()
            tid = str(w.property("scratch_tab_id") or "")
            w_nf = str(w.property("notebook_file_id") or "").strip()
            matched = bool(
                key
                and (
                    wk == key
                    or (scratch_suffix and tid == scratch_suffix)
                    or (nb_suffix and w_nf == nb_suffix)
                )
            )
            if matched:
                if nf_arg or nb_suffix:
                    w.setProperty("notebook_file_id", nf_arg or nb_suffix)
                if key:
                    w.setProperty("scratch_link_key", key)
                if initial_html.strip():
                    w.load_html_from_storage(initial_html)
                if task_id:
                    w.setProperty("scratch_task_id", task_id)
                self._tabs.setTabText(i, display_title)
                self._select_doc_tab(i)
                self._mark_editor_baseline(w)
                self._update_save_state_label()
                return
        ed = self._create_editor()
        ed.setProperty("scratch_tab_id", _new_id("tab"))
        ed.setProperty("scratch_task_id", task_id)
        ed.setProperty("notebook_file_id", nf_arg or nb_suffix)
        ed.setProperty("scratch_link_key", key)
        ed.setProperty("scratch_pinned", False)
        if initial_html.strip():
            ed.load_html_from_storage(initial_html)
        insert_at = max(1, self._tabs.count())
        self._tabs.blockSignals(True)
        try:
            self._tabs.insertTab(insert_at, ed, display_title)
        finally:
            self._tabs.blockSignals(False)
        self._select_doc_tab(insert_at)
        self._mark_editor_baseline(ed)
        self._update_save_state_label()
        QTimer.singleShot(0, self._refresh_tab_sidebar)

    def _hide_window_keep_instance(self) -> None:
        self.showMinimized()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._sync_load_overlay_geometry()
        if not (self._edge_resize_active or self._dragging or self._system_moving):
            self._schedule_round_mask()
        self._schedule_geometry_persist()

    def moveEvent(self, event) -> None:  # type: ignore[override]
        super().moveEvent(event)
        self._schedule_geometry_persist()

    def _start_window_drag(self, global_pos: QPoint) -> None:
        self.clearMask()
        self._drag_size_lock = QSize(self.width(), self.height())
        handle = self.windowHandle()
        if handle is not None and hasattr(handle, "startSystemMove"):
            try:
                if handle.startSystemMove():
                    self._system_moving = True
                    self._dragging = False
                    return
            except Exception:
                pass
        self._system_moving = False
        self._dragging = True
        self._drag_offset = global_pos - self.frameGeometry().topLeft()
        self._drag_start_global = global_pos

    def _drag_move_to(self, global_pos: QPoint) -> None:
        self.move(global_pos - self._drag_offset)

    def _end_window_drag(self) -> None:
        if not (self._dragging or self._system_moving or self._drag_size_lock is not None):
            return
        self._dragging = False
        self._system_moving = False
        self.clearMask()
        locked = self._drag_size_lock
        if locked is not None and (
            self.width() > locked.width() + 8 or self.height() > locked.height() + 8
        ):
            self._restoring_drag_size = True
            try:
                self.resize(locked)
            finally:
                self._restoring_drag_size = False
        self._drag_size_lock = None
        self._settle_on_screen()
        self._schedule_geometry_persist()

    def nativeEvent(self, eventType, message):  # type: ignore[override]
        """缩放消息交给 Qt，避免窗口画面和可点击区域错位。松手后再收尺寸。"""
        if self._is_exit_size_move(eventType, message):
            QTimer.singleShot(0, self._end_window_drag)
        result = super().nativeEvent(eventType, message)
        if isinstance(result, tuple):
            return result
        return False, 0

    def _is_exit_size_move(self, eventType, message) -> bool:
        if sys.platform != "win32":
            return False
        try:
            name = bytes(eventType)
        except Exception:
            return False
        if name != b"windows_generic_MSG":
            return False
        try:
            from ctypes import wintypes

            msg = wintypes.MSG.from_address(int(message))
        except Exception:
            return False
        return msg.message == _WM_EXITSIZEMOVE

    def eventFilter(self, watched: QWidget, event: QEvent) -> bool:  # type: ignore[override]
        if event.type() == QEvent.ChildAdded and hasattr(event, "child"):
            child = event.child()
            panel = getattr(self, "_english_panel", None)
            if isinstance(child, QWidget) and (
                bool(watched.property("_sp_edge_only")) or watched is panel
            ):
                self._watch_edge_only(child)
        if (
            watched is not self
            and bool(watched.property("_sp_edge_only"))
            and hasattr(event, "globalPos")
        ):
            gp = event.globalPos()
            et = event.type()
            if et == QEvent.MouseButtonPress and hasattr(event, "button"):
                if event.button() == Qt.LeftButton and self._begin_edge_resize(gp):
                    return True
            elif et == QEvent.MouseMove:
                if self._edge_resize_active and event.buttons() & Qt.LeftButton:
                    self._apply_edge_resize_step(gp)
                    return True
                if not event.buttons():
                    edges = self._edges_at_global(gp)
                    if edges:
                        cur = self._cursor_for_resize_edges(edges)
                        self.setCursor(cur)
                        watched.setCursor(cur)
                    elif not self._edge_resize_active:
                        shape = watched.cursor().shape()
                        if shape in (
                            Qt.SizeHorCursor,
                            Qt.SizeVerCursor,
                            Qt.SizeFDiagCursor,
                            Qt.SizeBDiagCursor,
                        ):
                            watched.unsetCursor()
                        self.unsetCursor()
            elif et == QEvent.MouseButtonRelease and hasattr(event, "button"):
                if event.button() == Qt.LeftButton and self._edge_resize_active:
                    self._finish_edge_resize(gp)
                    return True
            return False
        if watched is not self and hasattr(event, "globalPos"):
            gp = event.globalPos()
            if event.type() == QEvent.MouseButtonPress and hasattr(event, "button"):
                if event.button() == Qt.LeftButton and self._begin_edge_resize(gp):
                    return True
            elif event.type() == QEvent.MouseMove:
                if self._edge_resize_active and event.buttons() & Qt.LeftButton:
                    self._apply_edge_resize_step(gp)
                    return True
                if not event.buttons():
                    self._sync_chrome_cursor_at(watched, gp)
            elif event.type() == QEvent.MouseButtonRelease and hasattr(event, "button"):
                if event.button() == Qt.LeftButton and self._edge_resize_active:
                    self._finish_edge_resize(gp)
                    return True

        drag_targets = tuple(
            w
            for w in (
                self._persistent_drag_bar if hasattr(self, "_persistent_drag_bar") else None,
                self._drag_bar_grip if hasattr(self, "_drag_bar_grip") else None,
                self._drag_bar_title if hasattr(self, "_drag_bar_title") else None,
                self._top_nav_bar,
                self._lbl_top_title if hasattr(self, "_lbl_top_title") else None,
                self._lbl_save_state if hasattr(self, "_lbl_save_state") else None,
                self._left_bar,
                self._right_bar,
                self._task_panel if hasattr(self, "_task_panel") else None,
                self._english_panel if hasattr(self, "_english_panel") else None,
            )
            if w is not None
        )
        if (
            watched is getattr(self, "_drag_bar_title", None)
            and event.type() == QEvent.MouseButtonDblClick
            and getattr(event, "button", lambda: None)() == Qt.LeftButton
        ):
            self._end_window_drag()
            self._begin_document_title_edit()
            return True
        if not self._edge_resize_active and watched in drag_targets:
            if event.type() == QEvent.MouseButtonPress and hasattr(event, "button"):
                if event.button() == Qt.LeftButton and self._should_start_window_drag(watched, event):
                    self._start_window_drag(event.globalPos())
                    return True
            elif event.type() == QEvent.MouseMove and self._dragging and hasattr(event, "globalPos"):
                if event.buttons() & Qt.LeftButton:
                    self._drag_move_to(event.globalPos())
                    return True
            elif event.type() == QEvent.MouseButtonRelease and self._dragging:
                if hasattr(event, "button") and event.button() == Qt.LeftButton:
                    self._end_window_drag()
                    return True
        if not self._edge_resize_active and self._drag_handle is not None and watched == self._drag_handle:
            if event.type() == QEvent.MouseButtonPress:
                if hasattr(event, "button") and event.button() == Qt.LeftButton:
                    self._start_window_drag(event.globalPos())
                    return True
            elif event.type() == QEvent.MouseMove:
                if self._dragging and hasattr(event, "globalPos"):
                    self._drag_move_to(event.globalPos())
                    return True
            elif event.type() == QEvent.MouseButtonRelease:
                if self._dragging and hasattr(event, "button") and event.button() == Qt.LeftButton:
                    self._end_window_drag()
                    return True

        return super().eventFilter(watched, event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        if not (self._edge_resize_active or self._dragging):
            self.unsetCursor()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton and self._begin_edge_resize(event.globalPos()):
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._edge_resize_active and event.buttons() & Qt.LeftButton:
            self._apply_edge_resize_step(event.globalPos())
            event.accept()
            return
        if self._dragging and event.buttons() & Qt.LeftButton:
            self._drag_move_to(event.globalPos())
            event.accept()
            return
        if not event.buttons():
            e = self._hit_resize_edges(event.pos())
            cursor = self._cursor_for_resize_edges(e)
            self.setCursor(cursor)
            ed = self._current_editor()
            if ed is not None:
                if e:
                    ed.setCursor(cursor)
                    ed.viewport().setCursor(cursor)
                else:
                    ed.setCursor(Qt.IBeamCursor)
                    ed.viewport().setCursor(Qt.IBeamCursor)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton and self._edge_resize_active:
            self._finish_edge_resize(event.globalPos())
            event.accept()
            return
        if self._dragging and event.button() == Qt.LeftButton:
            self._end_window_drag()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def changeEvent(self, event) -> None:  # type: ignore[override]
        super().changeEvent(event)
        dpr_event = getattr(QEvent, "DevicePixelRatioChange", None)
        if dpr_event is not None and event.type() == dpr_event:
            self.clearMask()
            if not (self._dragging or self._system_moving or self._edge_resize_active):
                QTimer.singleShot(0, self._schedule_round_mask)
        if (
            event.type() == QEvent.ActivationChange
            and self.isActiveWindow()
            and getattr(self, "_restore_stay_on_top", False)
            and not getattr(self, "_suppress_topmost_restore", False)
        ):
            self._restore_stay_on_top = False
            self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)
            self.show()

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        # 草稿纸是 QDialog。输入框回车会被忽略并冒泡，从而点中默认按钮把小窗关掉。
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if not self._allow_real_close and not self._confirm_discard_dirty(what="关闭窗口"):
            event.ignore()
            return
        try:
            self._persist_timer.stop()
            self._persist_layout_snapshot()
            ed = self._current_editor()
            if self._should_notify_main_on_push(ed):
                self._notify_main_document_pushed()
            # 关闭时不要整树 reload：正文已 documentPushed，结构未变
        except Exception:
            pass
        if self._allow_real_close:
            self._allow_real_close = False
            event.accept()
            return
        event.ignore()
        self.hide()


def open_notebook_file_tab(
    storage: JsonStorage,
    parent: Optional[QWidget],
    file_id: str,
    title: str,
    html: str,
) -> None:
    w = show_scratchpad(storage, parent)
    w.open_linked_tab(
        link_key=f"nb:{file_id}",
        title=title or "未命名文稿",
        initial_html=html or "",
        notebook_file_id=file_id,
    )


def open_knowledge_card_tab(
    storage: JsonStorage,
    parent: Optional[QWidget],
    card_id: str,
    title: str,
    html: str,
) -> None:
    w = show_scratchpad(storage, parent)
    w.open_linked_tab(
        link_key=f"knowledge:{card_id}",
        title=title or "知识卡片",
        initial_html=html or "",
    )
