"""任务管理：日常 / 公司工作 / 普通任务，卡片分区展示与编辑。"""

from __future__ import annotations

import re
import threading
from datetime import date, datetime, time, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide2.QtCore import QEasingCurve, QDate, QPoint, QPropertyAnimation, QSettings, Qt, QThread, Signal
from PySide2.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QPainter, QWheelEvent
from PySide2.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QProgressBar,
    QScrollArea,
    QShortcut,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QScrollBar,
    QSplitter,
    QWidget,
)

from app.common.storage import JsonStorage
from app.common.task_backend_client import TaskBackendClient
from app.common.tasks_store import merge_local_task_aux_fields, save_tasks_data
from app.common.time_utils import now_iso
from app.common.agent.client import AgentClient
from app.common.agent.task_tools import TaskMcpRuntime
from app.common.system_role import build_daily_report_prompt_from_role
from app.common.widgets.knowledge_content_edit import KnowledgeContentEdit

from app.apps.tasks.yunxiao_automation import (
    automation_ready,
    resolve_credentials,
    run_yunxiao_fill_sync,
)
from app.apps.tasks.yunxiao_report_helpers import (
    collect_group_names_for_day,
    create_manual_daily_report,
    default_report_day_key,
    find_report_sections,
    section_fill_payload,
)

URGENCY_ORDER = {"紧急": 0, "一般": 1, "不紧急": 2}
IMPORTANCE_ORDER = {"非常重要": 0, "一般": 1, "较低": 2}
BUILTIN_BUTLER_MODEL_ID = "builtin_butler_model"

# 列表行：时间列与进度区固定宽度；标题占满复选框与时间列之间空间并随宽省略
_TASK_ROW_TIME_WIDTH_PX = 248
_TASK_ROW_PROGRESS_COL_WIDTH_PX = 200
_TASK_ROW_PROGRESS_BAR_WIDTH_PX = 176


class _NoWheelDateEdit(QDateEdit):
    """禁止滚轮改变日期（避免误触）。"""

    def wheelEvent(self, event: QWheelEvent) -> None:  # type: ignore[override]
        event.accept()


class _NoWheelSlider(QSlider):
    """禁止滚轮改进度（避免误触把进度改回原点）。"""

    def wheelEvent(self, event: QWheelEvent) -> None:  # type: ignore[override]
        event.accept()

# —— Design system: single source (work_system_theme / theme.py) ——
from app.apps.tasks.work_system_theme import (
    COMPANY_STYLE,
    DAILY_STYLE,
    DS_BORDER,
    DS_BTN_H,
    DS_CARD,
    DS_CARD_PAD,
    DS_CARD_RADIUS,
    DS_DANGER,
    DS_INPUT,
    DS_MUTED,
    DS_PAGE,
    DS_PRIMARY,
    DS_RADIUS,
    DS_SP,
    DS_TEXT,
    FILTER_TAB_BTN_H,
    FILTER_TAB_FONT_PX,
    NORMAL_STYLE,
    PAGE_BG,
    SECTION_BORDER_COLOR,
    SECTION_GRADIENT_QSS,
    SIDE_CARD_TITLE_FONT_PX,
    SIDE_ROW_FONT_PX,
    TAG_COLORS,
    TAG_SOFT_BG,
    _SECTION_PLAIN_WRAP_QSS,
    _ds_btn_danger,
    _ds_btn_ghost,
    _ds_btn_primary,
    _ds_card_frame_qss,
    _ds_global_qss,
    _ds_row_qss,
    _ds_tab_button,
    _ds_tag_qss,
    _ds_tag_qss_outline,
    _ds_tag_qss_soft,
    _ds_todo_section_qss,
    _side_checkbox_qss,
    ws_global_qss,
)

from app.common.typography import (
    FONT_BODY,
    FONT_EMPH,
    FONT_H2,
    FONT_H3,
    FONT_PAGE,
    FONT_XS,
)

def _tag_label(text: str, style: str) -> QLabel:
    lab = QLabel(text)
    lab.setAlignment(Qt.AlignCenter)
    lab.setAutoFillBackground(False)
    lab.setStyleSheet(style)
    return lab


