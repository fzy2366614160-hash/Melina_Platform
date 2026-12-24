"""个人系统：主任档案、长期计划、任务入口、数字人管家形象。

数据在 personal.json（后端 /api/personal），和任务系统分开存；计划步骤可以建成任务并关联。
"""

from __future__ import annotations

import os
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.budget.workers import run_worker
from app.apps.personal.workers import CallThread, PersonalLoadThread, PersonalMutateThread
from app.common.personal_client import personal_store
from app.common.storage import JsonStorage
from app.common.task_backend_client import TaskBackendClient
from app.common.typography import (
    FONT_BODY,
    FONT_EMPH,
    FONT_H3,
    FONT_PAGE,
    FONT_XS,
    button_css,
    font,
    input_css,
    label_css,
)

_BG = "#0F172A"
_CARD = "#111827"
_TEXT = "#E2E8F0"
_MUTED = "#94A3B8"
_ACCENT = "#93C5FD"
_INPUT = input_css(FONT_BODY, _TEXT, "#0B1220", "#334155")
_TABS = (
    ("profile", "档案"),
    ("life", "生活学习"),
    ("plans", "长期计划"),
    ("tasks", "任务"),
    ("routine", "作息"),
    ("personas", "管家"),
)


def _label(text: str, size: int = FONT_BODY, color: str = _TEXT, weight: int = 400) -> QLabel:
    w = QLabel(text)
    w.setWordWrap(True)
    w.setFont(font(size))
    w.setStyleSheet(label_css(size, color, weight=weight))
    w.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return w


def _button(text: str, kind: str = "plain") -> QPushButton:
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    b.setFont(font(FONT_BODY))
    b.setMinimumHeight(42)
    bg = {"primary": "#2563EB", "danger": "#7F1D1D", "ok": "#166534"}.get(kind, "#1E293B")
    b.setStyleSheet(button_css(FONT_BODY, "#FFFFFF" if kind != "plain" else _TEXT, bg=bg))
    return b


def _line(placeholder: str) -> QLineEdit:
    w = QLineEdit()
    w.setPlaceholderText(placeholder)
    w.setFont(font(FONT_BODY))
    w.setMinimumHeight(46)
    w.setStyleSheet(_INPUT)
    return w


def _text(placeholder: str, min_height: int = 88) -> QPlainTextEdit:
    w = QPlainTextEdit()
    w.setPlaceholderText(placeholder)
    w.setFont(font(FONT_BODY))
    w.setMinimumHeight(min_height)
    w.setStyleSheet(_INPUT)
    return w


def _combo(items: List[tuple]) -> QComboBox:
    w = QComboBox()
    w.setFont(font(FONT_BODY))
    w.setMinimumHeight(46)
    for value, label in items:
        w.addItem(label, value)
    return w


def _card() -> QFrame:
    f = QFrame()
    f.setObjectName("personalCard")
    return f


def _scroll(inner: QWidget) -> QScrollArea:
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setFrameShape(QFrame.NoFrame)
    s.setWidget(inner)
    return s


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.deleteLater()
        elif item.layout() is not None:
            _clear(item.layout())


def _select_data(combo: QComboBox, value: Any) -> None:
    idx = combo.findData(value)
    if idx >= 0:
        combo.setCurrentIndex(idx)


