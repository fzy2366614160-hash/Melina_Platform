# -*- coding: utf-8 -*-
"""作息：月历选一天，右边用竖向时间轴展示这一天。方案存在任务数据里。"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app.apps.tasks.work_system_theme import DS_BORDER, DS_CARD, DS_INPUT, DS_MUTED, DS_PAGE, DS_PRIMARY, DS_TEXT
from app.common.shared_modules import load as load_shared
from app.common.typography import FONT_BODY, FONT_H3, FONT_XS, button_css, font, input_css, label_css


def _tone(title: str) -> str:
    text = str(title or "")
    if "睡觉" in text or "休息" in text:
        return "#334155"
    if "吃饭" in text:
        return "#854D0E"
    if "通勤" in text or "回家" in text:
        return "#1E3A8A"
    if "工作" in text or "总结" in text or "计划" in text:
        return "#991B1B"
    if "单词" in text or "背诵" in text or "think" in text.lower():
        return "#14532D"
    if "写作" in text or "口语" in text:
        return "#5B21B6"
    if "听" in text or "阅读" in text or "TED" in text or "过滤" in text:
        return "#0F766E"
    return "#1E293B"


class RoutinePanel(QWidget):
    """一页只放作息：月历铺开，右边是当天时间轴，下面是管家对话。方案从按钮打开。"""

    def __init__(
        self,
        storage,
        on_save: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
        *,
        task_backend=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("RoutinePanel")
        self._storage = storage
        self._task_backend = task_backend
        self._on_save = on_save
        self._data: Dict[str, Any] = {}
        today = date.today()
        self._cursor = date(today.year, today.month, 1)
        self._selected = today
        self._build()
        self.reload()
        self.prepare_chat()

    def _mod(self):
        return load_shared("day_routine")

    def _data_dict(self) -> Dict[str, Any]:
        return self._data if isinstance(self._data, dict) else {}

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(0)
        split = QSplitter(Qt.Vertical)
        split.setChildrenCollapsible(False)
        root.addWidget(split, 1)

        top = QSplitter(Qt.Horizontal)
        top.setChildrenCollapsible(False)
        self._scheme_dialog = None

        center = QWidget()
        center.setObjectName("RoutineCalendar")
        center.setMinimumWidth(420)
        center.setStyleSheet(f"#RoutineCalendar {{ background:{DS_PAGE}; }}")
        center_lay = QVBoxLayout(center)
        center_lay.setContentsMargins(8, 8, 8, 8)
        center_lay.setSpacing(8)
        nav = QHBoxLayout()
        nav.setSpacing(8)
        scheme_btn = QPushButton("作息方案")
        prev = QPushButton("上月")
        next_btn = QPushButton("下月")
        for button in (scheme_btn, prev, next_btn):
            button.setFont(font(FONT_BODY))
            button.setMinimumHeight(int(FONT_BODY * 1.6 + 8))
            button.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet(
                button_css(FONT_BODY, DS_TEXT, bg=DS_INPUT, border=f"1px solid {DS_BORDER}", padding="4px 12px")
            )
        scheme_btn.clicked.connect(self._open_scheme)
        prev.clicked.connect(lambda: self._shift_month(-1))
        next_btn.clicked.connect(lambda: self._shift_month(1))
        self._month_label = QLabel("")
        self._month_label.setMinimumWidth(160)
        self._month_label.setAlignment(Qt.AlignCenter)
        self._month_label.setFont(font(FONT_H3))
        self._month_label.setStyleSheet(label_css(FONT_H3, DS_TEXT, weight=700))
        nav.addWidget(scheme_btn)
        nav.addWidget(prev)
        nav.addWidget(self._month_label, 1)
        nav.addWidget(next_btn)
        center_lay.addLayout(nav)
        self._cal_host = QWidget()
        self._cal_host.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._cal_grid = QGridLayout(self._cal_host)
        self._cal_grid.setSpacing(6)
        self._cal_grid.setContentsMargins(0, 0, 0, 0)
        for col in range(7):
            self._cal_grid.setColumnStretch(col, 1)
            self._cal_grid.setColumnMinimumWidth(col, 0)
        center_lay.addWidget(self._cal_host, 1)
        top.addWidget(center)

        right = QWidget()
        right.setMinimumWidth(220)
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(8, 8, 0, 8)
        right_lay.setSpacing(8)
        self._day_title = QLabel("")
        self._day_title.setWordWrap(True)
        self._day_title.setStyleSheet(label_css(FONT_H3, DS_TEXT, weight=700))
        right_lay.addWidget(self._day_title)
        self._day_meta = QLabel("点月历里的一天，这里按时间从上往下排。")
        self._day_meta.setWordWrap(True)
        self._day_meta.setStyleSheet(label_css(FONT_XS, DS_MUTED))
        right_lay.addWidget(self._day_meta)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(f"background:{DS_PAGE}; border:none;")
        self._axis_host = QWidget()
        self._axis_host.setObjectName("RoutineAxis")
        self._axis = QVBoxLayout(self._axis_host)
        self._axis.setContentsMargins(0, 0, 0, 0)
        self._axis.setSpacing(6)
        self._axis.addStretch(1)
        scroll.setWidget(self._axis_host)
        right_lay.addWidget(scroll, 1)
        top.addWidget(right)
        top.setStretchFactor(0, 3)
        top.setStretchFactor(1, 2)
        split.addWidget(top)

        from app.apps.notebook.document_agent_chat import DocumentAgentChatPanel

        self._chat = DocumentAgentChatPanel(self._storage, self, layout_mode="vertical")
        self._chat.setMinimumHeight(int(FONT_BODY * 1.6 * 6 + 24))
        self._chat.replyReady.connect(self.reload)
        split.addWidget(self._chat)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)

    def reload(self) -> None:
        from app.common.tasks_store import load_tasks_data

        data, _src = load_tasks_data(self._storage, self._task_backend)
        self._data = data if isinstance(data, dict) else {}
        self._paint_calendar()
        self._paint_schemes()
        self._paint_day()

    def _persist(self) -> None:
        from app.common.tasks_store import save_tasks_data

        save_tasks_data(self._storage, self._data, self._task_backend)
        if callable(self._on_save):
            self._on_save()

    def prepare_chat(self) -> None:
        from app.common.model_resolve import resolve_model_for_role

        roles = self._storage.load_system_roles()
        role = next((row for row in roles if isinstance(row, dict) and str(row.get("id") or "") == "sys_personal_butler"), None)
        if not isinstance(role, dict):
            self._chat._lbl_title.setText("作息对话")
            self._chat._user_input.setPlaceholderText("还没有个人管家，先到模型管理里配好。")
            return
        resolved = resolve_model_for_role(role, self._storage.load_models(), self._storage.load_config(), require_api_key=True)
        model_cfg = {str(key): str(value) for key, value in resolved.items()} if isinstance(resolved, dict) else {}
        hint = (
            "用户在作息页安排一天的时间表。他把原文发给你时，调用 mcp_tasks_routine_save，text 用原文，不要改写时间。"
            "name 用他说的住处或场景。说这周就 days=week，从他说的 start 排到周日；说再执行一个星期就 days=7。"
            "要沿用已经存好的方案时，先 mcp_tasks_routine_list，再 mcp_tasks_routine_apply。"
        )
        self._chat.configure(
            role_cfg=role,
            model_cfg=model_cfg,
            document_chat_key="routine:plan",
            document_context={"title": "作息", "chat_key": "routine:plan", "plain_text": hint},
            app_id="personal",
        )
        self._chat._lbl_title.setText("作息对话")
        self._chat._user_input.setPlaceholderText("把作息发给管家，例如：用现在的住处从明天再排一个星期")

    def _shift_month(self, delta: int) -> None:
        month = self._cursor.month - 1 + delta
        year = self._cursor.year + month // 12
        month = month % 12 + 1
        self._cursor = date(year, month, 1)
        self._paint_calendar()

    def _select_day(self, day: date) -> None:
        self._selected = day
        self._cursor = date(day.year, day.month, 1)
        self._paint_calendar()
        self._paint_day()

    def _paint_calendar(self) -> None:
        while self._cal_grid.count():
            item = self._cal_grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._month_label.setText(f"{self._cursor.year}年{self._cursor.month}月")
        mod = self._mod()
        filled = set()
        days = mod._routines(self._data)["days"]
        if isinstance(days, dict):
            filled = {key for key, row in days.items() if isinstance(row, dict) and row.get("blocks")}
        self._cal_grid.setRowStretch(0, 0)
        for col, label in enumerate("一二三四五六日"):
            head = QLabel(label)
            head.setAlignment(Qt.AlignCenter)
            head.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            head.setStyleSheet(label_css(FONT_XS, DS_MUTED))
            self._cal_grid.addWidget(head, 0, col)
        weeks = calendar.Calendar(firstweekday=0).monthdayscalendar(self._cursor.year, self._cursor.month)
        today = date.today()
        day_pad = "0px"
        for row_index, week in enumerate(weeks):
            self._cal_grid.setRowStretch(row_index + 1, 1)
            for col, day_num in enumerate(week):
                if not day_num:
                    blank = QLabel("")
                    blank.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
                    self._cal_grid.addWidget(blank, row_index + 1, col)
                    continue
                current = date(self._cursor.year, self._cursor.month, day_num)
                button = QPushButton(str(day_num))
                button.setFont(font(FONT_BODY))
                button.setMinimumSize(28, int(FONT_BODY * 1.6 + 4))
                button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
                button.setCursor(Qt.PointingHandCursor)
                key = current.isoformat()
                if current == self._selected:
                    button.setStyleSheet(button_css(FONT_BODY, "#FFFFFF", bg=DS_PRIMARY, border="none", padding=day_pad))
                elif current == today:
                    button.setStyleSheet(button_css(FONT_BODY, DS_TEXT, bg=DS_INPUT, border=f"1px solid {DS_PRIMARY}", padding=day_pad))
                elif key in filled:
                    button.setStyleSheet(button_css(FONT_BODY, "#F8FAFC", bg="#1E3A8A", border="none", padding=day_pad))
                else:
                    button.setStyleSheet(button_css(FONT_BODY, DS_TEXT, bg="transparent", border=f"1px solid {DS_BORDER}", padding=day_pad))
                if key in filled:
                    button.setToolTip("这一天已经有作息")
                button.clicked.connect(lambda _=False, picked=current: self._select_day(picked))
                self._cal_grid.addWidget(button, row_index + 1, col)

    def _open_scheme(self) -> None:
        dialog = self._ensure_scheme_dialog()
        self._paint_schemes()
        self._status.setText("")
        dialog.exec_()

    def _ensure_scheme_dialog(self) -> QDialog:
        existing = self._scheme_dialog
        if existing is not None:
            return existing
        dialog = QDialog(self)
        dialog.setObjectName("RoutineSchemeDialog")
        dialog.setWindowTitle("作息方案")
        dialog.setMinimumWidth(460)
        dialog.resize(480, 560)
        dialog.setStyleSheet(
            f"#RoutineSchemeDialog {{ background:{DS_CARD}; }}"
            f"#RoutineSchemeDialog QLabel {{ background:transparent; border:none; }}"
        )
        lay = QVBoxLayout(dialog)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(8)
        heading = QLabel("作息方案")
        heading.setStyleSheet(label_css(FONT_H3, DS_TEXT, weight=700))
        lay.addWidget(heading)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setObjectName("RoutineSchemeScroll")
        scroll.setMaximumHeight(int(FONT_BODY * 1.6 * 4 + 8))
        scroll.setStyleSheet("#RoutineSchemeScroll { background:transparent; border:none; }")
        host = QWidget()
        host.setObjectName("RoutineSchemeList")
        self._scheme_host = QVBoxLayout(host)
        self._scheme_host.setContentsMargins(0, 0, 0, 0)
        self._scheme_host.setSpacing(6)
        scroll.setWidget(host)
        lay.addWidget(scroll)
        self._name = QLineEdit()
        self._name.setPlaceholderText("方案名称，例如现在的住处")
        self._name.setFont(font(FONT_BODY))
        self._name.setMinimumHeight(int(FONT_BODY * 1.6 + 8))
        self._name.setStyleSheet(input_css(FONT_BODY, DS_TEXT, DS_INPUT, DS_BORDER))
        lay.addWidget(self._name)
        self._text = QPlainTextEdit()
        self._text.setPlaceholderText("7:00-7:20起床，7:20-8:30通勤+听力")
        self._text.setFont(font(FONT_BODY))
        self._text.setMinimumHeight(int(FONT_BODY * 1.6 * 5 + 16))
        self._text.setStyleSheet(input_css(FONT_BODY, DS_TEXT, DS_INPUT, DS_BORDER))
        lay.addWidget(self._text, 1)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        save = QPushButton("保存方案")
        apply_week = QPushButton("保存并排7天")
        for button, primary in ((save, False), (apply_week, True)):
            button.setFont(font(FONT_BODY))
            button.setMinimumHeight(int(FONT_BODY * 1.6 + 10))
            button.setCursor(Qt.PointingHandCursor)
            if primary:
                button.setStyleSheet(button_css(FONT_BODY, "#FFFFFF", bg=DS_PRIMARY, border="none"))
            else:
                button.setStyleSheet(button_css(FONT_BODY, DS_TEXT, bg=DS_INPUT, border=f"1px solid {DS_BORDER}"))
        save.clicked.connect(self._save_only)
        apply_week.clicked.connect(self._save_and_apply)
        actions.addWidget(save, 1)
        actions.addWidget(apply_week, 1)
        lay.addLayout(actions)
        self._status = QLabel("")
        self._status.setWordWrap(True)
        self._status.setStyleSheet(label_css(FONT_XS, "#93C5FD"))
        lay.addWidget(self._status)
        self._scheme_dialog = dialog
        return dialog

    def _paint_schemes(self) -> None:
        host = getattr(self, "_scheme_host", None)
        if host is None:
            return
        while host.count():
            item = self._scheme_host.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        schemes = [row for row in self._mod()._routines(self._data)["schemes"] if isinstance(row, dict)]
        schemes.sort(key=lambda row: str(row.get("created_at") or ""), reverse=True)
        if not schemes:
            empty = QLabel("还没有保存的作息方案。")
            empty.setWordWrap(True)
            empty.setStyleSheet(label_css(FONT_XS, DS_MUTED))
            self._scheme_host.addWidget(empty)
            return
        title = QLabel("已保存的方案")
        title.setStyleSheet(label_css(FONT_XS, DS_MUTED))
        self._scheme_host.addWidget(title)
        for scheme in schemes[:8]:
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(6)
            name = QLabel(str(scheme.get("name") or "未命名"))
            name.setMinimumWidth(0)
            name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            name.setStyleSheet(label_css(FONT_BODY, DS_TEXT))
            use = QPushButton("从这个日期排7天")
            use.setFont(font(FONT_XS))
            use.setMinimumHeight(int(FONT_XS * 1.6 + 8))
            use.setCursor(Qt.PointingHandCursor)
            use.setStyleSheet(button_css(FONT_XS, DS_TEXT, bg=DS_CARD, border=f"1px solid {DS_BORDER}", padding="4px 8px"))
            scheme_id = str(scheme.get("id") or "")
            use.clicked.connect(lambda _=False, sid=scheme_id: self._apply_saved(sid))
            lay.addWidget(name, 1)
            lay.addWidget(use, 0)
            self._scheme_host.addWidget(row)

    def _paint_day(self) -> None:
        while self._axis.count() > 1:
            item = self._axis.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        plan = self._mod().day_plan(self._data, self._selected.isoformat())
        weekday = "一二三四五六日"[self._selected.weekday()]
        self._day_title.setText(f"{self._selected.month}月{self._selected.day}日  周{weekday}")
        blocks: List[Dict[str, Any]] = list(plan.get("blocks") or [])
        scheme_name = str(plan.get("scheme_name") or "")
        if not blocks:
            self._day_meta.setText("这一天还没有作息。保存方案后，可以从这一天起排 7 天。")
            return
        self._day_meta.setText(scheme_name or "已排入这一天")
        for block in blocks:
            start = int(block.get("start_min") or 0)
            end = int(block.get("end_min") or start)
            minutes = max(1, end - start)
            card = QFrame()
            card.setObjectName("RoutineBlock")
            tone = _tone(str(block.get("title") or ""))
            card.setStyleSheet(f"#RoutineBlock {{ background:{tone}; border:none; border-radius:8px; }}")
            card.setMinimumHeight(max(int(FONT_BODY * 1.6 + 16), min(160, int(minutes * 0.7))))
            inner = QVBoxLayout(card)
            inner.setContentsMargins(10, 8, 10, 8)
            inner.setSpacing(2)
            clock = QLabel(f"{block.get('start')} – {block.get('end')}")
            clock.setStyleSheet(label_css(FONT_XS, "#E2E8F0"))
            title = QLabel(str(block.get("title") or ""))
            title.setWordWrap(True)
            title.setStyleSheet(label_css(FONT_BODY, "#FFFFFF"))
            inner.addWidget(clock)
            inner.addWidget(title)
            self._axis.insertWidget(self._axis.count() - 1, card)

    def _save_only(self) -> None:
        result = self._mod().save_scheme(self._data, self._text.toPlainText(), self._name.text())
        self._after_save(result, apply=False)

    def _save_and_apply(self) -> None:
        result = self._mod().save_scheme(self._data, self._text.toPlainText(), self._name.text())
        if not result.get("ok"):
            self._status.setText(str(result.get("error") or "没有保存"))
            return
        applied = self._mod().apply_scheme(
            self._data,
            scheme_id=str(result.get("scheme_id") or ""),
            start=self._selected.isoformat(),
            days=7,
        )
        self._after_save(applied if applied.get("ok") else result, apply=True, count=len(applied.get("days") or []))

    def _apply_saved(self, scheme_id: str) -> None:
        applied = self._mod().apply_scheme(self._data, scheme_id=scheme_id, start=self._selected.isoformat(), days=7)
        if not applied.get("ok"):
            self._status.setText(str(applied.get("error") or "没有排上"))
            return
        self._persist()
        self.reload()
        self._status.setText(f"已从 {self._selected.isoformat()} 排了 {len(applied.get('days') or [])} 天。")

    def _after_save(self, result: Dict[str, Any], apply: bool, count: int = 0) -> None:
        if not result.get("ok"):
            self._status.setText(str(result.get("error") or "没有保存"))
            return
        self._persist()
        self._text.clear()
        self.reload()
        if apply:
            self._status.setText(f"方案已保存，并从 {self._selected.isoformat()} 排了 {count} 天。")
        else:
            self._status.setText(f"已保存「{result.get('name') or '方案'}」。还没写进日历。")