class _TaskCard(QWidget):
    def __init__(
        self,
        on_activate: Callable[[], None],
        style_text: str,
        parent=None,
        hover_lift: bool = False,
        on_context_delete: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(parent)
        self._on_activate = on_activate
        self._base_style = style_text
        self._hover_lift = hover_lift
        self._on_context_delete = on_context_delete
        self.setObjectName("taskCard")
        self.setCursor(Qt.PointingHandCursor)
        # 直接作用在卡片实例本身，确保背景色和边框被绘制。
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(style_text)

    def enterEvent(self, event) -> None:  # type: ignore[override]
        if self._hover_lift:
            self.setStyleSheet(self._base_style + f" background:{DS_INPUT};")
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        if self._hover_lift:
            self.setStyleSheet(self._base_style)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        self._on_activate()
        super().mousePressEvent(event)

    def contextMenuEvent(self, event) -> None:  # type: ignore[override]
        if self._on_context_delete is None:
            return super().contextMenuEvent(event)
        menu = QMenu(self)
        menu.setStyleSheet(
            f"QMenu {{ background:{DS_CARD}; color:{DS_TEXT}; border:1px solid {DS_BORDER}; padding:8px; }}"
            f"QMenu::item {{ padding:8px 16px; border-radius:8px; }}"
            f"QMenu::item:selected {{ background:{DS_INPUT}; }}"
        )
        act_delete = menu.addAction("删除")
        chosen = menu.exec_(event.globalPos())
        if chosen == act_delete:
            self._on_context_delete()
        event.accept()


class _SideStripRow(QWidget):
    """左侧栏紧凑条，点击整行进入详情。"""

    def __init__(self, on_activate: Callable[[], None], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._on_activate = on_activate

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self._on_activate()
        super().mousePressEvent(event)


# 分类色仅用于小标签（Tab 本身用设计系统中性样式）
TAB_BASE_COLORS = TAG_COLORS

TAB_LABELS = {
    "all": "展示所有",
    "routine": "规律 To Do",
    "growth": "进步 To Do",
    "misc": "杂事 To Do",
}

PAGE_BG = DS_PAGE
# 左 / 中 / 右：侧栏固定宽度吸收压缩，中部 stretch=1
LEFT_PANEL_STRETCH = 0
CENTER_PANEL_STRETCH = 1
RIGHT_PANEL_STRETCH = 0
LEFT_PANEL_PREF_W = 260
RIGHT_PANEL_PREF_W = 220
CENTER_CONTENT_MIN_W = 800

FILTER_TAB_STYLES = {
    "all": ("#2563EB", "#FFFFFF", "#1D4ED8"),
    "work": ("#7F1D1D", "#FECACA", "#991B1B"),
    "growth": ("#1E3A5F", "#BAE6FD", "#0C4A6E"),
    "misc": ("#334155", "#E2E8F0", "#1E293B"),
    "routine": ("#5B21B6", "#E9D5FF", "#4C1D95"),
}

SECTION_TITLE_COLOR = {
    "overdue": "#F87171",
    "today": "#60A5FA",
    "short": "#4ADE80",
    "routine": "#C4B5FD",
    "long": "#FB923C",
}

# 中间表格列最小宽度与收窄时隐藏顺序
_TASK_COL_MIN = {
    "check": 28,
    "title": 140,
    "type": 56,
    "time": 180,
    "priority": 56,
    "status": 72,
    "progress": 140,
    "ops": 48,
}
_TASK_COL_HIDE_ORDER = ("progress", "priority", "status", "ops", "time", "type")

# 侧栏卡片：按视口高度等分；每条任务固定 50px，列表区高度 ÷ 50 = 最多可见条数
SIDE_SECTION_HEADER_H = 36
SIDE_SECTION_INNER_PAD_V = 12
SIDE_TASK_ROW_H = 50

SECTION_TAG = TAG_COLORS
SECTION_ACCENT = SECTION_TAG

CATEGORY_BADGE_LABEL = {
    "routine": "规律",
    "work": "工作",
    "growth": "进步",
    "misc": "杂事",
}


class _FixedSidebarColumn(QWidget):
    """侧栏固定等高分区，无滚动条；高度随视口等分，列表区按 50px/条取整。"""

    def __init__(self, section_keys: List[str], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._section_keys = list(section_keys)
        self._section_count = max(1, len(self._section_keys))
        self._sections: List[Tuple[QFrame, QWidget, QWidget, QVBoxLayout, QVBoxLayout]] = []
        self._content_list_h = SIDE_TASK_ROW_H
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(DS_SP[1])
        for key in self._section_keys:
            sec = QFrame()
            sec.setObjectName("todoSection")
            self._apply_section_frame_style(sec, key)
            sl = QVBoxLayout(sec)
            sl.setContentsMargins(8, 6, 8, 6)
            sl.setSpacing(2)
            header_host = QWidget()
            header_host.setObjectName("sectionHeader")
            header_host.setStyleSheet(_SECTION_PLAIN_WRAP_QSS)
            header_host.setAutoFillBackground(False)
            header_host.setFixedHeight(SIDE_SECTION_HEADER_H)
            hl = QVBoxLayout(header_host)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(0)
            content = QWidget()
            content.setObjectName("sectionContent")
            content.setStyleSheet(_SECTION_PLAIN_WRAP_QSS)
            content.setAutoFillBackground(False)
            content.setFixedHeight(SIDE_TASK_ROW_H)
            content_l = QVBoxLayout(content)
            content_l.setContentsMargins(0, 0, 0, 0)
            content_l.setSpacing(0)
            content_l.setAlignment(Qt.AlignTop)
            footer_host = QWidget()
            footer_host.setObjectName("sectionFooter")
            footer_host.setStyleSheet(_SECTION_PLAIN_WRAP_QSS)
            footer_host.setAutoFillBackground(False)
            footer_host.setFixedHeight(0)
            footer_host.setVisible(False)
            fl = QVBoxLayout(footer_host)
            fl.setContentsMargins(0, 0, 0, 0)
            fl.setSpacing(0)
            sl.addWidget(header_host, 0, Qt.AlignTop)
            sl.addWidget(content, 0, Qt.AlignTop)
            sl.addWidget(footer_host, 0, Qt.AlignTop)
            sl.addStretch(1)
            root.addWidget(sec, 0)
            self._sections.append((sec, header_host, content, content_l, fl))

    @staticmethod
    def _apply_section_frame_style(sec: QFrame, section_key: str) -> None:
        sec.setStyleSheet(_ds_todo_section_qss(section_key))
        sec.setAttribute(Qt.WA_StyledBackground, True)

    def section_content_layout(self, index: int) -> QVBoxLayout:
        return self._sections[index][3]

    def section_footer_layout(self, index: int) -> QVBoxLayout:
        return self._sections[index][4]

    def set_section_header(self, index: int, widget: QWidget) -> None:
        host = self._sections[index][1]
        lay = host.layout()
        if lay is None:
            return
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        lay.addWidget(widget)

    def apply_viewport_height(self, viewport_h: int, *, vertical_expanding: bool = False) -> None:
        vh = max(SIDE_TASK_ROW_H * 2, int(viewport_h))
        n = self._section_count
        between = DS_SP[1] * max(0, n - 1)
        avail = max(SIDE_TASK_ROW_H * n, vh - between)
        min_sec = SIDE_SECTION_HEADER_H + SIDE_SECTION_INNER_PAD_V + SIDE_TASK_ROW_H
        section_h = max(min_sec, avail // n)
        raw_content = section_h - SIDE_SECTION_HEADER_H - SIDE_SECTION_INNER_PAD_V
        content_h = max(SIDE_TASK_ROW_H, (raw_content // SIDE_TASK_ROW_H) * SIDE_TASK_ROW_H)
        section_h = content_h + SIDE_SECTION_HEADER_H + SIDE_SECTION_INNER_PAD_V
        self._content_list_h = content_h
        for sec, _, content, _, _ in self._sections:
            sec.setFixedHeight(section_h)
            sec.setMinimumHeight(section_h)
            sec.setMaximumHeight(section_h)
            content.setFixedHeight(content_h)
            content.setMinimumHeight(content_h)
            content.setMaximumHeight(content_h)
        total_h = section_h * n + between
        self.setFixedHeight(total_h)
        v_policy = QSizePolicy.Expanding if vertical_expanding else QSizePolicy.Fixed
        self.setSizePolicy(QSizePolicy.Preferred, v_policy)

    def max_visible_rows(self) -> int:
        return max(1, self._content_list_h // SIDE_TASK_ROW_H)

    def set_section_list_height(self, index: int, row_count: int, *, fill: bool = False) -> None:
        """按实际条数收缩列表区高度；fill=True 时撑满分区内容区（用于右侧规律/长期）。"""
        if fill:
            list_h = self._content_list_h
        else:
            rows = max(1, min(int(row_count), self.max_visible_rows()))
            list_h = rows * SIDE_TASK_ROW_H
        _, _, content, _, _ = self._sections[index]
        content.setFixedHeight(list_h)
        content.setMinimumHeight(list_h)
        content.setMaximumHeight(list_h)


def _todo_category(task: Dict[str, Any]) -> str:
    """规律 / 工作 / 进步 / 杂事。"""
    c = str(task.get("todo_category") or "").strip()
    if c in ("routine", "work", "growth", "misc"):
        return c
    k = task.get("kind")
    if k == "daily":
        return "routine"
    if k == "company":
        return "work"
    return "growth"


def _todo_span(task: Dict[str, Any]) -> str:
    """当日 / 短期 / 长期（规律 To Do 不参与 span）。"""
    if task.get("kind") == "daily":
        return ""
    sp = str(task.get("todo_span") or "").strip()
    if sp in ("today", "short", "long"):
        return sp
    lo, hi = _ordered_range(task)
    td = _today()
    if lo is None and hi is None:
        return "long"
    if lo and hi and lo == hi == td:
        return "today"
    return "short"


def _goes_to_right_column(task: Dict[str, Any]) -> bool:
    """规律 To Do（日常）与长期 To Do 固定在右侧栏。"""
    if task.get("kind") == "daily":
        return True
    return _todo_span(task) == "long"


def _ensure_todo_schema(task: Dict[str, Any]) -> bool:
    """补齐 todo_category / todo_span / importance，返回是否修改。"""
    changed = False
    if not str(task.get("todo_category") or "").strip():
        task["todo_category"] = _todo_category(task)
        changed = True
    if task.get("kind") in ("company", "normal"):
        if not str(task.get("todo_span") or "").strip():
            task["todo_span"] = _todo_span(task)
            changed = True
        sp = str(task.get("todo_span") or "").strip()
        if sp == "today":
            td = _today().isoformat()
            if str(task.get("start_date") or "") != td or str(task.get("end_date") or "") != td:
                task["start_date"] = td
                task["end_date"] = td
                changed = True
        elif sp == "long":
            if task.get("start_date") is not None or task.get("end_date") is not None:
                task["start_date"] = None
                task["end_date"] = None
                changed = True
    if not str(task.get("importance") or "").strip():
        u = str(task.get("urgency") or "一般")
        task["importance"] = "非常重要" if u == "紧急" else u
        changed = True
    return changed


def _report_tab_key(report: Dict[str, Any]) -> str:
    """日报与顶部 To Do 分栏对齐；旧数据无 todo_tab 时按 kind 推断。"""
    tt = str(report.get("todo_tab") or "").strip()
    if tt in ("all", "routine", "work", "growth", "misc"):
        return tt
    k = str(report.get("kind") or "")
    return {"daily": "routine", "company": "work", "normal": "growth"}.get(k, "all")


def _todo_category_label(cat: str) -> str:
    return {"routine": "规律", "work": "工作", "growth": "进步", "misc": "杂事"}.get(cat, cat)


def _todo_span_label(sp: str) -> str:
    return {"today": "当日", "short": "短期", "long": "长期"}.get(sp, sp or "")


def _importance_label(im: str) -> str:
    return str(im or "").strip() or "一般"


class _TaskListRow(QWidget):
    """任务条：点击空白/文字进入详情，点击复选框仅勾选。"""

    def __init__(
        self,
        task: Dict[str, Any],
        on_open: Callable[[Dict[str, Any]], Any],
        parent=None,
        on_context_delete: Optional[Callable[[Dict[str, Any]], None]] = None,
        on_popout: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        super().__init__(parent)
        self._task = task
        self._on_open = on_open
        self._on_context_delete = on_context_delete
        self._on_popout = on_popout
        self.setObjectName("taskListRow")
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(_ds_row_qss("taskListRow"))

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() != Qt.LeftButton:
            return super().mousePressEvent(event)
        w = self.childAt(event.pos())
        p = w
        while p is not None and p != self:
            if isinstance(p, QCheckBox):
                return super().mousePressEvent(event)
            p = p.parentWidget()
        self._on_open(self._task)
        super().mousePressEvent(event)

    def contextMenuEvent(self, event) -> None:  # type: ignore[override]
        if self._on_context_delete is None and self._on_popout is None:
            return super().contextMenuEvent(event)
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background:#0f172a; color:#e2e8f0; border:1px solid #334155; padding:6px; }"
            "QMenu::item { padding:8px 18px; border-radius:6px; }"
            "QMenu::item:selected { background:#7f1d1d; color:#fecaca; }"
        )
        if self._on_popout is not None:
            menu.addAction("小窗打开", lambda: self._on_popout(self._task))
        act_delete = None
        if self._on_context_delete is not None:
            act_delete = menu.addAction("删除")
        chosen = menu.exec_(event.globalPos())
        if act_delete is not None and chosen == act_delete:
            self._on_context_delete(self._task)
        event.accept()


class _ProgressHistoryCard(QWidget):
    def __init__(self, index: int, item: Dict[str, Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._index = index
        self._item = item
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(330, 220)
        self.setStyleSheet(
            f"background:{DS_CARD}; border:1px solid {DS_BORDER}; border-radius:{DS_CARD_RADIUS}px;"
        )
        rv = QVBoxLayout(self)
        rv.setContentsMargins(12, 10, 12, 10)
        rv.setSpacing(8)
        fr = int(item.get("from", 0))
        to = int(item.get("to", 0))
        note = str(item.get("note", ""))
        at_disp = _format_at_display(item.get("at"))
        time_fmt = at_disp.replace("/", "-").replace(" ", " - ")
        tim = QLabel(f"提交时间：{time_fmt}")
        tim.setStyleSheet(f"font-size:{FONT_XS}px; color:#93c5fd;")
        sub_title = str(item.get("subtask_title") or "").strip()
        hours = float(item.get("hours") or 0)
        meta_bits: List[str] = []
        if sub_title:
            meta_bits.append(f"子任务：{sub_title}")
        if hours > 0:
            meta_bits.append(f"耗时 {hours:g} 小时")
        title = QLabel(f"{index}. {fr}%->{to}%")
        title.setStyleSheet(f"font-size:{FONT_H2}px; font-weight:900; color:#f8fafc;")
        title.setWordWrap(True)
        if bool(item.get("completed", False)):
            top = QHBoxLayout()
            top.setSpacing(8)
            done_tag = QLabel("已完成")
            done_tag.setStyleSheet(
                f"font-size:{FONT_XS}px; color:#dcfce7; background:#16a34a; border:1px solid #86efac; "
                "border-radius:10px; padding:2px 8px; font-weight:700;"
            )
            top.addWidget(title, 1)
            top.addWidget(done_tag, 0, Qt.AlignRight)
            rv.addWidget(tim)
            rv.addLayout(top)
        else:
            rv.addWidget(tim)
            rv.addWidget(title)
        if meta_bits:
            meta_lab = QLabel(" | ".join(meta_bits))
            meta_lab.setStyleSheet(f"font-size:{FONT_XS}px; color:#94a3b8;")
            meta_lab.setWordWrap(True)
            rv.addWidget(meta_lab)
        body = QLabel(note)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        body.setStyleSheet(f"font-size:{FONT_EMPH}px; color:#cbd5e1; line-height:1.5;")
        body.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        body.setMinimumHeight(110)
        body.setToolTip("点击卡片查看完整内容")
        rv.addWidget(body)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self._show_full_note()
            event.accept()
            return
        super().mousePressEvent(event)

    def _show_full_note(self) -> None:
        d = QDialog(self.window())
        d.setWindowTitle("进度记录详情")
        d.setWindowModality(Qt.NonModal)
        d.setWindowFlags(d.windowFlags() | Qt.WindowStaysOnTopHint)
        d.resize(760, 520)
        lay = QVBoxLayout(d)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(12)
        fr = int(self._item.get("from", 0))
        to = int(self._item.get("to", 0))
        head = QLabel(f"{self._index}. 进度 {fr}% -> {to}%")
        head.setStyleSheet(f"font-size:{FONT_PAGE}px; font-weight:900; color:#f8fafc;")
        sub_title = str(self._item.get("subtask_title") or "").strip()
        hours = float(self._item.get("hours") or 0)
        meta_parts = []
        if sub_title:
            meta_parts.append(f"子任务：{sub_title}")
        if hours > 0:
            meta_parts.append(f"耗时 {hours:g} 小时")
        tm = QLabel(f"提交时间：{_format_at_display(self._item.get('at'))}")
        tm.setStyleSheet(f"font-size:{FONT_XS}px; color:#93c5fd;")
        body = QPlainTextEdit()
        body.setReadOnly(True)
        body.setPlainText(str(self._item.get("note", "")))
        body.setMinimumHeight(360)
        body.setStyleSheet(
            "QPlainTextEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            f"border-radius:12px; padding:14px; font-size:{FONT_EMPH}px; line-height:1.6; }}"
        )
        btn = QPushButton("关闭")
        btn.setFixedWidth(120)
        btn.clicked.connect(d.close)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(btn)
        lay.addWidget(head)
        lay.addWidget(tm)
        if meta_parts:
            meta = QLabel(" | ".join(meta_parts))
            meta.setStyleSheet(f"font-size:{FONT_XS}px; color:#94a3b8;")
            lay.addWidget(meta)
        lay.addWidget(body, 1)
        lay.addLayout(row)
        d.show()
        d.raise_()
        d.activateWindow()


class _ElideTitleLabel(QLabel):
    """占满左侧可用宽度，仅在接近时间列前才显示省略号。"""

    def __init__(self, full_text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._full = full_text
        self.setAutoFillBackground(False)
        self.setWordWrap(False)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def setFullText(self, text: str) -> None:
        self._full = text
        self._apply_elide()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._apply_elide()

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        self._apply_elide()

    def _apply_elide(self) -> None:
        w = max(1, self.width() - 2)
        fm = QFontMetrics(self.font())
        self.setText(fm.elidedText(self._full, Qt.ElideRight, w))
        self.setToolTip(self._full)


class _DualSegmentProgress(QWidget):
    """进度条：已完成部分蓝色，本次新增部分绿色，其余底色。"""

    def __init__(self, from_pct: int, to_pct: int, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._fr = max(0, min(100, int(from_pct)))
        self._to = max(0, min(100, int(to_pct)))
        self.setFixedHeight(12)
        self.setMinimumWidth(120)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        del event
        w, h = max(1, self.width()), max(1, self.height())
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1e293b"))
        p.drawRoundedRect(0, 0, w, h, 5, 5)
        fw = int(w * self._fr / 100)
        tw = int(w * self._to / 100)
        if fw > 0:
            p.setBrush(QColor("#2563eb"))
            p.drawRoundedRect(0, 0, max(1, fw), h, 5, 5)
        if tw > fw:
            p.setBrush(QColor("#22c55e"))
            p.drawRect(fw, 0, max(1, tw - fw), h)
        elif tw < fw:
            p.setBrush(QColor("#ea580c"))
            p.drawRect(tw, 0, max(1, fw - tw), h)


class _SubmissionLogRow(QWidget):
    def __init__(
        self,
        task_title: str,
        at_disp: str,
        from_pct: int,
        to_pct: int,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            "background:#0b1b33; border:1px solid #1e293b; border-radius:12px;"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(12)
        title = QLabel(task_title or "未命名任务")
        title.setStyleSheet(f"font-size:{FONT_EMPH}px; font-weight:800; color:#f8fafc; background:transparent; border:none;")
        title.setMinimumWidth(120)
        tm = QLabel(at_disp)
        tm.setStyleSheet(f"font-size:{FONT_XS}px; color:#94a3b8; background:transparent; border:none;")
        tm.setFixedWidth(220)
        prog_lab = QLabel(f"{from_pct}% → {to_pct}%")
        prog_lab.setStyleSheet(f"font-size:{FONT_XS}px; color:#cbd5e1; background:transparent; border:none;")
        prog_lab.setFixedWidth(96)
        bar = _DualSegmentProgress(from_pct, to_pct)
        bar.setFixedWidth(_TASK_ROW_PROGRESS_BAR_WIDTH_PX)
        lay.addWidget(title, 2)
        lay.addWidget(tm, 0)
        lay.addWidget(prog_lab, 0)
        lay.addWidget(bar, 0, Qt.AlignVCenter)


class _DailyReportSceneThread(QThread):
    """走后端 Scene Runtime 生成日报（禁止本地拼 prompt）。"""

    success = Signal(object)
    error = Signal(str)

    def __init__(self, params: Dict[str, Any]) -> None:
        super().__init__()
        self._params = dict(params)
        self._app_id = str(params.get("app_id") or "task_mgmt")

    def run(self) -> None:
        try:
            client = AgentClient()
            if not client.is_enabled():
                raise RuntimeError("Agent 后端未启用，请启动 backend 并配置 LLM_BACKEND_BASE_URL")
            p = {k: v for k, v in self._params.items() if k != "app_id"}
            result = client.run_scene("daily_report", p, app_id=self._app_id)
            if not result.ok:
                raise RuntimeError(result.error or "日报 Scene 执行失败")
            self.success.emit(
                {
                    "content": result.content,
                    "refresh_apps": result.refresh_apps,
                    "usage": (result.extra or {}).get("usage") or {},
                    "report_date": (result.extra or {}).get("report_date"),
                    "sources_count": (result.extra or {}).get("sources_count"),
                }
            )
        except Exception as e:
            self.error.emit(str(e))


class _YunxiaoFillThread(QThread):
    """云效工时录入 demo（Playwright 可视化 + 验证码人工确认）。"""

    need_confirm = Signal(str)
    progress = Signal(str)
    success = Signal(str)
    error = Signal(str)

    def __init__(
        self,
        payload: Dict[str, Any],
        *,
        username: str,
        password: str,
    ) -> None:
        super().__init__()
        self._payload = dict(payload)
        self._username = username
        self._password = password
        self._confirm_event = threading.Event()

    def confirm_continue(self) -> None:
        self._confirm_event.set()

    def _pause(self, message: str) -> None:
        self._confirm_event.clear()
        self.need_confirm.emit(message)
        self._confirm_event.wait()

    def run(self) -> None:
        try:
            msg = run_yunxiao_fill_sync(
                self._payload,
                username=self._username,
                password=self._password,
                on_pause=self._pause,
                on_progress=lambda m: self.progress.emit(m),
            )
            self.success.emit(msg)
        except Exception as e:
            self.error.emit(str(e))


def _new_id() -> str:
    return f"task_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"


def _week_key() -> str:
    y, w, _ = datetime.now().date().isocalendar()
    return f"{y}-W{w:02d}"


def _today() -> date:
    return datetime.now().date()


def _parse_day(s: Optional[str]) -> Optional[date]:
    """解析任务日期：YYYY-MM-DD，或 today / tomorrow / yesterday（与后端、MCP 一致）。"""
    if s is None:
        return None
    raw = str(s).strip()
    if not raw:
        return None
    low = raw.lower()
    td = _today()
    if low == "today":
        return td
    if low == "tomorrow":
        return td + timedelta(days=1)
    if low == "yesterday":
        return td - timedelta(days=1)
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None


def _ensure_daily_week(t: Dict[str, Any]) -> bool:
    wk = _week_key()
    if t.get("week_key") != wk:
        t["week_key"] = wk
        t["weekly_done"] = 0
        return True
    return False


def _work_completed(t: Dict[str, Any]) -> bool:
    if "is_completed" in t:
        return bool(t.get("is_completed"))
    return int(t.get("progress") or 0) >= 100


def _completed_within_days(task: Dict[str, Any], days: int) -> bool:
    if not _work_completed(task):
        return False
    raw = task.get("completed_at") or task.get("updated_at") or task.get("created_at")
    if not raw:
        return False
    try:
        done_dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return False
    delta_days = (_today() - done_dt.date()).days
    return 0 <= delta_days < days


def _format_at_display(at_iso: Optional[str]) -> str:
    if not at_iso:
        return ""
    try:
        s = str(at_iso).replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
    except ValueError:
        return str(at_iso)
    return f"{dt.year}/{dt.month}/{dt.day} {dt.strftime('%H:%M:%S')}"


def _append_progress_history(task: Dict[str, Any], from_pct: int, to_pct: int, note: str) -> None:
    hist = task.setdefault("progress_history", [])
    if not isinstance(hist, list):
        task["progress_history"] = []
        hist = task["progress_history"]
    hist.append(
        {
            "from": int(from_pct),
            "to": int(to_pct),
            "note": note.strip(),
            "at": now_iso(),
        }
    )


def _left_task_status(task: Dict[str, Any]) -> Tuple[str, bool, int]:
    """返回状态文案、是否红色、延期天数。"""
    td = _today()
    lo, hi = _ordered_range(task)
    if lo is None or hi is None:
        return ("", False, 0)
    if hi < td:
        d = (td - hi).days
        return (f"已延期{d}天", True, d)
    if hi == td:
        return ("今日最后一天", True, 0)
    return ("", False, 0)


def _progress_history_display_widget(task: Dict[str, Any], parent: Optional[QWidget] = None) -> QWidget:
    """只读展示进度历史（横向卡片）。"""
    outer = QWidget(parent)
    lay = QHBoxLayout(outer)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(12)
    hist = task.get("progress_history")
    if not isinstance(hist, list) or not hist:
        lab = QLabel("暂无进度记录。")
        lab.setStyleSheet(f"color:#64748b; font-size:{FONT_EMPH}px; padding:4px 0;")
        lab.setWordWrap(True)
        lay.addWidget(lab)
        lay.addStretch(1)
        return outer
    visible_count = 0
    for i, item in enumerate(hist, 1):
        if not isinstance(item, dict):
            continue
        lay.addWidget(_ProgressHistoryCard(i, item, outer))
        visible_count += 1
    card_w = 330
    spacing = 12
    total_w = max(360, visible_count * card_w + max(0, visible_count - 1) * spacing + 24)
    outer.setMinimumWidth(total_w)
    outer.setMaximumWidth(total_w)
    outer.setMinimumHeight(220)
    outer.resize(total_w, 220)
    lay.addStretch(1)
    return outer


def _range_of(t: Dict[str, Any]) -> Tuple[Optional[date], Optional[date]]:
    # 兼容旧字段 due_date
    start = _parse_day(t.get("start_date"))
    end = _parse_day(t.get("end_date"))
    if start is None and end is None and t.get("due_date"):
        d = _parse_day(t.get("due_date"))
        if d is not None:
            start, end = d, d
    return start, end


def _ordered_range(t: Dict[str, Any]) -> Tuple[Optional[date], Optional[date]]:
    """返回 (最早日, 最晚日)。起止填反时仍按真实区间参与分类与展示。"""
    start, end = _range_of(t)
    if start is None and end is None:
        return None, None
    if start is None:
        return end, end
    if end is None:
        return start, start
    if start <= end:
        return start, end
    return end, start


def _importance_rank(t: Dict[str, Any]) -> int:
    im = str(t.get("importance") or "").strip()
    if im in IMPORTANCE_ORDER:
        return int(IMPORTANCE_ORDER[im])
    if str(t.get("urgency") or "") == "紧急":
        return 0
    return 1


def _sort_work(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(
        items,
        key=lambda t: (
            _importance_rank(t),
            URGENCY_ORDER.get(t.get("urgency", "一般"), 1),
            t.get("created_at", ""),
        ),
    )


def _sort_created(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(items, key=lambda t: t.get("created_at", ""))


def _task_is_overdue(task: Dict[str, Any]) -> bool:
    """仅当日 / 短期任务可逾期。"""
    if _work_completed(task) or task.get("kind") == "daily":
        return False
    sp = _todo_span(task)
    if sp not in ("today", "short"):
        return False
    _, hi = _ordered_range(task)
    if hi is None:
        return False
    return hi < _today()


def _sort_by_deadline_then_created(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """截止日由早到晚；长期排最后；同截止日按录入时间由早到晚（越早越靠下）。"""
    far = date.max

    def _key(t: Dict[str, Any]) -> Tuple[int, date, str]:
        sp = _todo_span(t)
        _, hi = _ordered_range(t)
        if sp == "long" or hi is None:
            return (1, far, str(t.get("created_at") or ""))
        return (0, hi, str(t.get("created_at") or ""))

    return sorted(items, key=_key)


def _task_time_display(task: Dict[str, Any]) -> str:
    """列表时间列文案。"""
    if task.get("kind") == "daily":
        done = int(task.get("weekly_done") or 0)
        return f"本周进行了 {done} 次"
    sp = _todo_span(task)
    if sp == "long":
        return "长期任务"
    lo, hi = _ordered_range(task)
    if sp == "today":
        d = hi or lo or _today()
        return d.isoformat()
    if lo is None or hi is None:
        return "未指派时间"
    return f"{lo.isoformat()} —— {hi.isoformat()}"


def _task_group_key(task: Dict[str, Any], filter_key: str) -> str:
    if filter_key == "work":
        return str(task.get("project_name") or "").strip() or "未归档项目"
    return str(task.get("category") or "").strip() or "未分类"


def _group_tasks_by_project(
    items: List[Dict[str, Any]], filter_key: str
) -> Tuple[List[Tuple[str, List[Dict[str, Any]]]], List[Dict[str, Any]]]:
    """按项目/类别分组；返回 (未完成分组, 近三天已完成)。"""
    active: Dict[str, List[Dict[str, Any]]] = {}
    completed: List[Dict[str, Any]] = []
    for t in items:
        if _work_completed(t):
            if _completed_within_days(t, 3):
                completed.append(t)
            continue
        gk = _task_group_key(t, filter_key)
        active.setdefault(gk, []).append(t)
    groups = [(name, _sort_by_deadline_then_created(ts)) for name, ts in active.items()]
    groups.sort(key=lambda x: x[0])
    completed.sort(
        key=lambda x: str(x.get("completed_at") or x.get("updated_at") or x.get("created_at", "")),
        reverse=True,
    )
    return groups, completed


def _filter_tab_stylesheet(key: str, checked: bool) -> str:
    bg_on, fg_on, bg_off = FILTER_TAB_STYLES.get(key, (DS_CARD, DS_MUTED, DS_INPUT))
    if checked:
        return (
            f"QPushButton {{ background-color:{bg_on}; color:{fg_on}; border:none;"
            f"border-radius:{DS_RADIUS}px; min-height:{FILTER_TAB_BTN_H}px; max-height:{FILTER_TAB_BTN_H}px;"
            f"padding:0 20px; font-size:{FILTER_TAB_FONT_PX}px; font-weight:700; }}"
        )
    return (
        f"QPushButton {{ background-color:{bg_off}; color:{DS_MUTED}; border:1px solid {DS_BORDER};"
        f"border-radius:{DS_RADIUS}px; min-height:{FILTER_TAB_BTN_H}px; max-height:{FILTER_TAB_BTN_H}px;"
        f"padding:0 20px; font-size:{FILTER_TAB_FONT_PX}px; font-weight:600; }}"
        f"QPushButton:hover {{ color:{DS_TEXT}; border-color:{bg_on}; background-color:{bg_off}; }}"
    )


def _tab_button_stylesheet(key: str, font_px: int, h: int, w: int, checked: bool) -> str:
    _ = (font_px, h, w)
    return _filter_tab_stylesheet(key, checked)


def _content_looks_like_html(s: Optional[str]) -> bool:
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


def _plain_preview_from_content(s: Optional[str], max_len: int = 40) -> str:
    from app.common.rich_html import html_to_plain_text

    raw = html_to_plain_text(s)
    if not raw:
        return ""
    raw = " ".join(raw.split())
    return raw[:max_len] + ("..." if len(raw) > max_len else "")


def _plain_full_from_content(s: Optional[str]) -> str:
    from app.common.rich_html import html_to_plain_text

    return " ".join(html_to_plain_text(s).split())


class TaskManagementWindow(QDialog):
    def __init__(
        self,
        tasks_data: Dict[str, Any],
        storage: JsonStorage,
        parent=None,
        embedded: bool = False,
        task_backend: Optional[TaskBackendClient] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("To Do 管理")
        self.resize(1700, 1020)
        if embedded:
            self.setWindowFlags(Qt.Widget)
            self.setWindowModality(Qt.NonModal)
            self.setMinimumSize(400, 320)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        else:
            self.setMinimumSize(1440, 900)
            self.setWindowModality(Qt.NonModal)
            self.setWindowFlags(
                self.windowFlags() | Qt.Window | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint
            )
        self._data = tasks_data
        self._storage = storage
        self._task_backend = task_backend
        self._task_data_source = "后端" if self._task_backend is not None else "本地"
        # 数据由主窗口打开本页前已 load_tasks；此处仅用本地 tasks.json 补齐后端缺项（与旧逻辑一致）。
        if self._task_backend is not None:
            local_data = self._storage.load_tasks()
            if isinstance(local_data, dict) and merge_local_task_aux_fields(self._data, local_data):
                save_tasks_data(self._storage, self._data, self._task_backend)
        print(f"[TaskManagement] 初始化数据源：{self._task_data_source}")
        self._tasks: List[Dict[str, Any]] = self._data.setdefault("tasks", [])
        self._current_filter = "all"
        self._selected_task_id: Optional[str] = None
        self._detail_mode = False
        self._report_view_mode = False
        self._report_detail_mode = False
        self._selected_report_id: Optional[str] = None
        self._completion_history_mode = False
        self._submissions_view_mode = False
        self._side_full_section: Optional[str] = None
        self._tab_buttons: Dict[str, QPushButton] = {}
        self._top_shift_px = 0
        self._hidden_task_cols: set = set()
        self._detail_save_action: Optional[Callable[[], None]] = None
        self._detail_delete_action: Optional[Callable[[], None]] = None
        self._right_content_layout: Optional[QVBoxLayout] = None
        self._report_thread: Optional[_DailyReportSceneThread] = None
        self._yunxiao_thread: Optional[_YunxiaoFillThread] = None
        self._report_generating = False
        self._pending_report_kind = ""
        self._pending_report_date_key = ""
        self._pending_report_sources_count = 0
        self._pending_report_model_name = ""
        self._data.setdefault("progress_logs", [])
        self._data.setdefault("daily_reports", [])
        self._data.setdefault("report_generation_logs", [])
        self._backfill_progress_logs_from_histories()
        self.setObjectName("taskMgmtRoot")
        self.setStyleSheet(ws_global_qss("taskMgmtRoot"))
        self._build_ui()
        self._shortcut_fullscreen = QShortcut(QKeySequence("F11"), self)
        self._shortcut_fullscreen.activated.connect(self._toggle_fullscreen)
        self._refresh()

    def reload_tasks_data(self, data: Dict[str, Any]) -> None:
        """Agent refresh_apps 统一刷新入口。"""
        if not isinstance(data, dict):
            return
        self._data = data
        self._tasks = self._data.setdefault("tasks", [])
        self._refresh()

    def _save(self) -> bool:
        backend_ok, src = save_tasks_data(self._storage, self._data, self._task_backend)
        self._task_data_source = "后端" if src == "backend" else "本地"
        if backend_ok:
            print("[TaskManagement] 保存成功：已写入后端。")
            return True
        print("[TaskManagement] 后端不可用，已兜底写入 backend/data/task_mgmt/tasks.json。")
        return False

    def _ensure_periodic_tasks(self) -> None:
        pts = self._data.get("periodic_tasks")
        if isinstance(pts, list) and pts:
            return
        now = now_iso()
        self._data["periodic_tasks"] = [
            {"id": "periodic_report_director", "title": "向总监汇报", "period": "weekly", "records": [], "created_at": now, "updated_at": now},
            {"id": "periodic_kb_record", "title": "知识库记录", "period": "monthly", "records": [], "created_at": now, "updated_at": now},
            {"id": "periodic_center_task", "title": "中心任务汇报", "period": "quarterly", "records": [], "created_at": now, "updated_at": now},
        ]

    def _rollover_work_today_tasks(self) -> None:
        td = date.today()
        for t in self._tasks:
            if t.get("kind") != "company" or _work_completed(t):
                continue
            if not t.get("is_today"):
                continue
            set_day = str(t.get("today_date") or "")[:10]
            if not set_day:
                continue
            try:
                sd = datetime.strptime(set_day, "%Y-%m-%d").date()
            except ValueError:
                continue
            if sd < td:
                t["is_today"] = False
                if not t.get("end_date") or str(t.get("end_date")) >= td.isoformat():
                    t["end_date"] = set_day

    def _kind_label(self, kind: str) -> str:
        return {"daily": "日常", "company": "工作", "normal": "普通"}.get(kind, kind)

    def _subtask_title(self, task: Dict[str, Any], subtask_id: str) -> str:
        sid = str(subtask_id or "").strip()
        if not sid:
            return ""
        for s in task.get("subtasks") or []:
            if isinstance(s, dict) and str(s.get("id")) == sid:
                return str(s.get("title") or "").strip()
        return ""

    def record_submission(
        self,
        task: Dict[str, Any],
        *,
        from_pct: int,
        to_pct: int,
        note: str,
        subtask_id: str = "",
        hours: float = 0,
    ) -> None:
        """统一提交记录：含 task_id / subtask_id / 进度变化 / 耗时。"""
        _append_progress_history(task, from_pct, to_pct, note)
        hist = task.get("progress_history")
        if isinstance(hist, list) and hist:
            last = hist[-1]
            if isinstance(last, dict):
                last["completed"] = int(to_pct) >= 100
                if subtask_id:
                    last["subtask_id"] = subtask_id
                    st = self._subtask_title(task, subtask_id)
                    if st:
                        last["subtask_title"] = st
                if hours:
                    last["hours"] = hours
        if int(to_pct) >= 100 and not subtask_id:
            task["is_completed"] = True
            task["completed_at"] = now_iso()
        elif int(to_pct) < 100:
            task["is_completed"] = False
            task["completed_at"] = None
        task["progress"] = int(to_pct)
        logs = self._data.setdefault("progress_logs", [])
        if not isinstance(logs, list):
            self._data["progress_logs"] = []
            logs = self._data["progress_logs"]
        project_name = str(task.get("project_name", "") or task.get("category", "")).strip() or "未归档项目"
        project_group = str(task.get("project_group") or "").strip()
        if not project_group:
            project_group = self._project_group_for_name(project_name)
            task["project_group"] = project_group
        logs.append(
            {
                "id": f"pl_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
                "task_id": task.get("id", ""),
                "subtask_id": str(subtask_id or ""),
                "kind": task.get("kind", ""),
                "task_title": task.get("title", ""),
                "project_name": project_name,
                "project_group": project_group,
                "from": int(from_pct),
                "to": int(to_pct),
                "note": note.strip(),
                "hours": float(hours or 0),
                "at": now_iso(),
                "date": datetime.now().strftime("%Y-%m-%d"),
            }
        )

    def _record_progress_update(self, task: Dict[str, Any], from_pct: int, to_pct: int, note: str) -> None:
        self.record_submission(task, from_pct=from_pct, to_pct=to_pct, note=note, subtask_id="")

    def update_submission_after_weight_change(
        self,
        task: Dict[str, Any],
        subtask_id: str,
        from_pct: int,
        to_pct: int,
    ) -> None:
        """已完成子任务权重变更后，回写对应提交记录的进度变化。"""
        sid = str(subtask_id or "").strip()
        if not sid:
            return
        hist = task.get("progress_history")
        if isinstance(hist, list):
            for item in reversed(hist):
                if isinstance(item, dict) and str(item.get("subtask_id") or "") == sid:
                    item["from"] = int(from_pct)
                    item["to"] = int(to_pct)
                    break
        task_id = str(task.get("id", ""))
        logs = self._data.get("progress_logs") or []
        if isinstance(logs, list):
            for item in reversed(logs):
                if (
                    isinstance(item, dict)
                    and str(item.get("task_id") or "") == task_id
                    and str(item.get("subtask_id") or "") == sid
                ):
                    item["from"] = int(from_pct)
                    item["to"] = int(to_pct)
                    break

    def _backfill_progress_logs_from_histories(self) -> int:
        """从任务 progress_history 自动补齐 progress_logs（兼容旧数据/漏记场景）。"""
        logs = self._data.setdefault("progress_logs", [])
        if not isinstance(logs, list):
            self._data["progress_logs"] = []
            logs = self._data["progress_logs"]
        existed = set()
        for item in logs:
            if not isinstance(item, dict):
                continue
            existed.add(
                (
                    str(item.get("task_id", "")),
                    str(item.get("at", "")),
                    int(item.get("from", 0) or 0),
                    int(item.get("to", 0) or 0),
                    str(item.get("note", "") or "").strip(),
                )
            )
        added = 0
        for task in self._tasks:
            if not isinstance(task, dict):
                continue
            hist = task.get("progress_history")
            if not isinstance(hist, list):
                continue
            task_id = str(task.get("id", ""))
            kind = str(task.get("kind", ""))
            title = str(task.get("title", ""))
            project_name = str(task.get("project_name", "") or task.get("category", "")).strip() or "未归档项目"
            for i, h in enumerate(hist):
                if not isinstance(h, dict):
                    continue
                at = str(h.get("at", "") or "").strip()
                fr = int(h.get("from", 0) or 0)
                to = int(h.get("to", 0) or 0)
                note = str(h.get("note", "") or "").strip()
                key = (task_id, at, fr, to, note)
                if key in existed:
                    continue
                date_val = at[:10] if len(at) >= 10 else datetime.now().strftime("%Y-%m-%d")
                subtask_id = str(h.get("subtask_id") or "")
                project_group = str(task.get("project_group") or "").strip()
                if not project_group:
                    project_group = self._project_group_for_name(project_name)
                logs.append(
                    {
                        "id": f"pl_backfill_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{i}",
                        "task_id": task_id,
                        "subtask_id": subtask_id,
                        "kind": kind,
                        "task_title": title,
                        "project_name": project_name,
                        "project_group": project_group,
                        "from": fr,
                        "to": to,
                        "note": note,
                        "hours": float(h.get("hours") or 0),
                        "at": at or now_iso(),
                        "date": date_val,
                    }
                )
                existed.add(key)
                added += 1
        return added

    def _build_report_card(self, report: Dict[str, Any]) -> QWidget:
        row = _TaskListRow(report, self._open_report_detail)
        row.setFixedHeight(78)
        lay = QHBoxLayout(row)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(10)
        title = QLabel(f"{report.get('date', '')} 日报")
        title.setStyleSheet(f"font-size:{FONT_BODY}px; color:#f8fafc; font-weight:800; background:transparent; border:none;")
        tm = QLabel(f"生成时间：{_format_at_display(report.get('generated_at'))}")
        tm.setStyleSheet(f"font-size:{FONT_XS}px; color:#94a3b8; background:transparent; border:none;")
        lay.addWidget(title, 2)
        lay.addWidget(tm, 3)
        return row

    def _render_report_view(self) -> None:
        assert self._right_content_layout is not None
        reports = self._data.get("daily_reports", [])
        if not isinstance(reports, list):
            reports = []
        curr = self._current_filter
        items = [r for r in reports if isinstance(r, dict) and _report_tab_key(r) == curr]
        items = sorted(items, key=lambda x: str(x.get("generated_at", "")), reverse=True)
        if self._report_detail_mode and self._selected_report_id:
            one = next((x for x in items if x.get("id") == self._selected_report_id), None)
            if one is not None:
                self._right_content_layout.addWidget(self._build_report_detail(one))
                return
            self._report_detail_mode = False
            self._selected_report_id = None
        toolbar = QHBoxLayout()
        btn_create = QPushButton("创建今日日报")
        btn_create.setStyleSheet(_ds_btn_primary())
        btn_create.setFixedHeight(DS_BTN_H)
        btn_create.clicked.connect(self._open_create_today_report_dialog)
        toolbar.addWidget(btn_create, 0)
        toolbar.addStretch(1)
        tbw = QWidget()
        tbw.setLayout(toolbar)
        self._right_content_layout.addWidget(tbw)
        if not items:
            self._right_content_layout.addWidget(
                self._empty_hint("暂无日报。可点击「生成日报」由 AI 生成，或「创建今日日报」手动选择一级项目。")
            )
            return
        for r in items:
            self._right_content_layout.addWidget(self._build_report_card(r))

    def _open_report_detail(self, report: Dict[str, Any]) -> None:
        self._selected_report_id = str(report.get("id", ""))
        self._report_detail_mode = True
        self._refresh()

    def _build_report_detail(self, report: Dict[str, Any]) -> QWidget:
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(14)
        head = QLabel(f"{report.get('date', '')} 日报详情")
        head.setStyleSheet(f"font-size:{FONT_PAGE}px; font-weight:900; color:#f8fafc;")
        meta = QLabel(f"生成时间：{_format_at_display(report.get('generated_at'))}")
        meta.setStyleSheet(f"font-size:{FONT_XS}px; color:#94a3b8;")
        lay.addWidget(head)
        lay.addWidget(meta)
        sections = report.get("sections")
        editors: List[QPlainTextEdit] = []
        if isinstance(sections, list) and sections:
            for sec in sections:
                if not isinstance(sec, dict):
                    continue
                glab = QLabel(f"【{sec.get('group_name', '一级项目')}】")
                glab.setStyleSheet(f"font-size:{FONT_EMPH}px; font-weight:700; color:#e2e8f0;")
                ed = QPlainTextEdit()
                ed.setMinimumHeight(180)
                ed.setPlainText(str(sec.get("content", "") or ""))
                lay.addWidget(glab)
                lay.addWidget(ed)
                editors.append(ed)
        else:
            editor = QPlainTextEdit()
            editor.setMinimumHeight(520)
            editor.setPlainText(str(report.get("content", "") or ""))
            lay.addWidget(editor)
            editors.append(editor)
        btns = QHBoxLayout()
        btn_back = QPushButton("返回日报列表")
        btn_save = QPushButton("保存日报内容")
        btn_fill = QPushButton("日报填写")
        btn_fill.setStyleSheet(
            f"QPushButton {{ background:#16A34A; color:#fff; border:none; border-radius:8px; "
            f"padding:8px 18px; font-weight:700; }}"
            f"QPushButton:hover {{ background:#15803D; }}"
        )
        btn_fill.setFixedHeight(DS_BTN_H)
        btns.addWidget(btn_back)
        btns.addWidget(btn_fill)
        btns.addStretch(1)
        btns.addWidget(btn_save)
        lay.addLayout(btns)

        def _back() -> None:
            self._report_detail_mode = False
            self._selected_report_id = None
            self._refresh()

        def _save_report() -> None:
            if isinstance(sections, list) and sections:
                for sec, ed in zip(sections, editors):
                    if isinstance(sec, dict):
                        sec["content"] = ed.toPlainText().strip()
                report["content"] = "\n\n".join(
                    f"【{s.get('group_name','')}】\n{s.get('content','')}"
                    for s in sections
                    if isinstance(s, dict)
                )
            else:
                report["content"] = editors[0].toPlainText().strip()
            report["updated_at"] = now_iso()
            self._save()
            QMessageBox.information(self, "提示", "日报内容已保存。")

        btn_back.clicked.connect(_back)
        btn_save.clicked.connect(_save_report)
        btn_fill.clicked.connect(lambda: self._start_yunxiao_fill(report, sections, editors))
        return wrap

    def _open_create_today_report_dialog(self) -> None:
        if self._current_filter not in ("routine", "growth", "misc"):
            QMessageBox.information(self, "提示", "请先选择具体 To Do 类型。")
            return
        report_day = default_report_day_key()
        groups = collect_group_names_for_day(self._data, report_day)
        d = QDialog(self)
        d.setWindowTitle("创建今日日报")
        d.resize(520, 420)
        root = QVBoxLayout(d)
        root.addWidget(QLabel(f"日期：{report_day}（一级项目可多选，二级内容由后续填写/生成）"))
        checks: List[Tuple[QCheckBox, str]] = []
        box = QVBoxLayout()
        for gn in groups:
            cb = QCheckBox(gn)
            cb.setChecked(True)
            checks.append((cb, gn))
            box.addWidget(cb)
        if not checks:
            hint = QLabel("暂无已配置一级项目，请在下方新增。")
            hint.setStyleSheet("color:#94a3b8;")
            box.addWidget(hint)
        scroll_host = QWidget()
        scroll_host.setLayout(box)
        root.addWidget(scroll_host, 1)
        add_row = QHBoxLayout()
        new_name = QLineEdit()
        new_name.setPlaceholderText("新增一级项目名称")
        btn_add = QPushButton("添加")
        add_row.addWidget(new_name, 1)
        add_row.addWidget(btn_add)
        root.addLayout(add_row)

        def _add_group() -> None:
            name = new_name.text().strip()
            if not name:
                return
            if any(g == name for _, g in checks):
                QMessageBox.information(d, "提示", "该项目已存在。")
                return
            cb = QCheckBox(name)
            cb.setChecked(True)
            checks.append((cb, name))
            box.addWidget(cb)
            new_name.clear()

        btn_add.clicked.connect(_add_group)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = QPushButton("创建")
        cancel = QPushButton("取消")
        row.addWidget(ok)
        row.addWidget(cancel)
        root.addLayout(row)
        ok.clicked.connect(d.accept)
        cancel.clicked.connect(d.reject)
        if d.exec_() != QDialog.Accepted:
            return
        selected = [g for cb, g in checks if cb.isChecked()]
        if not selected:
            QMessageBox.warning(self, "提示", "请至少选择一个一级项目。")
            return
        entry = create_manual_daily_report(
            self._data,
            report_day=report_day,
            todo_tab=self._current_filter,
            group_names=selected,
        )
        reports = self._data.setdefault("daily_reports", [])
        if not isinstance(reports, list):
            self._data["daily_reports"] = []
            reports = self._data["daily_reports"]
        reports.append(entry)
        self._save()
        self._report_view_mode = True
        self._selected_report_id = str(entry.get("id", ""))
        self._report_detail_mode = True
        self._refresh()
        QMessageBox.information(self, "已创建", f"已创建 {report_day} 日报，共 {len(selected)} 个一级项目区块。")

    def _pick_report_section(
        self,
        report: Dict[str, Any],
        sections: Optional[List[Dict[str, Any]]],
        editors: List[QPlainTextEdit],
    ) -> Optional[Dict[str, Any]]:
        secs = list(sections) if isinstance(sections, list) and sections else find_report_sections(report)
        if not secs:
            QMessageBox.warning(self, "提示", "当前日报没有可填写的一级项目内容。")
            return None
        if len(secs) == 1:
            sec = dict(secs[0])
            if editors:
                sec["content"] = editors[0].toPlainText().strip()
            return sec
        names = [str(s.get("group_name") or f"区块{i+1}") for i, s in enumerate(secs)]
        d = QDialog(self)
        d.setWindowTitle("选择一级项目")
        lay = QVBoxLayout(d)
        lay.addWidget(QLabel("选择要填入云效的一级项目："))
        combo = QComboBox()
        for n in names:
            combo.addItem(n)
        lay.addWidget(combo)
        row = QHBoxLayout()
        ok = QPushButton("确定")
        cancel = QPushButton("取消")
        row.addStretch(1)
        row.addWidget(ok)
        row.addWidget(cancel)
        lay.addLayout(row)
        ok.clicked.connect(d.accept)
        cancel.clicked.connect(d.reject)
        if d.exec_() != QDialog.Accepted:
            return None
        idx = combo.currentIndex()
        sec = dict(secs[idx])
        if idx < len(editors):
            sec["content"] = editors[idx].toPlainText().strip()
        return sec

    def _start_yunxiao_fill(
        self,
        report: Dict[str, Any],
        sections: Optional[List[Dict[str, Any]]],
        editors: List[QPlainTextEdit],
    ) -> None:
        if self._yunxiao_thread is not None and self._yunxiao_thread.isRunning():
            QMessageBox.information(self, "提示", "云效 demo 正在运行，请稍候。")
            return
        ready, ready_msg = automation_ready()
        if not ready:
            QMessageBox.warning(self, "缺少依赖", ready_msg)
            return
        sec = self._pick_report_section(report, sections, editors)
        if sec is None:
            return
        payload = section_fill_payload(self._data, report, sec)
        user, pwd = resolve_credentials()
        if not user or not pwd:
            cred_d = QDialog(self)
            cred_d.setWindowTitle("云效登录")
            form = QFormLayout(cred_d)
            u = QLineEdit(user)
            p = QLineEdit(pwd)
            p.setEchoMode(QLineEdit.Password)
            form.addRow("账号", u)
            form.addRow("密码", p)
            row = QHBoxLayout()
            ok = QPushButton("开始")
            cancel = QPushButton("取消")
            row.addWidget(ok)
            row.addWidget(cancel)
            form.addRow(row)
            ok.clicked.connect(cred_d.accept)
            cancel.clicked.connect(cred_d.reject)
            if cred_d.exec_() != QDialog.Accepted:
                return
            user = u.text().strip()
            pwd = p.text()
            if not user or not pwd:
                QMessageBox.warning(self, "提示", "请填写账号密码。")
                return
        summary = (
            f"一级项目：{payload.get('project_group')}\n"
            f"工作时长：{payload.get('work_duration')}（合计 {payload.get('hours')} 小时）\n"
            f"日期：{payload.get('report_date')}\n\n"
            "将弹出可视化 Chrome 窗口，您可以全程看着自动填表。\n"
            "验证码需您在浏览器中手动输入；填表完成后不会自动提交。"
        )
        if QMessageBox.question(self, "日报填写 Demo", summary) != QMessageBox.Yes:
            return
        self._yunxiao_thread = _YunxiaoFillThread(payload, username=user, password=pwd)
        self._yunxiao_thread.need_confirm.connect(self._on_yunxiao_need_confirm)
        self._yunxiao_thread.progress.connect(lambda m: print(f"[YunxiaoDemo] {m}"))
        self._yunxiao_thread.success.connect(self._on_yunxiao_success)
        self._yunxiao_thread.error.connect(self._on_yunxiao_error)
        self._yunxiao_thread.finished.connect(lambda: setattr(self, "_yunxiao_thread", None))
        self._yunxiao_thread.start()

    def _on_yunxiao_need_confirm(self, message: str) -> None:
        QMessageBox.information(self, "云效 Demo — 需要您操作", message)
        if self._yunxiao_thread is not None:
            self._yunxiao_thread.confirm_continue()

    def _on_yunxiao_success(self, message: str) -> None:
        QMessageBox.information(self, "日报填写 Demo", message)

    def _on_yunxiao_error(self, err: str) -> None:
        QMessageBox.critical(self, "日报填写失败", err)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(DS_SP[2], DS_SP[2], DS_SP[2], DS_SP[2])
        outer.setSpacing(0)
        self._top_bar = QWidget()
        self._top_bar.setFixedHeight(0)
        self._top_slide = QWidget()
        slide_layout = QHBoxLayout(self._top_slide)
        slide_layout.setContentsMargins(0, 0, 0, 0)
        slide_layout.setSpacing(DS_SP[0])
        for key in ("all", "growth", "misc", "routine"):
            text = TAB_LABELS[key]
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(FILTER_TAB_BTN_H)
            btn.setMinimumWidth(96)
            btn.clicked.connect(lambda _=False, k=key: self._set_filter(k))
            self._tab_buttons[key] = btn
            slide_layout.addWidget(btn)
        _default_tab = "all"
        if _default_tab in self._tab_buttons:
            self._tab_buttons[_default_tab].setChecked(True)
        self._btn_save = QPushButton("保存")
        self._btn_save.setFixedHeight(DS_BTN_H)
        self._btn_save.setFixedWidth(100)
        self._btn_save.setStyleSheet(_ds_btn_primary())
        self._btn_save.clicked.connect(self._save_current_detail)
        self._btn_save.setParent(self._top_bar)
        self._btn_save.setVisible(False)
        self._btn_save_opacity = QGraphicsOpacityEffect(self._btn_save)
        self._btn_save_opacity.setOpacity(0.0)
        self._btn_save.setGraphicsEffect(self._btn_save_opacity)

        self._btn_back = QPushButton("返回")
        self._btn_back.setFixedHeight(DS_BTN_H)
        self._btn_back.setFixedWidth(100)
        self._btn_back.setStyleSheet(_ds_btn_ghost())
        self._btn_back.clicked.connect(self._exit_detail_mode)
        self._btn_back.setParent(self._top_bar)
        self._btn_back.setVisible(False)
        self._btn_back_opacity = QGraphicsOpacityEffect(self._btn_back)
        self._btn_back_opacity.setOpacity(0.0)
        self._btn_back.setGraphicsEffect(self._btn_back_opacity)

        self._btn_delete = QPushButton("删除")
        self._btn_delete.setFixedHeight(DS_BTN_H)
        self._btn_delete.setFixedWidth(100)
        self._btn_delete.setStyleSheet(_ds_btn_danger())
        self._btn_delete.clicked.connect(self._delete_current_detail)
        self._btn_delete.setParent(self._top_bar)
        self._btn_delete.setVisible(False)
        self._btn_delete_opacity = QGraphicsOpacityEffect(self._btn_delete)
        self._btn_delete_opacity.setOpacity(0.0)
        self._btn_delete.setGraphicsEffect(self._btn_delete_opacity)

        self._btn_done_history = QPushButton("任务完成记录")
        self._btn_done_history.setFixedHeight(DS_BTN_H)
        self._btn_done_history.setMinimumWidth(140)
        self._btn_done_history.setCursor(Qt.PointingHandCursor)
        self._btn_done_history.setStyleSheet(
            f"QPushButton {{ background:#16A34A; color:#FFFFFF; border:1px solid #22C55E;"
            f"border-radius:{DS_RADIUS}px; padding:0 14px; font-size:{FONT_XS}px; font-weight:700; }}"
            f"QPushButton:hover {{ background:#15803D; }}"
        )
        self._btn_done_history.clicked.connect(self._toggle_completion_history_mode)

        self._btn_bulk_delete = QPushButton("批量删除")
        self._btn_bulk_delete.setFixedHeight(DS_BTN_H)
        self._btn_bulk_delete.setCursor(Qt.PointingHandCursor)
        self._btn_bulk_delete.setStyleSheet(_ds_btn_danger())
        self._btn_bulk_delete.clicked.connect(self._delete_selected_tasks)

        self._sync_tab_styles()
        self._top_slide.adjustSize()
        self._layout_top_controls()
        outer.addWidget(self._top_bar)
        outer.setSpacing(DS_SP[2])

        self._body_host = QWidget()
        self._body_host.setObjectName("taskBodyHost")
        self._body_host.setStyleSheet("background:transparent;")
        body = QHBoxLayout(self._body_host)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self._body_layout = body
        outer.addWidget(self._body_host, 1)

        self._main_split = QSplitter(Qt.Horizontal)
        self._main_split.setHandleWidth(2)
        self._main_split.setChildrenCollapsible(False)
        body.addWidget(self._main_split, 1)

        self._left_column = _FixedSidebarColumn(["overdue", "today", "short"])
        self._left_column.setStyleSheet("background:transparent; border:none;")
        self._left_column.setAutoFillBackground(False)
        self._left_column.setMinimumWidth(180)
        self._left_column.setMaximumWidth(420)
        self._left_pref_w = LEFT_PANEL_PREF_W
        self._right_pref_w = RIGHT_PANEL_PREF_W
        self._main_split.addWidget(self._left_column)

        self._center_wrap = QWidget()
        self._center_wrap.setStyleSheet("background:transparent;")
        self._center_wrap.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._center_wrap.setMinimumWidth(320)
        center_lay = QVBoxLayout(self._center_wrap)
        center_lay.setContentsMargins(8, 0, 8, 0)
        center_lay.setSpacing(DS_SP[1])
        self._center_filter_bar = QWidget()
        self._center_filter_bar.setStyleSheet("background: transparent; border: none;")
        self._center_filter_bar.setAutoFillBackground(False)
        self._center_filter_bar.setFixedHeight(FILTER_TAB_BTN_H + DS_SP[0])
        cfb = QHBoxLayout(self._center_filter_bar)
        cfb.setContentsMargins(0, 0, 0, 0)
        cfb.setSpacing(DS_SP[0])
        cfb.addStretch(1)
        cfb.addWidget(self._top_slide, 0)
        cfb.addStretch(1)
        center_lay.addWidget(self._center_filter_bar, 0)

        self._center_action_bar = self._build_center_action_bar()
        center_lay.addWidget(self._center_action_bar, 0)

        self._right_scroll = QScrollArea()
        self._right_scroll.setObjectName("taskListScroll")
        self._right_scroll.setWidgetResizable(True)
        self._right_scroll.setFrameShape(QFrame.NoFrame)
        self._right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._right_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        right_inner = QWidget()
        right_inner.setObjectName("taskCenterInner")
        right_inner.setStyleSheet("background:transparent;")
        self._right_content_layout = QVBoxLayout(right_inner)
        self._right_content_layout.setContentsMargins(0, 0, 0, 0)
        self._right_content_layout.setSpacing(DS_SP[1])
        self._right_content_layout.setAlignment(Qt.AlignTop)
        right_inner.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self._right_scroll.setWidget(right_inner)
        center_lay.addWidget(self._right_scroll, 1)

        self._center_status_bar = self._build_center_status_bar()
        center_lay.addWidget(self._center_status_bar, 0)
        self._main_split.addWidget(self._center_wrap)

        self._right_wrap = QWidget()
        self._right_wrap.setStyleSheet("background:transparent;")
        self._right_wrap.setMinimumWidth(160)
        self._right_wrap.setMaximumWidth(400)
        right_col = QVBoxLayout(self._right_wrap)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(DS_SP[1])
        self._right_top_bar = QWidget()
        self._right_top_bar.setStyleSheet("background:transparent;")
        self._right_top_bar.setFixedHeight(DS_BTN_H)
        rtl = QHBoxLayout(self._right_top_bar)
        rtl.setContentsMargins(0, 0, 0, 0)
        rtl.setSpacing(DS_SP[0])
        rtl.setAlignment(Qt.AlignTop)
        rtl.addStretch(1)
        rtl.addWidget(self._btn_done_history, 0, Qt.AlignTop)
        rtl.addWidget(self._btn_bulk_delete, 0, Qt.AlignTop)
        right_col.addWidget(self._right_top_bar, 0)
        self._far_right_column = _FixedSidebarColumn(["routine", "long"])
        self._far_right_column.setStyleSheet("background:transparent; border:none;")
        self._far_right_column.setAutoFillBackground(False)
        right_col.addWidget(self._far_right_column, 1)
        self._main_split.addWidget(self._right_wrap)

        from app.common.widgets.left_panel_guard import configure_protected_side_splitter

        configure_protected_side_splitter(self._main_split, fixed_indices=(0, 2), content_stretch=1)
        self._main_split.splitterMoved.connect(self._persist_task_splitter)
        self._restore_task_splitter()
        self._update_side_column_heights()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._apply_responsive_scale()
        self._layout_top_controls()
        self._update_side_column_heights()
        self._update_responsive_task_cols()

    def _persist_task_splitter(self, *_args) -> None:
        split = getattr(self, "_main_split", None)
        if split is None:
            return
        sizes = split.sizes()
        if not sizes or sum(sizes) <= 0:
            return
        if len(sizes) >= 1 and sizes[0] >= 160:
            self._left_pref_w = int(sizes[0])
        if len(sizes) >= 3 and sizes[2] >= 140:
            self._right_pref_w = int(sizes[2])
        s = QSettings("LLM", "tasks")
        s.setValue("task_mgmt/splitter_sizes", sizes)

    def _restore_task_splitter(self) -> None:
        split = getattr(self, "_main_split", None)
        if split is None:
            return
        s = QSettings("LLM", "tasks")
        raw = s.value("task_mgmt/splitter_sizes")
        sizes = None
        if isinstance(raw, list) and len(raw) == 3:
            try:
                sizes = [max(120, int(x)) for x in raw]
            except (TypeError, ValueError):
                sizes = None
        if sizes:
            split.setSizes(sizes)
            self._left_pref_w = sizes[0]
            self._right_pref_w = sizes[2]
        else:
            left_w = int(getattr(self, "_left_pref_w", LEFT_PANEL_PREF_W) or LEFT_PANEL_PREF_W)
            right_w = int(getattr(self, "_right_pref_w", RIGHT_PANEL_PREF_W) or RIGHT_PANEL_PREF_W)
            split.setSizes([left_w, 640, right_w])

    def _sync_tab_styles(self) -> None:
        for k, b in self._tab_buttons.items():
            b.setFixedHeight(FILTER_TAB_BTN_H)
            b.setStyleSheet(_filter_tab_stylesheet(k, b.isChecked()))
        if getattr(self, "_btn_save", None) is not None:
            self._btn_save.setFixedHeight(DS_BTN_H)
        if getattr(self, "_btn_back", None) is not None:
            self._btn_back.setFixedHeight(DS_BTN_H)
        if getattr(self, "_btn_delete", None) is not None:
            self._btn_delete.setFixedHeight(DS_BTN_H)

    def _compute_hidden_task_cols(self, width: int) -> set:
        hidden: set = set()
        used = sum(_TASK_COL_MIN.values())
        avail = max(0, width - 24)
        for key in _TASK_COL_HIDE_ORDER:
            if used <= avail:
                break
            if key in _TASK_COL_MIN:
                hidden.add(key)
                used -= _TASK_COL_MIN[key]
        return hidden

    def _update_responsive_task_cols(self) -> None:
        if not getattr(self, "_right_scroll", None):
            return
        w = self._right_scroll.viewport().width()
        new_hidden = self._compute_hidden_task_cols(w)
        if new_hidden != self._hidden_task_cols:
            self._hidden_task_cols = new_hidden
            if not self._detail_mode:
                self._refresh()

    def _detail_uses_embedded_header(self) -> bool:
        if not self._detail_mode or not self._selected_task_id:
            return False
        task = next((t for t in self._tasks if t.get("id") == self._selected_task_id), None)
        return task is not None and task.get("kind") in ("company", "normal")

    def _apply_responsive_scale(self) -> None:
        if self._detail_uses_embedded_header():
            bar_h = 0
        elif self._detail_mode:
            bar_h = DS_BTN_H + DS_SP[2]
        else:
            bar_h = 0
        self._top_bar.setFixedHeight(bar_h)
        if getattr(self, "_center_wrap", None) is not None:
            cw = self._center_wrap.width()
            compact = cw > 0 and cw < 920
            for btn in self._tab_buttons.values():
                btn.setMinimumWidth(80 if compact else 96)
        self._sync_tab_styles()
        inner = self._right_scroll.widget()
        if inner is not None:
            inner.setMinimumWidth(0)

    def _apply_responsive_columns(self) -> None:
        """QSplitter 托管三栏；仅确保左右可见与最小宽，不再按宽度藏栏。"""
        split = getattr(self, "_main_split", None)
        if split is None:
            return
        self._left_column.setVisible(True)
        self._right_wrap.setVisible(True)
        self._left_column.setMinimumWidth(180)
        self._left_column.setMaximumWidth(420)
        self._right_wrap.setMinimumWidth(160)
        self._right_wrap.setMaximumWidth(400)
        self._center_wrap.setMinimumWidth(320)
        self._body_host.setMinimumWidth(0)

    def on_shell_right_panel_changed(self, collapsed: bool = False) -> None:
        """Shell 右栏变化后重申左栏宽，避免比例重算把左栏挤没。"""
        del collapsed
        from app.common.widgets.left_panel_guard import reapply_splitter_left_width

        reapply_splitter_left_width(
            getattr(self, "_main_split", None),
            getattr(self, "_left_pref_w", LEFT_PANEL_PREF_W),
            left_index=0,
            min_content=320,
        )
        self._update_side_column_heights()

    def _side_viewport_height(self, *, for_far_right: bool = False) -> int:
        if for_far_right:
            return self._far_right_viewport_height()
        if getattr(self, "_body_host", None) is not None and self._body_host.height() > 0:
            body_h = self._body_host.height()
        else:
            outer = self.layout()
            if outer is None:
                return 600
            top_h = self._top_bar.height() if getattr(self, "_top_bar", None) else 0
            m = outer.contentsMargins()
            spacing = outer.spacing()
            body_h = self.height() - top_h - m.top() - m.bottom() - spacing
        return max(SIDE_TASK_ROW_H * 2, body_h)

    def _far_right_viewport_height(self) -> int:
        """右侧栏：顶栏仅容纳按钮，其余高度全部给规律/长期卡片。"""
        if getattr(self, "_right_wrap", None) is not None and self._right_wrap.height() > 0:
            wrap_h = self._right_wrap.height()
        else:
            wrap_h = self._side_viewport_height(for_far_right=False)
        spacing = 0
        if getattr(self, "_right_wrap", None) is not None:
            lay = self._right_wrap.layout()
            if lay is not None:
                spacing = lay.spacing()
        top_h = DS_BTN_H
        col_h = max(SIDE_TASK_ROW_H * 2, wrap_h - top_h - spacing)
        if getattr(self, "_right_top_bar", None) is not None:
            self._right_top_bar.setFixedHeight(top_h)
        return col_h

    def _update_side_column_heights(self, *, repopulate_on_change: bool = True) -> None:
        prev = getattr(self, "_side_max_visible", None)
        if getattr(self, "_left_column", None) is not None:
            self._left_column.apply_viewport_height(self._side_viewport_height(for_far_right=False))
        if getattr(self, "_far_right_column", None) is not None:
            self._far_right_column.apply_viewport_height(self._far_right_viewport_height())
        left_max = self._left_column.max_visible_rows() if getattr(self, "_left_column", None) else 1
        right_max = self._far_right_column.max_visible_rows() if getattr(self, "_far_right_column", None) else 1
        cur = (left_max, right_max)
        self._side_max_visible = cur
        if repopulate_on_change and prev is not None and cur != prev and getattr(self, "_tasks", None):
            self._repopulate_side_columns()

    def _layout_top_controls(self) -> None:
        if getattr(self, "_center_filter_bar", None) is not None:
            self._center_filter_bar.setVisible(not self._detail_mode)
        self._sync_center_action_bar()
        bar_h = self._top_bar.height()
        if bar_h <= 0:
            return
        save_x = 12
        save_y = (bar_h - self._btn_save.height()) // 2
        self._btn_save.move(save_x, save_y)
        delete_x = save_x + self._btn_save.width() + 10
        delete_y = (bar_h - self._btn_delete.height()) // 2
        self._btn_delete.move(delete_x, delete_y)
        back_x = delete_x + self._btn_delete.width() + 10
        back_y = (bar_h - self._btn_back.height()) // 2
        self._btn_back.move(back_x, back_y)

        if getattr(self, "_btn_done_history", None) is not None:
            self._btn_done_history.setText("返回总览" if self._completion_history_mode else "任务完成记录")

    def _clear_layout(self, layout: Optional[QVBoxLayout]) -> None:
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

    def _section_title(self, text: str, size: int = 16) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet(f"font-size:{size}px; font-weight:800; color:#f8fafc;")
        return lab

    def _section_header_bar(
        self,
        title: str,
        section_key: str,
        *,
        show_top_view_all: bool = False,
        show_add: bool = False,
    ) -> QWidget:
        tag_color = SECTION_TAG.get(section_key, DS_MUTED)
        wrap = QWidget()
        wrap.setStyleSheet(_SECTION_PLAIN_WRAP_QSS)
        wrap.setAutoFillBackground(False)
        row = QHBoxLayout(wrap)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        icon_map = {
            "overdue": ("▲", SECTION_TITLE_COLOR.get("overdue", "#F87171")),
            "today": ("●", SECTION_TITLE_COLOR.get("today", "#60A5FA")),
            "short": ("●", SECTION_TITLE_COLOR.get("short", "#4ADE80")),
            "routine": ("●", SECTION_TITLE_COLOR.get("routine", "#C4B5FD")),
            "long": ("●", SECTION_TITLE_COLOR.get("long", "#FB923C")),
        }
        icon_char, icon_color = icon_map.get(section_key, ("●", tag_color))
        dot = QLabel(icon_char)
        dot.setStyleSheet(
            f"font-size:{FONT_XS}px; color:{icon_color}; background:transparent; border:none; padding:0;"
        )
        row.addWidget(dot, 0, Qt.AlignVCenter)
        lab = QLabel(title)
        accent = SECTION_TITLE_COLOR.get(section_key, DS_TEXT)
        lab.setStyleSheet(
            f"font-size:{SIDE_CARD_TITLE_FONT_PX}px; font-weight:700; color:{accent};"
            f"background:transparent; border:none;"
        )
        row.addWidget(lab, 1)
        side_btn_style = (
            f"QPushButton {{ background:transparent; color:{accent}; border:none;"
            f"font-size:{SIDE_CARD_TITLE_FONT_PX}px; font-weight:600; padding:0 6px;"
            f"min-height:{SIDE_SECTION_HEADER_H}px; max-height:{SIDE_SECTION_HEADER_H}px; }}"
            f"QPushButton:hover {{ color:{DS_TEXT}; }}"
        )
        muted_btn_style = (
            f"QPushButton {{ background:transparent; color:{DS_MUTED}; border:none;"
            f"font-size:{SIDE_CARD_TITLE_FONT_PX}px; font-weight:600; padding:0 6px;"
            f"min-height:{SIDE_SECTION_HEADER_H}px; max-height:{SIDE_SECTION_HEADER_H}px; }}"
            f"QPushButton:hover {{ color:{DS_TEXT}; }}"
        )
        if show_add:
            add_btn = QPushButton("+ 添加")
            add_btn.setStyleSheet(muted_btn_style)
            add_btn.setCursor(Qt.PointingHandCursor)
            add_btn.clicked.connect(lambda _=False, k=section_key: self._on_side_add_task(k))
            row.addWidget(add_btn, 0, Qt.AlignRight | Qt.AlignVCenter)
        if show_top_view_all and section_key:
            view_btn = self._make_view_all_link(section_key)
            view_btn.setStyleSheet(side_btn_style)
            row.addWidget(view_btn, 0, Qt.AlignRight | Qt.AlignVCenter)
        return wrap

    def _on_side_add_task(self, section_key: str) -> None:
        self._report_view_mode = False
        self._submissions_view_mode = False
        if section_key == "today":
            self._set_filter("all")
            self._open_create_todo_dialog()
        elif section_key == "short":
            self._set_filter("all")
            self._open_create_todo_dialog()
        elif section_key == "routine":
            self._set_filter("routine")
            self._on_bulk_add()

    def _make_view_all_link(self, section_key: str) -> QPushButton:
        btn = QPushButton("查看全部")
        btn.setStyleSheet(_ds_btn_ghost())
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(lambda _=False, k=section_key: self._on_view_all_section(k))
        return btn

    def _make_view_all_footer(self, section_key: str, total: int) -> QWidget:
        wrap = QWidget()
        wrap.setStyleSheet(_SECTION_PLAIN_WRAP_QSS)
        wrap.setAutoFillBackground(False)
        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(0, 6, 0, 2)
        lay.addStretch(1)
        btn = self._make_view_all_link(section_key)
        btn.setEnabled(total > 0)
        lay.addWidget(btn)
        lay.addStretch(1)
        return wrap

    def _format_side_date_range(self, task: Dict[str, Any]) -> str:
        lo, hi = _ordered_range(task)
        td = _today()
        if lo is None or hi is None:
            return "未指派"
        if lo == hi == td:
            return f"{lo.strftime('%m-%d')} (今天)"
        if lo == hi:
            return lo.strftime("%m-%d")
        return f"{lo.strftime('%m-%d')} 至 {hi.strftime('%m-%d')}"

    def _on_view_all_section(self, section_key: str) -> None:
        self._side_full_section = section_key
        self._detail_mode = False
        self._selected_task_id = None
        self._report_view_mode = False
        self._completion_history_mode = False
        self._submissions_view_mode = False
        self._animate_top(False)
        if section_key == "routine":
            self._current_filter = "routine"
        else:
            self._current_filter = "all"
        for k, b in self._tab_buttons.items():
            b.setChecked(k == self._current_filter)
        self._sync_tab_styles()
        self._layout_top_controls()
        self._refresh()

    def _exit_side_full_section(self) -> None:
        self._side_full_section = None
        self._refresh()

    def _tasks_for_side_section(self, section_key: str) -> List[Dict[str, Any]]:
        overdue, today_blk, short_blk = self._left_column_tasks()
        routine_blk, long_blk = self._far_right_split()
        mapping = {
            "overdue": overdue,
            "today": today_blk,
            "short": short_blk,
            "routine": routine_blk,
            "long": long_blk,
        }
        return list(mapping.get(section_key, []))

    def _side_section_title(self, section_key: str) -> str:
        names = {
            "overdue": "延期 To Do",
            "today": "今日 To Do",
            "short": "短期 To Do",
            "routine": "规律 To Do",
            "long": "长期 To Do",
        }
        return names.get(section_key, "To Do")

    def _priority_indicator(self, task: Dict[str, Any]) -> QLabel:
        im = str(task.get("importance") or task.get("urgency") or "一般")
        lab = QLabel()
        lab.setFixedWidth(28)
        lab.setAlignment(Qt.AlignCenter)
        if im in ("非常重要", "紧急"):
            lab.setText("★")
            lab.setStyleSheet(f"font-size:{FONT_XS}px; color:#ef4444; background:transparent; border:none;")
        else:
            lab.setText("●")
            lab.setStyleSheet(f"font-size:{FONT_XS}px; color:#38bdf8; background:transparent; border:none;")
        return lab

    def _build_left_strip(self, task: Dict[str, Any]) -> QWidget:
        row = _SideStripRow(lambda: self._enter_detail_mode(task))
        row.setFixedHeight(SIDE_TASK_ROW_H)
        row.setCursor(Qt.PointingHandCursor)
        row.setObjectName("leftStrip")
        row.setStyleSheet("QWidget#leftStrip { background:transparent; border:none; }")
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        ck = QCheckBox()
        ck.setCursor(Qt.PointingHandCursor)
        ck.setStyleSheet(_side_checkbox_qss())
        ck.setFixedHeight(SIDE_TASK_ROW_H)
        lay.addWidget(ck, 0, Qt.AlignVCenter)
        cat_key = self._task_category_key(task)
        lay.addWidget(self._category_badge_soft(cat_key), 0, Qt.AlignVCenter)
        title = _ElideTitleLabel(str(task.get("title", "未命名")).strip() or "未命名")
        title.setFixedHeight(SIDE_TASK_ROW_H)
        title.setStyleSheet(
            f"font-size:{SIDE_ROW_FONT_PX}px; font-weight:500; color:#CBD5E1; background:transparent; border:none; padding:0;"
        )
        f = title.font()
        f.setPixelSize(SIDE_ROW_FONT_PX)
        title.setFont(f)
        lay.addWidget(title, 1, Qt.AlignVCenter)
        st, red, days = _left_task_status(task)
        if st and red and days > 0:
            od = QLabel(f"逾期 {days} 天")
            od.setStyleSheet(
                f"font-size:{SIDE_ROW_FONT_PX}px; font-weight:600; color:#EF4444; background:transparent; border:none; padding:0;"
            )
            od.setFixedHeight(SIDE_TASK_ROW_H)
            lay.addWidget(od, 0, Qt.AlignVCenter)
        date_lab = QLabel(self._format_side_date_range(task))
        date_lab.setStyleSheet(
            f"font-size:{SIDE_ROW_FONT_PX}px; font-weight:400; color:{DS_MUTED}; background:transparent; border:none; padding:0;"
        )
        date_lab.setFixedHeight(SIDE_TASK_ROW_H)
        lay.addWidget(date_lab, 0, Qt.AlignVCenter)
        return row

    def _build_right_card(self, task: Dict[str, Any]) -> QWidget:
        is_daily = task.get("kind") == "daily"
        sk = "routine" if is_daily else "long"
        tag_color = SECTION_TAG.get(sk, DS_MUTED)
        row = _SideStripRow(lambda: self._enter_detail_mode(task))
        row.setFixedHeight(SIDE_TASK_ROW_H)
        row.setCursor(Qt.PointingHandCursor)
        row.setObjectName("rightCard")
        row.setStyleSheet("QWidget#rightCard { background:transparent; border:none; }")
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        icon = QLabel("◷" if is_daily else "◎")
        icon.setFixedSize(18, 18)
        icon.setAlignment(Qt.AlignCenter)
        icon.setStyleSheet(
            f"font-size:{FONT_XS}px; color:{tag_color}; background:transparent; border:none; padding:0;"
        )
        lay.addWidget(icon, 0, Qt.AlignVCenter)
        title = _ElideTitleLabel(str(task.get("title", "未命名")).strip() or "未命名")
        title.setFixedHeight(SIDE_TASK_ROW_H)
        title.setStyleSheet(
            f"font-size:{SIDE_ROW_FONT_PX}px; font-weight:500; color:#CBD5E1; background:transparent; border:none; padding:0;"
        )
        f = title.font()
        f.setPixelSize(SIDE_ROW_FONT_PX)
        title.setFont(f)
        lay.addWidget(title, 1, Qt.AlignVCenter)
        if is_daily:
            slot = str(task.get("daily_time_slot") or task.get("time_slot") or "").strip()
            freq = str(task.get("daily_freq") or "每日")
            sub_text = f"{freq} {slot}".strip() if slot else freq
        else:
            sub_text = "长期"
        meta = QLabel(sub_text)
        meta.setStyleSheet(
            f"font-size:{SIDE_ROW_FONT_PX}px; font-weight:400; color:{DS_MUTED}; background:transparent; border:none; padding:0;"
        )
        meta.setFixedHeight(SIDE_TASK_ROW_H)
        lay.addWidget(meta, 0, Qt.AlignVCenter)
        tag = _tag_label(
            "每日" if is_daily else "长期",
            _ds_tag_qss_soft(tag_color, sk),
        )
        tag.setFixedHeight(min(SIDE_TASK_ROW_H, 28))
        lay.addWidget(tag, 0, Qt.AlignVCenter)
        return row

    def _category_badge_soft(self, cat_key: str) -> QLabel:
        text = CATEGORY_BADGE_LABEL.get(cat_key, cat_key)
        color = TAG_COLORS.get(cat_key, DS_MUTED)
        lab = _tag_label(text, _ds_tag_qss_soft(color, cat_key))
        lab.setFixedHeight(min(SIDE_TASK_ROW_H, 28))
        return lab

    def _category_badge(self, cat_key: str) -> QLabel:
        text = CATEGORY_BADGE_LABEL.get(cat_key, cat_key)
        color = TAG_COLORS.get(cat_key, DS_MUTED)
        return _tag_label(text, _ds_tag_qss(color))

    def _task_status_label(self, task: Dict[str, Any]) -> Tuple[str, str]:
        if _task_is_overdue(task):
            return "逾期", "#ef4444"
        return "", ""

    def _build_table_header_row(self) -> QWidget:
        row = QWidget()
        row.setFixedHeight(DS_BTN_H)
        row.setStyleSheet(f"background:{DS_CARD}; border:1px solid {DS_BORDER}; border-radius:{DS_RADIUS}px;")
        lay = QHBoxLayout(row)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(10)
        hidden = self._hidden_task_cols
        specs = [
            ("", "check", 28),
            ("任务标题", "title", 0),
            ("类型", "type", 56),
            ("时间范围", "time", _TASK_ROW_TIME_WIDTH_PX),
            ("优先级", "priority", 56),
            ("状态", "status", 72),
            ("进度", "progress", _TASK_ROW_PROGRESS_COL_WIDTH_PX),
            ("操作", "ops", 48),
        ]
        for text, key, w in specs:
            if key in hidden:
                continue
            lab = QLabel(text)
            lab.setStyleSheet(f"font-size:{FONT_XS}px; font-weight:600; color:{DS_MUTED}; background:transparent; border:none;")
            if w:
                lab.setFixedWidth(w)
                lay.addWidget(lab, 0, Qt.AlignVCenter)
            else:
                lay.addWidget(lab, 1, Qt.AlignVCenter)
        return row

    def _build_center_action_bar(self) -> QWidget:
        bar = QWidget()
        bar.setFixedHeight(DS_BTN_H + DS_SP[0])
        h = QHBoxLayout(bar)
        h.setContentsMargins(0, 0, 0, DS_SP[0])
        h.addStretch(1)
        self._btn_submissions = QPushButton("提交记录查看")
        self._btn_submissions.setStyleSheet(_ds_btn_ghost())
        self._btn_submissions.setFixedHeight(DS_BTN_H)
        self._btn_submissions.clicked.connect(self._toggle_submissions_view)
        self._btn_report_view = QPushButton("查看日报")
        self._btn_report_view.setStyleSheet(_ds_btn_ghost())
        self._btn_report_view.setFixedHeight(DS_BTN_H)
        self._btn_report_view.clicked.connect(self._toggle_report_view)
        self._btn_report_gen = QPushButton("生成日报")
        self._btn_report_gen.setStyleSheet(_ds_btn_primary())
        self._btn_report_gen.setFixedHeight(DS_BTN_H)
        self._btn_report_gen.clicked.connect(self._generate_daily_report)
        self._btn_manage_meta = QPushButton("项目管理")
        self._btn_manage_meta.setStyleSheet(_ds_btn_ghost())
        self._btn_manage_meta.setFixedHeight(DS_BTN_H)
        self._btn_manage_meta.clicked.connect(self._on_manage_meta)
        self._btn_add = QPushButton("新增")
        self._btn_add.setStyleSheet(_ds_btn_primary())
        self._btn_add.setFixedHeight(DS_BTN_H)
        self._btn_add.clicked.connect(self._on_bulk_add)
        self._btn_del = QPushButton("删除")
        self._btn_del.setStyleSheet(_ds_btn_danger())
        self._btn_del.setFixedHeight(DS_BTN_H)
        self._btn_del.clicked.connect(self._delete_selected_tasks)
        h.addWidget(self._btn_submissions)
        h.addWidget(self._btn_report_view)
        h.addWidget(self._btn_report_gen)
        h.addWidget(self._btn_manage_meta)
        h.addWidget(self._btn_add)
        h.addWidget(self._btn_del)
        bar.setVisible(False)
        return bar

    def _sync_center_action_bar(self) -> None:
        if not getattr(self, "_center_action_bar", None):
            return
        show = (
            self._current_filter in ("routine", "growth", "misc")
            and not self._detail_mode
        )
        self._center_action_bar.setVisible(show)
        if not show:
            return
        self._btn_submissions.setText("返回任务" if self._submissions_view_mode else "提交记录查看")
        self._btn_report_view.setText("查看日报" if not self._report_view_mode else "返回任务")
        self._btn_report_gen.setEnabled(not self._report_generating)
        meta_labels = {
            "growth": "类别管理",
            "misc": "类别管理",
        }
        if self._current_filter in meta_labels:
            self._btn_manage_meta.setText(meta_labels[self._current_filter])
            self._btn_manage_meta.setVisible(True)
        else:
            self._btn_manage_meta.setVisible(False)

    def _meta_list_key(self, filter_key: Optional[str] = None) -> Optional[str]:
        fk = filter_key or self._current_filter
        return {"work": "work_projects", "growth": "growth_categories", "misc": "misc_categories"}.get(fk)

    def _ensure_meta_lists(self) -> None:
        for key in ("work_projects", "growth_categories", "misc_categories"):
            raw = self._data.get(key)
            if not isinstance(raw, list):
                self._data[key] = []
        groups = self._data.get("project_groups")
        if not isinstance(groups, list) or not groups:
            flat = [str(x).strip() for x in (self._data.get("work_projects") or []) if str(x).strip()]
            known_ops = {"安全环保", "生产技术", "实时联网", "公共服务", "生产调度", "生产技术资料"}
            ops_children = [p for p in flat if p in known_ops or p not in {"技术雷达"}]
            center_children = [p for p in flat if p == "技术雷达"]
            for p in flat:
                if p not in ops_children and p not in center_children:
                    ops_children.append(p)
            self._data["project_groups"] = [
                {"id": "grp_ops", "name": "平台运维组", "children": ops_children or flat},
                {"id": "grp_center", "name": "中心", "children": center_children},
            ]
            self._data["work_projects"] = ops_children + center_children
        for t in self._tasks:
            if t.get("kind") == "company":
                pn = str(t.get("project_name") or "").strip()
                if pn:
                    self._ensure_secondary_project(pn)
                    if not str(t.get("project_group") or "").strip():
                        t["project_group"] = self._project_group_for_name(pn)
            elif t.get("kind") == "normal":
                cat = str(t.get("category") or "").strip()
                tc = _todo_category(t)
                lk = "growth_categories" if tc == "growth" else "misc_categories"
                if cat and cat not in self._data[lk]:
                    self._data[lk].append(cat)

    def _project_group_for_name(self, project_name: str) -> str:
        pn = str(project_name or "").strip()
        for g in self._data.get("project_groups") or []:
            if not isinstance(g, dict):
                continue
            children = [str(c).strip() for c in (g.get("children") or []) if str(c).strip()]
            if pn in children:
                return str(g.get("name") or "")
        return "未分类"

    def _ensure_secondary_project(self, name: str) -> None:
        name = str(name or "").strip()
        if not name:
            return
        groups = self._data.setdefault("project_groups", [])
        for g in groups:
            if not isinstance(g, dict):
                continue
            children = g.setdefault("children", [])
            if name not in children:
                continue
            return
        if groups and isinstance(groups[0], dict):
            children = groups[0].setdefault("children", [])
            if name not in children:
                children.append(name)
        flat = self._data.setdefault("work_projects", [])
        if name not in flat:
            flat.append(name)

    def _meta_group_names(self) -> List[str]:
        self._ensure_meta_lists()
        out: List[str] = []
        for g in self._data.get("project_groups") or []:
            if isinstance(g, dict):
                name = str(g.get("name") or "").strip()
                if name:
                    out.append(name)
        return out or ["未分类"]

    def _meta_items_for_group(self, group_name: str) -> List[str]:
        self._ensure_meta_lists()
        gn = str(group_name or "").strip()
        for g in self._data.get("project_groups") or []:
            if isinstance(g, dict) and str(g.get("name") or "").strip() == gn:
                return [str(c).strip() for c in (g.get("children") or []) if str(c).strip()]
        return []

    def _meta_items(self, filter_key: Optional[str] = None) -> List[str]:
        self._ensure_meta_lists()
        fk = filter_key or self._current_filter
        if fk == "work":
            out: List[str] = []
            for g in self._data.get("project_groups") or []:
                if isinstance(g, dict):
                    out.extend([str(c).strip() for c in (g.get("children") or []) if str(c).strip()])
            return out or [str(x).strip() for x in (self._data.get("work_projects") or []) if str(x).strip()]
        lk = self._meta_list_key(filter_key)
        if not lk:
            return []
        return [str(x).strip() for x in (self._data.get(lk) or []) if str(x).strip()]

    def _on_manage_meta(self) -> None:
        lk = self._meta_list_key()
        if not lk:
            return
        if lk == "work_projects":
            self._open_project_tree_dialog()
            return
        titles = {
            "growth_categories": ("进步类别管理", "类别名称"),
            "misc_categories": ("杂事类别管理", "类别名称"),
        }
        dlg_title, item_label = titles.get(lk, ("管理", "名称"))
        self._open_meta_manager_dialog(dlg_title, item_label, lk)

    def _open_project_tree_dialog(self) -> None:
        self._ensure_meta_lists()
        d = QDialog(self)
        d.setWindowTitle("工作项目管理（一级 / 二级）")
        d.resize(560, 480)
        root = QVBoxLayout(d)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        inner_lay = QVBoxLayout(inner)
        inner_lay.setSpacing(10)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)
        group_rows: List[Tuple[QLineEdit, List[Tuple[QLineEdit, str]]]] = []

        def _rebuild() -> None:
            nonlocal group_rows
            group_rows = []
            while inner_lay.count():
                it = inner_lay.takeAt(0)
                w = it.widget()
                if w is not None:
                    w.deleteLater()
            groups = self._data.get("project_groups") or []
            for g in groups:
                if not isinstance(g, dict):
                    continue
                box = QFrame()
                box.setStyleSheet(f"background:{DS_CARD}; border:1px solid {DS_BORDER}; border-radius:8px;")
                bl = QVBoxLayout(box)
                bl.setContentsMargins(12, 10, 12, 10)
                top = QHBoxLayout()
                gname = QLineEdit(str(g.get("name") or ""))
                gname.setFixedHeight(DS_BTN_H)
                btn_del_g = QPushButton("删除一级")
                btn_del_g.setStyleSheet(_ds_btn_danger())
                btn_del_g.setFixedHeight(DS_BTN_H)

                def _del_group(gid=str(g.get("id", ""))) -> None:
                    if QMessageBox.question(d, "确认", "删除该一级项目？") != QMessageBox.Yes:
                        return
                    self._data["project_groups"] = [
                        x for x in (self._data.get("project_groups") or []) if str(x.get("id")) != gid
                    ]
                    self._save()
                    _rebuild()

                btn_del_g.clicked.connect(_del_group)
                top.addWidget(QLabel("一级项目"))
                top.addWidget(gname, 1)
                top.addWidget(btn_del_g, 0)
                bl.addLayout(top)
                child_rows: List[Tuple[QLineEdit, str]] = []
                for cname in [str(c).strip() for c in (g.get("children") or []) if str(c).strip()]:
                    row = QHBoxLayout()
                    ced = QLineEdit(cname)
                    ced.setFixedHeight(DS_BTN_H)
                    btn_del_c = QPushButton("删")
                    btn_del_c.setFixedHeight(DS_BTN_H)

                    def _del_child(old=cname, gid=str(g.get("id", ""))) -> None:
                        for gg in self._data.get("project_groups") or []:
                            if str(gg.get("id")) == gid and old in (gg.get("children") or []):
                                gg["children"].remove(old)
                        self._save()
                        _rebuild()

                    btn_del_c.clicked.connect(_del_child)
                    row.addWidget(QLabel("  二级"))
                    row.addWidget(ced, 1)
                    row.addWidget(btn_del_c, 0)
                    bl.addLayout(row)
                    child_rows.append((ced, cname))
                add_c = QHBoxLayout()
                new_c = QLineEdit()
                new_c.setPlaceholderText("新二级项目名")
                new_c.setFixedHeight(DS_BTN_H)
                btn_add_c = QPushButton("添加二级")
                btn_add_c.setFixedHeight(DS_BTN_H)
                btn_add_c.setStyleSheet(_ds_btn_primary())

                def _add_child(gid=str(g.get("id", ""))) -> None:
                    val = new_c.text().strip()
                    if not val:
                        return
                    for gg in self._data.get("project_groups") or []:
                        if str(gg.get("id")) == gid:
                            ch = gg.setdefault("children", [])
                            if val not in ch:
                                ch.append(val)
                    new_c.clear()
                    self._save()
                    _rebuild()

                btn_add_c.clicked.connect(_add_child)
                add_c.addWidget(new_c, 1)
                add_c.addWidget(btn_add_c, 0)
                bl.addLayout(add_c)
                inner_lay.addWidget(box)
                group_rows.append((gname, child_rows))

        _rebuild()
        add_g = QHBoxLayout()
        new_g = QLineEdit()
        new_g.setPlaceholderText("新一级项目名")
        new_g.setFixedHeight(DS_BTN_H)
        btn_add_g = QPushButton("添加一级")
        btn_add_g.setFixedHeight(DS_BTN_H)
        btn_add_g.setStyleSheet(_ds_btn_primary())

        def _add_group() -> None:
            val = new_g.text().strip()
            if not val:
                return
            self._data.setdefault("project_groups", []).append(
                {"id": f"grp_{datetime.now().strftime('%H%M%S%f')}", "name": val, "children": []}
            )
            new_g.clear()
            self._save()
            _rebuild()

        btn_add_g.clicked.connect(_add_group)
        add_g.addWidget(new_g, 1)
        add_g.addWidget(btn_add_g, 0)
        root.addLayout(add_g)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        ok = QPushButton("保存修改")
        ok.setStyleSheet(_ds_btn_primary())
        cancel = QPushButton("关闭")
        btn_row.addWidget(ok)
        btn_row.addWidget(cancel)
        root.addLayout(btn_row)

        def _save_tree() -> None:
            rename: Dict[str, str] = {}
            for gname_ed, child_rows in group_rows:
                # group rename handled via matching order - simplified: rebuild from UI
                pass
            new_groups: List[Dict[str, Any]] = []
            flat: List[str] = []
            idx = 0
            old_groups = self._data.get("project_groups") or []
            for gname_ed, child_rows in group_rows:
                og = old_groups[idx] if idx < len(old_groups) else {"id": f"grp_{idx}"}
                idx += 1
                gname_new = gname_ed.text().strip() or str(og.get("name") or "未命名")
                children: List[str] = []
                rename_map: Dict[str, str] = {}
                for ced, old in child_rows:
                    nn = ced.text().strip()
                    if not nn:
                        continue
                    if nn in children:
                        QMessageBox.warning(d, "提示", f"二级项目「{nn}」重复。")
                        return
                    if old != nn:
                        rename_map[old] = nn
                    children.append(nn)
                    flat.append(nn)
                new_groups.append({"id": str(og.get("id")), "name": gname_new, "children": children})
                for t in self._tasks:
                    if t.get("kind") == "company":
                        opn = str(t.get("project_name") or "").strip()
                        if opn in rename_map:
                            t["project_name"] = rename_map[opn]
                        if str(t.get("project_name") or "").strip() in children:
                            t["project_group"] = gname_new
            self._data["project_groups"] = new_groups
            self._data["work_projects"] = flat
            self._save()
            self._refresh()
            d.accept()

        ok.clicked.connect(_save_tree)
        cancel.clicked.connect(d.reject)
        d.exec_()

    def _open_meta_manager_dialog(self, dlg_title: str, item_label: str, list_key: str) -> None:
        d = QDialog(self)
        d.setWindowTitle(dlg_title)
        d.resize(480, 420)
        root = QVBoxLayout(d)
        lst_host = QVBoxLayout()
        lst_host.setSpacing(6)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        inner_lay = QVBoxLayout(inner)
        inner_lay.setContentsMargins(0, 0, 0, 0)
        inner_lay.setSpacing(6)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

        row_widgets: List[Tuple[QLineEdit, str]] = []

        def _rebuild_rows() -> None:
            nonlocal row_widgets
            row_widgets = []
            while inner_lay.count():
                it = inner_lay.takeAt(0)
                w = it.widget()
                if w is not None:
                    w.deleteLater()
            items = [str(x).strip() for x in (self._data.get(list_key) or []) if str(x).strip()]
            for name in items:
                row = QHBoxLayout()
                row_w = QWidget()
                row_l = QHBoxLayout(row_w)
                row_l.setContentsMargins(0, 0, 0, 0)
                ed = QLineEdit(name)
                ed.setFixedHeight(DS_BTN_H)
                btn_del = QPushButton("删除")
                btn_del.setFixedHeight(DS_BTN_H)
                btn_del.setStyleSheet(_ds_btn_danger())

                def _del_row(rw=row_w, old=name) -> None:
                    if QMessageBox.question(d, "确认", f"删除「{old}」？") != QMessageBox.Yes:
                        return
                    cur = [str(x).strip() for x in (self._data.get(list_key) or []) if str(x).strip()]
                    if old in cur:
                        cur.remove(old)
                    self._data[list_key] = cur
                    self._save()
                    _rebuild_rows()

                btn_del.clicked.connect(_del_row)
                row_l.addWidget(ed, 1)
                row_l.addWidget(btn_del, 0)
                inner_lay.addWidget(row_w)
                row_widgets.append((ed, name))

        _rebuild_rows()

        add_row = QHBoxLayout()
        new_ed = QLineEdit()
        new_ed.setPlaceholderText(f"新{item_label}")
        new_ed.setFixedHeight(DS_BTN_H)
        btn_add = QPushButton("添加")
        btn_add.setFixedHeight(DS_BTN_H)
        btn_add.setStyleSheet(_ds_btn_primary())

        def _add_item() -> None:
            val = new_ed.text().strip()
            if not val:
                return
            cur = [str(x).strip() for x in (self._data.get(list_key) or []) if str(x).strip()]
            if val in cur:
                QMessageBox.information(d, "提示", "该名称已存在。")
                return
            cur.append(val)
            self._data[list_key] = cur
            new_ed.clear()
            self._save()
            _rebuild_rows()

        btn_add.clicked.connect(_add_item)
        add_row.addWidget(new_ed, 1)
        add_row.addWidget(btn_add, 0)
        root.addLayout(add_row)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        ok = QPushButton("保存修改")
        ok.setStyleSheet(_ds_btn_primary())
        cancel = QPushButton("关闭")
        btn_row.addWidget(ok)
        btn_row.addWidget(cancel)
        root.addLayout(btn_row)

        def _save_edits() -> None:
            cur: List[str] = []
            rename_map: Dict[str, str] = {}
            for ed, old in row_widgets:
                new = ed.text().strip()
                if not new:
                    continue
                if new in cur:
                    QMessageBox.warning(d, "提示", f"名称「{new}」重复。")
                    return
                if old != new:
                    rename_map[old] = new
                cur.append(new)
            self._data[list_key] = cur
            for t in self._tasks:
                if list_key == "work_projects" and t.get("kind") == "company":
                    old_pn = str(t.get("project_name") or "").strip()
                    if old_pn in rename_map:
                        t["project_name"] = rename_map[old_pn]
                elif list_key in ("growth_categories", "misc_categories") and t.get("kind") == "normal":
                    tc = _todo_category(t)
                    expect = "growth" if list_key == "growth_categories" else "misc"
                    if tc != expect:
                        continue
                    old_cat = str(t.get("category") or "").strip()
                    if old_cat in rename_map:
                        t["category"] = rename_map[old_cat]
            self._save()
            self._refresh()
            d.accept()

        ok.clicked.connect(_save_edits)
        cancel.clicked.connect(d.reject)
        d.exec_()

    def _build_center_status_bar(self) -> QWidget:
        bar = QWidget()
        bar.setFixedHeight(DS_BTN_H + DS_SP[0])
        bar.setStyleSheet(f"background:{DS_CARD}; border:1px solid {DS_BORDER}; border-radius:{DS_RADIUS}px;")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(16, 0, 16, 0)
        lay.setSpacing(24)
        self._status_stat_labels: List[QLabel] = []
        for icon, label, _val in (
            ("📋", "总计", 0),
            ("✓", "已完成", 0),
            ("◐", "进行中", 0),
            ("○", "未开始", 0),
            ("!", "逾期", 0),
        ):
            item = QLabel(f"{icon}  {label}  0")
            item.setStyleSheet(
                f"font-size:{FONT_XS}px; font-weight:500; color:{DS_MUTED}; background:transparent; border:none;"
            )
            lay.addWidget(item)
            self._status_stat_labels.append(item)
        lay.addStretch(1)
        return bar

    def _sync_center_status_bar(self) -> None:
        if not getattr(self, "_status_stat_labels", None):
            return
        total = len(self._tasks)
        done = sum(1 for t in self._tasks if _work_completed(t))
        overdue_n = len(self._left_column_tasks()[0])
        in_prog = sum(
            1
            for t in self._tasks
            if not _work_completed(t) and int(t.get("progress") or 0) > 0
        )
        not_start = sum(
            1
            for t in self._tasks
            if not _work_completed(t) and int(t.get("progress") or 0) == 0 and t.get("kind") != "daily"
        )
        stats = (
            ("📋", "总计", total),
            ("✓", "已完成", done),
            ("◐", "进行中", in_prog),
            ("○", "未开始", not_start),
            ("!", "逾期", overdue_n),
        )
        for lab, (icon, label, val) in zip(self._status_stat_labels, stats):
            lab.setText(f"{icon}  {label}  {val}")

    def _task_category_key(self, task: Dict[str, Any]) -> str:
        if task.get("kind") == "daily":
            return "routine"
        if task.get("kind") == "company":
            return "work"
        return _todo_category(task)

    def _section_title_decorated(self, text: str) -> QWidget:
        wrap = QWidget()
        v = QVBoxLayout(wrap)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        lab = QLabel(text)
        lab.setStyleSheet(f"font-size:{FONT_H2}px; font-weight:900; color:#f8fafc; letter-spacing:1px;")
        line_wrap = QWidget()
        hl = QHBoxLayout(line_wrap)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(0)
        left = QFrame()
        left.setFixedHeight(2)
        left.setStyleSheet("background: rgba(255,255,255,0.35); border:none; border-radius:1px;")
        mid = QFrame()
        mid.setFixedHeight(3)
        mid.setMinimumWidth(120)
        mid.setStyleSheet("background: rgba(255,255,255,0.85); border:none; border-radius:1px;")
        right = QFrame()
        right.setFixedHeight(2)
        right.setStyleSheet("background: rgba(255,255,255,0.35); border:none; border-radius:1px;")
        hl.addWidget(left, 1)
        hl.addWidget(mid, 0, Qt.AlignVCenter)
        hl.addWidget(right, 1)
        v.addWidget(lab)
        v.addWidget(line_wrap)
        return wrap

    def _empty_hint(self, text: str) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet(f"font-size:{FONT_XS}px; color:#94a3b8;")
        return lab

    def _summary(self, task: Dict[str, Any]) -> str:
        return _plain_preview_from_content(task.get("content"), 40)

    def _kind_style(self, task: Dict[str, Any]) -> str:
        return _ds_card_frame_qss()

    def _kind_icon(self, task: Dict[str, Any]) -> str:
        return {"routine": "◔", "work": "▣", "growth": "◇", "misc": "◆"}.get(_todo_category(task), "•")

    def _left_column_tasks(self) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
        """左侧三区块：延期 / 当日 / 短期（不含规律与长期）。"""
        td = _today()
        overdue: List[Dict[str, Any]] = []
        today_block: List[Dict[str, Any]] = []
        short_block: List[Dict[str, Any]] = []
        seen: set = set()

        def add_unique(bucket: List[Dict[str, Any]], t: Dict[str, Any]) -> None:
            tid = t.get("id")
            if tid in seen:
                return
            seen.add(tid)
            bucket.append(t)

        for t in self._tasks:
            if _goes_to_right_column(t) or _work_completed(t):
                continue
            if t.get("kind") == "company":
                continue
            if t.get("kind") not in ("company", "normal"):
                continue
            _ensure_todo_schema(t)
            sp = _todo_span(t)
            lo, hi = _ordered_range(t)
            if sp == "today":
                if lo is not None and hi is not None:
                    if hi < td:
                        add_unique(overdue, t)
                    elif lo <= td <= hi:
                        add_unique(today_block, t)
                else:
                    add_unique(today_block, t)
            elif sp == "short":
                if lo is None or hi is None:
                    add_unique(short_block, t)
                elif hi < td:
                    add_unique(overdue, t)
                elif lo <= td <= hi:
                    add_unique(short_block, t)
                else:
                    add_unique(short_block, t)

        overdue.sort(
            key=lambda x: (
                (td - (_ordered_range(x)[1] or td)).days if _ordered_range(x)[1] else 0,
                _importance_rank(x),
                str(x.get("created_at", "")),
            ),
            reverse=True,
        )
        today_block = _sort_work(today_block)
        short_block = _sort_work(short_block)
        return overdue, today_block, short_block

    def _far_right_split(self) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        items = [t for t in self._tasks if _goes_to_right_column(t) and not _work_completed(t)]
        routine = _sort_created([t for t in items if t.get("kind") == "daily"])[::-1]
        longs = _sort_work([t for t in items if t.get("kind") != "daily"])
        return routine, longs

    def _build_left_card(self, task: Dict[str, Any]) -> QWidget:
        card_wrap = QWidget()
        root = QVBoxLayout(card_wrap)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        panel = _TaskCard(
            lambda: self._enter_detail_mode(task),
            self._kind_style(task),
            hover_lift=True,
            on_context_delete=lambda: self._delete_task(task),
        )
        is_daily = task.get("kind") == "daily"
        panel.setFixedHeight(104 if is_daily else 156)
        panel_lay = QVBoxLayout(panel)
        panel_lay.setContentsMargins(14, 10, 14, 10)
        panel_lay.setSpacing(8)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        icon = QLabel(self._kind_icon(task))
        icon.setStyleSheet(f"font-size:{FONT_BODY}px; color:#0f172a; background:transparent; border:none;")
        title = QLabel(task.get("title", "未命名"))
        title.setStyleSheet(
            f"font-size:{19 if not is_daily else 19}px; font-weight:800; color:#0f172a; background:transparent; border:none;"
        )
        title.setWordWrap(True)
        top.addWidget(icon)
        top.addWidget(title, 1)
        if is_daily:
            btn_plus = QPushButton("+")
            btn_plus.setFixedSize(24, 24)
            btn_plus.setCursor(Qt.PointingHandCursor)
            btn_plus.setStyleSheet(
                "QPushButton { background:#ffffff; color:#0f172a; border:1px solid #334155; border-radius:12px; "
                f"font-size:{FONT_BODY}px; font-weight:900; padding:0; }}"
                "QPushButton:hover { background:#e2e8f0; }"
            )

            def _inc_daily_from_card() -> None:
                if QMessageBox.question(self, "确认", "是否增加已完成次数？") != QMessageBox.Yes:
                    return
                task["weekly_done"] = int(task.get("weekly_done") or 0) + 1
                task["updated_at"] = now_iso()
                self._save()
                self._refresh()

            btn_plus.clicked.connect(_inc_daily_from_card)
            top.addWidget(btn_plus, 0, Qt.AlignRight)
        panel_lay.addLayout(top)
        full_text = _plain_full_from_content(task.get("content"))
        panel.setToolTip(full_text or "暂无内容")
        if is_daily:
            done = int(task.get("weekly_done") or 0)
            tgt = max(1, int(task.get("weekly_target") or 1))
            remain = max(0, tgt - done)
            daily_row = QWidget()
            daily_row.setStyleSheet("background:transparent; border:none;")
            dr = QHBoxLayout(daily_row)
            dr.setContentsMargins(0, 0, 0, 0)
            dr.setSpacing(8)
            left = QLabel(f"已完成 {done} 次")
            left.setStyleSheet(f"font-size:{FONT_EMPH}px; color:#334155; background:transparent; border:none;")
            right = QLabel(f"本周剩余 {remain} 次")
            right.setStyleSheet(f"font-size:{FONT_EMPH}px; color:#334155; background:transparent; border:none;")
            dr.addWidget(left, 0, Qt.AlignLeft)
            dr.addStretch(1)
            dr.addWidget(right, 0, Qt.AlignRight)
            panel_lay.addWidget(daily_row)
        else:
            pct = int(task.get("progress") or 0)
            st, red, _ = _left_task_status(task)
            meta = QWidget()
            meta.setStyleSheet("background:transparent; border:none;")
            ml = QHBoxLayout(meta)
            ml.setContentsMargins(0, 0, 0, 0)
            ml.setSpacing(8)
            p = QLabel(f"完成进度：{pct}%")
            p.setStyleSheet(f"font-size:{FONT_XS}px; font-weight:700; color:#0f172a; background:transparent; border:none;")
            ml.addWidget(p, 0, Qt.AlignLeft)
            ml.addStretch(1)
            if st:
                tag = QLabel(st)
                tag.setStyleSheet(
                    f"font-size:{FONT_XS}px; font-weight:800; color:{'#dc2626' if red else '#334155'}; background:transparent; border:none;"
                )
                ml.addWidget(tag, 0, Qt.AlignRight)
            panel_lay.addWidget(meta)
            summary = QLabel(self._summary(task) or "暂无简述")
            summary.setStyleSheet(f"font-size:{FONT_XS}px; color:#475569; background:transparent; border:none; line-height:1.6;")
            summary.setWordWrap(True)
            summary.setToolTip(full_text or "暂无内容")
            panel_lay.addWidget(summary)
            if task.get("kind") == "company":
                project_row = QWidget()
                project_row.setStyleSheet("background:transparent; border:none;")
                prj_l = QHBoxLayout(project_row)
                prj_l.setContentsMargins(0, 0, 0, 0)
                prj_l.setSpacing(6)
                prj_l.addStretch(1)
                project_name = str(task.get("project_name", "") or "未填写项目名称")
                project_lab = QLabel(project_name)
                project_lab.setStyleSheet(
                    f"font-size:{FONT_XS}px; font-weight:900; color:#0f172a; background:transparent; border:none;"
                )
                project_lab.setToolTip(project_name)
                prj_l.addWidget(project_lab, 0, Qt.AlignRight)
                panel_lay.addWidget(project_row)
        root.addWidget(panel)
        return card_wrap

    def _open_task_in_scratchpad(self, task: Dict[str, Any]) -> None:
        from app.apps.scratchpad.scratchpad_window import add_task_focus_tab

        add_task_focus_tab(
            self._storage,
            self,
            str(task.get("id", "") or ""),
            str(task.get("title", "任务") or "任务"),
            str(task.get("content", "") or ""),
        )

    def _toggle_today_task(self, task: Dict[str, Any]) -> None:
        if task.get("is_today"):
            task["is_today"] = False
        else:
            td = date.today().isoformat()
            task["is_today"] = True
            task["today_date"] = td
            task["start_date"] = td
            task["end_date"] = td
        task["updated_at"] = now_iso()
        self._save()
        self._refresh()

    def _task_row(self, task: Dict[str, Any], *, overdue: bool = False) -> QWidget:
        if overdue or _task_is_overdue(task):
            overdue = True
        row = _TaskListRow(
            task,
            self._enter_detail_mode,
            on_context_delete=self._delete_task,
            on_popout=self._open_task_in_scratchpad,
        )
        hidden = self._hidden_task_cols
        row.setFixedHeight(64)
        if overdue:
            row.setStyleSheet(
                f"QWidget#taskListRow {{ background:#3f1515; border:1px solid #7f1d1d; border-radius:{DS_RADIUS}px; }}"
                f"QWidget#taskListRow:hover {{ background:#4c1818; }}"
                f"QWidget#taskListRow QLabel {{ background:transparent; border:none; }}"
                f"QWidget#taskListRow QCheckBox {{ background:transparent; }}"
            )
        lay = QHBoxLayout(row)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)
        ck = QCheckBox()
        ck.setCursor(Qt.PointingHandCursor)
        tid = task.get("id")
        if tid is not None:
            ck.setProperty("task_id", tid)
        if "check" not in hidden:
            lay.addWidget(ck, 0, Qt.AlignVCenter)
        if "type" not in hidden:
            lay.addWidget(self._category_badge(self._task_category_key(task)), 0, Qt.AlignVCenter)
        raw_title = str(task.get("title", "未命名")).strip() or "未命名"
        title = _ElideTitleLabel(raw_title)
        title.setStyleSheet(
            f"font-size:{FONT_BODY}px; color:#f8fafc; font-weight:800; background:transparent; border:none; padding:0; margin:0;"
        )
        if "title" not in hidden:
            lay.addWidget(title, 1, Qt.AlignVCenter)
        kind = task.get("kind")
        if kind == "company" and "time" not in hidden:
            project_name = str(task.get("project_name", "") or "未归档项目")
            project_mid = QLabel(project_name)
            project_mid.setFixedWidth(180)
            project_mid.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            project_mid.setStyleSheet(
                f"font-size:{FONT_XS}px; color:#cbd5e1; font-weight:700; background:transparent; border:none; padding:0; margin:0;"
            )
            project_mid.setToolTip(project_name)
            lay.addWidget(project_mid, 0, Qt.AlignVCenter)
        time_text = _task_time_display(task)
        time_lab = QLabel(time_text)
        time_lab.setFixedWidth(_TASK_ROW_TIME_WIDTH_PX)
        time_lab.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        time_lab.setStyleSheet(
            f"font-size:{FONT_XS}px; color:#94a3b8; background:transparent; border:none; padding:0; margin:0;"
        )
        time_lab.setToolTip(time_text)
        if "time" not in hidden:
            lay.addWidget(time_lab, 0, Qt.AlignVCenter)
        if "priority" not in hidden:
            lay.addWidget(self._priority_indicator(task), 0, Qt.AlignVCenter)
        st_text, st_color = self._task_status_label(task)
        if "status" not in hidden and st_text:
            st_lab = _tag_label(st_text, _ds_tag_qss_outline(st_color))
            st_lab.setFixedWidth(72)
            lay.addWidget(st_lab, 0, Qt.AlignVCenter)
        elif "status" not in hidden:
            spacer_st = QWidget()
            spacer_st.setFixedWidth(72)
            spacer_st.setStyleSheet("background:transparent; border:none;")
            lay.addWidget(spacer_st, 0, Qt.AlignVCenter)
        if kind == "daily":
            tgt = max(1, int(task.get("weekly_target") or 1))
            done = int(task.get("weekly_done") or 0)
            remain = max(0, tgt - done)
            pct = min(100, int(done * 100 / tgt))
            progress_text = f"剩余 {remain} 次"
        else:
            pct = int(task.get("progress") or 0)
            progress_text = f"{pct}%"
        done = pct >= 100
        prog_txt = QLabel(progress_text)
        prog_txt.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        prog_txt.setFixedWidth(_TASK_ROW_PROGRESS_COL_WIDTH_PX)
        prog_txt.setStyleSheet(
            f"font-size:{FONT_XS}px; color:{'#86efac' if done else '#cbd5e1'}; font-weight:700; background:transparent; border:none; padding:0; margin:0;"
        )
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(pct)
        bar.setTextVisible(False)
        bar.setFixedHeight(10)
        bar.setFixedWidth(_TASK_ROW_PROGRESS_BAR_WIDTH_PX)
        bar.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        bar.setStyleSheet(
            f"QProgressBar {{ background:{DS_INPUT}; border:none; border-radius:4px; }}"
            f"QProgressBar::chunk {{ background:{DS_PRIMARY if not done else '#22C55E'}; border-radius:4px; }}"
        )
        bar_row = QHBoxLayout()
        bar_row.setContentsMargins(0, 0, 0, 0)
        bar_row.addStretch(1)
        bar_row.addWidget(bar)
        prog_col = QVBoxLayout()
        prog_col.setSpacing(6)
        prog_col.setContentsMargins(0, 0, 0, 0)
        prog_col.addWidget(prog_txt)
        prog_col.addLayout(bar_row)
        prog_wrap = QWidget()
        prog_wrap.setStyleSheet("background:transparent; border:none;")
        prog_wrap.setLayout(prog_col)
        if "progress" not in hidden:
            prog_wrap.setFixedWidth(_TASK_ROW_PROGRESS_COL_WIDTH_PX)
            lay.addWidget(prog_wrap, 0, Qt.AlignVCenter)
        if "ops" not in hidden:
            ops = QLabel("⋯")
            ops.setFixedWidth(40)
            ops.setAlignment(Qt.AlignCenter)
            ops.setStyleSheet(f"font-size:{FONT_EMPH}px; color:#64748b; background:transparent; border:none;")
            lay.addWidget(ops, 0, Qt.AlignVCenter)
        return row

    def _classify_tasks(self, items: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        td = _today()
        out: Dict[str, List[Dict[str, Any]]] = {"today": [], "future": [], "unassigned": [], "overdue": [], "completed": []}
        for t in items:
            lo, hi = _ordered_range(t)
            if _work_completed(t):
                if _completed_within_days(t, 3):
                    out["completed"].append(t)
                continue
            if lo is None or hi is None:
                out["unassigned"].append(t)
            elif lo > td:
                out["future"].append(t)
            elif hi < td:
                out["overdue"].append(t)
            else:
                out["today"].append(t)
        return {k: _sort_created(v)[::-1] for k, v in out.items()}

    def _tasks_by_filter(self) -> List[Dict[str, Any]]:
        # 随手条在小窗口里维护。工作台账只看已经收进来的大任务。
        tasks = [t for t in self._tasks if not t.get("inbox")]
        if self._current_filter == "all":
            return [t for t in tasks if t.get("kind") != "company"]
        if self._current_filter == "routine":
            return [t for t in tasks if t.get("kind") == "daily"]
        if self._current_filter == "growth":
            return [t for t in tasks if t.get("kind") == "normal" and _todo_category(t) == "growth"]
        if self._current_filter == "misc":
            return [t for t in tasks if t.get("kind") == "normal" and _todo_category(t) == "misc"]
        return list(tasks)

    def _backend_log_kind(self) -> str:
        """与 progress_logs / 日报 kind 字段对齐。"""
        return {"routine": "daily", "work": "company", "growth": "normal", "misc": "normal"}.get(
            self._current_filter, "normal"
        )

    def _on_bulk_add(self) -> None:
        self._report_view_mode = False
        self._submissions_view_mode = False
        if self._current_filter not in ("routine", "growth", "misc"):
            QMessageBox.information(self, "提示", "请先选择「规律 / 进步 / 杂事」分栏后再新建 To Do。")
            return
        self._open_create_todo_dialog()

    def _open_create_todo_dialog(self) -> None:
        cat_key = self._current_filter
        if cat_key not in ("routine", "growth", "misc"):
            return
        self._ensure_meta_lists()

        d = QDialog(self)
        d.setWindowTitle("新建 To Do")
        d.resize(660, 580)
        root = QVBoxLayout(d)
        form = QFormLayout()

        title = QLineEdit()
        imp = QComboBox()
        for im in ("非常重要", "一般", "较低"):
            imp.addItem(im)
        imp.setCurrentIndex(1)

        extra = QComboBox()
        extra.setEditable(True)
        group_combo: Optional[QComboBox] = None
        if cat_key == "work":
            group_combo = QComboBox()
            for gn in self._meta_group_names():
                group_combo.addItem(gn)

            def _reload_create_projects() -> None:
                if group_combo is None:
                    return
                cur = extra.currentText().strip()
                extra.blockSignals(True)
                extra.clear()
                for pn in self._meta_items_for_group(group_combo.currentText()):
                    extra.addItem(pn)
                if cur:
                    if extra.findText(cur) < 0:
                        extra.addItem(cur)
                    extra.setCurrentText(cur)
                extra.blockSignals(False)

            group_combo.currentIndexChanged.connect(lambda _i: _reload_create_projects())
            _reload_create_projects()
            extra.lineEdit().setPlaceholderText("请选择或输入二级项目")
        elif cat_key in ("growth", "misc"):
            for cn in self._meta_items(cat_key):
                extra.addItem(cn)
            extra.lineEdit().setPlaceholderText("请选择或输入类别")

        body = QPlainTextEdit()
        body.setMinimumHeight(120)

        target = QSpinBox()
        target.setRange(1, 99)
        target.setValue(3)

        span = QComboBox()
        for v, lab in (("today", "当日"), ("short", "短期"), ("long", "长期")):
            span.addItem(lab, v)
        span.setCurrentIndex(0)

        start_date = _NoWheelDateEdit()
        end_date = _NoWheelDateEdit()
        start_date.setCalendarPopup(True)
        end_date.setCalendarPopup(True)
        start_date.setDate(QDate.currentDate())
        end_date.setDate(QDate.currentDate())

        routine_box = QWidget()
        rl = QVBoxLayout(routine_box)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(QLabel("每周应完成次数"))
        rl.addWidget(target)

        work_box = QWidget()
        wl = QVBoxLayout(work_box)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.addWidget(QLabel("时间跨度"))
        wl.addWidget(span)
        date_lbl = QLabel("开始 / 结束（仅短期必填）")
        wl.addWidget(date_lbl)
        row_d = QHBoxLayout()
        row_d.addWidget(start_date)
        row_d.addWidget(end_date)
        wl.addLayout(row_d)

        stack_holder = QWidget()
        sl = QVBoxLayout(stack_holder)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(routine_box)
        work_area = work_box
        sl.addWidget(work_area)

        is_routine = cat_key == "routine"

        def _cap_daily() -> None:
            if not is_routine:
                return
            t = body.toPlainText()
            if len(t) > 100:
                body.blockSignals(True)
                body.setPlainText(t[:100])
                body.blockSignals(False)

        body.textChanged.connect(_cap_daily)

        def _sync_span_dates() -> None:
            if is_routine:
                return
            span_key = str(span.currentData())
            hide_dates = span_key in ("today", "long")
            date_lbl.setVisible(not hide_dates)
            start_date.setVisible(not hide_dates)
            end_date.setVisible(not hide_dates)
            td = _today()
            if span_key == "today":
                qd = QDate(td.year, td.month, td.day)
                start_date.setDate(qd)
                end_date.setDate(qd)
            elif span_key == "long":
                start_date.clearMinimumDate()
                end_date.clearMinimumDate()

        span.currentIndexChanged.connect(lambda _i: _sync_span_dates())
        _sync_span_dates()
        routine_box.setVisible(is_routine)
        work_area.setVisible(not is_routine)

        form.addRow("标题", title)
        if not is_routine:
            form.addRow("重要性", imp)
        if cat_key == "work":
            if group_combo is not None:
                form.addRow("一级项目", group_combo)
            form.addRow("二级项目", extra)
        elif cat_key in ("growth", "misc"):
            form.addRow("类别", extra)
        form.addRow("任务详情", body)
        form.addRow("", stack_holder)
        root.addLayout(form)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = QPushButton("确定")
        cancel = QPushButton("取消")
        row.addWidget(ok)
        row.addWidget(cancel)
        root.addLayout(row)
        ok.clicked.connect(d.accept)
        cancel.clicked.connect(d.reject)
        if d.exec_() != QDialog.Accepted:
            return
        if not title.text().strip():
            QMessageBox.warning(self, "提示", "请填写标题。")
            return
        now = now_iso()
        if is_routine:
            self._tasks.append(
                {
                    "id": _new_id(),
                    "kind": "daily",
                    "todo_category": "routine",
                    "title": title.text().strip(),
                    "content": body.toPlainText().strip()[:100],
                    "weekly_target": target.value(),
                    "weekly_done": 0,
                    "week_key": _week_key(),
                    "importance": "一般",
                    "notes": "",
                    "subtasks_outline": "",
                    "created_at": now,
                    "updated_at": now,
                }
            )
            self._save()
            self._refresh()
            return

        span_key = str(span.currentData())
        extra_val = extra.currentText().strip() if isinstance(extra, QComboBox) else extra.text().strip()
        if cat_key == "work" and not extra_val:
            QMessageBox.warning(self, "提示", "工作 To Do 必须选择项目。")
            return
        if span_key == "short" and end_date.date() < start_date.date():
            QMessageBox.warning(self, "提示", "结束日期不能早于开始日期。")
            return

        td_iso = _today().isoformat()
        if span_key == "today":
            sd, ed = td_iso, td_iso
        elif span_key == "long":
            sd, ed = None, None
        else:
            sd = start_date.date().toString("yyyy-MM-dd")
            ed = end_date.date().toString("yyyy-MM-dd")

        kind = "company" if cat_key == "work" else "normal"
        task_obj: Dict[str, Any] = {
            "id": _new_id(),
            "kind": kind,
            "todo_category": cat_key,
            "todo_span": span_key,
            "title": title.text().strip(),
            "importance": imp.currentText(),
            "content": body.toPlainText().strip(),
            "start_date": sd,
            "end_date": ed,
            "progress_history": [],
            "progress": 0,
            "is_completed": False,
            "completed_at": None,
            "notes": "",
            "subtasks_outline": "",
            "attachments": "",
            "created_at": now,
            "updated_at": now,
        }
        if kind == "company":
            task_obj["project_name"] = extra_val
            task_obj["category"] = ""
            pg = group_combo.currentText().strip() if group_combo is not None else ""
            if not pg:
                pg = self._project_group_for_name(extra_val)
            task_obj["project_group"] = pg
            self._ensure_secondary_project(extra_val)
            if extra_val and extra_val not in self._data.setdefault("work_projects", []):
                self._data["work_projects"].append(extra_val)
        else:
            task_obj["project_name"] = ""
            task_obj["category"] = extra_val
            lk = "growth_categories" if cat_key == "growth" else "misc_categories"
            if extra_val and extra_val not in self._data.setdefault(lk, []):
                self._data[lk].append(extra_val)
        self._tasks.append(task_obj)
        self._save()
        self._refresh()

    def _toggle_report_view(self) -> None:
        self._report_view_mode = not self._report_view_mode
        self._report_detail_mode = False
        self._selected_report_id = None
        self._submissions_view_mode = False
        self._completion_history_mode = False
        self._refresh()

    def _toggle_completion_history_mode(self) -> None:
        if self._current_filter != "all":
            return
        self._completion_history_mode = not self._completion_history_mode
        self._refresh()

    def _toggle_submissions_view(self) -> None:
        if self._current_filter not in ("routine", "growth", "misc"):
            return
        self._submissions_view_mode = not self._submissions_view_mode
        self._report_view_mode = False
        self._report_detail_mode = False
        self._selected_report_id = None
        self._refresh()

    def _collect_today_report_sources(self, kind: str, report_day_key: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        task_map = {str(t.get("id", "")): t for t in self._tasks}
        if kind == "daily":
            for t in self._tasks:
                if t.get("kind") != "daily":
                    continue
                updated = str(t.get("updated_at", ""))
                if not updated.startswith(report_day_key):
                    continue
                out.append(
                    {
                        "task_id": t.get("id", ""),
                        "task_title": t.get("title", ""),
                        "project_name": "日常任务",
                        "task_content": _plain_preview_from_content(t.get("content"), 220),
                        "from": max(0, int(t.get("weekly_done", 0)) - 1),
                        "to": int(t.get("weekly_done", 0)),
                        "progress_change": f"{max(0, int(t.get('weekly_done', 0)) - 1)}%-{int(t.get('weekly_done', 0))}%",
                        "note": f"本周完成 {int(t.get('weekly_done', 0))} / {int(t.get('weekly_target', 0))}",
                        "at": updated or now_iso(),
                    }
                )
            return out
        logs = self._data.get("progress_logs", [])
        if not isinstance(logs, list):
            return out
        for item in logs:
            if not isinstance(item, dict):
                continue
            if item.get("kind") != kind or str(item.get("date", "")) != report_day_key:
                continue
            # 先基于提交日志构建基础字典，再按 task_id 回查任务详情补齐字段。
            record = {
                "task_id": str(item.get("task_id", "") or ""),
                "from": int(item.get("from", 0)),
                "to": int(item.get("to", 0)),
                "progress_change": f"{int(item.get('from', 0))}%-{int(item.get('to', 0))}%",
                "note": str(item.get("note", "")),
                "at": item.get("at", ""),
            }
            task = task_map.get(record["task_id"], {})
            project_name = (
                str(task.get("project_name", "") or task.get("category", "") or item.get("project_name", "")).strip()
                or "未归档项目"
            )
            out.append(
                {
                    "task_id": record["task_id"],
                    "task_title": str(task.get("title", "") or item.get("task_title", "")),
                    "project_name": project_name,
                    "task_content": _plain_full_from_content(task.get("content"))[:1600],
                    "from": record["from"],
                    "to": record["to"],
                    "progress_change": record["progress_change"],
                    "note": record["note"],
                    "at": record["at"],
                }
            )
        return out

    def _build_daily_report_prompt(self, kind: str, sources: List[Dict[str, Any]], report_day_key: str) -> str:
        today_text = report_day_key
        lines: List[str] = []
        for i, s in enumerate(sources, 1):
            progress_change = str(s.get("progress_change", "")).strip()
            if not progress_change:
                progress_change = f"{s.get('from', 0)}%-{s.get('to', 0)}%"
            lines.append(
                f"{i}. task_id={s.get('task_id','')} | 项目名称={s.get('project_name','')} | 任务标题={s.get('task_title','')}\n"
                f"   进度变化={progress_change}"
                f" | 本次完成情况={s.get('note','')} | 提交时间={_format_at_display(s.get('at'))}\n"
                f"   任务内容={s.get('task_content','')}"
            )
        helper = self._task_helper_system_role()
        return build_daily_report_prompt_from_role(
            role=helper,
            kind_label=TAB_LABELS.get(self._current_filter, self._kind_label(kind)),
            report_day=today_text,
            records="\n".join(lines),
        )

    def _task_helper_system_role(self) -> Dict[str, Any]:
        system_roles = self._storage.load_system_roles()
        if isinstance(system_roles, list):
            for r in system_roles:
                if isinstance(r, dict) and str(r.get("app_id", "")) == "task_mgmt":
                    return dict(r)
        return {
            "id": "sys_task_helper",
            "name": "任务管理助手",
            "prompt_template": "你是任务管理助手，专注任务拆解、排期、进度更新与日报。",
            "tool_prompt": "任务相关结论必须基于提交记录，禁止臆造。",
            "mcp_doc": "可用工具：mcp_tasks_query_progress_logs、mcp_tasks_generate_daily_report。",
            "conditional_prompts": [
                {"condition": "点击生成日报按钮", "prompt": "仅基于进度提交记录生成日报，不得虚构未提交工作。"},
                {"condition": "生成日报模板", "prompt": "你是日报助手，请基于{kind_label}在{report_day}的提交记录生成中文日报。\n仅使用给定信息，不要编造。\n\n提交记录：\n{records}"},
            ],
        }

    def _collect_report_sources_via_query(self, kind: str, report_day_key: str) -> List[Dict[str, Any]]:
        if kind == "daily":
            return self._collect_today_report_sources(kind, report_day_key)
        rt = TaskMcpRuntime(self._storage.base_dir)
        result = rt.query_progress_logs({"date": report_day_key, "kind": kind})
        if not isinstance(result, dict) or not bool(result.get("ok")):
            return []
        logs = result.get("logs")
        if not isinstance(logs, list):
            return []
        task_map = {str(t.get("id", "")): t for t in self._tasks if isinstance(t, dict)}
        out: List[Dict[str, Any]] = []
        for item in logs:
            if not isinstance(item, dict):
                continue
            tid = str(item.get("task_id", "") or "")
            task = task_map.get(tid, {})
            if kind == "normal" and self._current_filter in ("growth", "misc"):
                if _todo_category(task) != self._current_filter:
                    continue
            project_name = (
                str(task.get("project_name", "") or task.get("category", "") or item.get("project_name", "")).strip()
                or "未归档项目"
            )
            out.append(
                {
                    "task_id": tid,
                    "task_title": str(task.get("title", "") or item.get("task_title", "")),
                    "project_name": project_name,
                    "task_content": _plain_full_from_content(task.get("content"))[:1600],
                    "from": int(item.get("from", 0) or 0),
                    "to": int(item.get("to", 0) or 0),
                    "progress_change": f"{int(item.get('from', 0) or 0)}%-{int(item.get('to', 0) or 0)}%",
                    "note": str(item.get("note", "")),
                    "at": str(item.get("at", "")),
                }
            )
        return out

    def _pick_report_model(self) -> Optional[Dict[str, Any]]:
        cfg = self._storage.load_config()
        models = self._storage.load_models()
        if not isinstance(models, list) or not models:
            return None
        current_id = str(cfg.get("current_model_id", "") or "")
        candidates: List[Dict[str, Any]] = []
        cur = next((m for m in models if isinstance(m, dict) and str(m.get("id", "")) == current_id), None)
        if isinstance(cur, dict):
            candidates.append(cur)
        butler = next((m for m in models if isinstance(m, dict) and str(m.get("id", "")) == BUILTIN_BUTLER_MODEL_ID), None)
        if isinstance(butler, dict) and butler not in candidates:
            candidates.append(butler)
        for m in models:
            if isinstance(m, dict) and m not in candidates:
                candidates.append(m)
        for m in candidates:
            if str(m.get("api_key", "") or "").strip():
                return m
        return None

    def _generate_daily_report(self) -> None:
        if self._report_generating:
            QMessageBox.information(self, "提示", "日报正在生成中，请稍候。")
            return
        if self._current_filter not in ("routine", "growth", "misc"):
            QMessageBox.information(self, "提示", "请先选择具体 To Do 类型后再生成日报。")
            return
        now = datetime.now()
        td = _today()
        cutoff = datetime.combine(td, time(16, 0))
        if now < cutoff:
            if (
                QMessageBox.question(
                    self,
                    "提示",
                    "还未到今日填报工时时间，是否生成昨日日报？",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                != QMessageBox.Yes
            ):
                return
            report_day = td - timedelta(days=1)
        else:
            report_day = td
        report_key = report_day.isoformat()
        kind = self._backend_log_kind()
        existed = self._data.get("daily_reports", [])
        existed_for_day = False
        if isinstance(existed, list):
            existed_for_day = any(
                isinstance(x, dict)
                and str(x.get("date", "")) == report_key
                and _report_tab_key(x) == self._current_filter
                for x in existed
            )
        if existed_for_day:
            if QMessageBox.question(self, "确认", "该日期已生成过日报，是否重新生成？") != QMessageBox.Yes:
                return
        elif now >= cutoff:
            if QMessageBox.question(self, "确认", "确认生成日报？") != QMessageBox.Yes:
                return
        self._report_generating = True
        self._pending_report_kind = kind
        self._pending_report_date_key = report_key
        self._report_thread = _DailyReportSceneThread(
            {
                "kind": kind,
                "report_date": report_key,
                "todo_tab": self._current_filter,
                "app_id": "task_mgmt",
            }
        )
        self._report_thread.success.connect(self._on_report_gen_success)
        self._report_thread.error.connect(self._on_report_gen_error)
        self._report_thread.finished.connect(self._on_report_gen_finished)
        self._report_thread.start()
        self._refresh()

    def _on_report_gen_success(self, result: object) -> None:
        payload = dict(result) if isinstance(result, dict) else {}
        content = str(payload.get("content", "") or "").strip()
        if not content:
            QMessageBox.warning(self, "提示", "Scene 未返回有效日报内容。")
            return
        if self._task_backend is not None:
            latest = self._task_backend.load_tasks()
            if isinstance(latest, dict):
                self._data = latest
                self._tasks = self._data.setdefault("tasks", [])
        usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
        usage = {
            "prompt_tokens": int(usage.get("prompt_tokens", 0) or 0),
            "completion_tokens": int(usage.get("completion_tokens", 0) or 0),
            "total_tokens": int(usage.get("total_tokens", 0) or 0),
        }
        self._storage.append_log(
            {
                "event": "llm_usage",
                "scene": "任务管理-生成日报(scene)",
                "model": "agent_scene_daily_report",
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "usage": usage,
            }
        )
        self._save()
        self._report_view_mode = True
        self._report_detail_mode = False
        self._selected_report_id = None
        self._refresh()
        QMessageBox.information(
            self,
            "生成成功",
            f"{TAB_LABELS.get(self._current_filter, self._current_filter)} 日报已生成（Scene Runtime）。\n"
            f"数据源 {payload.get('sources_count', '?')} 条。"
            + (
                f"\nToken: P={usage['prompt_tokens']} C={usage['completion_tokens']} T={usage['total_tokens']}"
                if usage.get("total_tokens")
                else ""
            ),
        )

    def _on_report_gen_error(self, err: str) -> None:
        QMessageBox.critical(self, "生成失败", err)

    def _on_report_gen_finished(self) -> None:
        self._report_generating = False
        self._refresh()

    def _delete_selected_tasks(self) -> None:
        ids: List[str] = []
        for cb in self._right_scroll.findChildren(QCheckBox):
            tid = cb.property("task_id")
            if tid and cb.isChecked():
                ids.append(str(tid))
        if not ids:
            QMessageBox.information(self, "提示", "请先勾选要删除的任务。")
            return
        if QMessageBox.question(self, "确认", f"确定删除选中的 {len(ids)} 条任务？") != QMessageBox.Yes:
            return
        id_set = set(ids)
        self._tasks[:] = [t for t in self._tasks if t.get("id") not in id_set]
        self._save()
        self._refresh()

    def _render_completion_history(self) -> None:
        assert self._right_content_layout is not None
        done = [t for t in self._tasks if _work_completed(t)]
        done.sort(
            key=lambda x: str(x.get("completed_at") or x.get("updated_at") or x.get("created_at", "")),
            reverse=True,
        )
        self._right_content_layout.addWidget(self._section_title_decorated("历史已完成任务"))
        if not done:
            self._right_content_layout.addWidget(self._empty_hint("暂无已完成任务。"))
            return
        for t in done:
            self._right_content_layout.addWidget(self._task_row(t))

    def _render_submissions_view(self) -> None:
        assert self._right_content_layout is not None
        self._backfill_progress_logs_from_histories()
        kind = self._backend_log_kind()
        logs = self._data.get("progress_logs", [])
        if not isinstance(logs, list):
            logs = []
        task_map = {str(t.get("id", "")): t for t in self._tasks}
        rows: List[Dict[str, Any]] = []
        for item in logs:
            if not isinstance(item, dict):
                continue
            if str(item.get("kind", "") or "") != str(kind):
                continue
            if self._current_filter in ("growth", "misc"):
                tid = str(item.get("task_id", "") or "")
                task = task_map.get(tid, {})
                if _todo_category(task) != self._current_filter:
                    continue
            rows.append(item)
        rows.sort(key=lambda x: str(x.get("at", "")), reverse=True)
        self._right_content_layout.addWidget(self._section_title_decorated("进度提交记录"))
        if not rows:
            self._right_content_layout.addWidget(self._empty_hint("暂无提交记录。"))
            return
        for item in rows:
            tid = str(item.get("task_id", "") or "")
            title = str(item.get("task_title", "") or "")
            if not title:
                title = str(task_map.get(tid, {}).get("title", "") or "未命名任务")
            at_disp = _format_at_display(item.get("at"))
            fr = int(item.get("from", 0))
            to = int(item.get("to", 0))
            stid = str(item.get("subtask_id") or "")
            if stid:
                from app.apps.tasks.subtask_model import find_subtask

                sub = find_subtask(task_map.get(tid, {}), stid)
                if sub:
                    title = f"{title} / 子任务#{sub.get('seq', '?')} {sub.get('title', '')}"
            self._right_content_layout.addWidget(_SubmissionLogRow(title, at_disp, fr, to))

    def _render_side_full_list(self) -> None:
        assert self._right_content_layout is not None
        key = self._side_full_section or ""
        bar = QWidget()
        hl = QHBoxLayout(bar)
        hl.setContentsMargins(0, 0, 0, 12)
        btn_back = QPushButton("← 返回侧栏")
        btn_back.setCursor(Qt.PointingHandCursor)
        btn_back.setStyleSheet(
            f"QPushButton {{ color:#94a3b8; font-size:{FONT_XS}px; border:1px solid #475569; border-radius:8px; "
            f"padding:6px 14px; background:transparent; }}"
            f"QPushButton:hover {{ color:#f8fafc; border-color:#94a3b8; }}"
        )
        btn_back.clicked.connect(self._exit_side_full_section)
        hl.addWidget(btn_back, 0)
        title = QLabel(self._side_section_title(key))
        title.setStyleSheet(f"font-size:{FONT_H3}px; font-weight:900; color:#f8fafc;")
        hl.addWidget(title, 1)
        self._right_content_layout.addWidget(bar)
        tasks = self._tasks_for_side_section(key)
        if not tasks:
            self._right_content_layout.addWidget(self._empty_hint("该分区暂无任务。"))
            return
        for t in tasks:
            self._right_content_layout.addWidget(self._task_row(t))

    def _build_right_list_mode(self) -> None:
        assert self._right_content_layout is not None
        if self._report_view_mode:
            self._render_report_view()
            return
        if self._current_filter == "all" and self._completion_history_mode:
            self._render_completion_history()
            return
        if self._side_full_section:
            self._render_side_full_list()
            return
        tasks_all = self._tasks_by_filter()
        if self._current_filter in ("routine", "growth", "misc") and self._submissions_view_mode:
            self._render_submissions_view()
            return
        if self._current_filter == "all":
            recent_done = [t for t in tasks_all if _work_completed(t) and _completed_within_days(t, 3)]
            recent_done.sort(
                key=lambda x: str(x.get("completed_at") or x.get("updated_at") or x.get("created_at", "")),
                reverse=True,
            )

            def _include_in_main_all_lists(t: Dict[str, Any]) -> bool:
                if _work_completed(t):
                    return False
                if _goes_to_right_column(t):
                    return False
                return True

            norm_grp = [t for t in tasks_all if t.get("kind") == "normal" and _include_in_main_all_lists(t)]
            norm_grp = _sort_work(norm_grp)
            if norm_grp:
                self._right_content_layout.addWidget(self._section_title_decorated("进步 / 杂事 To Do"))
                for t in norm_grp:
                    self._right_content_layout.addWidget(self._task_row(t))
                spacer2 = QWidget()
                spacer2.setFixedHeight(24)
                spacer2.setStyleSheet("background:transparent;")
                self._right_content_layout.addWidget(spacer2)

            gap_before_recent = QWidget()
            gap_before_recent.setFixedHeight(40)
            gap_before_recent.setStyleSheet("background:transparent;")
            self._right_content_layout.addWidget(gap_before_recent)

            self._right_content_layout.addWidget(self._section_title_decorated("近三天已完成"))
            if not recent_done:
                self._right_content_layout.addWidget(self._empty_hint("暂无近三天内完成的 To Do。"))
            else:
                for t in recent_done:
                    self._right_content_layout.addWidget(self._task_row(t))
            spacer_tail = QWidget()
            spacer_tail.setFixedHeight(24)
            spacer_tail.setStyleSheet("background:transparent;")
            self._right_content_layout.addWidget(spacer_tail)
        elif self._current_filter == "routine":
            group = _sort_by_deadline_then_created([t for t in tasks_all if t.get("kind") == "daily"])
            if not group:
                self._right_content_layout.addWidget(self._empty_hint("暂无规律 To Do。"))
            for t in group:
                self._right_content_layout.addWidget(self._task_row(t))
            self._right_content_layout.addStretch(1)
        elif self._current_filter in ("growth", "misc"):
            proj_groups, recent_done = _group_tasks_by_project(tasks_all, self._current_filter)
            if not proj_groups and not recent_done:
                self._right_content_layout.addWidget(self._empty_hint("暂无 To Do。"))
            for proj_name, items in proj_groups:
                self._right_content_layout.addWidget(self._section_title_decorated(proj_name))
                if not items:
                    self._right_content_layout.addWidget(self._empty_hint(f"暂无「{proj_name}」下的任务。"))
                for t in items:
                    self._right_content_layout.addWidget(self._task_row(t))
                spacer = QWidget()
                spacer.setFixedHeight(24)
                spacer.setStyleSheet("background:transparent;")
                self._right_content_layout.addWidget(spacer)
            if recent_done:
                gap = QWidget()
                gap.setFixedHeight(40)
                gap.setStyleSheet("background:transparent;")
                self._right_content_layout.addWidget(gap)
                self._right_content_layout.addWidget(self._section_title_decorated("近三天已完成"))
                for t in recent_done:
                    self._right_content_layout.addWidget(self._task_row(t))
            self._right_content_layout.addStretch(1)
        else:
            groups = self._classify_tasks(tasks_all)
            for title, key in (
                ("今日 To Do", "today"),
                ("未来 To Do", "future"),
                ("未指派时间", "unassigned"),
                ("延期 To Do", "overdue"),
                ("已完成", "completed"),
            ):
                self._right_content_layout.addWidget(self._section_title_decorated(title))
                items = groups[key]
                if not items:
                    self._right_content_layout.addWidget(self._empty_hint(f"暂无{title}。"))
                for t in items:
                    self._right_content_layout.addWidget(self._task_row(t))
                spacer = QWidget()
                spacer.setFixedHeight(24)
                spacer.setStyleSheet("background:transparent;")
                self._right_content_layout.addWidget(spacer)
            self._right_content_layout.addStretch(1)

    def _detail_corner_radius(self, h: int) -> int:
        return max(6, int(h * 0.4))

    def _apply_detail_wrap_style(self, wrap: QWidget) -> None:
        wrap.setStyleSheet(
            f"QLineEdit, QComboBox, QSpinBox, QDateEdit {{"
            f"  min-height:{DS_BTN_H}px; font-size:{FONT_XS}px; padding:0 12px;"
            f"  background:{DS_INPUT}; color:{DS_TEXT}; border:1px solid {DS_BORDER}; border-radius:{DS_RADIUS}px;"
            f"}}"
            f"QSlider::groove:horizontal {{ height:6px; border-radius:4px; border:1px solid {DS_BORDER}; background:{DS_INPUT}; }}"
            f"QSlider::sub-page:horizontal {{ background:{DS_PRIMARY}; border-radius:4px; }}"
            f"QSlider::add-page:horizontal {{ background:{DS_INPUT}; border-radius:4px; }}"
            f"QSlider::handle:horizontal {{ background:{DS_PRIMARY}; border:1px solid {DS_BORDER}; width:14px; height:14px;"
            f"  margin:-5px 0; border-radius:7px; }}"
            f"QTextEdit, QPlainTextEdit {{ font-size:{FONT_XS}px; padding:8px; border-radius:{DS_RADIUS}px; }}"
        )

    def _form_label(self, text: str) -> QLabel:
        lab = QLabel(text)
        lab.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lab.setStyleSheet(f"color:{DS_MUTED}; font-size:{FONT_XS}px; font-weight:500;")
        return lab

    def _load_rich_editor(self, editor: KnowledgeContentEdit, raw: Optional[str]) -> None:
        raw = raw or ""
        if _content_looks_like_html(raw):
            editor.load_html_from_storage(str(raw))
        else:
            editor.setPlainText(str(raw))

    def _detail_chip(self, text: str, tag_color: str) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet(_ds_tag_qss(tag_color))
        return lab

    def _build_detail_form(self, task: Dict[str, Any]) -> QWidget:
        kind = task.get("kind")
        _ensure_todo_schema(task)
        from app.apps.tasks.subtask_model import ensure_subtasks

        ensure_subtasks(task)
        if kind in ("company", "normal"):
            from app.apps.tasks.task_detail_view import TaskDetailView

            view = TaskDetailView(task, self)
            view.wire_save_action()
            return view

        wrap = QWidget()
        self._apply_detail_wrap_style(wrap)
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(DS_SP[2], DS_SP[2], DS_SP[2], DS_SP[2])
        lay.setSpacing(DS_SP[2])

        header = QFrame()
        header.setObjectName("detailCard")
        header.setStyleSheet(f"#detailCard {{ {_ds_card_frame_qss()} }}")
        hl = QVBoxLayout(header)
        hl.setContentsMargins(DS_CARD_PAD, DS_CARD_PAD, DS_CARD_PAD, DS_CARD_PAD)
        hl.setSpacing(DS_SP[2])
        tag_row = QHBoxLayout()
        tag_row.setSpacing(DS_SP[0])
        cat = _todo_category(task)
        chip_map = {
            "routine": ("规律", TAG_COLORS["routine"]),
            "work": ("工作", TAG_COLORS["work"]),
            "growth": ("进步", TAG_COLORS["growth"]),
            "misc": ("杂事", TAG_COLORS["misc"]),
        }
        ctext, cc = chip_map.get(cat, ("To Do", DS_MUTED))
        tag_row.addWidget(self._detail_chip(ctext, cc), 0)
        if kind != "daily":
            sp0 = _todo_span(task)
            if sp0:
                span_colors = {"today": TAG_COLORS["today"], "short": TAG_COLORS["short"], "long": TAG_COLORS["long"]}
                tag_row.addWidget(self._detail_chip(_todo_span_label(sp0), span_colors.get(sp0, DS_MUTED)), 0)
        tag_row.addStretch(1)
        hl.addLayout(tag_row)

        title = QLineEdit(str(task.get("title", "") or ""))
        title.setPlaceholderText("标题")
        title.setStyleSheet(
            f"font-size:{FONT_H3}px; font-weight:600; color:{DS_TEXT}; padding:0 0 {DS_SP[1]}px 0;"
            f"background:transparent; border:none; border-bottom:1px solid {DS_BORDER};"
        )
        hl.addWidget(title)

        im_combo = QComboBox()
        for im in ("非常重要", "一般", "较低"):
            im_combo.addItem(im)
        im_cur = str(task.get("importance") or "一般").strip()
        ix = im_combo.findText(im_cur)
        im_combo.setCurrentIndex(ix if ix >= 0 else 1)
        im_combo.setFixedHeight(DS_BTN_H)

        form_grid = QGridLayout()
        form_grid.setHorizontalSpacing(DS_SP[2])
        form_grid.setVerticalSpacing(DS_SP[2])
        form_grid.setColumnStretch(1, 1)
        form_grid.setColumnStretch(3, 1)
        grid_row = 0

        target: Optional[QSpinBox] = None
        done_count_holder = [int(task.get("weekly_done") or 0)]
        done_text: Optional[QLabel] = None
        btn_done_plus: Optional[QPushButton] = None
        span_combo: Optional[QComboBox] = None
        start: Optional[_NoWheelDateEdit] = None
        end: Optional[_NoWheelDateEdit] = None
        project_name: Optional[QLineEdit] = None

        if kind == "daily":
            form_grid.addWidget(self._form_label("重要性"), grid_row, 0)
            form_grid.addWidget(im_combo, grid_row, 1)
            tgt = QSpinBox()
            tgt.setRange(1, 999)
            tgt.setValue(max(1, int(task.get("weekly_target") or 1)))
            tgt.setFixedHeight(DS_BTN_H)
            form_grid.addWidget(self._form_label("本周目标"), grid_row, 2)
            form_grid.addWidget(tgt, grid_row, 3)
            target = tgt
            grid_row += 1
            done_text = QLabel(f"本周已完成 {done_count_holder[0]} 次")
            done_text.setStyleSheet(f"font-size:{FONT_XS}px; color:{DS_MUTED};")
            btn_done_plus = QPushButton("+1")
            btn_done_plus.setFixedSize(DS_BTN_H, DS_BTN_H)
            btn_done_plus.setStyleSheet(_ds_btn_primary())
            btn_done_plus.setCursor(Qt.PointingHandCursor)

            def _inc_done() -> None:
                if QMessageBox.question(self, "确认", "是否增加已完成次数？") != QMessageBox.Yes:
                    return
                done_count_holder[0] += 1
                if done_text is not None:
                    done_text.setText(f"本周已完成 {done_count_holder[0]} 次")

            btn_done_plus.clicked.connect(_inc_done)
            form_grid.addWidget(done_text, grid_row, 0, 1, 2)
            form_grid.addWidget(btn_done_plus, grid_row, 2, 1, 2)
        elif kind in ("company", "normal"):
            span_combo = QComboBox()
            for v, lab in (("today", "当日"), ("short", "短期"), ("long", "长期")):
                span_combo.addItem(lab, v)
            sp_cur = _todo_span(task)
            span_combo.setCurrentIndex({"today": 0, "short": 1, "long": 2}.get(sp_cur, 0))
            span_combo.setFixedHeight(DS_BTN_H)
            proj = QLineEdit(
                str(task.get("project_name", "") if kind == "company" else task.get("category", "") or "")
            )
            proj.setPlaceholderText("项目名称" if kind == "company" else "类别（可选）")
            proj.setFixedHeight(DS_BTN_H)
            project_name = proj
            form_grid.addWidget(self._form_label("重要性"), grid_row, 0)
            form_grid.addWidget(im_combo, grid_row, 1)
            form_grid.addWidget(self._form_label("时间跨度"), grid_row, 2)
            form_grid.addWidget(span_combo, grid_row, 3)
            grid_row += 1
            form_grid.addWidget(self._form_label("项目" if kind == "company" else "类别"), grid_row, 0)
            form_grid.addWidget(proj, grid_row, 1, 1, 3)
            grid_row += 1
            start = _NoWheelDateEdit()
            end = _NoWheelDateEdit()
            start.setCalendarPopup(True)
            end.setCalendarPopup(True)
            sd = _parse_day(task.get("start_date"))
            ed = _parse_day(task.get("end_date"))
            start.setDate(QDate(sd.year, sd.month, sd.day) if sd else QDate.currentDate())
            end.setDate(QDate(ed.year, ed.month, ed.day) if ed else QDate.currentDate())
            start.setFixedHeight(DS_BTN_H)
            end.setFixedHeight(DS_BTN_H)
            form_grid.addWidget(self._form_label("开始"), grid_row, 0)
            form_grid.addWidget(start, grid_row, 1)
            form_grid.addWidget(self._form_label("结束"), grid_row, 2)
            form_grid.addWidget(end, grid_row, 3)

            def _sync_span_dates() -> None:
                if span_combo is None or start is None or end is None:
                    return
                key = span_combo.currentData()
                td = _today()
                if key == "today":
                    qd = QDate(td.year, td.month, td.day)
                    start.setDate(qd)
                    end.setDate(qd)
                    start.setEnabled(False)
                    end.setEnabled(False)
                elif key == "long":
                    start.setEnabled(False)
                    end.setEnabled(False)
                else:
                    start.setEnabled(True)
                    end.setEnabled(True)

            span_combo.currentIndexChanged.connect(lambda _i: _sync_span_dates())
            _sync_span_dates()
        else:
            form_grid.addWidget(self._form_label("重要性"), grid_row, 0)
            form_grid.addWidget(im_combo, grid_row, 1, 1, 3)

        hl.addLayout(form_grid)
        lay.addWidget(header)

        tabs = QTabWidget()
        tabs.setDocumentMode(True)

        notes = QPlainTextEdit()
        notes.setPlaceholderText("备注、随手记录…")
        notes.setPlainText(str(task.get("notes", "") or ""))
        notes.setMinimumHeight(160)

        sub_outline = QPlainTextEdit()
        sub_outline.setPlaceholderText("子任务：每行一条（可选）")
        sub_outline.setPlainText(str(task.get("subtasks_outline", "") or ""))

        attach = QLineEdit(str(task.get("attachments", "") or ""))
        attach.setPlaceholderText("附件路径或说明，逗号分隔（可选）")

        content = KnowledgeContentEdit()
        content.setAcceptRichText(True)
        content.setPlaceholderText("支持富文本、粘贴图片；从 IDE 粘贴代码可保留着色与缩进。")
        content.setMinimumHeight(260)
        content.setFont(QFont("Microsoft YaHei UI", 16))
        self._load_rich_editor(content, task.get("content"))

        if kind == "daily":
            tw_subd = QWidget()
            tsd = QVBoxLayout(tw_subd)
            tsd.addWidget(sub_outline)
            tabs.addTab(tw_subd, "子任务")
            tw_desc = QWidget()
            tld = QVBoxLayout(tw_desc)
            tld.addWidget(content)
            tabs.addTab(tw_desc, "详细描述")
            tabs.addTab(notes, "备注")
            hist_w = QWidget()
            hw = QVBoxLayout(hist_w)
            hw.addWidget(
                QLabel("规律 To Do 的周期统计见上方「本周已完成」；其余历史可在备注中记录。"),
                0,
            )
            tabs.addTab(hist_w, "历史记录")

            def _save_daily_inline() -> None:
                task["title"] = title.text().strip()
                task["content"] = content.export_html_for_storage()
                task["weekly_done"] = done_count_holder[0]
                if target is not None:
                    task["weekly_target"] = target.value()
                task["importance"] = im_combo.currentText()
                task["notes"] = notes.toPlainText().strip()
                task["subtasks_outline"] = sub_outline.toPlainText().strip()
                task["updated_at"] = now_iso()
                self._save()
                self._refresh()

            self._detail_save_action = _save_daily_inline
        else:
            assert span_combo is not None and start is not None and end is not None and project_name is not None
            baseline_progress = int(task.get("progress") or 0)
            progress = _NoWheelSlider(Qt.Horizontal)
            progress.setTracking(True)
            progress.setRange(baseline_progress, 100)
            progress.setValue(baseline_progress)
            progress.setMinimumHeight(40)
            progress.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            progress_value = QLabel(f"{progress.value()}%")
            progress_value.setStyleSheet(f"font-size:{FONT_XS}px; color:{DS_TEXT}; min-width:56px; font-weight:600;")
            session_note = QPlainTextEdit()
            session_note.setMinimumHeight(100)
            session_note.setMaximumHeight(200)
            session_note.setEnabled(False)
            session_note.setPlaceholderText("请先拖动进度条离开当前进度后，再填写本次完成情况。")

            prog_bar = QProgressBar()
            prog_bar.setRange(0, 100)
            prog_bar.setValue(baseline_progress)
            prog_bar.setTextVisible(True)
            prog_bar.setFormat("%p% — 整体进度")
            prog_bar.setStyleSheet(
                f"QProgressBar {{ background:{DS_INPUT}; border:none; border-radius:4px; height:8px; color:{DS_MUTED}; }}"
                f"QProgressBar::chunk {{ background:{DS_PRIMARY}; border-radius:4px; }}"
            )

            def _sync_note_from_progress() -> None:
                v = progress.value()
                progress_value.setText(f"{v}%")
                prog_bar.setValue(v)
                if v == baseline_progress:
                    session_note.setEnabled(False)
                    if session_note.toPlainText().strip():
                        session_note.setPlaceholderText("当前未变更进度；已保留已输入内容。")
                    else:
                        session_note.setPlaceholderText("请先拖动进度条离开当前进度后，再填写本次完成情况。")
                else:
                    session_note.setEnabled(True)
                    session_note.setPlaceholderText("简要描述本次推进（保存时必填）。")

            progress.valueChanged.connect(lambda _v: _sync_note_from_progress())
            _sync_note_from_progress()

            tw_sub = QWidget()
            tsl = QVBoxLayout(tw_sub)
            tsl.addWidget(QLabel("整体进度"))
            tsl.addWidget(prog_bar)
            tsl.addWidget(QLabel("调整进度并记录本次推进"))
            pr_row = QHBoxLayout()
            pr_row.addWidget(progress, 1)
            pr_row.addWidget(progress_value)
            tsl.addLayout(pr_row)
            tsl.addWidget(session_note)
            tsl.addWidget(QLabel("子任务清单（每行一条）"))
            tsl.addWidget(sub_outline)
            tabs.addTab(tw_sub, "子任务")

            tw_desc = QWidget()
            tld2 = QVBoxLayout(tw_desc)
            tld2.addWidget(content)
            tabs.addTab(tw_desc, "详细描述")
            tabs.addTab(notes, "备注")
            tw_att = QWidget()
            tal = QVBoxLayout(tw_att)
            tal.addWidget(attach)
            tabs.addTab(tw_att, "附件")

            hist_inner = _progress_history_display_widget(task, wrap)
            hist_scroll = QScrollArea()
            hist_scroll.setWidgetResizable(False)
            hist_scroll.setFrameShape(QFrame.NoFrame)
            hist_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            hist_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            hist_scroll.setMinimumHeight(246)
            hist_scroll.setMaximumHeight(280)
            hist_scroll.setWidget(hist_inner)
            hist_scroll.setStyleSheet(
                "QScrollArea { background: transparent; border: none; }"
                "QScrollArea > QWidget > QWidget { background: transparent; }"
            )
            tabs.addTab(hist_scroll, "历史记录")

            def _save_work_inline() -> None:
                key = str(span_combo.currentData())
                task["todo_span"] = key
                if kind == "company":
                    if not project_name.text().strip():
                        QMessageBox.warning(self, "提示", "工作 To Do 须填写项目名称。")
                        return
                    task["project_name"] = project_name.text().strip()
                    task["todo_category"] = "work"
                else:
                    task["category"] = project_name.text().strip()
                    if not str(task.get("todo_category") or "").strip():
                        task["todo_category"] = "growth"
                if key == "long":
                    task["start_date"] = None
                    task["end_date"] = None
                elif key == "today":
                    ds = _today().isoformat()
                    task["start_date"] = ds
                    task["end_date"] = ds
                else:
                    if end.date() < start.date():
                        QMessageBox.warning(self, "提示", "结束日期不能早于开始日期。")
                        return
                    task["start_date"] = start.date().toString("yyyy-MM-dd")
                    task["end_date"] = end.date().toString("yyyy-MM-dd")
                cur = progress.value()
                if cur != baseline_progress:
                    n = session_note.toPlainText().strip()
                    if not n:
                        QMessageBox.warning(self, "提示", "您已调整进度，请填写「本次完成情况」后再保存。")
                        return
                    self._record_progress_update(task, baseline_progress, cur, n)
                task["title"] = title.text().strip()
                task["content"] = content.export_html_for_storage()
                task["progress"] = cur
                task["is_completed"] = cur >= 100
                task["completed_at"] = now_iso() if cur >= 100 else None
                task["importance"] = im_combo.currentText()
                task["notes"] = notes.toPlainText().strip()
                task["subtasks_outline"] = sub_outline.toPlainText().strip()
                task["attachments"] = attach.text().strip()
                task.pop("completion_note", None)
                task["updated_at"] = now_iso()
                self._save()
                self._refresh()

            self._detail_save_action = _save_work_inline

        lay.addWidget(tabs, 1)
        self._detail_delete_action = lambda: self._delete_task(task)
        return wrap

    def _animate_top(self, enter_detail: bool) -> None:
        if enter_detail:
            self._btn_save.setVisible(True)
            self._btn_delete.setVisible(True)
            self._btn_back.setVisible(True)
            self._top_bar.setFixedHeight(DS_BTN_H + DS_SP[2])
            self._layout_top_controls()
        else:
            self._top_bar.setFixedHeight(0)
        fade = QPropertyAnimation(self._btn_back_opacity, b"opacity")
        fade.setDuration(260)
        fade.setEasingCurve(QEasingCurve.OutCubic)
        fade_save = QPropertyAnimation(self._btn_save_opacity, b"opacity")
        fade_save.setDuration(260)
        fade_save.setEasingCurve(QEasingCurve.OutCubic)
        fade_delete = QPropertyAnimation(self._btn_delete_opacity, b"opacity")
        fade_delete.setDuration(260)
        fade_delete.setEasingCurve(QEasingCurve.OutCubic)
        if enter_detail:
            fade.setStartValue(float(self._btn_back_opacity.opacity()))
            fade.setEndValue(1.0)
            fade_save.setStartValue(float(self._btn_save_opacity.opacity()))
            fade_save.setEndValue(1.0)
            fade_delete.setStartValue(float(self._btn_delete_opacity.opacity()))
            fade_delete.setEndValue(1.0)
        else:
            fade.setStartValue(float(self._btn_back_opacity.opacity()))
            fade.setEndValue(0.0)
            fade_save.setStartValue(float(self._btn_save_opacity.opacity()))
            fade_save.setEndValue(0.0)
            fade_delete.setStartValue(float(self._btn_delete_opacity.opacity()))
            fade_delete.setEndValue(0.0)
            fade.finished.connect(self._on_back_hidden)
        self._fade_anim = fade
        self._fade_anim_save = fade_save
        self._fade_anim_delete = fade_delete
        fade.start()
        fade_save.start()
        fade_delete.start()
        self._apply_responsive_scale()

    def _on_back_hidden(self) -> None:
        self._btn_save.setVisible(False)
        self._btn_delete.setVisible(False)
        self._btn_back.setVisible(False)
        self._layout_top_controls()

    def _save_current_detail(self) -> None:
        if self._detail_save_action is not None:
            self._detail_save_action()

    def _delete_current_detail(self) -> None:
        if self._detail_delete_action is not None:
            self._detail_delete_action()

    def _delete_task(self, task: Dict[str, Any]) -> None:
        title = str(task.get("title", "未命名任务"))
        if QMessageBox.question(self, "确认", f"确定删除任务「{title}」？") != QMessageBox.Yes:
            return
        task_id = task.get("id")
        self._tasks[:] = [t for t in self._tasks if t.get("id") != task_id]
        if self._selected_task_id == task_id:
            self._detail_mode = False
            self._selected_task_id = None
            self._detail_save_action = None
            self._detail_delete_action = None
            self._animate_top(False)
        self._save()
        self._refresh()

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _set_filter(self, key: str) -> None:
        self._current_filter = key
        self._side_full_section = None
        self._report_view_mode = False
        self._report_detail_mode = False
        self._selected_report_id = None
        self._completion_history_mode = False
        self._submissions_view_mode = False
        for k, b in self._tab_buttons.items():
            b.setChecked(k == key)
        self._sync_tab_styles()
        if self._detail_mode:
            self._exit_detail_mode()
        else:
            self._refresh()

    def _enter_detail_mode(self, task: Dict[str, Any]) -> None:
        self._selected_task_id = task.get("id")
        self._detail_save_action = None
        self._detail_delete_action = None
        self._report_view_mode = False
        self._completion_history_mode = False
        self._submissions_view_mode = False
        uses_task_detail_view = task.get("kind") in ("company", "normal")
        if not self._detail_mode:
            self._detail_mode = True
            if uses_task_detail_view:
                self._top_bar.setFixedHeight(0)
                self._btn_save.setVisible(False)
                self._btn_delete.setVisible(False)
                self._btn_back.setVisible(False)
                self._layout_top_controls()
            else:
                self._animate_top(True)
        self._refresh()

    def _exit_detail_mode(self) -> None:
        self._detail_mode = False
        self._selected_task_id = None
        self._detail_save_action = None
        self._detail_delete_action = None
        self._animate_top(False)
        self._refresh()

    def _populate_side_section(
        self,
        column: _FixedSidebarColumn,
        index: int,
        section_key: str,
        title: str,
        tasks: List[Dict[str, Any]],
        max_visible: int,
        *,
        strip: bool,
        empty_hint: str,
        fill_content_height: bool = False,
    ) -> None:
        total = len(tasks)
        column.set_section_header(
            index,
            self._section_header_bar(
                f"{title} ({total})",
                section_key,
                show_top_view_all=(total > max_visible or section_key == "overdue"),
                show_add=(section_key in ("today", "short")),
            ),
        )
        content = column.section_content_layout(index)
        footer = column.section_footer_layout(index)
        self._clear_layout(content)
        self._clear_layout(footer)
        visible = tasks[:max_visible]
        if not visible:
            hint = self._empty_hint(empty_hint)
            hint.setStyleSheet(
                f"font-size:{SIDE_ROW_FONT_PX}px; color:{DS_MUTED}; padding:8px 0;"
                f"background:transparent; border:none;"
            )
            content.addWidget(hint, 0, Qt.AlignTop)
            column.set_section_list_height(index, 1, fill=fill_content_height)
        else:
            build = self._build_left_strip if strip else self._build_right_card
            for t in visible:
                row = build(t)
                row.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
                content.addWidget(row, 0, Qt.AlignTop)
            column.set_section_list_height(index, len(visible), fill=fill_content_height)

    def _repopulate_side_columns(self) -> None:
        if not getattr(self, "_left_column", None) or not getattr(self, "_far_right_column", None):
            return
        left_max = self._left_column.max_visible_rows()
        right_max = self._far_right_column.max_visible_rows()
        overdue, today_blk, short_blk = self._left_column_tasks()
        self._populate_side_section(
            self._left_column,
            0,
            "overdue",
            "延期 To Do",
            overdue,
            left_max,
            strip=True,
            empty_hint="暂无延期任务。",
        )
        self._populate_side_section(
            self._left_column,
            1,
            "today",
            "今日 To Do",
            today_blk,
            left_max,
            strip=True,
            empty_hint="暂无今日任务。",
        )
        self._populate_side_section(
            self._left_column,
            2,
            "short",
            "短期 To Do",
            short_blk,
            left_max,
            strip=True,
            empty_hint="暂无短期任务。",
        )
        routine_blk, long_blk = self._far_right_split()
        self._populate_side_section(
            self._far_right_column,
            0,
            "routine",
            "规律 To Do",
            routine_blk,
            right_max,
            strip=False,
            empty_hint="暂无规律任务。",
            fill_content_height=True,
        )
        self._populate_side_section(
            self._far_right_column,
            1,
            "long",
            "长期 To Do",
            long_blk,
            right_max,
            strip=False,
            empty_hint="暂无长期任务。",
            fill_content_height=True,
        )

    def _refresh(self) -> None:
        self._clear_layout(self._right_content_layout)
        assert self._right_content_layout is not None
        self._ensure_meta_lists()

        changed = False
        from app.apps.tasks.subtask_model import ensure_subtasks as _ensure_subtasks

        for t in self._tasks:
            if _ensure_subtasks(t):
                changed = True
            if _ensure_todo_schema(t):
                changed = True
            if t.get("kind") == "daily":
                changed = _ensure_daily_week(t) or changed
            if t.get("due_date") and (not t.get("start_date") and not t.get("end_date")):
                t["start_date"] = t.get("due_date")
                t["end_date"] = t.get("due_date")
                changed = True
            if t.get("kind") in ("company", "normal"):
                if "is_completed" not in t:
                    t["is_completed"] = int(t.get("progress") or 0) >= 100
                    changed = True
                if t.get("is_completed"):
                    if not t.get("completed_at"):
                        t["completed_at"] = t.get("updated_at") or now_iso()
                        changed = True
                elif t.get("completed_at") is not None:
                    t["completed_at"] = None
                    changed = True
        if changed:
            self._save()

        self._update_side_column_heights(repopulate_on_change=False)
        left_max = self._left_column.max_visible_rows()
        right_max = self._far_right_column.max_visible_rows()

        overdue, today_blk, short_blk = self._left_column_tasks()
        self._populate_side_section(
            self._left_column,
            0,
            "overdue",
            "延期 To Do",
            overdue,
            left_max,
            strip=True,
            empty_hint="暂无延期任务。",
        )
        self._populate_side_section(
            self._left_column,
            1,
            "today",
            "今日 To Do",
            today_blk,
            left_max,
            strip=True,
            empty_hint="暂无今日任务。",
        )
        self._populate_side_section(
            self._left_column,
            2,
            "short",
            "短期 To Do",
            short_blk,
            left_max,
            strip=True,
            empty_hint="暂无短期任务。",
        )

        routine_blk, long_blk = self._far_right_split()
        self._populate_side_section(
            self._far_right_column,
            0,
            "routine",
            "规律 To Do",
            routine_blk,
            right_max,
            strip=False,
            empty_hint="暂无规律任务。",
            fill_content_height=True,
        )
        self._populate_side_section(
            self._far_right_column,
            1,
            "long",
            "长期 To Do",
            long_blk,
            right_max,
            strip=False,
            empty_hint="暂无长期任务。",
            fill_content_height=True,
        )

        if self._detail_mode and self._selected_task_id:
            task = next((x for x in self._tasks if x.get("id") == self._selected_task_id), None)
            if task is None:
                self._detail_mode = False
                self._selected_task_id = None
                self._detail_save_action = None
                self._detail_delete_action = None
                self._build_right_list_mode()
            else:
                self._right_content_layout.addWidget(self._build_detail_form(task))
        else:
            self._detail_save_action = None
            self._detail_delete_action = None
            self._build_right_list_mode()
        self._sync_center_action_bar()
        self._sync_center_status_bar()

    def _add_daily(self) -> None:
        d = QDialog(self)
        d.setWindowTitle("新建日常任务")
        d.resize(520, 360)
        form = QFormLayout(d)
        title = QLineEdit()
        content = QPlainTextEdit()
        content.setMaximumHeight(120)
        target = QSpinBox()
        target.setRange(1, 99)
        target.setValue(3)

        def _cap_text() -> None:
            t = content.toPlainText()
            if len(t) > 100:
                content.blockSignals(True)
                content.setPlainText(t[:100])
                content.blockSignals(False)

        content.textChanged.connect(_cap_text)
        form.addRow("标题", title)
        form.addRow("内容（≤100字）", content)
        form.addRow("每周应完成次数", target)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = QPushButton("确定")
        cancel = QPushButton("取消")
        row.addWidget(ok)
        row.addWidget(cancel)
        form.addRow(row)
        ok.clicked.connect(d.accept)
        cancel.clicked.connect(d.reject)
        if d.exec_() != QDialog.Accepted:
            return
        if not title.text().strip():
            QMessageBox.warning(self, "提示", "请填写标题。")
            return
        self._tasks.append(
            {
                "id": _new_id(),
                "kind": "daily",
                "title": title.text().strip(),
                "content": content.toPlainText().strip()[:100],
                "weekly_target": target.value(),
                "weekly_done": 0,
                "week_key": _week_key(),
                "created_at": now_iso(),
                "updated_at": now_iso(),
            }
        )
        self._save()
        self._refresh()

    def _add_work_task(self) -> None:
        self._add_typed_task("company")

    def _add_normal_task(self) -> None:
        self._add_typed_task("normal")

    def _add_typed_task(self, kind: str) -> None:
        d = QDialog(self)
        d.setWindowTitle("新建工作任务" if kind == "company" else "新建普通任务")
        d.resize(620, 540)
        root = QFormLayout(d)
        title = QLineEdit()
        extra = QLineEdit()
        content = QPlainTextEdit()
        content.setMinimumHeight(100)
        start_date = _NoWheelDateEdit()
        end_date = _NoWheelDateEdit()
        start_date.setCalendarPopup(True)
        end_date.setCalendarPopup(True)
        start_date.setDate(QDate.currentDate())
        end_date.setDate(QDate.currentDate())

        root.addRow("任务标题", title)
        root.addRow("项目名称" if kind == "company" else "任务类别", extra)
        root.addRow("任务内容", content)
        root.addRow("进行开始日期", start_date)
        root.addRow("进行结束日期", end_date)

        row = QHBoxLayout()
        row.addStretch(1)
        ok = QPushButton("确定")
        cancel = QPushButton("取消")
        row.addWidget(ok)
        row.addWidget(cancel)
        root.addRow(row)
        ok.clicked.connect(d.accept)
        cancel.clicked.connect(d.reject)
        if d.exec_() != QDialog.Accepted:
            return
        if not title.text().strip():
            QMessageBox.warning(self, "提示", "请填写任务标题。")
            return
        if kind == "company" and not extra.text().strip():
            QMessageBox.warning(self, "提示", "工作任务必须填写项目名称。")
            return
        if end_date.date() < start_date.date():
            QMessageBox.warning(self, "提示", "结束日期不能早于开始日期。")
            return

        self._tasks.append(
            {
                "id": _new_id(),
                "kind": kind,
                "title": title.text().strip(),
                "project_name": extra.text().strip() if kind == "company" else "",
                "category": extra.text().strip() if kind == "normal" else "",
                "content": content.toPlainText().strip(),
                "start_date": start_date.date().toString("yyyy-MM-dd"),
                "end_date": end_date.date().toString("yyyy-MM-dd"),
                "progress_history": [],
                "progress": 0,
                "is_completed": False,
                "completed_at": None,
                "created_at": now_iso(),
                "updated_at": now_iso(),
            }
        )
        self._save()
        self._refresh()

    def _open_detail(self, task: Dict[str, Any]) -> None:
        if task.get("kind") == "daily":
            self._detail_daily(task)
        else:
            self._detail_work(task)

    def _detail_daily(self, task: Dict[str, Any]) -> None:
        _ensure_daily_week(task)
        d = QDialog(self)
        d.setWindowTitle("日常任务")
        d.resize(520, 420)
        v = QVBoxLayout(d)
        v.addWidget(QLabel(f"<b>{task.get('title', '')}</b>"))
        v.addWidget(QLabel(f"每周目标次数：{int(task.get('weekly_target') or 0)}"))
        content = QPlainTextEdit()
        content.setPlainText(task.get("content", ""))
        v.addWidget(QLabel("内容"))
        v.addWidget(content)

        done_tmp = int(task.get("weekly_done") or 0)
        tgt = int(task.get("weekly_target") or 0)
        stat = QLabel("")
        stat.setStyleSheet("color:#94a3b8;")

        def _refresh_stat() -> None:
            stat.setText(f"本周已完成：{done_tmp} 次　　本周剩余：{max(0, tgt - done_tmp)} 次")

        _refresh_stat()
        v.addWidget(stat)

        def _bump() -> None:
            nonlocal done_tmp
            done_tmp += 1
            _refresh_stat()

        inc = QPushButton("完成次数 +1")
        inc.clicked.connect(_bump)
        v.addWidget(inc)

        row = QHBoxLayout()
        del_btn = QPushButton("删除")
        save = QPushButton("保存")
        close = QPushButton("关闭")
        row.addWidget(del_btn)
        row.addStretch(1)
        row.addWidget(save)
        row.addWidget(close)
        v.addLayout(row)

        def _save_daily() -> None:
            task["content"] = content.toPlainText().strip()[:100]
            task["weekly_done"] = done_tmp
            task["updated_at"] = now_iso()
            self._save()
            self._refresh()
            d.accept()

        def _delete_daily() -> None:
            if QMessageBox.question(d, "确认", "确定删除该日常任务？") != QMessageBox.Yes:
                return
            tid = task.get("id")
            self._tasks[:] = [x for x in self._tasks if x.get("id") != tid]
            self._save()
            self._refresh()
            d.accept()

        del_btn.clicked.connect(_delete_daily)
        save.clicked.connect(_save_daily)
        close.clicked.connect(d.reject)
        d.exec_()

    def _detail_work(self, task: Dict[str, Any]) -> None:
        d = QDialog(self)
        d.setWindowTitle("公司工作任务" if task.get("kind") == "company" else "普通任务")
        d.resize(700, 720)
        d.setStyleSheet(_ds_global_qss())
        v = QVBoxLayout(d)
        v.addWidget(QLabel(f"<b>{task.get('title', '')}</b>"))
        if task.get("kind") == "company":
            v.addWidget(QLabel(f"项目名称：{task.get('project_name', '')}"))
        else:
            v.addWidget(QLabel(f"任务类别：{task.get('category', '')}"))
        v.addWidget(QLabel(f"进行时间：{task.get('start_date', '')} 至 {task.get('end_date', '')}"))
        v.addWidget(QLabel("任务内容"))
        body = QPlainTextEdit()
        body.setPlainText(str(task.get("content", "") or ""))
        body.setMinimumHeight(100)
        v.addWidget(body)

        baseline_progress = int(task.get("progress") or 0)
        pr = QHBoxLayout()
        pr.addWidget(QLabel("进度"), 0)
        slider = _NoWheelSlider(Qt.Horizontal)
        slider.setTracking(True)
        slider.setRange(baseline_progress, 100)
        slider.setValue(baseline_progress)
        slider.setMinimumHeight(40)
        pct_lab = QLabel(f"{slider.value()}%")
        pct_lab.setStyleSheet(f"font-size:{FONT_EMPH}px; color:#7dd3fc; font-weight:800; min-width:64px;")
        pr.addWidget(slider, 1)
        pr.addWidget(pct_lab)
        v.addLayout(pr)

        v.addWidget(QLabel("本次完成情况"))
        session_note = QPlainTextEdit()
        session_note.setMinimumHeight(100)
        session_note.setMaximumHeight(180)
        session_note.setEnabled(False)
        session_note.setPlaceholderText("请先拖动进度条离开当前进度后，再填写本次完成情况。")
        v.addWidget(session_note)

        def _sync_note() -> None:
            x = slider.value()
            pct_lab.setText(f"{x}%")
            if x == baseline_progress:
                session_note.setEnabled(False)
                if session_note.toPlainText().strip():
                    session_note.setPlaceholderText("当前未变更进度；已保留已输入内容。")
                else:
                    session_note.setPlaceholderText("请先拖动进度条离开当前进度后，再填写本次完成情况。")
            else:
                session_note.setEnabled(True)
                session_note.setPlaceholderText("简要描述本次推进（保存时必填）。")

        slider.valueChanged.connect(lambda _=0: _sync_note())
        _sync_note()

        v.addWidget(QLabel("进度历史"))
        hist_inner = _progress_history_display_widget(task, d)
        hist_scroll = QScrollArea()
        hist_scroll.setWidgetResizable(False)
        hist_scroll.setFrameShape(QFrame.NoFrame)
        hist_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        hist_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        hist_scroll.setMinimumHeight(246)
        hist_scroll.setMaximumHeight(246)
        hist_scroll.setWidget(hist_inner)
        v.addWidget(hist_scroll)

        status = QLabel("")
        status.setStyleSheet("color:#94a3b8;")
        v.addWidget(status)

        def _update_status() -> None:
            status.setText("状态：已完成" if slider.value() >= 100 else "状态：进行中")

        _update_status()
        slider.valueChanged.connect(lambda _=0: _update_status())

        row = QHBoxLayout()
        del_btn = QPushButton("删除任务")
        save = QPushButton("保存")
        close = QPushButton("关闭")
        row.addWidget(del_btn)
        row.addStretch(1)
        row.addWidget(save)
        row.addWidget(close)
        v.addLayout(row)

        def _save_work() -> None:
            cur = slider.value()
            if cur != baseline_progress:
                n = session_note.toPlainText().strip()
                if not n:
                    QMessageBox.warning(d, "提示", "您已调整进度，请填写「本次完成情况」后再保存。")
                    return
                self._record_progress_update(task, baseline_progress, cur, n)
            task["content"] = body.toPlainText().strip()
            task["progress"] = cur
            task["is_completed"] = cur >= 100
            task["completed_at"] = now_iso() if cur >= 100 else None
            task.pop("completion_note", None)
            task["updated_at"] = now_iso()
            self._save()
            self._refresh()
            d.accept()

        def _delete_work() -> None:
            if QMessageBox.question(d, "确认", "确定删除该任务？") != QMessageBox.Yes:
                return
            tid = task.get("id")
            self._tasks[:] = [x for x in self._tasks if x.get("id") != tid]
            self._save()
            self._refresh()
            d.accept()

        del_btn.clicked.connect(_delete_work)
        save.clicked.connect(_save_work)
        close.clicked.connect(d.reject)
        d.exec_()