class PersonalAppWindow(QWidget):
    def __init__(
        self,
        storage: JsonStorage,
        shell: Any,
        parent: Optional[QWidget] = None,
        *,
        task_backend: Optional[TaskBackendClient] = None,
    ) -> None:
        super().__init__(parent)
        self._storage = storage
        self._shell = shell
        self._task_backend = task_backend
        self._store = personal_store()
        self._data: Dict[str, Any] = self._store.default_data()
        self._roles: List[Dict[str, Any]] = []
        self._workers: list = []
        self._plan_id = ""
        self._persona_id = ""
        self._today_board = None
        self.setObjectName("PersonalAppRoot")
        self.setStyleSheet(
            f"#PersonalAppRoot {{ background:{_BG}; }}"
            f"#PersonalAppRoot #personalCard {{ background:{_CARD}; border:none; border-radius:12px; }}"
            "#PersonalAppRoot QScrollArea { background:transparent; border:none; }"
            "#PersonalAppRoot QScrollArea > QWidget > QWidget { background:transparent; }"
            f"#PersonalAppRoot QListWidget {{ background:{_CARD}; color:{_TEXT}; border:none; border-radius:12px; padding:6px; }}"
            "#PersonalAppRoot QListWidget::item { padding:10px 8px; border-radius:8px; }"
            "#PersonalAppRoot QListWidget::item:selected { background:#1D4ED8; color:#FFFFFF; }"
            f"#PersonalAppRoot QComboBox {{ background:#0B1220; color:{_TEXT}; border:1px solid #334155;"
            " border-radius:8px; padding:6px 10px; }"
            f"#PersonalAppRoot QComboBox QAbstractItemView {{ background:{_CARD}; color:{_TEXT};"
            " selection-background-color:#1D4ED8; }"
            f"#PersonalAppRoot QCheckBox {{ color:{_TEXT}; spacing:8px; background:transparent; }}"
            "#PersonalAppRoot QCheckBox::indicator { width:18px; height:18px; }"
            "#PersonalAppRoot QSplitter::handle { background:#334155; }"
            "#PersonalAppRoot QScrollBar:vertical { width:12px; background:transparent; margin:0; }"
            "#PersonalAppRoot QScrollBar::handle:vertical { background:#334155; border-radius:4px; min-height:40px; }"
            "#PersonalAppRoot QScrollBar::add-line:vertical, #PersonalAppRoot QScrollBar::sub-line:vertical { height:0; }"
        )
        self._tasks_data: Optional[Dict[str, Any]] = None
        self._task_loading = False
        self._profile_editing = False
        self._life_editing = False
        self._build()
        self.reload()

    # ---- 框架 ----

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        head = QHBoxLayout()
        title = _label("个人系统", FONT_PAGE, _TEXT, 700)
        head.addWidget(title, 1)
        self._status = _label("", FONT_XS, _ACCENT)
        self._status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        head.addWidget(self._status, 2)
        root.addLayout(head)
        tabs = QHBoxLayout()
        tabs.setSpacing(8)
        self._tab_buttons: Dict[str, QPushButton] = {}
        for key, label in _TABS:
            b = _button(label)
            b.setCheckable(True)
            b.setStyleSheet(
                button_css(FONT_BODY, _TEXT, bg="#1E293B")
                + "QPushButton:checked { background:#1D4ED8; color:#FFFFFF; }"
            )
            b.clicked.connect(lambda _=False, k=key: self._show_tab(k))
            self._tab_buttons[key] = b
            tabs.addWidget(b, 1)
        root.addLayout(tabs)
        self._stack = QStackedWidget()
        self._pages: Dict[str, QWidget] = {
            "profile": self._build_profile(),
            "life": self._build_life(),
            "plans": self._build_plans(),
            "tasks": self._build_tasks(),
            "routine": self._build_routine_host(),
            "personas": self._build_personas(),
        }
        for page in self._pages.values():
            self._stack.addWidget(page)
        root.addWidget(self._stack, 1)
        self._show_tab("profile")

    def _show_tab(self, key: str) -> None:
        for k, b in self._tab_buttons.items():
            b.setChecked(k == key)
        self._stack.setCurrentWidget(self._pages[key])
        if key == "tasks":
            self._ensure_today_board()
        if key == "routine":
            self._ensure_routine_page()

    def _build_routine_host(self) -> QWidget:
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self._routine_panel = None
        return host

    def _ensure_routine_page(self) -> None:
        if getattr(self, "_routine_panel", None) is not None:
            self._routine_panel.reload()
            return
        from app.apps.tasks.routine_panel import RoutinePanel

        host = self._pages["routine"]
        panel = RoutinePanel(self._storage, parent=host, task_backend=self._task_backend)
        host.layout().addWidget(panel)
        self._routine_panel = panel

    def _say(self, text: str) -> None:
        self._status.setText(text)

    def show_status(self, text: str) -> None:
        self._say(text)

    def _ask(self, text: str) -> None:
        if hasattr(self._shell, "ask_agent"):
            self._shell.ask_agent(text)
            self._say("已交给管家。")

    def reload(self) -> None:
        storage = self._storage
        worker = PersonalLoadThread(storage.data_dir, lambda _data: storage.load_system_roles())
        worker.loaded.connect(self._on_loaded)
        worker.failed.connect(self._say)
        run_worker(self._workers, worker)

    def _on_loaded(self, data: object, roles: object) -> None:
        self._data = data if isinstance(data, dict) else self._store.default_data()
        if isinstance(roles, list):
            self._roles = [r for r in roles if isinstance(r, dict)]
        self._render_all()

    def _mutate(self, fn: Callable[[Dict[str, Any]], Optional[str]], *, notify_shell: bool = False) -> None:
        worker = PersonalMutateThread(self._storage.data_dir, fn)

        def done(data: object, message: str) -> None:
            self._data = data if isinstance(data, dict) else self._data
            self._render_all()
            if message:
                self._say(message)
            if notify_shell and hasattr(self._shell, "on_personal_changed"):
                self._shell.on_personal_changed(from_window=True)

        worker.done.connect(done)
        worker.failed.connect(self._say)
        run_worker(self._workers, worker)

    def _render_all(self) -> None:
        self._render_profile()
        self._render_life()
        self._render_plans()
        self._render_personas()

    # ---- 我的档案 ----

    def _build_profile(self) -> QWidget:
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 12, 0)
        lay.setSpacing(14)
        tools = QHBoxLayout()
        tools.setSpacing(8)
        self._profile_edit_btn = _button("编辑")
        self._profile_edit_btn.clicked.connect(self._toggle_profile_edit)
        tools.addWidget(self._profile_edit_btn, 1)
        export = _button("导出文字简历")
        export.clicked.connect(self._export_resume)
        tools.addWidget(export, 1)
        lay.addLayout(tools)
        materials = QHBoxLayout()
        materials.setSpacing(8)
        bring = _button("导入材料")
        bring.clicked.connect(self._import_material)
        materials.addWidget(bring, 1)
        template = _button("导入模板")
        template.clicked.connect(self._import_template)
        materials.addWidget(template, 1)
        fill = _button("填入模板")
        fill.clicked.connect(self._fill_template)
        materials.addWidget(fill, 1)
        lay.addLayout(materials)
        self._profile_read = QWidget()
        self._profile_read_host = QVBoxLayout(self._profile_read)
        self._profile_read_host.setContentsMargins(0, 0, 0, 0)
        self._profile_read_host.setSpacing(14)
        lay.addWidget(self._profile_read)
        self._profile_edit_box = QWidget()
        edit = QVBoxLayout(self._profile_edit_box)
        edit.setContentsMargins(0, 0, 0, 0)
        edit.setSpacing(10)
        edit.addWidget(_label("总体印象", FONT_XS, _MUTED))
        self._impression_edit = _text("管家怎么理解你。保存后旧印象会留档。", 96)
        edit.addWidget(self._impression_edit)
        self._section_edits: Dict[str, QPlainTextEdit] = {}
        for key, title in self._store.SECTIONS.items():
            edit.addWidget(_label(title, FONT_XS, _MUTED))
            box = _text(f"写{title}", 96)
            self._section_edits[key] = box
            edit.addWidget(box)
        save_row = QHBoxLayout()
        save = _button("保存", "ok")
        save.clicked.connect(self._save_profile)
        save_row.addWidget(save, 1)
        cancel = _button("取消")
        cancel.clicked.connect(self._cancel_profile_edit)
        save_row.addWidget(cancel, 1)
        edit.addLayout(save_row)
        self._profile_edit_box.setVisible(False)
        lay.addWidget(self._profile_edit_box)
        ask_row = QHBoxLayout()
        ask_row.setSpacing(8)
        self._profile_ask = _line("用一句话告诉管家怎么改，例如：把英语口语写进我会什么")
        ask_row.addWidget(self._profile_ask, 1)
        ask = _button("交给管家", "primary")
        ask.clicked.connect(self._ask_profile)
        self._profile_ask.returnPressed.connect(self._ask_profile)
        ask_row.addWidget(ask, 0)
        lay.addLayout(ask_row)
        lay.addStretch(1)
        return _scroll(inner)

    def _render_profile(self) -> None:
        if self._profile_editing:
            return
        _clear(self._profile_read_host)
        profile = self._data.get("profile") or {}
        self._profile_read_host.addWidget(self._resume_block(
            "总体印象",
            str(profile.get("impression") or "").strip() or "还没有总体印象。可以编辑，也可以交给管家整理。",
            str(profile.get("impression_at") or ""),
        ))
        sections = profile.get("sections") or {}
        for key, title in self._store.SECTIONS.items():
            raw = sections.get(key) if isinstance(sections.get(key), dict) else {}
            self._profile_read_host.addWidget(self._resume_block(
                title,
                str((raw or {}).get("text") or "").strip() or "还没写。",
                str((raw or {}).get("updated_at") or ""),
            ))

    def _resume_block(self, title: str, body: str, updated_at: str) -> QWidget:
        card = _card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 14, 18, 14)
        cl.setSpacing(8)
        cl.addWidget(_label(title, FONT_H3, _TEXT, 700))
        text = _label(body, FONT_BODY, _TEXT)
        text.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        cl.addWidget(text)
        if updated_at:
            cl.addWidget(_label(updated_at[:16].replace("T", " "), FONT_XS, _MUTED))
        return card

    def _toggle_profile_edit(self) -> None:
        self._profile_editing = True
        profile = self._data.get("profile") or {}
        self._impression_edit.setPlainText(str(profile.get("impression") or ""))
        sections = profile.get("sections") or {}
        for key, box in self._section_edits.items():
            raw = sections.get(key) if isinstance(sections.get(key), dict) else {}
            box.setPlainText(str((raw or {}).get("text") or ""))
        self._profile_read.setVisible(False)
        self._profile_edit_box.setVisible(True)
        self._profile_edit_btn.setEnabled(False)

    def _cancel_profile_edit(self) -> None:
        self._profile_editing = False
        self._profile_edit_box.setVisible(False)
        self._profile_read.setVisible(True)
        self._profile_edit_btn.setEnabled(True)
        self._render_profile()

    def _save_profile(self) -> None:
        store = self._store
        impression = self._impression_edit.toPlainText().strip()
        sections = {key: box.toPlainText().strip() for key, box in self._section_edits.items()}

        def fn(data: Dict[str, Any]) -> str:
            if impression:
                store.set_impression(data, impression, source="user")
            elif str((data.get("profile") or {}).get("impression") or "").strip():
                data["profile"]["impression"] = ""
            for key, text in sections.items():
                store.set_section(data, key, text, mode="replace")
            return "档案已保存。"

        self._cancel_profile_edit()
        self._mutate(fn)

    def _ask_profile(self) -> None:
        hint = self._profile_ask.text().strip()
        if hint:
            text = (
                "请按这个要求修改我的档案（我会什么、学历、经历、项目与成果），"
                f"只做我提到的改动，其余内容保留：{hint}"
            )
        else:
            text = "请根据你已了解的情况，补全我的档案：我会什么、学历、经历、项目与成果。只补充，不要删已有内容。"
        self._profile_ask.clear()
        self._ask(text)

    def _export_resume(self) -> None:
        from app.common import shared_modules

        resume = shared_modules.load("resume_store")
        folder = resume.write_markdown(self._storage.data_dir, self._data.get("profile") or {})
        self._say(f"文字简历已写入 {folder}")

    def _import_material(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "导入个人材料",
            "",
            "文字材料 (*.docx *.pdf *.txt *.md *.html *.htm *.rtf)",
        )
        if not path:
            return
        from app.common.resume_client import ingest_material

        self._say("正在读取材料，并交给模型总结。")
        worker = CallThread(lambda: ingest_material(path))
        worker.done.connect(self._on_material_done)
        worker.failed.connect(self._say)
        run_worker(self._workers, worker)

    def _on_material_done(self, result: object) -> None:
        payload = result if isinstance(result, dict) else {}
        if not payload.get("ok"):
            self._say(str(payload.get("error") or "材料没有写入档案"))
            return
        self.reload()
        self._say(str(payload.get("message") or "已写入档案。"))

    def _import_template(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入 PPT 模板", "", "PowerPoint (*.pptx)")
        if not path:
            return
        from app.common.resume_client import remember_template

        saved = remember_template(self._storage.data_dir, path)
        self._say(f"模板已保存。模板里写 {{{{skills}}}} 这类占位，或点填入模板让模型改原文。位置：{saved}")

    def _fill_template(self) -> None:
        from app.common.resume_client import fill_saved_template

        data_dir = self._storage.data_dir
        profile = dict(self._data.get("profile") or {})
        self._say("正在把简历写进模板。")
        worker = CallThread(lambda: fill_saved_template(data_dir, profile))
        worker.done.connect(self._on_material_done)
        worker.failed.connect(self._say)
        run_worker(self._workers, worker)

    # ---- 生活与学习 ----

    def _build_life(self) -> QWidget:
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 12, 0)
        lay.setSpacing(14)
        head = QHBoxLayout()
        head.addWidget(_label("生活、学习和喜好记在这里，不进简历。", FONT_BODY, _MUTED), 1)
        self._life_edit_btn = _button("编辑")
        self._life_edit_btn.clicked.connect(self._toggle_life_edit)
        head.addWidget(self._life_edit_btn, 0)
        lay.addLayout(head)
        self._life_read = QWidget()
        self._life_host = QVBoxLayout(self._life_read)
        self._life_host.setContentsMargins(0, 0, 0, 0)
        self._life_host.setSpacing(14)
        lay.addWidget(self._life_read)
        row = QHBoxLayout()
        row.setSpacing(8)
        self._life_facet = _combo([(k, self._store.FACETS[k]) for k in self._store.LIFE_FACETS])
        self._life_facet.setMinimumWidth(140)
        row.addWidget(self._life_facet, 0)
        self._life_entry = _line("补一条，例如：晚上不安排会")
        row.addWidget(self._life_entry, 1)
        add = _button("记下", "primary")
        add.clicked.connect(self._add_life_note)
        self._life_entry.returnPressed.connect(self._add_life_note)
        row.addWidget(add, 0)
        lay.addLayout(row)
        lay.addStretch(1)
        return _scroll(inner)

    def _render_life(self) -> None:
        _clear(self._life_host)
        facets = (self._data.get("profile") or {}).get("facets") or {}
        for key in self._store.LIFE_FACETS:
            notes = facets.get(key) or []
            card = _card()
            cl = QVBoxLayout(card)
            cl.setContentsMargins(18, 14, 18, 14)
            cl.setSpacing(8)
            cl.addWidget(_label(self._store.FACETS[key], FONT_H3, _TEXT, 700))
            if not notes:
                cl.addWidget(_label("还没有记录。", FONT_BODY, _MUTED))
            else:
                lines = [str(n.get("text") or "").strip() for n in notes if str(n.get("text") or "").strip()]
                cl.addWidget(_label("\n".join(lines), FONT_BODY, _TEXT))
            if self._life_editing:
                for note in notes:
                    nid = str(note.get("id") or "")
                    if not nid:
                        continue
                    rm = _button("删除这条")
                    rm.clicked.connect(lambda _=False, k=key, n=nid: self._remove_note(k, n))
                    cl.addWidget(rm)
            self._life_host.addWidget(card)

    def _toggle_life_edit(self) -> None:
        self._life_editing = not self._life_editing
        self._life_edit_btn.setText("完成" if self._life_editing else "编辑")
        self._render_life()

    def _add_life_note(self) -> None:
        text = self._life_entry.text().strip()
        facet = str(self._life_facet.currentData() or "life")
        if not text:
            return
        store = self._store

        def fn(data: Dict[str, Any]) -> str:
            r = store.add_note(data, facet, text, source="user")
            return "这条已经有了。" if r.get("duplicate") else "已记下。"

        self._life_entry.clear()
        self._mutate(fn)

    def _remove_note(self, facet: str, note_id: str) -> None:
        store = self._store
        self._mutate(lambda data: "已删除。" if store.remove_note(data, facet, note_id) else "没找到这条。")

    # ---- 长期计划 ----

    def _build_plans(self) -> QWidget:
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(10)
        self._plan_list = QListWidget()
        self._plan_list.setFont(font(FONT_BODY))
        self._plan_list.currentItemChanged.connect(self._on_plan_selected)
        left.addWidget(self._plan_list, 1)
        form = _card()
        fl = QVBoxLayout(form)
        fl.setContentsMargins(14, 12, 14, 12)
        fl.setSpacing(8)
        fl.addWidget(_label("新计划", FONT_EMPH, _TEXT, 600))
        self._plan_title = _line("计划名，例如：英语口语到能开会")
        fl.addWidget(self._plan_title)
        self._plan_goal = _text("想达到什么样子、有什么限制", 80)
        fl.addWidget(self._plan_goal)
        self._plan_horizon = _combo([(h, h) for h in self._store.HORIZONS])
        fl.addWidget(self._plan_horizon)
        row = QHBoxLayout()
        create = _button("建空计划")
        create.clicked.connect(self._create_plan)
        row.addWidget(create, 1)
        ai = _button("让管家出方案", "primary")
        ai.clicked.connect(self._ask_plan)
        row.addWidget(ai, 1)
        fl.addLayout(row)
        left.addWidget(form, 0)
        left_host = QWidget()
        left_host.setLayout(left)
        left_host.setMinimumWidth(340)
        left_host.setMaximumWidth(460)
        lay.addWidget(left_host, 0)
        detail = QWidget()
        self._plan_detail = QVBoxLayout(detail)
        self._plan_detail.setContentsMargins(0, 0, 8, 0)
        self._plan_detail.setSpacing(10)
        lay.addWidget(_scroll(detail), 1)
        return page

    def _render_plans(self) -> None:
        plans = self._data.get("plans") or []
        self._plan_list.blockSignals(True)
        self._plan_list.clear()
        selected = None
        for plan in plans:
            steps = plan.get("steps") or []
            done = sum(1 for s in steps if s.get("status") == "done")
            mark = "已完成 · " if plan.get("status") == "done" else ""
            item = QListWidgetItem(f"{mark}{plan.get('title')}\n{plan.get('horizon') or ''} · {done}/{len(steps)} 步")
            item.setData(Qt.UserRole, plan.get("id"))
            self._plan_list.addItem(item)
            if plan.get("id") == self._plan_id:
                selected = item
        if selected is None and self._plan_list.count():
            selected = self._plan_list.item(0)
        if selected is not None:
            self._plan_list.setCurrentItem(selected)
            self._plan_id = str(selected.data(Qt.UserRole) or "")
        else:
            self._plan_id = ""
        self._plan_list.blockSignals(False)
        self._render_plan_detail()

    def _on_plan_selected(self, item: Optional[QListWidgetItem], _prev=None) -> None:
        self._plan_id = str(item.data(Qt.UserRole) or "") if item is not None else ""
        self._render_plan_detail()

    def _render_plan_detail(self) -> None:
        _clear(self._plan_detail)
        plan = self._store.find_plan(self._data, self._plan_id) if self._plan_id else None
        if plan is None:
            self._plan_detail.addWidget(
                _label("还没有长期计划。左边写下目标，让管家出方案，或者直接对右侧数字人说。", FONT_BODY, _MUTED)
            )
            self._plan_detail.addStretch(1)
            return
        self._plan_detail.addWidget(_label(str(plan.get("title") or ""), FONT_H3, _TEXT, 700))
        if plan.get("goal"):
            self._plan_detail.addWidget(_label(str(plan.get("goal")), FONT_BODY, "#CBD5E1"))
        self._plan_detail.addWidget(
            _label(f"{plan.get('horizon') or ''} · 建于 {str(plan.get('created_at') or '')[:10]}", FONT_XS, _MUTED)
        )
        for step in plan.get("steps") or []:
            self._plan_detail.addWidget(self._step_card(plan, step))
        add_row = QHBoxLayout()
        entry = _line("加一步")
        add_row.addWidget(entry, 1)
        add = _button("添加", "primary")
        pid = str(plan.get("id"))
        add.clicked.connect(lambda _=False, e=entry: self._add_step(pid, e))
        entry.returnPressed.connect(lambda e=entry: self._add_step(pid, e))
        add_row.addWidget(add, 0)
        self._plan_detail.addLayout(add_row)
        actions = QHBoxLayout()
        more = _button("让管家补全步骤", "primary")
        more.clicked.connect(
            lambda: self._ask(f"看一下我的长期计划「{plan.get('title')}」，补上缺的分步计划，直接加进去。")
        )
        actions.addWidget(more, 1)
        delete = _button("删除这个计划", "danger")
        delete.clicked.connect(lambda: self._delete_plan(pid, str(plan.get("title") or "")))
        actions.addWidget(delete, 1)
        self._plan_detail.addLayout(actions)
        self._plan_detail.addStretch(1)

    def _step_card(self, plan: Dict[str, Any], step: Dict[str, Any]) -> QWidget:
        card = _card()
        cl = QHBoxLayout(card)
        cl.setContentsMargins(14, 10, 14, 10)
        cl.setSpacing(10)
        body = QVBoxLayout()
        body.addWidget(_label(str(step.get("title") or ""), FONT_BODY, _TEXT, 600))
        meta = []
        if step.get("detail"):
            meta.append(str(step.get("detail")))
        if step.get("due"):
            meta.append(f"建议 {step.get('due')} 前")
        if step.get("task_id"):
            meta.append("已建成任务")
        if meta:
            body.addWidget(_label(" · ".join(meta), FONT_XS, _MUTED))
        cl.addLayout(body, 1)
        status = _combo(list(self._store.STEP_STATUS.items()))
        _select_data(status, step.get("status") or "todo")
        pid, sid = str(plan.get("id")), str(step.get("id"))
        status.currentIndexChanged.connect(
            lambda _i, c=status: self._set_step_status(pid, sid, str(c.currentData()))
        )
        cl.addWidget(status, 0)
        if not step.get("task_id"):
            to_task = _button("建成任务")
            to_task.clicked.connect(lambda: self._step_to_task(pid, sid))
            cl.addWidget(to_task, 0)
        return card

    def _create_plan(self) -> None:
        title = self._plan_title.text().strip()
        if not title:
            self._say("先写计划名。")
            return
        goal = self._plan_goal.toPlainText().strip()
        horizon = str(self._plan_horizon.currentData())
        store = self._store

        def fn(data: Dict[str, Any]) -> str:
            r = store.create_plan(data, title, goal, horizon, source="user")
            self._plan_id = str(r.get("plan_id") or "")
            return "计划已建。"

        self._plan_title.clear()
        self._plan_goal.clear()
        self._mutate(fn)

    def _ask_plan(self) -> None:
        title = self._plan_title.text().strip()
        goal = self._plan_goal.toPlainText().strip()
        if not title and not goal:
            self._say("先写下目标，管家才好出方案。")
            return
        horizon = str(self._plan_horizon.currentData())
        self._ask(
            f"帮我做一个{horizon}计划「{title or goal[:20]}」。目标：{goal or title}。"
            "结合你对我的了解拆成分步计划，直接建好，再简单说说思路。"
        )

    def _add_step(self, plan_id: str, entry: QLineEdit) -> None:
        text = entry.text().strip()
        if not text:
            return
        store = self._store
        self._mutate(lambda data: "已加上。" if store.add_steps(data, plan_id, [text]).get("added") else "这一步已经有了。")

    def _set_step_status(self, plan_id: str, step_id: str, status: str) -> None:
        store = self._store
        self._mutate(lambda data: (store.update_step(data, plan_id, step_id, status), "状态已改。")[1])

    def _step_to_task(self, plan_id: str, step_id: str) -> None:
        from app.common.agent.task_tools import TaskMcpRuntime

        store = self._store
        runtime = TaskMcpRuntime(self._storage.base_dir)

        def create_task(fields: Dict[str, Any]) -> Optional[str]:
            created = runtime.create_task(fields)
            task = created.get("task") if isinstance(created, dict) else None
            return str(task.get("id")) if isinstance(task, dict) and task.get("id") else None

        def fn(data: Dict[str, Any]) -> str:
            r = store.link_step_task(data, plan_id, step_id, create_task)
            if not r.get("ok"):
                return str(r.get("error") or "没建成")
            return "这一步已经是任务了。" if r.get("already") else "已建成任务，任务管理和今日任务里都能看到。"

        self._mutate(fn)
        if hasattr(self._shell, "refresh_today_board"):
            self._shell.refresh_today_board()

    def _delete_plan(self, plan_id: str, title: str) -> None:
        ok = QMessageBox.question(self, "删除计划", f"删除计划「{title}」？已经建成的任务不会删。")
        if ok != QMessageBox.Yes:
            return
        store = self._store
        self._plan_id = ""
        self._mutate(lambda data: "计划已删除。" if store.delete_plan(data, plan_id).get("ok") else "没找到这个计划。")

    # ---- 任务 ----

    def _build_tasks(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        row_host = QWidget()
        row = QHBoxLayout(row_host)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        row.addWidget(self._build_today_write(), 1)
        row.addWidget(self._build_today_log(), 1)
        outer.addWidget(row_host, 1)
        return page

    def _build_today_write(self) -> QWidget:
        card = _card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        lay.addWidget(_label("今日任务", FONT_H3, _TEXT, 700))
        self._today_paste = _text("一行一件事。工作写成 (工)，或在句尾写「工作」。拿不准归哪条时，到小窗口任务系统里选。", 120)
        self._today_paste.setMaximumHeight(168)
        lay.addWidget(self._today_paste, 0)
        write = _button("写入今日任务", "primary")
        write.clicked.connect(self._write_today)
        lay.addWidget(write)
        self._today_list_host = QVBoxLayout()
        self._today_list_host.setSpacing(8)
        list_inner = QWidget()
        list_inner.setLayout(self._today_list_host)
        scroll = _scroll(list_inner)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(scroll, 1)
        return card

    def _build_today_log(self) -> QWidget:
        card = _card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        lay.addWidget(_label("做了什么", FONT_H3, _TEXT, 700))
        self._did_text = _text("写下来。如果对得上左边的今日任务，可以同时标成已完成。", 160)
        lay.addWidget(self._did_text, 1)
        self._did_done = QCheckBox("这条已经完成")
        self._did_done.setFont(font(FONT_BODY))
        self._did_done.setMinimumHeight(36)
        lay.addWidget(self._did_done)
        note = _button("记下", "primary")
        note.clicked.connect(self._log_did)
        lay.addWidget(note)
        ask = _button("让管家排一下今天")
        ask.clicked.connect(
            lambda: self._ask("看一下我今天的任务和进行中的长期计划，帮我排一下今天先做什么，说清楚理由。")
        )
        lay.addWidget(ask)
        return card

    def _ensure_today_board(self) -> None:
        if self._tasks_data is None and not self._task_loading:
            self._load_tasks()
            return
        self._render_today()

    def _load_tasks(self) -> None:
        self._task_loading = True
        storage = self._storage
        backend = self._task_backend

        def load() -> object:
            from app.common.tasks_store import load_tasks_data

            data, _src = load_tasks_data(storage, backend)
            return data

        worker = CallThread(load)
        worker.done.connect(self._on_tasks_loaded)
        worker.failed.connect(self._on_tasks_failed)
        run_worker(self._workers, worker)

    def _on_tasks_failed(self, message: str) -> None:
        self._task_loading = False
        self._say(message or "任务没有加载出来。")

    def _on_tasks_loaded(self, data: object) -> None:
        self._task_loading = False
        self._tasks_data = data if isinstance(data, dict) else {"version": 1, "tasks": []}
        self._render_today()

    def refresh_tasks(self) -> None:
        self._tasks_data = None
        self._load_tasks()

    def _write_today(self) -> None:
        text = self._today_paste.toPlainText().strip()
        if not text:
            self._say("先写下今天要做的事。")
            return
        if not isinstance(self._tasks_data, dict):
            self._say("任务数据还在加载。")
            return
        from app.apps.tasks.day_board_bridge import day_board

        result = day_board().capture_inbox(self._tasks_data, text)
        if not result.get("count"):
            self._say("没有认出要添加的内容。")
            return
        self._today_paste.clear()
        self._persist_tasks("已添加。归到哪条如果拿不准，会在小窗口「任务系统」里问你。", then=self._start_task_maintain)

    def _log_did(self) -> None:
        text = self._did_text.toPlainText().strip()
        if not text:
            self._say("先写做了什么。")
            return
        if not isinstance(self._tasks_data, dict):
            self._say("任务数据还在加载。")
            return
        from app.apps.tasks.day_board_bridge import day_board

        done = self._did_done.isChecked()
        result = day_board().log_work(self._tasks_data, text, completed=done)
        self._did_text.clear()
        self._did_done.setChecked(False)
        if done and result.get("action") == "complete_task":
            msg = f"已记下，并把「{result.get('title') or ''}」标成完成。"
        elif done:
            msg = "已记下。没有对上未完成的今日任务，所以没有改完成状态。"
        else:
            msg = "已记下。"
        self._persist_tasks(msg)

    def _start_task_maintain(self) -> None:
        from app.apps.tasks.task_filing import MaintainThread

        worker = MaintainThread(self._storage, self._task_backend)
        worker.done.connect(lambda _result: self.refresh_tasks())
        worker.failed.connect(self._say)
        run_worker(self._workers, worker)

    def _persist_tasks(self, message: str, *, then: Optional[Callable[[], None]] = None) -> None:
        storage = self._storage
        backend = self._task_backend
        data = self._tasks_data or {}

        def save() -> object:
            from app.common.tasks_store import save_tasks_data

            ok, where = save_tasks_data(storage, data, backend)
            return {"ok": ok, "where": where}

        worker = CallThread(save)

        def done(_result: object) -> None:
            self._render_today()
            if hasattr(self._shell, "refresh_today_board"):
                self._shell.refresh_today_board()
            self._say(message)
            if then is not None:
                then()

        worker.done.connect(done)
        worker.failed.connect(self._say)
        run_worker(self._workers, worker)

    def _render_today(self) -> None:
        if not hasattr(self, "_today_list_host"):
            return
        _clear(self._today_list_host)
        if not isinstance(self._tasks_data, dict):
            self._today_list_host.addWidget(_label("任务还在加载。", FONT_BODY, _MUTED))
            return
        from app.apps.tasks.day_board_bridge import day_board

        board = day_board().list_today(self._tasks_data)
        rows = board.get("rows") or []
        if not rows:
            self._today_list_host.addWidget(_label("今天还没有任务。", FONT_BODY, _MUTED))
            return
        for row in rows:
            title = str(row.get("title") or "")
            mark = "已完成" if row.get("done") else ("延续" if row.get("carried") else "进行中")
            bits = [f"{title}　{mark}"]
            subs = []
            for sub in row.get("subtasks") or []:
                flag = "完成" if sub.get("done") else "未完成"
                subs.append(f"· {sub.get('title') or ''}（{flag}）")
            if subs:
                bits.append("\n".join(subs))
            color = _MUTED if row.get("done") else _TEXT
            self._today_list_host.addWidget(_label("\n".join(bits), FONT_BODY, color))

    # ---- 数字人管家 ----

    def _build_personas(self) -> QWidget:
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(10)
        self._persona_list = QListWidget()
        self._persona_list.setFont(font(FONT_BODY))
        self._persona_list.currentItemChanged.connect(self._on_persona_selected)
        left.addWidget(self._persona_list, 1)
        new_btn = _button("新建形象", "primary")
        new_btn.clicked.connect(self._new_persona)
        left.addWidget(new_btn)
        from_roles = _button("把已有 AI 角色都建成形象")
        from_roles.clicked.connect(self._personas_from_roles)
        left.addWidget(from_roles)
        studio = _button("去模型管理调角色")
        studio.clicked.connect(self._open_role_studio)
        left.addWidget(studio)
        left_host = QWidget()
        left_host.setLayout(left)
        left_host.setMinimumWidth(300)
        left_host.setMaximumWidth(400)
        lay.addWidget(left_host, 0)

        inner = QWidget()
        form = QVBoxLayout(inner)
        form.setContentsMargins(0, 0, 8, 0)
        form.setSpacing(10)
        form.addWidget(_label("名字", FONT_XS, _MUTED))
        self._p_name = _line("例如：小林")
        form.addWidget(self._p_name)
        form.addWidget(_label("绑定的 AI 角色（决定他的专业和提示词）", FONT_XS, _MUTED))
        self._p_role = _combo([])
        form.addWidget(self._p_role)
        form.addWidget(_label("情绪基调", FONT_XS, _MUTED))
        self._p_emotion = _combo(list(self._store.EMOTIONS.items()))
        form.addWidget(self._p_emotion)
        form.addWidget(_label("音色", FONT_XS, _MUTED))
        self._p_voice = _combo(list(self._store.VOICES))
        form.addWidget(self._p_voice)
        form.addWidget(_label("负责的工作", FONT_XS, _MUTED))
        self._p_duties = _text("例如：工作日报、任务跟进、提醒我休息", 80)
        form.addWidget(self._p_duties)
        form.addWidget(_label("形象设定", FONT_XS, _MUTED))
        self._p_appearance = _text("例如：三十岁左右，干练，说话利落", 80)
        form.addWidget(self._p_appearance)
        pic_row = QHBoxLayout()
        self._p_portrait = _label("还没有照片", FONT_XS, _MUTED)
        pic_row.addWidget(self._p_portrait, 1)
        pick = _button("选照片")
        pick.clicked.connect(self._pick_portrait)
        pic_row.addWidget(pick, 0)
        form.addLayout(pic_row)
        actions = QHBoxLayout()
        save = _button("保存", "ok")
        save.clicked.connect(self._save_persona)
        actions.addWidget(save, 1)
        active = _button("设为当前管家", "primary")
        active.clicked.connect(self._set_active_persona)
        actions.addWidget(active, 1)
        form.addLayout(actions)
        actions2 = QHBoxLayout()
        talk = _button("和他对话", "primary")
        talk.clicked.connect(self._talk_to_persona)
        actions2.addWidget(talk, 1)
        delete = _button("删除形象", "danger")
        delete.clicked.connect(self._delete_persona)
        actions2.addWidget(delete, 1)
        form.addLayout(actions2)
        form.addStretch(1)
        lay.addWidget(_scroll(inner), 1)
        self._pending_portrait = ""
        return page

    def _render_personas(self) -> None:
        self._p_role.blockSignals(True)
        current_role = self._p_role.currentData()
        self._p_role.clear()
        for r in self._roles:
            self._p_role.addItem(str(r.get("name") or r.get("id")), str(r.get("id") or ""))
        if current_role:
            _select_data(self._p_role, current_role)
        self._p_role.blockSignals(False)
        active_id = str(self._data.get("active_persona_id") or "")
        self._persona_list.blockSignals(True)
        self._persona_list.clear()
        selected = None
        for p in self._data.get("personas") or []:
            mark = "当前 · " if p.get("id") == active_id else ""
            emotion = self._store.EMOTIONS.get(str(p.get("emotion") or "calm"), "")
            item = QListWidgetItem(f"{mark}{p.get('name')}\n{emotion} · {self._role_name(str(p.get('role_id') or ''))}")
            item.setData(Qt.UserRole, p.get("id"))
            self._persona_list.addItem(item)
            if p.get("id") == self._persona_id:
                selected = item
        if selected is None and self._persona_list.count():
            selected = self._persona_list.item(0)
        self._persona_list.blockSignals(False)
        if selected is not None:
            self._persona_list.setCurrentItem(selected)
            self._on_persona_selected(selected)
        elif not self._persona_id:
            self._fill_persona_form({})

    def _role_name(self, role_id: str) -> str:
        for r in self._roles:
            if str(r.get("id")) == role_id:
                return str(r.get("name") or role_id)
        return role_id or "未绑定角色"

    def _on_persona_selected(self, item: Optional[QListWidgetItem], _prev=None) -> None:
        self._persona_id = str(item.data(Qt.UserRole) or "") if item is not None else ""
        persona = self._store.find_persona(self._data, self._persona_id) if self._persona_id else None
        self._fill_persona_form(persona or {})

    def _fill_persona_form(self, p: Dict[str, Any]) -> None:
        self._pending_portrait = ""
        self._p_name.setText(str(p.get("name") or ""))
        _select_data(self._p_role, str(p.get("role_id") or self._store.DEFAULT_ROLE_ID))
        _select_data(self._p_emotion, str(p.get("emotion") or "calm"))
        _select_data(self._p_voice, str(p.get("voice") or self._store.VOICES[0][0]))
        self._p_duties.setPlainText(str(p.get("duties") or ""))
        self._p_appearance.setPlainText(str(p.get("appearance") or ""))
        portrait = str(p.get("portrait") or "")
        self._p_portrait.setText(os.path.basename(portrait) if portrait else "还没有照片")

    def _new_persona(self) -> None:
        self._persona_id = ""
        self._persona_list.clearSelection()
        self._fill_persona_form({"name": "", "emotion": "warm"})
        self._p_name.setFocus()
        self._say("填好后点保存。")

    def _form_fields(self) -> Dict[str, Any]:
        fields: Dict[str, Any] = {
            "name": self._p_name.text().strip() or "管家",
            "role_id": str(self._p_role.currentData() or self._store.DEFAULT_ROLE_ID),
            "emotion": str(self._p_emotion.currentData() or "calm"),
            "voice": str(self._p_voice.currentData() or ""),
            "duties": self._p_duties.toPlainText().strip(),
            "appearance": self._p_appearance.toPlainText().strip(),
        }
        if self._pending_portrait:
            fields["portrait"] = self._pending_portrait
        return fields

    def _save_persona(self) -> None:
        fields = self._form_fields()
        if self._persona_id:
            fields["id"] = self._persona_id
        store = self._store

        def fn(data: Dict[str, Any]) -> str:
            p = store.upsert_persona(data, fields)
            self._persona_id = str(p.get("id"))
            return f"形象「{p.get('name')}」已保存。"

        self._mutate(fn, notify_shell=True)

    def _set_active_persona(self) -> None:
        pid = self._persona_id
        if not pid:
            self._say("先保存这个形象。")
            return

        def fn(data: Dict[str, Any]) -> str:
            data["active_persona_id"] = pid
            return "已设为当前管家，右侧数字人会换成他。"

        self._mutate(fn, notify_shell=True)

    def _delete_persona(self) -> None:
        pid = self._persona_id
        if not pid:
            return
        name = self._p_name.text().strip() or "这个形象"
        if QMessageBox.question(self, "删除形象", f"删除「{name}」？绑定的 AI 角色不会删。") != QMessageBox.Yes:
            return
        store = self._store
        self._persona_id = ""
        self._mutate(lambda data: "形象已删除。" if store.delete_persona(data, pid) else "没找到。", notify_shell=True)

    def _personas_from_roles(self) -> None:
        roles = list(self._roles)
        store = self._store
        self._mutate(
            lambda data: f"新建了 {store.personas_from_roles(data, roles)} 个形象，每个对应一个已有 AI 角色。",
            notify_shell=True,
        )

    def _pick_portrait(self) -> None:
        from app.shell.digital_human_stage import portrait_path_for

        path, _ = QFileDialog.getOpenFileName(self, "选择形象照片", "", "图片 (*.png *.jpg *.jpeg *.webp)")
        if not path:
            return
        pid = self._persona_id or "pending"
        target = portrait_path_for(self._storage.data_dir, f"{pid}_{os.path.getmtime(path):.0f}")
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(path, "rb") as src, open(target, "wb") as dst:
                dst.write(src.read())
        except OSError as exc:
            self._say(f"照片没放进去：{exc}")
            return
        self._pending_portrait = target
        self._p_portrait.setText(f"{os.path.basename(path)}（保存后生效）")

    def _open_role_studio(self) -> None:
        if hasattr(self._shell, "open_model_studio"):
            self._shell.open_model_studio("roles")

    def _talk_to_persona(self) -> None:
        pid = self._persona_id
        if not pid:
            self._say("先保存这个形象。")
            return
        if pid != self._data.get("active_persona_id"):
            self._set_active_persona()
        if hasattr(self._shell, "open_digital_human"):
            self._shell.open_digital_human()
