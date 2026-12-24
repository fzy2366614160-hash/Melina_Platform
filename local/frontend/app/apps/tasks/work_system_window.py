"""工作系统 — 独立 PySide 桌面端（按设计图重构，仅管理 kind=company 任务）。"""

from __future__ import annotations

import threading
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional

from PySide2.QtCore import QSettings, Qt, QThread, Signal
from PySide2.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.tasks.task_detail_view import TaskDetailView
from app.apps.tasks.task_management_window import (
    _DailyReportSceneThread,
    _YunxiaoFillThread,
    _report_tab_key,
)
from app.common.time_utils import now_iso
from app.apps.tasks.work_system_helpers import (
    PERIOD_LABELS,
    collect_projects,
    company_tasks,
    deadline_text,
    filter_by_project,
    filter_by_status,
    new_task_id,
    overdue_tasks,
    rollover_today_tasks,
    sort_tasks,
    stats_summary,
    task_is_overdue,
    task_status,
    today,
    today_tasks,
    work_completed,
)
from app.apps.tasks.work_system_task_host import WorkSystemTaskHostMixin
from app.apps.tasks.work_system_theme import (
    PROJECT_COLORS,
    DS_BORDER,
    DS_CARD,
    DS_INPUT,
    DS_DANGER,
    DS_MUTED,
    DS_PRIMARY,
    DS_PURPLE,
    DS_SUCCESS,
    DS_TEXT,
    ws_btn_ghost,
    ws_btn_primary,
    ws_btn_secondary,
    ws_card_qss,
    ws_filter_tab,
    ws_global_qss,
    ws_stat_card_qss,
    ws_tag_qss,
    ws_task_row_qss,
)

from app.common.typography import (
    FONT_BODY,
    FONT_EMPH,
    FONT_H2,
    FONT_H3,
    FONT_PAGE,
    FONT_XS,
)
from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H3, FONT_PAGE, FONT_XS, font, input_css
from app.apps.tasks.yunxiao_automation import automation_ready, resolve_credentials
from app.apps.tasks.yunxiao_report_helpers import section_fill_payload
from app.common.storage import JsonStorage
from app.common.task_backend_client import TaskBackendClient
from app.common.tasks_store import save_tasks_data
from app.common.work_api_client import WorkApiClient

_WORK_API = WorkApiClient()


def _parse_task_via_backend(text: str, project_hint: str = "") -> Dict[str, Any]:
    return _WORK_API.parse_task(text, project_hint)


def _query_work_summary(question: str, range_days: int = 90) -> str:
    try:
        return _WORK_API.query_work_summary(question, range_days)
    except Exception as e:
        return f"查询失败：{e}"


def _query_periodic_report(period: str, user_hint: str = "", range_days: int = 0) -> str:
    try:
        return _WORK_API.query_periodic_report(period, user_hint, range_days)
    except Exception as e:
        return f"生成失败：{e}"


class _ClickFrame(QFrame):
    clicked = Signal()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class _PeriodicReportThread(QThread):
    finished_ok = Signal(str)
    finished_err = Signal(str)

    def __init__(self, period: str, hint: str, range_days: int) -> None:
        super().__init__()
        self._period = period
        self._hint = hint
        self._range_days = range_days

    def run(self) -> None:
        try:
            ans = _query_periodic_report(self._period, self._hint, self._range_days)
            self.finished_ok.emit(ans)
        except Exception as e:
            self.finished_err.emit(str(e))


class _WorkSummaryThread(QThread):
    finished_ok = Signal(str)
    finished_err = Signal(str)

    def __init__(self, question: str, range_days: int) -> None:
        super().__init__()
        self._question = question
        self._range_days = range_days

    def run(self) -> None:
        try:
            ans = _query_work_summary(self._question, self._range_days)
            self.finished_ok.emit(ans)
        except Exception as e:
            self.finished_err.emit(str(e))


