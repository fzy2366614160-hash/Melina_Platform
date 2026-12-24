"""Role Studio — Agent Capability Composer。"""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
    QComboBox,
    QMessageBox,
)

from app.apps.llm.studio.context import StudioContext


class RoleStudioPage(QWidget):
    def __init__(self, ctx: StudioContext, parent=None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._current_id = ""
        self._tool_checks: Dict[str, QCheckBox] = {}
        self._skill_checks: Dict[str, QCheckBox] = {}
        self._guard = False

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split)

        left = QWidget()
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(12, 12, 8, 12)
        left_lay.addWidget(QLabel("Role Profiles"))
        self._list = QListWidget()
        self._list.itemClicked.connect(self._on_select)
        left_lay.addWidget(self._list, 1)
        btn_row = QHBoxLayout()
        self._btn_add = QPushButton("New")
        self._btn_add.setObjectName("StudioGhostBtn")
        self._btn_del = QPushButton("Delete")
        self._btn_del.setObjectName("StudioGhostBtn")
        self._btn_add.clicked.connect(self._add_role)
        self._btn_del.clicked.connect(self._delete_role)
        btn_row.addWidget(self._btn_add)
        btn_row.addWidget(self._btn_del)
        left_lay.addLayout(btn_row)
        split.addWidget(left)

        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setFrameShape(QScrollArea.NoFrame)
        self._editor = QWidget()
        self._editor_lay = QVBoxLayout(self._editor)
        self._editor_lay.setContentsMargins(16, 12, 16, 12)
        right_scroll.setWidget(self._editor)
        split.addWidget(right_scroll)
        split.setSizes([220, 700])

        ctx.roles.changed.connect(self._reload_list)
        ctx.catalog.loaded.connect(self._reload_list)
        self._build_editor_shell()
        self._reload_list()

    def _build_editor_shell(self) -> None:
        while self._editor_lay.count():
            item = self._editor_lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        self._input_name = QPlainTextEdit()
        self._input_name.setMaximumHeight(36)
        self._input_app = QComboBox()
        for app_id in sorted(self._ctx.catalog.app_templates.keys()):
            self._input_app.addItem(app_id, app_id)
        self._input_model = QComboBox()
        self._input_prompt = QPlainTextEdit()
        self._input_prompt.setMinimumHeight(120)
        self._spin_memory = QSpinBox()
        self._spin_memory.setRange(0, 30)
        self._spin_output = QSpinBox()
        self._spin_output.setRange(16, 32000)
        self._spin_output.setValue(2000)
        self._spin_rounds = QSpinBox()
        self._spin_rounds.setRange(1, 12)

        form = QFormLayout()
        form.addRow("Name", self._input_name)
        form.addRow("App", self._input_app)
        form.addRow("Model", self._input_model)
        form.addRow("Memory turns", self._spin_memory)
        form.addRow("Output token limit", self._spin_output)
        form.addRow("Max tool rounds", self._spin_rounds)
        self._editor_lay.addLayout(form)
        self._editor_lay.addWidget(QLabel("Identity (prompt_template)"))
        self._editor_lay.addWidget(self._input_prompt)

        self._editor_lay.addWidget(QLabel("Tool IDs (chat permissions)"))
        self._tools_box = QVBoxLayout()
        tools_wrap = QWidget()
        tools_wrap.setLayout(self._tools_box)
        self._editor_lay.addWidget(tools_wrap)

        self._editor_lay.addWidget(QLabel("Skills"))
        self._skills_box = QVBoxLayout()
        skills_wrap = QWidget()
        skills_wrap.setLayout(self._skills_box)
        self._editor_lay.addWidget(skills_wrap)

        self._btn_save = QPushButton("Save Role")
        self._btn_save.setObjectName("StudioPrimaryBtn")
        self._btn_save.clicked.connect(self._save)
        self._editor_lay.addWidget(self._btn_save)
        self._editor_lay.addStretch(1)
        self._rebuild_tool_skill_checks()

    def _rebuild_tool_skill_checks(self) -> None:
        while self._tools_box.count():
            item = self._tools_box.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._tool_checks.clear()
        groups: Dict[str, List[dict]] = {}
        for t in self._ctx.catalog.chat_tools():
            g = str(t.get("group", "other") or "other")
            groups.setdefault(g, []).append(t)
        for g in sorted(groups.keys()):
            self._tools_box.addWidget(QLabel(f"— {g} —"))
            for t in groups[g]:
                tid = str(t.get("id", ""))
                cb = QCheckBox(f"{tid}  —  {t.get('description', '')}")
                cb.stateChanged.connect(lambda *_: self._sync_selection_tool(tid))
                self._tool_checks[tid] = cb
                self._tools_box.addWidget(cb)

        while self._skills_box.count():
            item = self._skills_box.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._skill_checks.clear()
        for s in self._ctx.catalog.skills:
            sid = str(s.get("id", ""))
            cb = QCheckBox(f"{s.get('name', sid)} — {s.get('description', '')}")
            cb.stateChanged.connect(lambda *_: self._sync_selection_skill(sid))
            self._skill_checks[sid] = cb
            self._skills_box.addWidget(cb)
        if not self._ctx.catalog.skills:
            self._skills_box.addWidget(QLabel("No skills in catalog"))

    def _reload_list(self) -> None:
        self._rebuild_model_combo()
        cur = self._current_id
        self._list.clear()
        for r in self._ctx.roles.roles:
            item = QListWidgetItem(str(r.get("name", r.get("id", ""))))
            item.setData(Qt.UserRole, str(r.get("id", "")))
            self._list.addItem(item)
        if cur:
            for i in range(self._list.count()):
                if str(self._list.item(i).data(Qt.UserRole)) == cur:
                    self._list.setCurrentRow(i)
                    self._load_role(cur)
                    return
        if self._ctx.roles.roles:
            rid = str(self._ctx.roles.roles[0].get("id", ""))
            self._list.setCurrentRow(0)
            self._load_role(rid)

    def _rebuild_model_combo(self) -> None:
        self._input_model.clear()
        for m in self._ctx.roles.models:
            self._input_model.addItem(str(m.get("display_name", m.get("id", ""))), str(m.get("id", "")))

    def _on_select(self, item: QListWidgetItem) -> None:
        rid = str(item.data(Qt.UserRole) or "")
        self._load_role(rid)

    def _load_role(self, role_id: str) -> None:
        role = self._ctx.roles.find(role_id)
        if not role:
            return
        self._guard = True
        self._current_id = role_id
        self._ctx.roles.set_active(role_id)
        self._ctx.selection.select("role", role_id, role)
        self._input_name.setPlainText(str(role.get("name", "")))
        idx = self._input_app.findData(str(role.get("app_id", "")))
        if idx >= 0:
            self._input_app.setCurrentIndex(idx)
        from app.common.model_resolve import resolve_model_id_for_role

        config = self._ctx.storage.load_config()
        mid = str(role.get("model_id", "") or "").strip()
        if not mid:
            mid = resolve_model_id_for_role(role, self._ctx.roles.models, config)
        midx = self._input_model.findData(mid)
        if midx >= 0:
            self._input_model.setCurrentIndex(midx)
        self._input_prompt.setPlainText(str(role.get("prompt_template", "")))
        self._spin_memory.setValue(int(role.get("memory_turns", 10) or 10))
        self._spin_output.setValue(int(role.get("output_token_limit", 2000) or 2000))
        self._spin_rounds.setValue(int(role.get("max_tool_rounds", 6) or 6))
        tool_ids = set(self._ctx.catalog.default_tool_ids_for_role(role))
        for tid, cb in self._tool_checks.items():
            cb.setChecked(tid in tool_ids)
        skill_ids = set(str(x) for x in (role.get("skill_ids") or []))
        for sid, cb in self._skill_checks.items():
            cb.setChecked(sid in skill_ids)
        self._guard = False

    def _sync_selection_tool(self, tool_id: str) -> None:
        if self._guard or not self._current_id:
            return
        self._ctx.selection.select("tool", tool_id, self._ctx.catalog.tool_by_id(tool_id) or {})

    def _sync_selection_skill(self, skill_id: str) -> None:
        if self._guard or not self._current_id:
            return
        skill = next((s for s in self._ctx.catalog.skills if str(s.get("id")) == skill_id), {})
        self._ctx.selection.select("skill", skill_id, skill)

    def _collect_tool_ids(self) -> List[str]:
        return [tid for tid, cb in self._tool_checks.items() if cb.isChecked()]

    def _collect_skill_ids(self) -> List[str]:
        return [sid for sid, cb in self._skill_checks.items() if cb.isChecked()]

    def _save(self) -> None:
        if not self._current_id:
            return
        role = self._ctx.roles.find(self._current_id) or {"id": self._current_id}
        role["name"] = self._input_name.toPlainText().strip() or role.get("name", "")
        role["app_id"] = str(self._input_app.currentData() or "")
        role["model_id"] = str(self._input_model.currentData() or "")
        role["prompt_template"] = self._input_prompt.toPlainText()
        role["memory_turns"] = int(self._spin_memory.value())
        role["output_token_limit"] = int(self._spin_output.value())
        role["max_tool_rounds"] = int(self._spin_rounds.value())
        role["tool_ids"] = self._collect_tool_ids()
        role["skill_ids"] = self._collect_skill_ids()
        self._ctx.roles.upsert_role(role)
        self._ctx.selection.select("role", self._current_id, role)
        QMessageBox.information(self, "Saved", "Role configuration saved.")

    def _add_role(self) -> None:
        rid = f"sys_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        app_id = str(self._input_app.currentData() or "llm_chat")
        tpl = self._ctx.catalog.app_templates.get(app_id) or {}
        bound_id = str(tpl.get("system_role_id") or "")
        bound = self._ctx.roles.find(bound_id) if bound_id else None
        ref = bound if isinstance(bound, dict) else {}
        role = {
            "id": rid,
            "name": "New Role",
            "app_id": app_id,
            "model_id": str(self._ctx.roles.models[0].get("id", "")) if self._ctx.roles.models else "",
            "prompt_template": str(ref.get("prompt_template", "") or "You are a helpful agent."),
            "memory_turns": int(ref.get("memory_turns", 10) or 10),
            "output_token_limit": int(ref.get("output_token_limit", 2000) or 2000),
            "max_tool_rounds": int(ref.get("max_tool_rounds", 6) or 6),
            "tool_ids": list(ref.get("tool_ids") or self._ctx.catalog.expand_groups(list(tpl.get("tool_groups") or []))),
            "skill_ids": list(ref.get("skill_ids") or []),
            "conditional_prompts": [],
        }
        self._ctx.roles.upsert_role(role)
        self._current_id = rid
        self._reload_list()

    def _delete_role(self) -> None:
        if not self._current_id:
            return
        if not QMessageBox.question(self, "Delete", "Delete this role?", QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            return
        self._ctx.roles.delete_role(self._current_id)
        self._current_id = ""
        self._reload_list()
