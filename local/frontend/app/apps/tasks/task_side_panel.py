"""草稿纸/侧栏用紧凑任务面板：列表 + 页签 + 单区详情（无底部子 Tab）。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QInputDialog,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.tasks.subtask_model import (
    STATUS_COMPLETED,
    STATUS_LABELS,
    STATUS_NOT_STARTED,
    add_subtask,
    ensure_subtasks,
    progress_from_subtasks,
    subtasks_display_order,
    sync_parent_progress,
)
from app.common.rich_html import html_to_plain_text

_CATEGORY_BADGE_LABEL = {"routine": "规律", "work": "工作", "growth": "进步", "misc": "杂事"}
_CATEGORY_COLORS = {"routine": "#8B5CF6", "work": "#EF4444", "growth": "#38BDF8", "misc": "#64748B"}


def _todo_category_key(task: Dict[str, Any]) -> str:
    c = str(task.get("todo_category") or "").strip()
    if c in _CATEGORY_BADGE_LABEL:
        return c
    if task.get("kind") == "daily":
        return "routine"
    if task.get("kind") == "company":
        return "work"
    return "growth"


from app.common.storage import JsonStorage
from app.common.task_backend_client import TaskBackendClient
from app.common.tasks_store import load_tasks_data, save_tasks_data
from app.common.typography import (
    FONT_BODY,
    FONT_EMPH,
    FONT_H2,
    FONT_H3,
    FONT_PAGE,
    FONT_XS,
    button_css,
    font,
    input_css,
    label_css,
)
from app.apps.tasks.work_system_theme import (
    DS_BORDER,
    DS_CARD,
    DS_INPUT,
    DS_MUTED,
    DS_PAGE,
    DS_PRIMARY,
    DS_TEXT,
)

# Legacy name aliases used in this file
FONT_SM = FONT_BODY
FONT_MD = FONT_EMPH
FONT_LG = FONT_PAGE
FONT_XL = FONT_H2

_PRIORITY_COLORS = {
    "非常重要": ("#A855F7", "高优先级"),
    "紧急": ("#A855F7", "高优先级"),
    "一般": ("#EAB308", "中优先级"),
    "较低": ("#22C55E", "低优先级"),
}

_DOT_COLORS = {
    "非常重要": "#EF4444",
    "紧急": "#EF4444",
    "一般": "#F97316",
    "较低": "#22C55E",
}


def _today() -> date:
    return date.today()


def _parse_day(raw: Any) -> Optional[date]:
    s = str(raw or "").strip()[:10]
    if not s:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def _task_completed(task: Dict[str, Any]) -> bool:
    if bool(task.get("is_completed")):
        return True
    if task.get("kind") == "daily":
        tgt = max(1, int(task.get("weekly_target") or 1))
        return int(task.get("weekly_done") or 0) >= tgt
    return int(task.get("progress") or 0) >= 100


def _task_in_progress(task: Dict[str, Any]) -> bool:
    if _task_completed(task):
        return False
    if task.get("kind") == "daily":
        return int(task.get("weekly_done") or 0) > 0
    return int(task.get("progress") or 0) > 0


def _task_today(task: Dict[str, Any]) -> bool:
    td = _today()
    lo = _parse_day(task.get("start_date")) or _parse_day(task.get("due_date"))
    hi = _parse_day(task.get("end_date")) or lo
    if lo and hi:
        return lo <= td <= hi
    if lo:
        return lo == td
    return str(task.get("todo_span", "") or task.get("span", "")) == "today"


def _date_label(task: Dict[str, Any]) -> str:
    td = _today()
    lo = _parse_day(task.get("start_date")) or _parse_day(task.get("due_date"))
    hi = _parse_day(task.get("end_date")) or lo
    if lo and hi and lo == hi == td:
        return f"今天 {td.strftime('%m-%d')}"
    if lo and hi:
        return f"{lo.strftime('%m-%d')} — {hi.strftime('%m-%d')}"
    if lo:
        return lo.strftime("%m-%d")
    return "未排期"


def _is_work_task(task: Dict[str, Any]) -> bool:
    if str(task.get("todo_category") or "") == "work":
        return True
    return str(task.get("kind") or "") == "company"


class _CompactTaskRow(QFrame):
    """右侧一条任务：只有标题，点进去直接改。工作任务整行红色，排在前面。"""

    titleEdited = Signal(dict, str)

    def __init__(self, task: Dict[str, Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._task = task
        work = _is_work_task(task)
        self.setObjectName("compactTaskRow")
        if work:
            self.setStyleSheet("#compactTaskRow { background:#991B1B; border:none; border-radius:8px; }")
        else:
            self.setStyleSheet("#compactTaskRow { background:transparent; border:none; }")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(0)
        text = str(task.get("title") or "未命名")
        self._edit = QLineEdit(text)
        self._edit.setFont(font(FONT_BODY))
        self._edit.setMinimumHeight(int(round(FONT_BODY * 1.6 + 8)))
        ink = "#FFFFFF" if work else DS_TEXT
        self._edit.setStyleSheet(input_css(FONT_BODY, ink, "transparent", "transparent"))
        width = self._edit.fontMetrics().horizontalAdvance(text) + 28
        self._edit.setMinimumWidth(max(160, width))
        history = [row for row in (task.get("title_history") or []) if isinstance(row, dict)]
        if history and str(history[-1].get("from") or "").strip():
            self._edit.setToolTip("原：" + str(history[-1].get("from") or ""))
        self._edit.editingFinished.connect(self._commit)
        lay.addWidget(self._edit, 1)

    def _commit(self) -> None:
        self.titleEdited.emit(self._task, self._edit.text())


class _LongTaskButton(QPushButton):
    """长期任务不在侧栏里改。点一下，到主窗口打开。"""

    def __init__(self, task: Dict[str, Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(str(task.get("title") or "未命名"), parent)
        self.task = task
        self.setObjectName("longTaskOpen")
        self.setCursor(Qt.PointingHandCursor)
        self.setFont(font(FONT_BODY))
        self.setMinimumHeight(int(round(FONT_BODY * 1.6 + 10)))
        self.setToolTip("在主窗口打开")
        if _is_work_task(task):
            self.setStyleSheet(
                "#longTaskOpen { background:#991B1B; color:#FFFFFF; border:none; border-radius:8px; "
                "text-align:left; padding:8px 10px; }"
            )
        else:
            self.setStyleSheet(
                f"#longTaskOpen {{ background:transparent; color:{DS_TEXT}; border:none; "
                "text-align:left; padding:8px 10px; }"
                f"#longTaskOpen:hover {{ background:{DS_INPUT}; }}"
            )


class _DocTabButton(QPushButton):
    def __init__(self, title: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        t = (title or "任务")[:18]
        self.setText(t + ("…" if len(title or "") > 18 else ""))
        self.setStyleSheet(
            f"QPushButton {{ background:transparent; color:{DS_MUTED}; border:none; "
            f"padding:6px 12px; font-size:{FONT_SM}px; font-weight:600; }}"
            f"QPushButton:checked {{ color:{DS_TEXT}; border-bottom:2px solid {DS_PRIMARY}; }}"
            f"QPushButton:hover {{ color:{DS_TEXT}; }}"
        )


class TaskSidePanel(QWidget):
    """可嵌入草稿纸右侧的任务区。"""

    tasksChanged = Signal()

    def __init__(
        self,
        storage: JsonStorage,
        parent: Optional[QWidget] = None,
        *,
        task_backend: Optional[TaskBackendClient] = None,
    ) -> None:
        super().__init__(parent)
        self._storage = storage
        self._task_backend = task_backend
        self._data: Dict[str, Any] = {}
        self._tasks: List[Dict[str, Any]] = []
        self._filter = "all"
        self._list_filter = "today"
        self._open_tabs: List[str] = []
        self._tab_buttons: Dict[str, _DocTabButton] = {}
        self._detail_pages: Dict[str, QWidget] = {}
        self._open_scratchpad: Optional[Callable[[Dict[str, Any]], None]] = None
        self._workers: List[Any] = []
        self.setObjectName("taskSidePanelRoot")
        self.setStyleSheet("background:transparent; color:inherit;")
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._build_ui()
        self.reload_tasks()

    def set_open_scratchpad_callback(self, cb: Callable[[Dict[str, Any]], None]) -> None:
        self._open_scratchpad = cb

    def reload_tasks(self) -> None:
        data, _src = load_tasks_data(self._storage, self._task_backend)
        self._data = data
        self._tasks = [t for t in (data.get("tasks") or []) if isinstance(t, dict)]
        self._refresh_filter_counts()
        self._rebuild_list()
        self._render_questions()

    def _save(self) -> None:
        save_tasks_data(self._storage, self._data, self._task_backend)
        self.tasksChanged.emit()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        head = QFrame()
        head.setStyleSheet(f"background:{DS_CARD}; border-bottom:1px solid {DS_BORDER};")
        hl = QVBoxLayout(head)
        hl.setContentsMargins(12, 12, 12, 8)
        hl.setSpacing(8)
        title_row = QHBoxLayout()
        tlab = QLabel("任务系统")
        tlab.setStyleSheet(label_css(FONT_LG, DS_TEXT, weight=700))
        title_row.addWidget(tlab)
        title_row.addStretch(1)
        self._btn_new = QPushButton("+ 新建任务")
        self._btn_new.setStyleSheet(
            f"QPushButton {{ background:{DS_PRIMARY}; color:#fff; border:none; border-radius:8px; "
            f"padding:6px 14px; font-size:{FONT_SM}px; font-weight:600; }}"
            f"QPushButton:hover {{ background:#2563EB; }}"
        )
        self._btn_new.clicked.connect(self._on_new_task)
        title_row.addWidget(self._btn_new)
        hl.addLayout(title_row)
        root.addWidget(head)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(8)

        capture = QWidget()
        capture.setObjectName("taskCapturePane")
        capture.setMinimumWidth(280)
        capture.setStyleSheet(f"#taskCapturePane {{ background:{DS_CARD}; }}")
        cap = QVBoxLayout(capture)
        cap.setContentsMargins(12, 10, 12, 10)
        cap.setSpacing(8)
        cap_title = QLabel("添加")
        cap_title.setFont(font(FONT_H3))
        cap_title.setStyleSheet(label_css(FONT_H3, DS_TEXT, weight=700))
        cap.addWidget(cap_title)
        cap_hint = QLabel("左边写今天要做的。工作任务在今日和延期里用红底排到最前。和延期里对得上的，会并进今天这条，延期那条删掉。长期任务点开后在主窗口看。")
        cap_hint.setWordWrap(True)
        cap_hint.setFont(font(FONT_XS))
        cap_hint.setStyleSheet(label_css(FONT_XS, DS_MUTED))
        cap.addWidget(cap_hint)
        self._capture = QPlainTextEdit()
        self._capture.setPlaceholderText("回客户邮件\n晚上跑步\n以上都是工作任务")
        self._capture.setFont(font(FONT_BODY))
        self._capture.setMinimumHeight(int(round(FONT_BODY * 1.6 + 16)))
        self._capture.setStyleSheet(input_css(FONT_BODY, DS_TEXT, DS_INPUT, DS_BORDER))
        cap.addWidget(self._capture, 1)
        cap_btns = QHBoxLayout()
        cap_btns.setSpacing(8)
        self._btn_add = QPushButton("添加")
        self._btn_add.setFont(font(FONT_BODY))
        self._btn_add.setFixedHeight(36)
        self._btn_add.setCursor(Qt.PointingHandCursor)
        self._btn_add.setStyleSheet(button_css(FONT_BODY, "#FFFFFF", bg=DS_PRIMARY, border="none", padding="0px 12px"))
        self._btn_add.clicked.connect(self._on_capture)
        self._btn_note = QPushButton("记进度")
        self._btn_note.setFont(font(FONT_BODY))
        self._btn_note.setFixedHeight(36)
        self._btn_note.setCursor(Qt.PointingHandCursor)
        self._btn_note.setStyleSheet(button_css(FONT_BODY, DS_TEXT, bg=DS_INPUT, border=f"1px solid {DS_BORDER}", padding="0px 12px"))
        self._btn_note.clicked.connect(self._on_note)
        cap_btns.addWidget(self._btn_add, 1)
        cap_btns.addWidget(self._btn_note, 1)
        cap.addLayout(cap_btns)
        self._capture_status = QLabel("")
        self._capture_status.setWordWrap(True)
        self._capture_status.setFont(font(FONT_XS))
        self._capture_status.setStyleSheet(label_css(FONT_XS, "#93C5FD"))
        cap.addWidget(self._capture_status)
        self._ask_host = QVBoxLayout()
        self._ask_host.setSpacing(8)
        cap.addLayout(self._ask_host)
        splitter.addWidget(capture)

        right = QWidget()
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(0)
        self._doc_tab_bar = QWidget()
        self._doc_tab_bar.setStyleSheet(f"background:{DS_PAGE}; border-bottom:1px solid {DS_BORDER};")
        dtl = QHBoxLayout(self._doc_tab_bar)
        dtl.setContentsMargins(8, 4, 8, 4)
        dtl.setSpacing(4)
        self._doc_tabs_layout = dtl
        self._btn_back_list = _DocTabButton("列表")
        self._btn_back_list.setChecked(True)
        self._btn_back_list.clicked.connect(self._on_list_tab_clicked)
        dtl.addWidget(self._btn_back_list, 0)
        dtl.addStretch(1)
        right_lay.addWidget(self._doc_tab_bar)

        self._stack = QStackedWidget()
        list_page = QWidget()
        ll = QVBoxLayout(list_page)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(0)

        filter_bar = QWidget()
        filter_bar.setObjectName("taskListFilters")
        filter_bar.setStyleSheet(f"#taskListFilters {{ background:{DS_PAGE}; border-bottom:1px solid {DS_BORDER}; }}")
        fl = QHBoxLayout(filter_bar)
        fl.setContentsMargins(8, 6, 8, 6)
        fl.setSpacing(6)
        self._filter_buttons: Dict[str, QPushButton] = {}
        for key, label in (("today", "今日任务"), ("deferred", "延期任务"), ("long", "长期任务")):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setFont(font(FONT_BODY))
            button.setMinimumHeight(int(round(FONT_BODY * 1.6 + 8)))
            button.clicked.connect(lambda _=False, name=key: self._set_list_filter(name))
            fl.addWidget(button, 1)
            self._filter_buttons[key] = button
        ll.addWidget(filter_bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setStyleSheet(f"background:{DS_PAGE}; border:none;")
        self._list_scroll = scroll
        self._list_host = QWidget()
        self._list_host.setSizePolicy(QSizePolicy.MinimumExpanding, QSizePolicy.Preferred)
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(0)
        self._list_layout.addStretch(1)
        scroll.setWidget(self._list_host)
        ll.addWidget(scroll, 1)
        self._stack.addWidget(list_page)
        right_lay.addWidget(self._stack, 1)
        right.setMinimumWidth(120)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        splitter.setCollapsible(0, False)
        splitter.setCollapsible(1, False)
        root.addWidget(splitter, 1)

    def _buckets(self) -> Dict[str, List[Dict[str, Any]]]:
        from app.apps.tasks.day_board_bridge import day_board

        board = day_board()
        day = _today().isoformat()
        buckets: Dict[str, List[Dict[str, Any]]] = {"today": [], "deferred": [], "long": []}
        for task in self._tasks:
            if not isinstance(task, dict):
                continue
            name = board.list_bucket(task, day)
            if name in buckets:
                buckets[name].append(task)
        for name in buckets:
            rows = buckets[name]
            rows.sort(key=lambda task: str(task.get("created_at") or ""), reverse=True)
            rows.sort(key=lambda task: 0 if _is_work_task(task) else 1)
        return buckets

    def _set_list_filter(self, name: str) -> None:
        if name not in ("today", "deferred", "long"):
            name = "today"
        self._list_filter = name
        self._rebuild_list()

    def _sync_filter_buttons(self, buckets: Dict[str, List[Dict[str, Any]]]) -> None:
        labels = {"today": "今日任务", "deferred": "延期任务", "long": "长期任务"}
        for key, button in self._filter_buttons.items():
            count = len(buckets.get(key) or [])
            button.setText(f"{labels[key]}  {count}" if count else labels[key])
            button.setChecked(key == self._list_filter)
            if key == self._list_filter:
                button.setStyleSheet(button_css(FONT_BODY, "#FFFFFF", bg=DS_PRIMARY, border="none", padding="6px 10px"))
            else:
                button.setStyleSheet(button_css(FONT_BODY, DS_MUTED, bg="transparent", border="none", padding="6px 10px"))

    def _refresh_filter_counts(self) -> None:
        return

    def _clear_list(self) -> None:
        while self._list_layout.count() > 1:
            it = self._list_layout.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

    def _rebuild_list(self) -> None:
        self._clear_list()
        buckets = self._buckets()
        self._sync_filter_buttons(buckets)
        items = buckets.get(self._list_filter) or []
        if not items:
            empty_text = {
                "today": "今天还没写任务。",
                "deferred": "没有过了日期还没做完的任务。",
                "long": "没有长期任务。",
            }.get(self._list_filter, "暂无任务")
            empty = QLabel(empty_text)
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(label_css(FONT_MD, DS_MUTED, extra="padding:32px;"))
            self._list_layout.insertWidget(0, empty)
            self._list_host.setMinimumWidth(0)
            return
        widest = 0
        for task in items:
            if self._list_filter == "long":
                row = _LongTaskButton(task)
                row.clicked.connect(lambda _=False, item=task: self._popout_task(item))
                self._list_layout.insertWidget(self._list_layout.count() - 1, row)
                widest = max(widest, row.sizeHint().width())
                continue
            row = _CompactTaskRow(task)
            row.titleEdited.connect(self._on_inline_title)
            self._list_layout.insertWidget(self._list_layout.count() - 1, row)
            widest = max(widest, row.sizeHint().width())
        self._list_host.setMinimumWidth(widest)

    def _on_inline_title(self, task: Dict[str, Any], text: str) -> None:
        title = str(text or "").strip() or "未命名"
        if title == str(task.get("title") or ""):
            return
        task["title"] = title
        task["updated_at"] = datetime.now().isoformat(timespec="seconds")
        from app.apps.tasks.day_board_bridge import day_board

        folded = day_board().fold_same_title(self._data, task, _today().isoformat())
        self._save()
        if folded:
            self.reload_tasks()
            self._set_capture_status("这条和另一条对上了，延期的已并进今日任务。")
            return

    def _find_task(self, tid: str) -> Optional[Dict[str, Any]]:
        for t in self._tasks:
            if str(t.get("id", "")) == tid:
                return t
        return None

    def _open_task_detail(self, task: Dict[str, Any]) -> None:
        tid = str(task.get("id", "") or "")
        if not tid:
            return
        if tid not in self._open_tabs:
            self._open_tabs.append(tid)
            page = self._build_detail_page(task)
            self._detail_pages[tid] = page
            self._stack.addWidget(page)
            btn = _DocTabButton(str(task.get("title", "任务")))
            btn.clicked.connect(lambda _=False, i=tid: self._switch_to_task(i))
            self._tab_buttons[tid] = btn
            self._doc_tabs_layout.insertWidget(self._doc_tabs_layout.count() - 1, btn)
        self._switch_to_task(tid)

    def _switch_to_task(self, tid: str) -> None:
        page = self._detail_pages.get(tid)
        if page is None:
            return
        self._stack.setCurrentWidget(page)
        self._btn_back_list.setChecked(False)
        for k, b in self._tab_buttons.items():
            b.setChecked(k == tid)

    def _on_list_tab_clicked(self) -> None:
        self._show_list()

    def _show_list(self) -> None:
        self._stack.setCurrentIndex(0)
        self._btn_back_list.setChecked(True)
        for b in self._tab_buttons.values():
            b.setChecked(False)

    def _close_task_tab(self, tid: str) -> None:
        if tid in self._open_tabs:
            self._open_tabs.remove(tid)
        btn = self._tab_buttons.pop(tid, None)
        if btn is not None:
            self._doc_tabs_layout.removeWidget(btn)
            btn.deleteLater()
        page = self._detail_pages.pop(tid, None)
        if page is not None:
            self._stack.removeWidget(page)
            page.deleteLater()
        if self._open_tabs:
            self._switch_to_task(self._open_tabs[-1])
        else:
            self._show_list()

    def _popout_task(self, task: Dict[str, Any]) -> None:
        if self._open_scratchpad:
            self._open_scratchpad(task)
        else:
            from app.apps.scratchpad.scratchpad_window import add_task_focus_tab

            add_task_focus_tab(
                self._storage,
                self.window(),
                str(task.get("id", "")),
                str(task.get("title", "任务")),
                str(task.get("content", "") or ""),
            )

    def _set_capture_status(self, text: str) -> None:
        if hasattr(self, "_capture_status"):
            self._capture_status.setText(text)

    def _clear_questions(self) -> None:
        while self._ask_host.count():
            item = self._ask_host.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _render_questions(self) -> None:
        if not hasattr(self, "_ask_host"):
            return
        self._clear_questions()
        questions = [q for q in (self._data.get("inbox_questions") or []) if isinstance(q, dict)]
        if not questions:
            return
        for question in questions:
            card = QFrame()
            card.setObjectName("taskAskCard")
            card.setStyleSheet(
                f"#taskAskCard {{ background:{DS_INPUT}; border:1px solid {DS_BORDER}; border-radius:10px; }}"
            )
            lay = QVBoxLayout(card)
            lay.setContentsMargins(12, 10, 12, 10)
            lay.setSpacing(8)
            title = QLabel(str(question.get("question") or "这条归到哪一条？"))
            title.setWordWrap(True)
            title.setFont(font(FONT_BODY))
            title.setStyleSheet(label_css(FONT_BODY, DS_TEXT, weight=600))
            lay.addWidget(title)
            for option in question.get("options") or []:
                if not isinstance(option, dict):
                    continue
                label = str(option.get("title") or "未命名")
                if question.get("kind") == "rewrite":
                    button_text = f"改写「{label}」"
                elif question.get("kind") == "note":
                    button_text = f"记到「{label}」"
                else:
                    button_text = f"归到「{label}」"
                btn = QPushButton(button_text)
                btn.setFont(font(FONT_BODY))
                btn.setMinimumHeight(40)
                btn.setCursor(Qt.PointingHandCursor)
                btn.setStyleSheet(button_css(FONT_BODY, DS_TEXT, bg=DS_CARD, border=f"1px solid {DS_BORDER}", padding="6px 12px"))
                picked = str(option.get("task_id") or "")
                qid = str(question.get("id") or "")
                btn.clicked.connect(lambda _=False, i=qid, c=picked: self._answer_question(i, c))
                lay.addWidget(btn)
            if question.get("kind") == "note":
                dismiss_text = "先不记"
            elif question.get("kind") == "rewrite":
                dismiss_text = "另建一条"
            else:
                dismiss_text = "单独放着"
            dismiss = QPushButton(dismiss_text)
            dismiss.setFont(font(FONT_XS))
            dismiss.setMinimumHeight(36)
            dismiss.setCursor(Qt.PointingHandCursor)
            dismiss.setStyleSheet(button_css(FONT_XS, DS_MUTED, bg="transparent", border="none", padding="4px 8px"))
            qid = str(question.get("id") or "")
            dismiss.clicked.connect(lambda _=False, i=qid: self._answer_question(i, ""))
            lay.addWidget(dismiss)
            self._ask_host.addWidget(card)

    def _answer_question(self, question_id: str, choice: str) -> None:
        from app.apps.tasks.day_board_bridge import day_board

        result = day_board().answer_question(self._data, question_id, choice)
        if not result.get("ok"):
            self._set_capture_status(str(result.get("error") or "没能处理"))
            return
        self._save()
        self.reload_tasks()
        if result.get("action") == "keep":
            self._set_capture_status("先单独放着。")
        elif result.get("action") == "dismiss":
            self._set_capture_status("这句进度先不记。")
        elif result.get("action") == "rewrite":
            previous = str(result.get("previous") or "")
            current = str(result.get("title") or "")
            self._set_capture_status(f"已把「{previous}」改成「{current}」。" if previous else f"已改成「{current}」。")
        elif result.get("action") == "create":
            self._set_capture_status("这是另一件事，已单独添加。")
        elif result.get("parent_title"):
            self._set_capture_status(f"已归到「{result.get('parent_title')}」。")
        elif result.get("title"):
            self._set_capture_status(f"已记在「{result.get('title')}」。")
        else:
            self._set_capture_status("已记下。")

    def _on_delete_task(self, task: Dict[str, Any]) -> None:
        title = str(task.get("title") or "这条任务")
        answer = QMessageBox.question(self, "删除任务", f"删除「{title}」？")
        if answer != QMessageBox.Yes:
            return
        from app.apps.tasks.day_board_bridge import day_board

        task_id = str(task.get("id") or "")
        result = day_board().delete_task(self._data, task_id)
        if not result.get("ok"):
            self._set_capture_status(str(result.get("error") or "没删掉"))
            return
        if task_id in self._open_tabs or task_id in self._detail_pages:
            self._close_task_tab(task_id)
        self._save()
        self.reload_tasks()
        self._set_capture_status(f"已删除「{title}」。")

    def _set_busy(self, busy: bool) -> None:
        self._btn_add.setEnabled(not busy)
        self._btn_note.setEnabled(not busy)

    def _on_capture(self) -> None:
        text = self._capture.toPlainText().strip()
        if not text:
            self._set_capture_status("先写一件事。")
            return
        self._pending_mode = "tasks"
        self._pending_text = text
        self._set_busy(True)
        self._set_capture_status("正在识别要添加的任务…")
        catalog = [task for task in self._tasks if isinstance(task, dict) and not _task_completed(task)]
        self._start_interpret("tasks", text, catalog)

    def _on_note(self) -> None:
        text = self._capture.toPlainText().strip()
        if not text:
            self._set_capture_status("先写做了什么。")
            return
        catalog = [task for task in self._tasks if isinstance(task, dict) and not _task_completed(task)]
        if not catalog:
            self._set_capture_status("还没有可以记进度的任务。")
            return
        self._pending_mode = "progress"
        self._pending_text = text
        self._set_busy(True)
        self._set_capture_status("正在把进度对到已有任务…")
        self._start_interpret("progress", text, catalog)

    def _start_interpret(self, mode: str, text: str, tasks: List[Dict[str, Any]]) -> None:
        from app.apps.tasks.task_filing import InterpretThread
        from app.common.workers import run_worker

        worker = InterpretThread(mode, text, tasks)
        worker.done.connect(self._on_interpreted)
        worker.failed.connect(self._on_interpret_failed)
        run_worker(self._workers, worker)

    def _on_interpret_failed(self, _message: str) -> None:
        self._set_busy(False)
        if self._pending_mode == "progress":
            self._apply_progress(self._pending_text, None)
        else:
            self._apply_tasks(self._pending_text, None)

    def _on_interpreted(self, payload: object) -> None:
        self._set_busy(False)
        if not isinstance(payload, dict):
            return
        text = str(payload.get("text") or self._pending_text or "")
        if payload.get("mode") == "progress":
            notes = payload.get("notes")
            self._apply_progress(text, notes if isinstance(notes, list) or notes is None else None)
            return
        items = payload.get("items")
        self._apply_tasks(text, items if isinstance(items, list) or items is None else None)

    def _apply_tasks(self, text: str, items: Optional[List[Dict[str, Any]]]) -> None:
        from app.apps.tasks.day_board_bridge import day_board

        board = day_board()
        offline = items is None
        rewritten: List[str] = []
        asked = 0
        creates = items or []
        if not offline:
            creates = []
            open_tasks = [task for task in (self._data.get("tasks") or []) if isinstance(task, dict) and not _task_completed(task)]
            titles = {str(task.get("id") or ""): str(task.get("title") or "") for task in open_tasks}
            for item in items or []:
                if not isinstance(item, dict) or str(item.get("action") or "") != "rewrite":
                    creates.append(item)
                    continue
                changed, did_ask = self._rewrite_or_ask(board, item, titles)
                if changed:
                    rewritten.append(changed)
                if did_ask:
                    asked += 1
        if offline:
            result = board.capture_inbox(self._data, text)
        else:
            result = board.capture_items(self._data, creates)
        if not result.get("count") and not rewritten and not asked:
            self._set_capture_status("没有认出要添加的内容。")
            return
        polished = any(
            isinstance(item, dict)
            and str(item.get("raw") or "").strip()
            and str(item.get("raw") or "").strip() != str(item.get("title") or "").strip()
            for item in (items or [])
        )
        self._capture.clear()
        self._list_filter = "today"
        self._save()
        self.reload_tasks()
        bits = []
        merged = [row for row in (result.get("actions") or []) if isinstance(row, dict) and row.get("action") == "merge"]
        if rewritten:
            bits.append("已改写：" + "、".join(rewritten))
        if merged:
            bits.append("延期里对得上的已并进今天，原来那条已去掉。")
        if result.get("count"):
            lead = "模型暂时没连上，按原句添加了。" if offline else "已添加。"
            if polished:
                lead += "简写已补全。"
            bits.append(lead + "正在看它属于哪一条。")
        if asked:
            bits.append("有拿不准是不是同一件事的，先选一下。")
        self._set_capture_status("".join(bits) or "已更新。")
        if result.get("count"):
            self._start_maintain()

    def _rewrite_or_ask(self, board: Any, item: Dict[str, Any], titles: Dict[str, str]) -> tuple:
        new_title = str(item.get("title") or "").strip()
        reason = str(item.get("reason") or item.get("raw") or "").strip()
        task_id = str(item.get("task_id") or "")
        if task_id in titles and new_title:
            result = board.rewrite_task(self._data, task_id, new_title, reason)
            if result.get("ok") and result.get("action") == "rewrite":
                return f"「{result.get('previous')}」→「{result.get('title')}」", False
            if result.get("action") == "same":
                return "", False
        options = [
            {"task_id": option_id, "title": titles.get(option_id) or option_id}
            for option_id in (item.get("options") or [])
            if str(option_id) in titles
        ]
        if not options and titles:
            hint = board.filing_hint(
                new_title,
                [{"id": key, "title": value, "is_completed": False} for key, value in titles.items()],
            )
            options = [row for row in (hint.get("options") or []) if isinstance(row, dict)]
        if not options or not new_title:
            return "", False
        question = board.queue_question(
            self._data,
            kind="rewrite",
            question=f"「{new_title}」是要改写哪一条？",
            options=options,
            note_id=f"rewrite_{datetime.now().strftime('%H%M%S%f')}",
            note=reason,
            title=new_title,
        )
        if isinstance(question, dict):
            question["work"] = bool(item.get("work"))
        return "", True

    def _apply_progress(self, text: str, notes: Optional[List[Dict[str, Any]]]) -> None:
        from app.apps.tasks.day_board_bridge import day_board

        board = day_board()
        if notes is None:
            result = board.stage_note(self._data, text)
            if not result.get("ok"):
                self._set_capture_status(str(result.get("error") or "没记下"))
                return
            self._capture.clear()
            self._save()
            self._set_capture_status("模型暂时没连上，正在对这句进度。")
            self._start_maintain()
            return
        usable = [
            note for note in notes
            if isinstance(note, dict) and str(note.get("text") or "").strip() and board.parse_capture_lines(str(note.get("text") or ""))
        ]
        if not usable:
            self._set_capture_status("没有认出要记的进度。")
            return
        tasks = self._data.get("tasks") if isinstance(self._data.get("tasks"), list) else []
        open_ids = {str(task.get("id") or "") for task in tasks if isinstance(task, dict) and not _task_completed(task)}
        titles = {str(task.get("id") or ""): str(task.get("title") or "") for task in tasks if isinstance(task, dict)}
        logged = asked = 0
        rewritten: List[str] = []
        for index, note in enumerate(usable):
            body = str(note.get("text") or "").strip()
            if str(note.get("action") or "") == "rewrite":
                changed, did_ask = self._rewrite_or_ask(
                    board,
                    {
                        "title": str(note.get("title") or body),
                        "reason": body,
                        "raw": body,
                        "task_id": str(note.get("task_id") or ""),
                        "options": note.get("options") or [],
                    },
                    {key: titles[key] for key in open_ids if key in titles},
                )
                if changed:
                    rewritten.append(changed)
                if did_ask:
                    asked += 1
                continue
            task_id = str(note.get("task_id") or "")
            if task_id in open_ids and board.append_task_note(self._data, task_id, body).get("ok"):
                logged += 1
                continue
            options = [
                {"task_id": option_id, "title": titles.get(option_id) or option_id}
                for option_id in (note.get("options") or [])
                if str(option_id) in open_ids
            ]
            if not options:
                hint = board.filing_hint(body, tasks)
                if hint.get("action") == "attach" and str(hint.get("parent_id") or "") in open_ids:
                    if board.append_task_note(self._data, str(hint.get("parent_id") or ""), body).get("ok"):
                        logged += 1
                        continue
                options = [row for row in (hint.get("options") or []) if isinstance(row, dict)]
            if not options:
                continue
            board.queue_question(
                self._data,
                kind="note",
                question=f"「{body}」记在哪一条？",
                options=options,
                note_id=f"note_match_{index}_{datetime.now().strftime('%H%M%S%f')}",
                note=body,
                title=body,
            )
            asked += 1
        if not logged and not asked and not rewritten:
            self._set_capture_status("还没有可以记进度的任务。" if not open_ids else "没对上已有任务。")
            return
        self._capture.clear()
        self._save()
        self.reload_tasks()
        bits = []
        if rewritten:
            bits.append("已改写：" + "、".join(rewritten))
        if logged:
            bits.append(f"记下了 {logged} 笔进度")
        if asked:
            bits.append("有拿不准的，先选一下")
        self._set_capture_status("，".join(bits))

    def _start_maintain(self) -> None:
        from app.apps.tasks.task_filing import MaintainThread
        from app.common.workers import run_worker

        self._set_busy(True)
        worker = MaintainThread(self._storage, self._task_backend)
        worker.done.connect(self._on_maintained)
        worker.failed.connect(self._on_maintain_failed)
        run_worker(self._workers, worker)

    def _on_maintain_failed(self, message: str) -> None:
        self._set_busy(False)
        self._set_capture_status(message or "归类没有完成，这条先单独放着。")

    def _on_maintained(self, result: object) -> None:
        self._set_busy(False)
        self.reload_tasks()
        if not isinstance(result, dict):
            self._set_capture_status("已更新。")
            return
        if result.get("unplaced"):
            self._set_capture_status("还没有可以记进度的任务。")
            return
        bits = []
        if result.get("attached"):
            bits.append(f"归入了 {result.get('attached')} 条")
        if result.get("asked"):
            bits.append("有拿不准的，先选一下")
        if result.get("logged"):
            bits.append(f"记下了 {result.get('logged')} 笔进度")
        self._set_capture_status("，".join(bits) or "先单独放着。")

    def _on_new_task(self) -> None:
        tid = f"task_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
        task = {
            "id": tid,
            "kind": "normal",
            "title": "新任务",
            "importance": "一般",
            "progress": 0,
            "is_completed": False,
            "start_date": _today().isoformat(),
            "end_date": _today().isoformat(),
            "todo_span": "today",
            "inbox": True,
            "needs_filing": False,
            "content": "",
            "notes": "",
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }
        self._tasks.append(task)
        self._save()
        self._refresh_filter_counts()
        self._rebuild_list()
        self._open_task_detail(task)

    def _build_detail_page(self, task: Dict[str, Any]) -> QWidget:
        tid = str(task.get("id", ""))
        ensure_subtasks(task)
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(12, 8, 12, 12)
        outer.setSpacing(10)

        top = QHBoxLayout()
        title = QLineEdit(str(task.get("title", "") or ""))
        title.setFont(font(FONT_XL, bold=True))
        title.setStyleSheet(
            f"font-size:{FONT_XL}px; font-weight:700; color:{DS_TEXT}; background:transparent; "
            f"border:none; border-bottom:1px solid {DS_BORDER}; padding:2px 0 6px 0;"
        )
        top.addWidget(title, 1)
        btn_pop = QPushButton("小窗")
        btn_pop.setFixedHeight(32)
        btn_pop.clicked.connect(lambda: self._popout_task(task))
        btn_pop.setStyleSheet(
            f"QPushButton {{ background:transparent; color:{DS_PRIMARY}; border:1px solid {DS_BORDER}; "
            f"border-radius:8px; padding:4px 12px; font-size:{FONT_SM}px; }}"
        )
        btn_close = QPushButton("×")
        btn_close.setFixedSize(32, 32)
        btn_close.clicked.connect(lambda: self._close_task_tab(tid))
        btn_close.setStyleSheet(
            f"QPushButton {{ background:transparent; color:{DS_MUTED}; border:none; font-size:{FONT_LG}px; }}"
        )
        top.addWidget(btn_pop)
        top.addWidget(btn_close)
        outer.addLayout(top)

        im = str(task.get("importance") or "一般")
        _, pl = _PRIORITY_COLORS.get(im, (DS_MUTED, im))
        meta = QLabel(f"{pl}  ·  {_date_label(task)}  ·  {int(task.get('progress') or 0)}%")
        meta.setStyleSheet(label_css(FONT_SM, DS_MUTED))
        outer.addWidget(meta)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("border:none; background:transparent;")
        inner = QWidget()
        inner.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        prog: Optional[QSlider] = None
        prog_val: Optional[QLabel] = None
        if task.get("kind") != "daily":
            prog = QSlider(Qt.Horizontal)
            prog.setRange(0, 100)
            prog.setValue(int(task.get("progress") or 0))
            prog.setStyleSheet(
                f"QSlider::groove:horizontal {{ height:6px; background:{DS_INPUT}; border-radius:3px; }}"
                f"QSlider::handle:horizontal {{ width:12px; margin:-4px 0; background:{DS_PRIMARY}; border-radius:6px; }}"
            )
            prog_val = QLabel(f"{prog.value()}%")
            prog_val.setStyleSheet(label_css(FONT_SM, DS_MUTED))
            prog.valueChanged.connect(lambda v, lbl=prog_val: lbl.setText(f"{v}%"))
            pr = QHBoxLayout()
            pr_lbl = QLabel("进度")
            pr_lbl.setStyleSheet(label_css(FONT_SM, DS_TEXT, weight=600))
            pr.addWidget(pr_lbl, 0)
            pr.addWidget(prog, 1)
            pr.addWidget(prog_val, 0)
            lay.addLayout(pr)
        else:
            wk = QLabel(f"本周 {int(task.get('weekly_done') or 0)}/{int(task.get('weekly_target') or 1)} 次")
            wk.setStyleSheet(label_css(FONT_MD, DS_TEXT, weight=600))
            lay.addWidget(wk)

        sub_head = QHBoxLayout()
        sub_lbl = QLabel("子任务")
        sub_lbl.setStyleSheet(label_css(FONT_LG, DS_TEXT, weight=700))
        sub_head.addWidget(sub_lbl, 0)
        sub_head.addStretch(1)
        btn_add_sub = QPushButton("+ 添加")
        btn_add_sub.setCursor(Qt.PointingHandCursor)
        btn_add_sub.setStyleSheet(
            f"QPushButton {{ background:transparent; color:{DS_PRIMARY}; border:1px solid {DS_BORDER}; "
            f"border-radius:6px; padding:2px 10px; font-size:{FONT_SM}px; }}"
            f"QPushButton:hover {{ background:{DS_INPUT}; }}"
        )
        btn_add_sub.clicked.connect(lambda: self._on_add_subtask(task, tid))
        sub_head.addWidget(btn_add_sub, 0)
        pct_lbl = QLabel("0%")
        pct_lbl.setStyleSheet(label_css(FONT_SM, DS_PRIMARY, weight=700))
        sub_head.addWidget(pct_lbl, 0)
        lay.addLayout(sub_head)

        sub_prog = QProgressBar()
        sub_prog.setRange(0, 100)
        sub_prog.setTextVisible(False)
        sub_prog.setFixedHeight(6)
        sub_prog.setStyleSheet(
            f"QProgressBar {{ background:{DS_INPUT}; border:none; border-radius:3px; }}"
            f"QProgressBar::chunk {{ background:{DS_PRIMARY}; border-radius:3px; }}"
        )
        lay.addWidget(sub_prog)

        ensure_subtasks(task)
        subs = subtasks_display_order(task)
        if subs:
            cat_key = _todo_category_key(task)
            cat_color = _CATEGORY_COLORS.get(cat_key, DS_MUTED)
            im = str(task.get("importance") or task.get("urgency") or "一般")
            for s in subs:
                row = QFrame()
                row.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                row.setStyleSheet(
                    f"QFrame {{ background:{DS_INPUT}; border:1px solid {DS_BORDER}; border-radius:8px; }}"
                )
                rl = QHBoxLayout(row)
                rl.setContentsMargins(10, 8, 10, 8)
                rl.setSpacing(8)
                ck = QCheckBox()
                ck.setChecked(str(s.get("status")) == STATUS_COMPLETED)
                ck.toggled.connect(
                    lambda checked, sub=s: self._toggle_side_subtask(task, sub, checked, sub_prog, pct_lbl, prog)
                )
                rl.addWidget(ck, 0)
                dot = QLabel("●")
                dot.setStyleSheet(f"color:{_DOT_COLORS.get(im, '#64748B')}; font-size:{FONT_SM}px;")
                rl.addWidget(dot, 0)
                cat_tag = QLabel(_CATEGORY_BADGE_LABEL.get(cat_key, cat_key))
                cat_tag.setStyleSheet(
                    f"font-size:{FONT_SM}px; font-weight:600; color:{cat_color}; background:{DS_INPUT}; "
                    f"border:1px solid {DS_BORDER}; border-left:3px solid {cat_color}; "
                    f"border-radius:4px; padding:2px 8px;"
                )
                rl.addWidget(cat_tag, 0)
                name = QLabel(str(s.get("title", "")))
                name.setStyleSheet(label_css(FONT_SM, DS_TEXT, weight=600))
                name.setWordWrap(True)
                rl.addWidget(name, 1)
                st = QLabel(STATUS_LABELS.get(str(s.get("status")), ""))
                st.setStyleSheet(label_css(FONT_SM, DS_MUTED))
                rl.addWidget(st, 0)
                lay.addWidget(row)
        else:
            empty_sub = QLabel("暂无子任务")
            empty_sub.setStyleSheet(label_css(FONT_SM, DS_MUTED))
            lay.addWidget(empty_sub)

        desc_lbl = QLabel("描述")
        desc_lbl.setStyleSheet(label_css(FONT_MD, DS_TEXT, weight=600))
        lay.addWidget(desc_lbl)
        desc = QPlainTextEdit()
        desc.setPlainText(html_to_plain_text(str(task.get("content", "") or "")))
        desc.setMinimumHeight(96)
        desc.setMaximumHeight(140)
        desc.setFont(font(FONT_MD))
        desc.setStyleSheet(input_css(FONT_MD, DS_TEXT, DS_INPUT, DS_BORDER, padding="8px 10px"))
        lay.addWidget(desc)

        notes_lbl = QLabel("备注")
        notes_lbl.setStyleSheet(label_css(FONT_MD, DS_TEXT, weight=600))
        lay.addWidget(notes_lbl)
        notes = QPlainTextEdit(str(task.get("notes", "") or ""))
        notes.setMinimumHeight(72)
        notes.setMaximumHeight(120)
        notes.setFont(font(FONT_MD))
        notes.setStyleSheet(input_css(FONT_MD, DS_TEXT, DS_INPUT, DS_BORDER, padding="8px 10px"))
        lay.addWidget(notes)

        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)

        def _refresh_sub_progress() -> None:
            pct = progress_from_subtasks(task.get("subtasks") or [])
            if not task.get("subtasks"):
                pct = int(task.get("progress") or 0)
            sub_prog.setValue(pct)
            pct_lbl.setText(f"{pct}%")
            if prog is not None:
                prog.blockSignals(True)
                prog.setValue(pct)
                prog.blockSignals(False)
                if prog_val is not None:
                    prog_val.setText(f"{pct}%")

        _refresh_sub_progress()

        bar = QHBoxLayout()
        btn_save = QPushButton("保存")
        btn_save.setStyleSheet(
            f"QPushButton {{ background:{DS_PRIMARY}; color:#fff; border:none; border-radius:8px; "
            f"padding:8px 20px; font-size:{FONT_MD}px; font-weight:600; }}"
        )

        def _save_detail() -> None:
            sync_parent_progress(task)
            task["title"] = title.text().strip() or "未命名"
            task["content"] = desc.toPlainText()
            task["notes"] = notes.toPlainText()
            if prog is not None:
                task["progress"] = prog.value()
                task["is_completed"] = prog.value() >= 100
            task["updated_at"] = datetime.now().isoformat(timespec="seconds")
            if tid in self._tab_buttons:
                self._tab_buttons[tid].setText(task["title"][:18])
            self._save()
            self._refresh_filter_counts()
            _refresh_sub_progress()
            QMessageBox.information(self, "任务", "已保存。")

        btn_save.clicked.connect(_save_detail)
        bar.addStretch(1)
        bar.addWidget(btn_save)
        outer.addLayout(bar)
        return page

    def _on_add_subtask(self, task: Dict[str, Any], tid: str) -> None:
        title, ok = QInputDialog.getText(self, "添加子任务", "子任务标题：", text="新子任务")
        if not ok:
            return
        add_subtask(task, title=(title or "新子任务").strip() or "新子任务")
        sync_parent_progress(task)
        self._save()
        self._refresh_filter_counts()
        self._refresh_task_detail(tid)

    def _refresh_task_detail(self, tid: str) -> None:
        task = self._find_task(tid)
        page = self._detail_pages.get(tid)
        if task is None or page is None:
            return
        idx = self._stack.indexOf(page)
        was_current = self._stack.currentWidget() is page
        self._stack.removeWidget(page)
        page.deleteLater()
        new_page = self._build_detail_page(task)
        self._detail_pages[tid] = new_page
        self._stack.insertWidget(max(1, idx), new_page)
        if was_current:
            self._switch_to_task(tid)
        title = str(task.get("title", "任务"))
        btn = self._tab_buttons.get(tid)
        if btn is not None:
            btn.setText(title[:18] + ("…" if len(title) > 18 else ""))

    def _toggle_side_subtask(
        self,
        task: Dict[str, Any],
        sub: Dict[str, Any],
        checked: bool,
        sub_prog: QProgressBar,
        pct_lbl: QLabel,
        prog: Optional[QSlider],
    ) -> None:
        sub["status"] = STATUS_COMPLETED if checked else STATUS_NOT_STARTED
        sync_parent_progress(task)
        pct = progress_from_subtasks(task.get("subtasks") or [])
        sub_prog.setValue(pct)
        pct_lbl.setText(f"{pct}%")
        if prog is not None:
            prog.blockSignals(True)
            prog.setValue(pct)
            prog.blockSignals(False)
        self._save()
