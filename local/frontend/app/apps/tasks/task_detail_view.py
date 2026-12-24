"""任务详情页（对齐设计图：顶栏 / 元信息 / Tab / 工作流 / 备注）。"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from PySide2.QtCore import Qt, QDate
from PySide2.QtGui import QFont
from PySide2.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.tasks.subtask_model import (
    STATUS_COMPLETED,
    can_complete_main_task,
    ensure_subtasks,
    progress_from_subtasks,
    sync_parent_progress,
)
from app.apps.tasks.subtask_workflow_widget import SubtaskWorkflowWidget
from app.apps.tasks.work_system_theme import (
    DS_BORDER,
    DS_BTN_H,
    DS_CARD,
    DS_INPUT,
    DS_MUTED,
    DS_PAGE,
    DS_PRIMARY,
    DS_SP,
    DS_TEXT,
    ws_btn_danger,
    ws_btn_ghost,
    ws_btn_primary,
)

from app.common.typography import (
    FONT_BODY,
    FONT_EMPH,
    FONT_H2,
    FONT_H3,
    FONT_PAGE,
    FONT_XS,
)
from app.common.typography import FONT_BODY, FONT_EMPH, FONT_PAGE, FONT_XS
from app.common.widgets.knowledge_content_edit import KnowledgeContentEdit

if TYPE_CHECKING:
    from app.apps.tasks.task_management_window import TaskManagementWindow


def _action_btn(text: str, *, danger: bool = False, primary: bool = False) -> QPushButton:
    b = QPushButton(text)
    if primary:
        b.setStyleSheet(ws_btn_primary())
    elif danger:
        b.setStyleSheet(ws_btn_danger())
    else:
        b.setStyleSheet(ws_btn_ghost())
    b.setCursor(Qt.PointingHandCursor)
    return b


class _NoWheelDateEdit(QDateEdit):
    def wheelEvent(self, event) -> None:  # type: ignore[override]
        event.accept()


class TaskDetailView(QWidget):
    """任务详情主视图；由 TaskManagementWindow 嵌入中央区域。"""

    def __init__(self, task: Dict[str, Any], host: "TaskManagementWindow") -> None:
        super().__init__(host)
        self._task = task
        self._host = host
        ensure_subtasks(task)
        self._workflow_sub: Optional[SubtaskWorkflowWidget] = None
        self._build_ui()
        self._bind_workflows()
        self._update_done_button_state()

    def _update_done_button_state(self) -> None:
        subs = [s for s in (self._task.get("subtasks") or []) if isinstance(s, dict)]
        if self._task.get("is_completed"):
            self._btn_done.setText("已完成")
            self._btn_done.setEnabled(False)
            return
        if subs:
            enabled = can_complete_main_task(self._task)
        else:
            enabled = True
        self._btn_done.setEnabled(enabled)
        self._btn_done.setText("完成")

    def _tab_stylesheet(self) -> str:
        line = "rgba(255,255,255,0.42)"
        return (
            f"QTabWidget::pane {{ border:none; border-top:1px solid {line}; "
            f"background:{DS_PAGE}; padding-top:14px; margin-top:0px; }}"
            f"QTabBar {{ background:transparent; }}"
            f"QTabBar::tab {{ color:{DS_MUTED}; background:{DS_CARD}; "
            f"padding:6px 22px 8px 22px; margin-right:6px; "
            f"font-size:{FONT_XS}px; font-weight:600; "
            f"border:1px solid {DS_BORDER}; border-bottom:none; "
            f"border-top-left-radius:8px; border-top-right-radius:8px; "
            f"min-width:84px; min-height:30px; }}"
            f"QTabBar::tab:selected {{ color:#fff; background:{DS_PRIMARY}; "
            f"border:1px solid {DS_PRIMARY}; border-bottom:2px solid {DS_PRIMARY}; }}"
            f"QTabBar::tab:!selected {{ border-bottom:1px solid {line}; }}"
            f"QTabBar::tab:!selected:hover {{ color:{DS_TEXT}; background:{DS_INPUT}; }}"
            f"QTabBar::base {{ border-bottom:1px solid {line}; background:transparent; }}"
        )

    def _build_ui(self) -> None:
        self.setObjectName("taskDetailRoot")
        self.setStyleSheet("background:transparent; color:inherit;")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 16, 24, 20)
        outer.setSpacing(0)

        header = QFrame()
        header.setStyleSheet("background:transparent; border:none;")
        hl = QVBoxLayout(header)
        hl.setContentsMargins(0, 0, 0, 16)
        hl.setSpacing(12)

        nav = QHBoxLayout()
        nav.setSpacing(16)
        btn_back = QPushButton("← 返回")
        btn_back.setCursor(Qt.PointingHandCursor)
        btn_back.setStyleSheet(
            f"QPushButton {{ background:transparent; color:{DS_MUTED}; border:none; "
            f"font-size:{FONT_BODY}px; font-weight:600; padding:4px 0; }}"
            f"QPushButton:hover {{ color:{DS_TEXT}; }}"
        )
        btn_back.clicked.connect(self._host._exit_detail_mode)
        nav.addWidget(btn_back, 0)
        nav.addStretch(1)
        self._btn_save = _action_btn("保存", primary=True)
        self._btn_save.clicked.connect(self._save)
        self._btn_done = _action_btn("完成")
        self._btn_done.clicked.connect(self._mark_complete)
        btn_del = _action_btn("删除", danger=True)
        btn_del.clicked.connect(self._delete)
        nav.addWidget(self._btn_save, 0)
        nav.addWidget(self._btn_done, 0)
        nav.addWidget(btn_del, 0)
        hl.addLayout(nav)

        cat = self._host._task_category_key(self._task)
        cat_lab = {"work": "工作", "growth": "进步", "misc": "杂事", "routine": "规律"}.get(cat, "任务")
        cat_colors = {"work": "#DC2626", "growth": "#0EA5E9", "misc": "#64748B", "routine": "#8B5CF6"}
        im = str(self._task.get("importance") or "一般")
        sd = str(self._task.get("start_date") or "")[:10] or date.today().isoformat()
        ed = str(self._task.get("end_date") or "")[:10]
        span = f"{sd}" + (f" — {ed}" if ed and ed != sd else "")
        st = "已完成" if self._task.get("is_completed") else ""

        self._title_edit = QLineEdit(str(self._task.get("title", "") or ""))
        self._title_edit.setStyleSheet(
            f"font-size:{FONT_PAGE}px; font-weight:700; color:{DS_TEXT}; background:transparent; border:none; padding:0;"
        )
        hl.addWidget(self._title_edit)

        meta_line = QHBoxLayout()
        meta_line.setSpacing(10)
        tag_cat = QLabel(cat_lab)
        tag_cat.setStyleSheet(
            f"font-size:{FONT_XS}px; font-weight:700; color:#fff; background:{cat_colors.get(cat, DS_PRIMARY)}; "
            f"border-radius:6px; padding:4px 12px;"
        )
        tag_im = QLabel(f"★ {im}")
        tag_im.setStyleSheet(
            f"font-size:{FONT_XS}px; font-weight:600; color:#FCA5A5; background:transparent; padding:2px 0;"
        )
        tag_time = QLabel(f"📅 {span}")
        tag_time.setStyleSheet(f"font-size:{FONT_XS}px; color:{DS_MUTED}; background:transparent;")
        for w in (tag_cat, tag_im, tag_time):
            meta_line.addWidget(w, 0)
        if st:
            tag_st = QLabel(f"◎ {st}")
            tag_st.setStyleSheet(f"font-size:{FONT_XS}px; color:{DS_TEXT}; background:transparent;")
            meta_line.addWidget(tag_st, 0)
        meta_line.addStretch(1)
        hl.addLayout(meta_line)

        outer.addWidget(header)

        self._tabs = QTabWidget()
        self._tabs.setDocumentMode(False)
        self._tabs.setStyleSheet(self._tab_stylesheet())
        tab_bar = self._tabs.tabBar()
        tab_bar.setExpanding(False)
        tab_bar.setDrawBase(True)
        tab_bar.setFixedHeight(40)

        # —— Tab 任务属性 ——
        tab_props = QScrollArea()
        tab_props.setWidgetResizable(True)
        tab_props.setFrameShape(QFrame.NoFrame)
        props_host = QWidget()
        props_lay = QVBoxLayout(props_host)
        props_lay.setContentsMargins(0, 0, 0, DS_SP[2])
        props_lay.setSpacing(DS_SP[2])

        form = QFormLayout()
        form.setSpacing(12)
        self._cat_combo = QComboBox()
        for key, lab in (("work", "工作 To Do"), ("growth", "进步 To Do"), ("misc", "杂事 To Do")):
            self._cat_combo.addItem(lab, key)
        cur_cat = self._host._task_category_key(self._task)
        if cur_cat in ("work", "growth", "misc"):
            ix = {"work": 0, "growth": 1, "misc": 2}[cur_cat]
            self._cat_combo.setCurrentIndex(ix)
        self._cat_combo.setFixedHeight(DS_BTN_H)

        self._span_combo = QComboBox()
        for v, lab in (("today", "当日"), ("short", "短期"), ("long", "长期")):
            self._span_combo.addItem(lab, v)
        from app.apps.tasks.task_management_window import _todo_span

        sp_cur = _todo_span(self._task)
        self._span_combo.setCurrentIndex({"today": 0, "short": 1, "long": 2}.get(sp_cur, 0))
        self._span_combo.setFixedHeight(DS_BTN_H)

        self._start_date = _NoWheelDateEdit()
        self._end_date = _NoWheelDateEdit()
        self._start_date.setCalendarPopup(True)
        self._end_date.setCalendarPopup(True)
        self._start_date.setFixedHeight(DS_BTN_H)
        self._end_date.setFixedHeight(DS_BTN_H)
        sd_raw = str(self._task.get("start_date") or "")[:10]
        ed_raw = str(self._task.get("end_date") or "")[:10]
        if sd_raw:
            parts = [int(x) for x in sd_raw.split("-")]
            self._start_date.setDate(QDate(parts[0], parts[1], parts[2]))
        else:
            self._start_date.setDate(QDate.currentDate())
        if ed_raw:
            parts = [int(x) for x in ed_raw.split("-")]
            self._end_date.setDate(QDate(parts[0], parts[1], parts[2]))
        else:
            self._end_date.setDate(QDate.currentDate())

        self._group_combo = QComboBox()
        self._group_combo.setFixedHeight(DS_BTN_H)
        self._project_combo = QComboBox()
        self._project_combo.setEditable(True)
        self._project_combo.setFixedHeight(DS_BTN_H)
        self._group_row_lbl = QLabel("一级项目")
        self._group_row_widget = self._group_combo
        self._reload_project_options()

        self._imp_combo = QComboBox()
        for im in ("非常重要", "一般", "较低"):
            self._imp_combo.addItem(im)
        im_cur = str(self._task.get("importance") or "一般").strip()
        ix_im = self._imp_combo.findText(im_cur)
        self._imp_combo.setCurrentIndex(ix_im if ix_im >= 0 else 1)
        self._imp_combo.setFixedHeight(DS_BTN_H)

        self._date_row_lbl = QLabel("开始 / 结束")
        self._date_row_widget = QWidget()
        date_row_l = QHBoxLayout(self._date_row_widget)
        date_row_l.setContentsMargins(0, 0, 0, 0)
        date_row_l.addWidget(self._start_date)
        date_row_l.addWidget(self._end_date)

        form.addRow("任务属性", self._cat_combo)
        form.addRow("时间跨度", self._span_combo)
        form.addRow(self._date_row_lbl, self._date_row_widget)
        self._proj_label = QLabel("项目" if self._task.get("kind") == "company" else "类别")
        form.addRow(self._group_row_lbl, self._group_row_widget)
        form.addRow(self._proj_label, self._project_combo)
        form.addRow("重要性", self._imp_combo)
        props_lay.addLayout(form)

        def _sync_span_dates() -> None:
            from app.apps.tasks.task_management_window import _today

            key = str(self._span_combo.currentData())
            hide = key in ("today", "long")
            self._date_row_lbl.setVisible(not hide)
            self._date_row_widget.setVisible(not hide)
            if key == "today":
                td = _today()
                qd = QDate(td.year, td.month, td.day)
                self._start_date.setDate(qd)
                self._end_date.setDate(qd)

        def _on_cat_changed() -> None:
            fk = str(self._cat_combo.currentData())
            self._reload_project_options(fk)
            is_work = fk == "work"
            self._group_row_lbl.setVisible(is_work)
            self._group_combo.setVisible(is_work)
            self._proj_label.setText("二级项目" if is_work else "类别")

        def _on_group_changed() -> None:
            if str(self._cat_combo.currentData()) == "work":
                self._reload_project_options("work")

        self._span_combo.currentIndexChanged.connect(lambda _i: _sync_span_dates())
        self._cat_combo.currentIndexChanged.connect(lambda _i: _on_cat_changed())
        self._group_combo.currentIndexChanged.connect(lambda _i: _on_group_changed())
        _sync_span_dates()
        _on_cat_changed()

        props_lay.addWidget(self._section_label("任务详情"))
        self._main_content = KnowledgeContentEdit()
        self._main_content.setAcceptRichText(True)
        self._main_content.setMinimumHeight(200)
        self._main_content.setFont(QFont("Microsoft YaHei UI", 14))
        self._main_content.setStyleSheet(
            f"QTextEdit {{ background:{DS_INPUT}; color:{DS_TEXT}; border:1px solid {DS_BORDER}; "
            f"border-radius:8px; padding:12px; }}"
        )
        self._host._load_rich_editor(self._main_content, self._task.get("content"))
        props_lay.addWidget(self._main_content)

        props_lay.addWidget(self._section_label("备注"))
        self._notes = QPlainTextEdit(str(self._task.get("notes", "") or ""))
        self._notes.setPlaceholderText("备注内容…")
        self._notes.setMinimumHeight(88)
        self._notes.setMaximumHeight(140)
        self._notes.setStyleSheet(
            f"QPlainTextEdit {{ background:{DS_INPUT}; color:{DS_TEXT}; border:1px solid {DS_BORDER}; "
            f"border-radius:8px; padding:8px; font-size:{FONT_XS}px; }}"
        )
        props_lay.addWidget(self._notes)
        props_lay.addStretch(1)
        tab_props.setWidget(props_host)
        self._tabs.addTab(tab_props, "任务属性")

        # —— Tab 子任务 ——
        tab_sub = QWidget()
        sub_lay = QVBoxLayout(tab_sub)
        sub_lay.setContentsMargins(0, 16, 0, 0)
        sub_lay.setSpacing(16)

        prog_row = QHBoxLayout()
        prog_lab = QLabel("整体进度")
        prog_lab.setStyleSheet(f"font-size:{FONT_XS}px; font-weight:600; color:{DS_TEXT};")
        prog_row.addWidget(prog_lab, 0)
        prog_row.addStretch(1)
        self._prog_pct = QLabel("0%")
        self._prog_pct.setStyleSheet(f"font-size:{FONT_XS}px; color:{DS_PRIMARY}; font-weight:700;")
        prog_row.addWidget(self._prog_pct, 0)
        sub_lay.addLayout(prog_row)

        self._prog_bar = QProgressBar()
        self._prog_bar.setRange(0, 100)
        self._prog_bar.setTextVisible(False)
        self._prog_bar.setFixedHeight(8)
        self._prog_bar.setStyleSheet(
            f"QProgressBar {{ background:{DS_INPUT}; border:none; border-radius:4px; }}"
            f"QProgressBar::chunk {{ background:{DS_PRIMARY}; border-radius:4px; }}"
        )
        sub_lay.addWidget(self._prog_bar)

        self._workflow_sub = SubtaskWorkflowWidget()
        sub_lay.addWidget(self._workflow_sub, 1)
        self._tabs.addTab(tab_sub, "子任务")

        tab_att = QWidget()
        att_l = QVBoxLayout(tab_att)
        self._attach = QLineEdit(str(self._task.get("attachments", "") or ""))
        self._attach.setPlaceholderText("附件路径或说明，逗号分隔")
        self._attach.setStyleSheet(
            f"QLineEdit {{ background:{DS_INPUT}; color:{DS_TEXT}; border:1px solid {DS_BORDER}; "
            f"border-radius:8px; min-height:36px; padding:0 12px; }}"
        )
        att_l.addWidget(self._attach)
        self._tabs.addTab(tab_att, "附件")

        hist = QWidget()
        hl_hist = QVBoxLayout(hist)
        from app.apps.tasks.task_management_window import _progress_history_display_widget

        hist_inner = _progress_history_display_widget(self._task, self)
        hl_hist.addWidget(hist_inner)
        self._tabs.addTab(hist, "历史记录")

        outer.addWidget(self._tabs, 1)
        self._refresh_progress_ui()

    def _reload_project_options(self, filter_key: Optional[str] = None) -> None:
        fk = filter_key or str(self._cat_combo.currentData())
        cur = (
            str(self._task.get("project_name") or "")
            if fk == "work"
            else str(self._task.get("category") or "")
        ).strip()
        if fk == "work":
            self._group_combo.blockSignals(True)
            self._group_combo.clear()
            groups = self._host._meta_group_names()
            cur_group = str(self._task.get("project_group") or "").strip()
            if not cur_group and cur:
                cur_group = self._host._project_group_for_name(cur)
            for gn in groups:
                self._group_combo.addItem(gn)
            if cur_group:
                ix_g = self._group_combo.findText(cur_group)
                if ix_g >= 0:
                    self._group_combo.setCurrentIndex(ix_g)
                else:
                    self._group_combo.addItem(cur_group)
                    self._group_combo.setCurrentText(cur_group)
            self._group_combo.blockSignals(False)
            items = self._host._meta_items_for_group(self._group_combo.currentText())
        else:
            items = self._host._meta_items(fk)
        self._project_combo.blockSignals(True)
        self._project_combo.clear()
        for item in items:
            self._project_combo.addItem(item)
        if cur:
            if self._project_combo.findText(cur) < 0:
                self._project_combo.addItem(cur)
            self._project_combo.setCurrentText(cur)
        self._project_combo.blockSignals(False)

    def _section_label(self, text: str) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet(f"font-size:{FONT_XS}px; font-weight:700; color:{DS_TEXT}; padding-top:8px;")
        return lab

    def _bind_workflows(self) -> None:
        if self._workflow_sub:
            self._workflow_sub.bind_task(self._task)
            self._workflow_sub.workflowChanged.connect(self._on_workflow_changed)
            self._workflow_sub.set_completion_handler(self._on_subtask_complete)
            self._workflow_sub.set_weight_recalc_handler(self._on_weight_recalc)

    def _on_workflow_changed(self) -> None:
        sync_parent_progress(self._task)
        self._refresh_progress_ui()
        self._host._save()

    def _on_subtask_complete(
        self, sub: Dict[str, Any], hours: float, from_pct: int, to_pct: int
    ) -> None:
        note = str(sub.get("content") or sub.get("title") or "").strip()
        self._host.record_submission(
            self._task,
            from_pct=from_pct,
            to_pct=to_pct,
            note=note,
            subtask_id=str(sub.get("id", "")),
            hours=hours,
        )
        self._host._save()
        self._refresh_progress_ui()

    def _on_weight_recalc(
        self, sub: Dict[str, Any], from_pct: int, to_pct: int
    ) -> None:
        self._host.update_submission_after_weight_change(
            self._task,
            str(sub.get("id", "")),
            from_pct,
            to_pct,
        )
        self._host._save()
        self._refresh_progress_ui()

    def _refresh_progress_ui(self) -> None:
        pct = progress_from_subtasks(self._task.get("subtasks") or [])
        if not self._task.get("subtasks"):
            pct = int(self._task.get("progress") or 0)
        self._task["progress"] = pct
        self._prog_bar.setValue(pct)
        self._prog_pct.setText(f"{pct}%")
        self._update_done_button_state()

    def _mark_complete(self) -> None:
        from PySide2.QtWidgets import QDialogButtonBox, QDoubleSpinBox, QFormLayout

        subs = [s for s in (self._task.get("subtasks") or []) if isinstance(s, dict)]
        if subs:
            if not can_complete_main_task(self._task):
                return
            self._task["progress"] = 100
            self._task["is_completed"] = True
            from app.common.time_utils import now_iso

            self._task["completed_at"] = now_iso()
        else:
            d = QDialog(self)
            d.setWindowTitle("完成任务")
            form = QFormLayout(d)
            sp = QDoubleSpinBox()
            sp.setRange(0.1, 48)
            sp.setDecimals(1)
            sp.setValue(1.0)
            form.addRow("消耗时间（小时）", sp)
            box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
            box.accepted.connect(d.accept)
            box.rejected.connect(d.reject)
            form.addRow(box)
            if d.exec_() != QDialog.Accepted:
                return
            hours = sp.value()
            from_pct = int(self._task.get("progress") or 0)
            self._host.record_submission(
                self._task,
                from_pct=from_pct,
                to_pct=100,
                note=str(self._task.get("content") or self._task.get("title") or ""),
                subtask_id="",
                hours=hours,
            )
            self._task["progress"] = 100
            self._task["is_completed"] = True
        if self._workflow_sub:
            self._workflow_sub.reload_scene()
        self._refresh_progress_ui()
        self.collect_to_task()
        self._host._save()
        self._host._refresh()
        self._update_done_button_state()

    def _delete(self) -> None:
        self._host._delete_task(self._task)

    def collect_to_task(self) -> None:
        """将 UI 写回 task 字典（由 host 保存）。"""
        from app.apps.tasks.task_management_window import _today

        self._task["title"] = self._title_edit.text().strip()
        self._task["content"] = self._main_content.export_html_for_storage()
        self._task["notes"] = self._notes.toPlainText().strip()
        self._task["attachments"] = self._attach.text().strip()
        self._task["importance"] = self._imp_combo.currentText()

        cat_key = str(self._cat_combo.currentData())
        self._task["todo_category"] = cat_key
        self._task["kind"] = "company" if cat_key == "work" else "normal"

        span_key = str(self._span_combo.currentData())
        self._task["todo_span"] = span_key
        proj_val = self._project_combo.currentText().strip()
        if cat_key == "work":
            self._task["project_name"] = proj_val
            self._task["category"] = ""
            pg = self._group_combo.currentText().strip()
            if not pg and proj_val:
                pg = self._host._project_group_for_name(proj_val)
            self._task["project_group"] = pg
            self._host._ensure_secondary_project(proj_val)
            if proj_val and proj_val not in self._host._data.setdefault("work_projects", []):
                self._host._data["work_projects"].append(proj_val)
        else:
            self._task["project_name"] = ""
            self._task["category"] = proj_val
            lk = "growth_categories" if cat_key == "growth" else "misc_categories"
            if proj_val and proj_val not in self._host._data.setdefault(lk, []):
                self._host._data[lk].append(proj_val)

        td_iso = _today().isoformat()
        if span_key == "today":
            self._task["start_date"] = td_iso
            self._task["end_date"] = td_iso
        elif span_key == "long":
            self._task["start_date"] = None
            self._task["end_date"] = None
        else:
            self._task["start_date"] = self._start_date.date().toString("yyyy-MM-dd")
            self._task["end_date"] = self._end_date.date().toString("yyyy-MM-dd")

        sync_parent_progress(self._task)

    def wire_save_action(self) -> None:
        """注册到 host 的保存回调。"""
        self._host._detail_save_action = self._save
        self._host._detail_delete_action = lambda: self._host._delete_task(self._task)

    def _save(self) -> None:
        self.collect_to_task()
        self._host._save()
        self._host._refresh()