class WorkSystemWindow(QWidget, WorkSystemTaskHostMixin):
    """工作系统主窗口。"""

    def __init__(
        self,
        tasks_data: Dict[str, Any],
        storage: JsonStorage,
        parent=None,
        embedded: bool = True,
        task_backend: Optional[TaskBackendClient] = None,
    ) -> None:
        super().__init__(parent)
        self._data = tasks_data
        self._storage = storage
        self._task_backend = task_backend
        self._tasks: List[Dict[str, Any]] = self._data.setdefault("tasks", [])
        self._selected_project: Optional[str] = None
        self._status_filter = "all"
        self._detail_mode = False
        self._report_view_mode = False
        self._selected_task_id: Optional[str] = None
        self._detail_save_action = None
        self._detail_delete_action = None
        self._report_generating = False
        self._report_thread: Optional[_DailyReportSceneThread] = None
        self._yunxiao_thread: Optional[_YunxiaoFillThread] = None
        self._summary_thread: Optional[_WorkSummaryThread] = None
        self._assist_workers: list = []
        self._data.setdefault("progress_logs", [])
        self._data.setdefault("daily_reports", [])
        self._ensure_periodic_tasks()
        if rollover_today_tasks(self._tasks):
            self._save()
        self.setObjectName("workSystemRoot")
        self.setStyleSheet(ws_global_qss("workSystemRoot"))
        self._build_ui()
        self._refresh()

    def reload_tasks_data(self, data: Dict[str, Any]) -> None:
        if not isinstance(data, dict):
            return
        self._data = data
        self._tasks = self._data.setdefault("tasks", [])
        self._refresh()

    def _save(self) -> bool:
        ok, _src = save_tasks_data(self._storage, self._data, self._task_backend)
        return ok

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

    # —— UI 构建 ——

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(16)
        root.addWidget(self._build_top_bar())
        root.addWidget(self._build_stats_row())
        self._main_split = QSplitter(Qt.Horizontal)
        self._main_split.setHandleWidth(2)
        self._main_split.setChildrenCollapsible(False)
        left = self._build_left_sidebar()
        left.setMinimumWidth(200)
        left.setMaximumWidth(360)
        center = self._build_center()
        center.setMinimumWidth(320)
        right = self._build_right_sidebar()
        right.setMinimumWidth(200)
        right.setMaximumWidth(360)
        self._main_split.addWidget(left)
        self._main_split.addWidget(center)
        self._main_split.addWidget(right)
        from app.common.widgets.left_panel_guard import configure_protected_side_splitter

        configure_protected_side_splitter(self._main_split, fixed_indices=(0, 2), content_stretch=1)
        self._main_split.splitterMoved.connect(self._persist_ws_splitter)
        self._restore_ws_splitter()
        root.addWidget(self._main_split, 1)

    def _persist_ws_splitter(self, *_args) -> None:
        sizes = self._main_split.sizes()
        if not sizes or sum(sizes) <= 0:
            return
        QSettings("LLM", "tasks").setValue("work_system/splitter_sizes", sizes)

    def _restore_ws_splitter(self) -> None:
        raw = QSettings("LLM", "tasks").value("work_system/splitter_sizes")
        sizes = None
        if isinstance(raw, list) and len(raw) == 3:
            try:
                sizes = [max(160, int(x)) for x in raw]
            except (TypeError, ValueError):
                sizes = None
        self._main_split.setSizes(sizes or [240, 720, 260])

    def _build_top_bar(self) -> QWidget:
        bar = QWidget()
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        title = QLabel("工作系统")
        title.setStyleSheet(f"font-size:{FONT_H3}px; font-weight:800; color:#FFFFFF;")
        lay.addWidget(title)
        search = QLineEdit()
        search.setPlaceholderText("搜索项目、任务、文档…")
        search.setMinimumWidth(280)
        search.textChanged.connect(self._on_search)
        self._search_edit = search
        lay.addWidget(search, 1)
        for text, slot, primary in [
            ("生成日报", self._generate_daily_report, True),
            ("填写日报", self._open_report_list, False),
            ("登录公司网站填工时", self._start_yunxiao_direct, False),
        ]:
            btn = QPushButton(text)
            btn.setStyleSheet(ws_btn_primary() if primary else ws_btn_secondary())
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(slot)
            lay.addWidget(btn)
        user = QLabel("开发小助手 ▾")
        user.setStyleSheet(f"color:{DS_MUTED}; font-size:{FONT_XS}px; padding:0 8px;")
        lay.addWidget(user)
        return bar

    def _build_stats_row(self) -> QWidget:
        row = QWidget()
        grid = QHBoxLayout(row)
        grid.setSpacing(12)
        self._stat_labels: Dict[str, QLabel] = {}
        self._stat_sub_labels: Dict[str, QLabel] = {}
        cards = [
            ("today", "今日任务", DS_PRIMARY),
            ("overdue", "延期任务", DS_DANGER),
            ("week", "本周任务", DS_PRIMARY),
            ("month", "本月任务", DS_PURPLE),
            ("projects", "全部项目", DS_MUTED),
        ]
        for key, title, accent in cards:
            card = QFrame()
            card.setStyleSheet(ws_stat_card_qss(accent))
            card.setMinimumHeight(88)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(16, 12, 16, 12)
            tlab = QLabel(title)
            tlab.setStyleSheet(f"font-size:{FONT_XS}px; color:{DS_MUTED};")
            vlab = QLabel("0")
            vlab.setStyleSheet(f"font-size:{FONT_PAGE}px; font-weight:800; color:#FFFFFF;")
            sub = QLabel("")
            sub.setStyleSheet(f"font-size:{FONT_XS}px; color:{DS_MUTED};")
            cl.addWidget(tlab)
            cl.addWidget(vlab)
            cl.addWidget(sub)
            self._stat_labels[key] = vlab
            self._stat_sub_labels[key] = sub
            grid.addWidget(card, 1)
        return row

    def _build_left_sidebar(self) -> QWidget:
        wrap = QFrame()
        wrap.setFixedWidth(300)
        wrap.setStyleSheet(ws_card_qss())
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(12, 12, 12, 12)
        tabs = QTabWidget()
        proj_page = QWidget()
        pl = QVBoxLayout(proj_page)
        pl.setContentsMargins(4, 8, 4, 4)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        self._project_list_lay = QVBoxLayout(inner)
        self._project_list_lay.setAlignment(Qt.AlignTop)
        scroll.setWidget(inner)
        pl.addWidget(scroll, 1)
        btn_all = QPushButton("全部项目")
        btn_all.setStyleSheet(ws_btn_ghost())
        btn_all.clicked.connect(lambda: self._select_project(None))
        pl.addWidget(btn_all)
        btn_add = QPushButton("+ 新增项目")
        btn_add.setStyleSheet(ws_btn_primary())
        btn_add.clicked.connect(self._on_add_project)
        pl.addWidget(btn_add)
        tabs.addTab(proj_page, "项目总览")
        periodic_page = QWidget()
        ppl = QVBoxLayout(periodic_page)
        ppl.setContentsMargins(4, 8, 4, 4)
        pscroll = QScrollArea()
        pscroll.setWidgetResizable(True)
        pscroll.setFrameShape(QFrame.NoFrame)
        pinner = QWidget()
        self._periodic_list_lay = QVBoxLayout(pinner)
        self._periodic_list_lay.setAlignment(Qt.AlignTop)
        pscroll.setWidget(pinner)
        ppl.addWidget(pscroll, 1)
        btn_add_p = QPushButton("+ 新增周期任务")
        btn_add_p.setStyleSheet(ws_btn_primary())
        btn_add_p.clicked.connect(self._on_add_periodic)
        ppl.addWidget(btn_add_p)
        tabs.addTab(periodic_page, "周期任务")
        lay.addWidget(tabs, 1)
        return wrap

    def _build_center(self) -> QWidget:
        wrap = QFrame()
        wrap.setStyleSheet(ws_card_qss())
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(16, 16, 16, 16)
        self._center_stack = QStackedWidget()
        list_page = QWidget()
        ll = QVBoxLayout(list_page)
        ll.setSpacing(12)
        header = QHBoxLayout()
        self._center_title = QLabel("任务列表（全部项目）")
        self._center_title.setStyleSheet(f"font-size:{FONT_BODY}px; font-weight:800;")
        header.addWidget(self._center_title, 1)
        btn_new = QPushButton("+ 新建任务")
        btn_new.setStyleSheet(ws_btn_primary())
        btn_new.clicked.connect(self._on_new_task)
        header.addWidget(btn_new)
        ll.addLayout(header)
        filter_row = QHBoxLayout()
        self._filter_btns: Dict[str, QPushButton] = {}
        for key, label in [("all", "全部"), ("pending", "待办"), ("progress", "进行中"), ("done", "已完成"), ("overdue", "延期")]:
            btn = QPushButton(label)
            btn.setStyleSheet(ws_filter_tab(key == "all"))
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self._set_status_filter(k))
            self._filter_btns[key] = btn
            filter_row.addWidget(btn)
        filter_row.addStretch(1)
        sort = QComboBox()
        sort.addItems(["按优先级", "按截止日期", "按创建时间"])
        sort.setFixedWidth(120)
        filter_row.addWidget(sort)
        ll.addLayout(filter_row)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        self._task_list_lay = QVBoxLayout(inner)
        self._task_list_lay.setAlignment(Qt.AlignTop)
        self._task_list_lay.setSpacing(8)
        scroll.setWidget(inner)
        ll.addWidget(scroll, 1)
        self._task_footer = QLabel("")
        self._task_footer.setStyleSheet(f"color:{DS_MUTED}; font-size:{FONT_XS}px;")
        ll.addWidget(self._task_footer)
        self._center_stack.addWidget(list_page)
        self._detail_host = QWidget()
        self._detail_host_lay = QVBoxLayout(self._detail_host)
        self._detail_host_lay.setContentsMargins(0, 0, 0, 0)
        self._center_stack.addWidget(self._detail_host)
        self._report_host = QWidget()
        self._report_host_lay = QVBoxLayout(self._report_host)
        self._report_host_lay.setContentsMargins(0, 0, 0, 0)
        self._center_stack.addWidget(self._report_host)
        lay.addWidget(self._center_stack, 1)
        return wrap

    def _build_right_sidebar(self) -> QWidget:
        wrap = QFrame()
        wrap.setFixedWidth(320)
        wrap.setStyleSheet(ws_card_qss())
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(12)
        lay.addWidget(self._build_side_section("today", "今日任务", DS_PRIMARY))
        lay.addWidget(self._build_side_section("overdue", "延期任务", DS_DANGER))
        lay.addWidget(self._build_recorder())
        lay.addWidget(self._build_quick_actions())
        return wrap

    def _build_side_section(self, key: str, title: str, accent: str) -> QWidget:
        sec = QFrame()
        sec.setStyleSheet(f"background:{DS_CARD}; border:1px solid {DS_BORDER}; border-radius:8px;")
        vl = QVBoxLayout(sec)
        vl.setContentsMargins(10, 10, 10, 10)
        head = QHBoxLayout()
        head.addWidget(QLabel(f"● {title}"))
        self._side_count_labels = getattr(self, "_side_count_labels", {})
        cnt = QLabel("0 个任务")
        cnt.setStyleSheet(f"color:{accent}; font-size:{FONT_XS}px; font-weight:700;")
        self._side_count_labels[key] = cnt
        head.addWidget(cnt)
        head.addStretch(1)
        btn_all = QPushButton("查看全部")
        btn_all.setStyleSheet(ws_btn_ghost())
        if key == "today":
            btn_all.clicked.connect(lambda: self._set_status_filter("all"))
        else:
            btn_all.clicked.connect(lambda: self._set_status_filter("overdue"))
        head.addWidget(btn_all)
        vl.addLayout(head)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMaximumHeight(140)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setAlignment(Qt.AlignTop)
        lay.setSpacing(4)
        scroll.setWidget(inner)
        setattr(self, f"_{key}_side_lay", lay)
        vl.addWidget(scroll)
        return sec

    def _build_recorder(self) -> QWidget:
        box = QFrame()
        box.setStyleSheet(f"background:{DS_CARD}; border:1px solid {DS_BORDER}; border-radius:8px;")
        vl = QVBoxLayout(box)
        vl.setContentsMargins(10, 10, 10, 10)
        vl.addWidget(QLabel("任务记录区（AI 智能解析）"))
        hint = QLabel("输入任务描述，AI 自动识别所属项目并创建任务。")
        hint.setStyleSheet(f"color:{DS_MUTED}; font-size:{FONT_XS}px;")
        hint.setWordWrap(True)
        vl.addWidget(hint)
        self._recorder = QPlainTextEdit()
        self._recorder.setPlaceholderText("例如：实时联网金属矿山页面增加「单位名称」查询条件")
        self._recorder.setMaximumHeight(80)
        vl.addWidget(self._recorder)
        row = QHBoxLayout()
        self._rec_project = QComboBox()
        self._rec_project.setEditable(True)
        self._rec_project.addItem("自动识别项目")
        vl.addLayout(row)
        row.addWidget(self._rec_project, 1)
        btn = QPushButton("确定添加任务")
        btn.setStyleSheet(ws_btn_primary())
        btn.clicked.connect(self._on_parse_add_task)
        row.addWidget(btn)
        return box

    def _build_quick_actions(self) -> QWidget:
        box = QFrame()
        box.setStyleSheet(f"background:{DS_CARD}; border:1px solid {DS_BORDER}; border-radius:8px;")
        vl = QVBoxLayout(box)
        vl.setContentsMargins(10, 10, 10, 10)
        vl.addWidget(QLabel("整理助手"))
        hint = QLabel("只看大任务和随手条。对不上就问你，不改台账。")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color:{DS_MUTED}; font-size:{FONT_XS}px;")
        vl.addWidget(hint)
        assist = QHBoxLayout()
        assist.setSpacing(8)
        self._assist_buttons = []
        from app.apps.tasks.work_assist import ASSISTANTS

        for scene_id, label in ASSISTANTS:
            btn = QPushButton(label)
            btn.setStyleSheet(ws_btn_secondary())
            btn.setMinimumHeight(44)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, sid=scene_id: self._run_assist(sid))
            self._assist_buttons.append(btn)
            assist.addWidget(btn, 1)
        vl.addLayout(assist)
        self._assist_result = QPlainTextEdit()
        self._assist_result.setReadOnly(True)
        self._assist_result.setPlaceholderText("点上面三个助手。结果出现在这里。")
        self._assist_result.setFont(font(FONT_BODY))
        self._assist_result.setMinimumHeight(96)
        self._assist_result.setMaximumHeight(160)
        self._assist_result.setStyleSheet(input_css(FONT_BODY, DS_TEXT, DS_INPUT, DS_BORDER))
        vl.addWidget(self._assist_result)
        vl.addWidget(QLabel("快捷操作"))
        grid = QGridLayout()
        actions = [
            ("新建任务", self._on_new_task),
            ("工作总结", self._open_work_summary),
            ("周报生成", lambda: self._open_periodic_summary("weekly")),
            ("月报生成", lambda: self._open_periodic_summary("monthly")),
        ]
        for i, (text, slot) in enumerate(actions):
            btn = QPushButton(text)
            btn.setStyleSheet(ws_btn_secondary())
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(slot)
            grid.addWidget(btn, i // 2, i % 2)
        vl.addLayout(grid)
        return box

    # —— 刷新 ——

    def _refresh(self) -> None:
        self._ensure_meta_lists()
        self._update_stats()
        self._rebuild_project_list()
        self._rebuild_periodic_list()
        self._rebuild_task_list()
        self._rebuild_side_panels()
        self._sync_rec_project_combo()
        if self._detail_mode and self._selected_task_id:
            self._center_stack.setCurrentIndex(1)
            self._render_detail()
        elif self._report_view_mode:
            self._center_stack.setCurrentIndex(2)
            self._render_report_view()
        else:
            self._center_stack.setCurrentIndex(0)

    def _update_stats(self) -> None:
        projects = [str(x) for x in (self._data.get("work_projects") or [])]
        s = stats_summary(self._tasks, projects)
        mapping = {
            "today": (str(s["today"]), "个待办"),
            "overdue": (str(s["overdue"]), "个未完成"),
            "week": (str(s["week_total"]), f"已完成 {s['week_done']} 个"),
            "month": (str(s["month_total"]), f"已完成 {s['month_done']} 个"),
            "projects": (str(s["projects"]), "进行中"),
        }
        for key, (val, sub) in mapping.items():
            lab = self._stat_labels.get(key)
            if lab:
                lab.setText(val)
            sub_lab = self._stat_sub_labels.get(key)
            if sub_lab:
                sub_lab.setText(sub)

    def _rebuild_project_list(self) -> None:
        while self._project_list_lay.count():
            item = self._project_list_lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        q = self._search_edit.text().strip().lower() if hasattr(self, "_search_edit") else ""
        for proj in collect_projects(self._data):
            name = proj["name"]
            if q and q not in name.lower():
                continue
            card = self._project_card(proj)
            self._project_list_lay.addWidget(card)
        self._project_list_lay.addStretch(1)

    def _project_card(self, proj: Dict[str, Any]) -> QWidget:
        card = _ClickFrame()
        color = PROJECT_COLORS[proj["color_idx"] % len(PROJECT_COLORS)]
        selected = self._selected_project == proj["name"]
        border = DS_PRIMARY if selected else DS_BORDER
        card.setStyleSheet(
            f"background:{DS_CARD}; border:1px solid {border}; border-radius:10px; "
            f"border-left:4px solid {color};"
        )
        card.setCursor(Qt.PointingHandCursor)
        card.clicked.connect(lambda n=proj["name"]: self._select_project(n))
        vl = QVBoxLayout(card)
        vl.setContentsMargins(12, 10, 12, 10)
        row = QHBoxLayout()
        icon = QLabel("▣")
        icon.setStyleSheet(f"color:{color}; font-size:{FONT_EMPH}px;")
        title = QLabel(proj["name"])
        title.setStyleSheet(f"font-size:{FONT_XS}px; font-weight:800;")
        row.addWidget(icon)
        row.addWidget(title, 1)
        vl.addLayout(row)
        desc = QLabel(f"待办 {proj['pending']} · 进行中 {proj['in_progress']} · 延期 {proj['overdue']}")
        desc.setStyleSheet(f"color:{DS_MUTED}; font-size:{FONT_XS}px;")
        vl.addWidget(desc)
        if proj["group"]:
            grp = QLabel(proj["group"])
            grp.setStyleSheet(f"color:{DS_MUTED}; font-size:{FONT_XS}px;")
            vl.addWidget(grp)
        tag = QLabel("进行中" if proj["pending"] else "已完成")
        tag.setStyleSheet(ws_tag_qss(DS_PRIMARY if proj["pending"] else DS_SUCCESS))
        tag.setFixedWidth(60)
        vl.addWidget(tag, 0, Qt.AlignLeft)
        return card

    def _rebuild_periodic_list(self) -> None:
        while self._periodic_list_lay.count():
            item = self._periodic_list_lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        for pt in self._data.get("periodic_tasks") or []:
            if not isinstance(pt, dict):
                continue
            period = PERIOD_LABELS.get(str(pt.get("period", "")), str(pt.get("period", "")))
            btn = QPushButton(f"{pt.get('title', '')}  ({period})")
            btn.setStyleSheet(
                f"text-align:left; padding:10px; background:#1E2633; color:{DS_TEXT}; "
                f"border:1px solid {DS_BORDER}; border-radius:8px;"
            )
            btn.clicked.connect(lambda _=False, p=pt: self._open_periodic_detail(p))
            self._periodic_list_lay.addWidget(btn)
        self._periodic_list_lay.addStretch(1)

    def _visible_tasks(self) -> List[Dict[str, Any]]:
        items = filter_by_project(self._tasks, self._selected_project)
        items = filter_by_status(items, self._status_filter)
        q = self._search_edit.text().strip().lower() if hasattr(self, "_search_edit") else ""
        if q:
            items = [
                t for t in items
                if q in str(t.get("title", "")).lower()
                or q in str(t.get("project_name", "")).lower()
                or q in str(t.get("content", "")).lower()
            ]
        return sort_tasks(items)

    def _rebuild_task_list(self) -> None:
        while self._task_list_lay.count():
            item = self._task_list_lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        tasks = self._visible_tasks()
        for t in tasks:
            self._task_list_lay.addWidget(self._build_task_row(t))
        self._task_list_lay.addStretch(1)
        n = len(tasks)
        self._task_footer.setText(f"显示 {min(n, n)} / {len(company_tasks(self._tasks))} 个任务")
        proj = self._selected_project or "全部项目"
        self._center_title.setText(f"任务列表（{proj}）")

    def _build_task_row(self, task: Dict[str, Any]) -> QWidget:
        overdue = task_is_overdue(task)
        row = QWidget()
        row.setObjectName("wsTaskRow")
        row.setStyleSheet(ws_task_row_qss(overdue))
        row.setFixedHeight(72)
        lay = QHBoxLayout(row)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(8)
        ck = QCheckBox()
        ck.setChecked(work_completed(task))
        ck.stateChanged.connect(lambda s, t=task: self._toggle_complete(t, s))
        lay.addWidget(ck)
        star = QLabel("★" if task.get("is_today") else "☆")
        star.setStyleSheet(f"color:{'#F59E0B' if task.get('is_today') else DS_MUTED}; font-size:{FONT_XS}px;")
        lay.addWidget(star)
        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        title = QLabel(str(task.get("title") or "未命名"))
        title.setStyleSheet(f"font-size:{FONT_XS}px; font-weight:700;")
        title.setCursor(Qt.PointingHandCursor)
        title.mousePressEvent = lambda e, t=task: self._enter_detail_mode(t)  # type: ignore
        title_col.addWidget(title)
        tags = QHBoxLayout()
        tags.setSpacing(4)
        pn = str(task.get("project_name") or "未分类")
        tags.addWidget(self._mini_tag(pn, "#475569"))
        tags.addWidget(self._mini_tag("后端开发", "#1e3a5f"))
        tags.addStretch(1)
        tw = QWidget()
        tw.setLayout(tags)
        title_col.addWidget(tw)
        lay.addLayout(title_col, 1)
        st_text, st_color = task_status(task)
        st = QLabel(st_text)
        st.setStyleSheet(ws_tag_qss(st_color))
        st.setFixedWidth(64)
        lay.addWidget(st)
        dl = QLabel(deadline_text(task))
        dl.setStyleSheet(f"color:{DS_DANGER if overdue else DS_MUTED}; font-size:{FONT_XS}px;")
        dl.setFixedWidth(80)
        lay.addWidget(dl)
        if not work_completed(task):
            btn = QPushButton("取消今日" if task.get("is_today") else "设为今日")
            btn.setStyleSheet(ws_btn_ghost())
            btn.clicked.connect(lambda _=False, t=task: self._toggle_today_task(t))
            lay.addWidget(btn)
        menu = QPushButton("⋯")
        menu.setFixedWidth(28)
        menu.setStyleSheet(ws_btn_ghost())
        menu.clicked.connect(lambda _=False, t=task: self._task_context_menu(t, menu))
        lay.addWidget(menu)
        return row

    def _mini_tag(self, text: str, bg: str) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet(ws_tag_qss(bg))
        return lab

    def _rebuild_side_panels(self) -> None:
        today_items = today_tasks(self._tasks)
        od_items = overdue_tasks(self._tasks)
        self._side_count_labels["today"].setText(f"{len(today_items)} 个任务")
        self._side_count_labels["overdue"].setText(f"{len(od_items)} 个任务")
        self._fill_side_list(self._today_side_lay, today_items[:5])
        self._fill_side_list(self._overdue_side_lay, od_items[:5])

    def _fill_side_list(self, lay: QVBoxLayout, tasks: List[Dict[str, Any]]) -> None:
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        if not tasks:
            lay.addWidget(QLabel("暂无任务"))
            return
        for t in tasks:
            row = QHBoxLayout()
            ck = QCheckBox()
            ck.setChecked(work_completed(t))
            row.addWidget(ck)
            title = QLabel(str(t.get("title", ""))[:20])
            title.setStyleSheet(f"font-size:{FONT_XS}px;")
            title.setCursor(Qt.PointingHandCursor)
            title.mousePressEvent = lambda e, task=t: self._enter_detail_mode(task)  # type: ignore
            row.addWidget(title, 1)
            tag = QLabel(str(t.get("project_name", ""))[:6])
            tag.setStyleSheet(ws_tag_qss("#475569"))
            row.addWidget(tag)
            w = QWidget()
            w.setLayout(row)
            lay.addWidget(w)

    def _sync_rec_project_combo(self) -> None:
        cur = self._rec_project.currentText()
        self._rec_project.clear()
        self._rec_project.addItem("自动识别项目")
        for pn in self._data.get("work_projects") or []:
            if str(pn).strip():
                self._rec_project.addItem(str(pn))
        ix = self._rec_project.findText(cur)
        if ix >= 0:
            self._rec_project.setCurrentIndex(ix)

    def _render_detail(self) -> None:
        while self._detail_host_lay.count():
            item = self._detail_host_lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        task = next((t for t in self._tasks if t.get("id") == self._selected_task_id), None)
        if not task:
            self._exit_detail_mode()
            return
        view = TaskDetailView(task, self)
        view.wire_save_action()
        self._detail_host_lay.addWidget(view)

    def _render_report_view(self) -> None:
        while self._report_host_lay.count():
            item = self._report_host_lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        head = QHBoxLayout()
        btn_back = QPushButton("← 返回任务")
        btn_back.clicked.connect(lambda: setattr(self, "_report_view_mode", False) or self._refresh())
        head.addWidget(btn_back)
        head.addStretch(1)
        hw = QWidget()
        hw.setLayout(head)
        self._report_host_lay.addWidget(hw)
        reports = self._data.get("daily_reports") or []
        items = [r for r in reports if isinstance(r, dict) and _report_tab_key(r) == "work"]
        items.sort(key=lambda x: str(x.get("generated_at", "")), reverse=True)
        if not items:
            self._report_host_lay.addWidget(QLabel("暂无工作日报。点击顶部「生成日报」创建。"))
            return
        for r in items:
            btn = QPushButton(f"{r.get('date', '')} 工作日报")
            btn.setStyleSheet(ws_btn_secondary())
            btn.clicked.connect(lambda _=False, rep=r: self._open_report_detail(rep))
            self._report_host_lay.addWidget(btn)

    def _open_report_detail(self, report: Dict[str, Any]) -> None:
        d = QDialog(self)
        d.setWindowTitle(f"{report.get('date', '')} 日报")
        d.resize(720, 560)
        lay = QVBoxLayout(d)
        sections = report.get("sections")
        editors: List[QPlainTextEdit] = []
        if isinstance(sections, list) and sections:
            for sec in sections:
                if not isinstance(sec, dict):
                    continue
                lay.addWidget(QLabel(f"【{sec.get('group_name', '项目')}】"))
                ed = QPlainTextEdit()
                ed.setPlainText(str(sec.get("content", "") or ""))
                ed.setMinimumHeight(120)
                lay.addWidget(ed)
                editors.append(ed)
        else:
            ed = QPlainTextEdit()
            ed.setPlainText(str(report.get("content", "") or ""))
            lay.addWidget(ed)
            editors.append(ed)
        row = QHBoxLayout()
        btn_fill = QPushButton("填写到公司网站")
        btn_fill.setStyleSheet(ws_btn_primary())
        btn_fill.clicked.connect(lambda: self._start_yunxiao_from_report(report, sections, editors))
        row.addWidget(btn_fill)
        row.addStretch(1)
        lay.addLayout(row)
        d.exec_()

    # —— 交互 ——

    def _select_project(self, name: Optional[str]) -> None:
        self._selected_project = name
        self._detail_mode = False
        self._report_view_mode = False
        self._refresh()

    def _set_status_filter(self, key: str) -> None:
        self._status_filter = key
        for k, btn in self._filter_btns.items():
            btn.setStyleSheet(ws_filter_tab(k == key))
        self._refresh()

    def _on_search(self, _text: str) -> None:
        self._refresh()

    def _toggle_complete(self, task: Dict[str, Any], state: int) -> None:
        if state == Qt.Checked:
            task["progress"] = 100
            task["is_completed"] = True
            task["completed_at"] = now_iso()
        else:
            task["progress"] = 0
            task["is_completed"] = False
            task["completed_at"] = None
        task["updated_at"] = now_iso()
        self._save()
        self._refresh()

    def _task_context_menu(self, task: Dict[str, Any], btn: QPushButton) -> None:
        from PySide2.QtWidgets import QMenu
        menu = QMenu(self)
        menu.addAction("编辑", lambda: self._enter_detail_mode(task))
        menu.addAction("删除", lambda: self._delete_task(task))
        menu.exec_(btn.mapToGlobal(btn.rect().bottomLeft()))

    def _on_new_task(self) -> None:
        title, ok = QInputDialog.getText(self, "新建任务", "任务标题：")
        if not ok or not title.strip():
            return
        proj = self._selected_project or "未分类"
        now = now_iso()
        task = {
            "id": new_task_id(),
            "kind": "company",
            "title": title.strip(),
            "project_name": proj,
            "urgency": "一般",
            "content": "",
            "progress": 0,
            "is_completed": False,
            "todo_category": "work",
            "todo_span": "short",
            "start_date": today().isoformat(),
            "end_date": today().isoformat(),
            "created_at": now,
            "updated_at": now,
            "subtasks": [],
            "subtask_edges": [],
        }
        self._tasks.append(task)
        self._ensure_secondary_project(proj)
        self._save()
        self._refresh()

    def _on_add_project(self) -> None:
        name, ok = QInputDialog.getText(self, "新增项目", "项目名称：")
        if not ok or not name.strip():
            return
        self._ensure_secondary_project(name.strip())
        self._save()
        self._refresh()

    def _on_add_periodic(self) -> None:
        title, ok = QInputDialog.getText(self, "新增周期任务", "任务名称：")
        if not ok or not title.strip():
            return
        period, ok2 = QInputDialog.getItem(
            self, "周期", "选择周期：", ["weekly", "monthly", "quarterly"], 0, False
        )
        if not ok2:
            return
        pt = {
            "id": f"periodic_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
            "title": title.strip(),
            "period": period,
            "records": [],
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
        self._data.setdefault("periodic_tasks", []).append(pt)
        self._save()
        self._refresh()

    def _open_periodic_detail(self, pt: Dict[str, Any]) -> None:
        d = QDialog(self)
        d.setWindowTitle(str(pt.get("title", "周期任务")))
        d.resize(560, 480)
        root = QVBoxLayout(d)
        period = PERIOD_LABELS.get(str(pt.get("period", "")), "")
        root.addWidget(QLabel(f"周期：{period}"))
        hist = QPlainTextEdit()
        hist.setReadOnly(True)
        lines = []
        for r in pt.get("records") or []:
            if isinstance(r, dict):
                lines.append(f"[{r.get('date', '')}] {r.get('content', '')}")
        hist.setPlainText("\n\n".join(lines) if lines else "（暂无记录）")
        root.addWidget(hist, 1)
        new_content = QPlainTextEdit()
        new_content.setMaximumHeight(80)
        root.addWidget(QLabel("新增汇报记录："))
        root.addWidget(new_content)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        root.addWidget(bb)
        if d.exec_() != QDialog.Accepted:
            return
        text = new_content.toPlainText().strip()
        if not text:
            return
        rec = {
            "id": f"prec_{datetime.now().strftime('%H%M%S')}",
            "date": today().isoformat(),
            "content": text,
            "created_at": now_iso(),
        }
        pt.setdefault("records", []).insert(0, rec)
        pt["updated_at"] = rec["created_at"]
        self._save()
        self._refresh()

    def _on_parse_add_task(self) -> None:
        text = self._recorder.toPlainText().strip()
        if not text:
            return
        hint = self._rec_project.currentText().strip()
        if hint == "自动识别项目":
            hint = ""
        parsed = _parse_task_via_backend(text, hint)
        project_name = str(parsed.get("project_name") or hint or "").strip()
        if project_name in ("", "未分类", "自动识别项目"):
            names = [str(x).strip() for x in (self._data.get("work_projects") or []) if str(x).strip()]
            if not names:
                QMessageBox.information(self, "先选项目", "这条对不上现有项目。先在左边建一个项目，再添加。")
                return
            picked, ok = QInputDialog.getItem(
                self,
                "归到哪个项目",
                f"「{str(parsed.get('title') or text[:40])}」对不上现有项目。选一个再创建，不确定就先不建。",
                names,
                0,
                False,
            )
            if not ok or not str(picked).strip():
                return
            project_name = str(picked).strip()
        now = now_iso()
        task = {
            "id": new_task_id(),
            "kind": "company",
            "title": str(parsed.get("title") or text[:80]),
            "project_name": project_name,
            "urgency": str(parsed.get("urgency") or "一般"),
            "content": text,
            "progress": 0,
            "is_completed": False,
            "todo_category": "work",
            "todo_span": "short",
            "start_date": today().isoformat(),
            "end_date": today().isoformat(),
            "created_at": now,
            "updated_at": now,
            "subtasks": [],
            "subtask_edges": [],
        }
        self._tasks.append(task)
        pn = task["project_name"]
        self._ensure_secondary_project(pn)
        self._save()
        self._recorder.clear()
        self._refresh()
        QMessageBox.information(self, "已添加", f"已创建任务：{task['title']}\n项目：{task['project_name']}")

    def _run_assist(self, scene_id: str) -> None:
        from app.apps.tasks.work_assist import WorkAssistThread
        from app.common.workers import run_worker

        for btn in getattr(self, "_assist_buttons", []):
            btn.setEnabled(False)
        self._assist_result.setPlainText("正在看任务…")
        worker = WorkAssistThread(scene_id)
        worker.done.connect(self._on_assist_done)
        worker.failed.connect(self._on_assist_failed)
        run_worker(self._assist_workers, worker)

    def _on_assist_done(self, result: object) -> None:
        for btn in getattr(self, "_assist_buttons", []):
            btn.setEnabled(True)
        text = str(result.get("content") or "") if isinstance(result, dict) else ""
        self._assist_result.setPlainText(text or "没有整理出内容。")

    def _on_assist_failed(self, message: str) -> None:
        for btn in getattr(self, "_assist_buttons", []):
            btn.setEnabled(True)
        self._assist_result.setPlainText(message or "整理没有完成。")

    def _generate_daily_report(self) -> None:
        if self._report_generating:
            QMessageBox.information(self, "提示", "日报正在生成中，请稍候。")
            return
        now = datetime.now()
        td = today()
        cutoff = datetime.combine(td, time(16, 0))
        if now < cutoff:
            if (
                QMessageBox.question(self, "提示", "还未到今日填报工时时间，是否生成昨日日报？")
                != QMessageBox.Yes
            ):
                return
            report_day = td - timedelta(days=1)
        else:
            report_day = td
        report_key = report_day.isoformat()
        existed = any(
            isinstance(x, dict) and str(x.get("date", "")) == report_key and _report_tab_key(x) == "work"
            for x in (self._data.get("daily_reports") or [])
        )
        if existed and QMessageBox.question(self, "确认", "该日期已生成过工作日报，是否重新生成？") != QMessageBox.Yes:
            return
        elif not existed and now >= cutoff:
            if QMessageBox.question(self, "确认", "确认生成工作日报？") != QMessageBox.Yes:
                return
        self._report_generating = True
        self._report_thread = _DailyReportSceneThread(
            {"kind": "company", "report_date": report_key, "todo_tab": "work", "app_id": "work_system"}
        )
        self._report_thread.success.connect(self._on_report_gen_success)
        self._report_thread.error.connect(lambda e: QMessageBox.critical(self, "生成失败", e))
        self._report_thread.finished.connect(lambda: setattr(self, "_report_generating", False))
        self._report_thread.start()

    def _on_report_gen_success(self, result: object) -> None:
        payload = dict(result) if isinstance(result, dict) else {}
        if self._task_backend is not None:
            latest = self._task_backend.load_tasks()
            if isinstance(latest, dict):
                self._data = latest
                self._tasks = self._data.setdefault("tasks", [])
        self._save()
        self._report_view_mode = True
        self._refresh()
        QMessageBox.information(self, "生成成功", "工作日报已生成。")

    def _open_report_list(self) -> None:
        self._detail_mode = False
        self._report_view_mode = True
        self._refresh()

    def _start_yunxiao_direct(self) -> None:
        reports = self._data.get("daily_reports") or []
        items = [r for r in reports if isinstance(r, dict) and _report_tab_key(r) == "work"]
        if not items:
            QMessageBox.information(self, "提示", "请先生成或填写工作日报。")
            return
        self._open_report_detail(items[0])

    def _start_yunxiao_from_report(
        self, report: Dict[str, Any], sections: Optional[List], editors: List[QPlainTextEdit]
    ) -> None:
        if self._yunxiao_thread is not None and self._yunxiao_thread.isRunning():
            QMessageBox.information(self, "提示", "云效自动化正在运行，请稍候。")
            return
        ready, msg = automation_ready()
        if not ready:
            QMessageBox.warning(self, "缺少依赖", msg)
            return
        if isinstance(sections, list) and sections and editors:
            sec = dict(sections[0])
            sec["content"] = editors[0].toPlainText().strip()
        else:
            sec = {"group_name": "默认", "content": editors[0].toPlainText() if editors else ""}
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
        self._yunxiao_thread = _YunxiaoFillThread(payload, username=user, password=pwd)
        self._yunxiao_thread.need_confirm.connect(
            lambda m: (QMessageBox.information(self, "云效 — 需要您操作", m), self._yunxiao_thread.confirm_continue())
        )
        self._yunxiao_thread.success.connect(lambda m: QMessageBox.information(self, "完成", m))
        self._yunxiao_thread.error.connect(lambda e: QMessageBox.critical(self, "失败", e))
        self._yunxiao_thread.start()

    def _open_work_summary(self) -> None:
        d = QDialog(self)
        d.setWindowTitle("工作总结查询")
        d.resize(640, 480)
        lay = QVBoxLayout(d)
        lay.addWidget(QLabel("询问已完成的工作，例如：我干过的性能优化有哪些？"))
        qedit = QLineEdit()
        qedit.setPlaceholderText("输入问题…")
        lay.addWidget(qedit)
        result = QPlainTextEdit()
        result.setReadOnly(True)
        lay.addWidget(result, 1)
        btn = QPushButton("查询")
        btn.setStyleSheet(ws_btn_primary())

        def _run():
            q = qedit.text().strip()
            if not q:
                return
            btn.setEnabled(False)
            result.setPlainText("查询中…")
            self._summary_thread = _WorkSummaryThread(q, 90)
            self._summary_thread.finished_ok.connect(lambda a: (result.setPlainText(a), btn.setEnabled(True)))
            self._summary_thread.finished_err.connect(lambda e: (result.setPlainText(e), btn.setEnabled(True)))
            self._summary_thread.start()

        btn.clicked.connect(_run)
        lay.addWidget(btn)
        d.exec_()

    def _open_periodic_summary(self, period: str) -> None:
        label = {"weekly": "周报", "monthly": "月报", "quarterly": "季度报告"}.get(period, "报告")
        q, ok = QInputDialog.getText(self, f"生成{label}", f"请描述{label}重点或留空自动生成：")
        if not ok:
            return
        hint = q.strip()
        range_days = {"weekly": 7, "monthly": 30, "quarterly": 90}.get(period, 30)
        d = QDialog(self)
        d.setWindowTitle(f"工作{label}")
        d.resize(640, 480)
        lay = QVBoxLayout(d)
        out = QPlainTextEdit()
        out.setPlainText("生成中…")
        lay.addWidget(out, 1)
        thread = _PeriodicReportThread(period, hint, range_days)
        thread.finished_ok.connect(out.setPlainText)
        thread.finished_err.connect(out.setPlainText)
        thread.start()
        d.exec_()
