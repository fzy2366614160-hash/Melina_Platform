"""Inspector — 选中对象详情。"""

from __future__ import annotations

import json

from PySide2.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.apps.llm.studio.context import StudioContext


class InspectorPanel(QWidget):
    def __init__(self, ctx: StudioContext, parent=None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._skill_edit_mode = False
        self._current_skill_id = ""
        self.setObjectName("StudioInspector")
        self.setMinimumWidth(300)
        self.setMaximumWidth(480)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        self._title = QLabel("检查器")
        self._title.setStyleSheet("font-size:16px;font-weight:700;color:#e6edf3;")
        lay.addWidget(self._title)
        self._subtitle = QLabel("")
        self._subtitle.setObjectName("StudioMuted")
        self._subtitle.setWordWrap(True)
        lay.addWidget(self._subtitle)

        self._skill_toolbar = QWidget()
        skill_tb = QHBoxLayout(self._skill_toolbar)
        skill_tb.setContentsMargins(0, 0, 0, 0)
        self._btn_skill_edit = QPushButton("编辑")
        self._btn_skill_edit.setObjectName("StudioGhostBtn")
        self._btn_skill_save = QPushButton("保存")
        self._btn_skill_save.setObjectName("StudioPrimaryBtn")
        self._btn_skill_delete = QPushButton("删除")
        self._btn_skill_delete.setObjectName("StudioGhostBtn")
        self._btn_skill_edit.clicked.connect(self._skill_begin_edit)
        self._btn_skill_save.clicked.connect(self._skill_save)
        self._btn_skill_delete.clicked.connect(self._skill_delete)
        skill_tb.addWidget(self._btn_skill_edit)
        skill_tb.addWidget(self._btn_skill_save)
        skill_tb.addWidget(self._btn_skill_delete)
        skill_tb.addStretch(1)
        self._skill_toolbar.setVisible(False)
        lay.addWidget(self._skill_toolbar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        self._body = QPlainTextEdit()
        self._body.setReadOnly(True)
        scroll.setWidget(self._body)
        lay.addWidget(scroll, 1)
        ctx.selection.changed.connect(self._render)

    def _render(self, sel: dict) -> None:
        obj_type = str(sel.get("type", "") or "")
        obj_id = str(sel.get("id", "") or "")
        payload = sel.get("payload") if isinstance(sel.get("payload"), dict) else {}
        self._skill_edit_mode = False
        self._body.setReadOnly(True)
        self._skill_toolbar.setVisible(obj_type == "skill" and bool(obj_id))
        self._btn_skill_save.setEnabled(False)
        if not obj_type:
            self._current_skill_id = ""
            self._title.setText("检查器")
            self._subtitle.setText("选择角色 / 工具 / 技能 / 场景 / 追踪 查看详情")
            self._body.setPlainText("")
            return
        if obj_type == "role":
            self._current_skill_id = ""
            self._render_role(obj_id)
        elif obj_type == "tool":
            self._current_skill_id = ""
            self._render_tool(obj_id)
        elif obj_type == "skill":
            self._render_skill(obj_id, payload)
        elif obj_type == "scene":
            self._current_skill_id = ""
            self._render_scene(obj_id)
        elif obj_type == "trace":
            self._current_skill_id = ""
            self._render_trace(obj_id)
        elif obj_type == "model":
            self._current_skill_id = ""
            self._render_model(obj_id)
        else:
            self._current_skill_id = ""
            self._title.setText(obj_type)
            self._subtitle.setText(obj_id)
            self._body.setPlainText(json.dumps(payload, ensure_ascii=False, indent=2))

    def _render_role(self, role_id: str) -> None:
        role = self._ctx.roles.find(role_id) or {}
        self._title.setText(str(role.get("name", "Role")))
        self._subtitle.setText(f"id: {role_id}")
        tool_ids = self._ctx.catalog.default_tool_ids_for_role(role)
        skill_ids = [str(x) for x in (role.get("skill_ids") or [])]
        lines = [
            f"app_id: {role.get('app_id', '')}",
            f"model_id: {role.get('model_id', '')}",
            f"memory_turns: {role.get('memory_turns', 10)}",
            f"output_token_limit: {role.get('output_token_limit', 2000)}",
            f"max_tool_rounds: {role.get('max_tool_rounds', 6)}",
            "",
            f"tool_ids ({len(tool_ids)}):",
            "\n".join(f"  - {x}" for x in tool_ids) or "  (none)",
            "",
            f"skill_ids ({len(skill_ids)}):",
            "\n".join(f"  - {x}" for x in skill_ids) or "  (none)",
            "",
            "prompt_template:",
            str(role.get("prompt_template", "") or ""),
        ]
        self._body.setPlainText("\n".join(lines))

    def _render_tool(self, tool_id: str) -> None:
        tool = self._ctx.catalog.tool_by_id(tool_id) or {}
        self._title.setText(tool_id)
        roles = self._ctx.roles.roles_using_tool(tool_id)
        self._subtitle.setText(f"group: {tool.get('group', '')} | used by {len(roles)} roles")
        schema = tool.get("schema")
        lines = [
            f"description: {tool.get('description', '')}",
            f"permissions: {', '.join(tool.get('permissions') or [])}",
            f"scene_only: {tool.get('scene_only', False)}",
            f"handler: {tool.get('handler_status', 'ok')}",
            f"roles: {', '.join(roles) or '—'}",
            "",
            "schema:",
            json.dumps(schema, ensure_ascii=False, indent=2) if schema else "(local fallback — start backend for schema)",
        ]
        self._body.setPlainText("\n".join(lines))

    def _render_skill(self, skill_id: str, payload: dict) -> None:
        self._current_skill_id = skill_id
        meta = next((s for s in self._ctx.catalog.skills if str(s.get("id")) == skill_id), payload or {})
        detail = self._ctx.skills.fetch_detail(skill_id) or meta
        self._title.setText(str(detail.get("name", skill_id)))
        roles = self._ctx.roles.roles_using_skill(skill_id)
        self._subtitle.setText(
            f"{skill_id}  ·  绑定 {len(roles)} 个角色  ·  下文仅详情可见，模型列表不见 body"
        )
        lines = [
            "【元数据 — 模型可见摘要部分】",
            f"description: {detail.get('description', '')}",
            f"apps: {', '.join(detail.get('apps') or []) or '—'}",
            f"required_tools: {', '.join(detail.get('required_tools') or []) or '—'}",
            f"capabilities: {', '.join(detail.get('capabilities') or []) or '—'}",
            f"trigger_rules: {', '.join(detail.get('trigger_rules') or []) or '—'}",
            f"memory_policy: {detail.get('memory_policy', 'session')}",
            f"token_policy: {detail.get('token_policy', 'default')}",
            f"roles: {', '.join(roles) or '—'}",
            "",
            "【详细规范 body — 绑定/load_skill 后注入 Layer 4】",
            str(detail.get("body") or "(加载中或为空)"),
        ]
        self._body.setPlainText("\n".join(lines))
        self._skill_cached = dict(detail)

    def _skill_begin_edit(self) -> None:
        if not self._current_skill_id:
            return
        d = getattr(self, "_skill_cached", None) or self._ctx.skills.fetch_detail(self._current_skill_id)
        if not d:
            return
        self._skill_edit_mode = True
        self._body.setReadOnly(False)
        self._btn_skill_save.setEnabled(True)
        edit_lines = [
            f"@name: {d.get('name', '')}",
            f"@description: {d.get('description', '')}",
            f"@apps: {', '.join(d.get('apps') or [])}",
            f"@required_tools: {', '.join(d.get('required_tools') or [])}",
            f"@capabilities: {', '.join(d.get('capabilities') or [])}",
            f"@trigger_rules: {', '.join(d.get('trigger_rules') or [])}",
            f"@memory_policy: {d.get('memory_policy', 'session')}",
            f"@token_policy: {d.get('token_policy', 'default')}",
            "",
            "--- body ---",
            str(d.get("body") or ""),
        ]
        self._body.setPlainText("\n".join(edit_lines))

    def _parse_skill_edit(self, text: str) -> dict:
        lines = text.splitlines()
        meta: dict = {}
        body_lines: list[str] = []
        in_body = False
        for line in lines:
            if in_body:
                body_lines.append(line)
                continue
            if line.strip() == "--- body ---":
                in_body = True
                continue
            if line.startswith("@") and ":" in line:
                k, v = line[1:].split(":", 1)
                k = k.strip()
                v = v.strip()
                if k in ("apps", "required_tools", "capabilities", "trigger_rules"):
                    meta[k] = [x.strip() for x in v.split(",") if x.strip()]
                else:
                    meta[k] = v
        base = getattr(self, "_skill_cached", {}) or {}
        return {
            "id": self._current_skill_id,
            "name": meta.get("name") or base.get("name") or self._current_skill_id,
            "description": meta.get("description") or base.get("description") or "",
            "apps": meta.get("apps") if "apps" in meta else (base.get("apps") or []),
            "required_tools": meta.get("required_tools") if "required_tools" in meta else (base.get("required_tools") or []),
            "capabilities": meta.get("capabilities") if "capabilities" in meta else (base.get("capabilities") or []),
            "trigger_rules": meta.get("trigger_rules") if "trigger_rules" in meta else (base.get("trigger_rules") or []),
            "memory_policy": meta.get("memory_policy") or base.get("memory_policy") or "session",
            "token_policy": meta.get("token_policy") or base.get("token_policy") or "default",
            "body": "\n".join(body_lines).strip(),
        }

    def _skill_save(self) -> None:
        if not self._current_skill_id:
            return
        skill = self._parse_skill_edit(self._body.toPlainText())
        ok, err = self._ctx.skills.save(skill)
        if not ok:
            QMessageBox.warning(self, "Skill", err or "保存失败")
            return
        self._ctx.skills.invalidate(self._current_skill_id)
        self._ctx.catalog.reload()
        self._skill_edit_mode = False
        self._body.setReadOnly(True)
        self._btn_skill_save.setEnabled(False)
        self._render_skill(self._current_skill_id, skill)
        QMessageBox.information(self, "Skill", "已保存")

    def _skill_delete(self) -> None:
        if not self._current_skill_id:
            return
        ans = QMessageBox.question(
            self,
            "删除 Skill",
            f"确定删除 {self._current_skill_id}？",
            QMessageBox.Yes | QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        ok, err = self._ctx.skills.delete(self._current_skill_id)
        if not ok:
            QMessageBox.warning(self, "Skill", err or "删除失败")
            return
        self._ctx.catalog.reload()
        self._ctx.selection.clear()
        QMessageBox.information(self, "Skill", "已删除")

    def _render_scene(self, scene_id: str) -> None:
        scene = next((s for s in self._ctx.catalog.scenes if str(s.get("id")) == scene_id), {})
        self._title.setText(str(scene.get("title", scene_id)))
        self._subtitle.setText(f"app: {scene.get('app_id', '')} | role: {scene.get('role_id', '')}")
        steps = scene.get("steps") or []
        step_lines = []
        for st in steps:
            if isinstance(st, dict):
                step_lines.append(f"  - {st.get('id', '')} ({st.get('type', '')})")
        lines = [
            str(scene.get("description", "") or ""),
            "",
            f"trigger: {scene.get('trigger', '')}",
            f"refresh_apps: {', '.join(scene.get('refresh_apps') or [])}",
            f"schedule: {scene.get('schedule_interval_sec', 0)}s",
            "",
            "steps:",
            "\n".join(step_lines) or "  (none)",
        ]
        self._body.setPlainText("\n".join(lines))

    def _render_trace(self, trace_id: str) -> None:
        item = self._ctx.trace.get(trace_id)
        self._title.setText(str(item.get("title", "Trace")))
        self._subtitle.setText(f"{item.get('time', '')} | {item.get('status', '')}")
        spans = item.get("spans") or []
        lines = [f"mode: {item.get('mode', '')}", "", "timeline:"]
        for sp in spans:
            if isinstance(sp, dict):
                lines.append(f"  → [{sp.get('type', '')}] {sp.get('label', '')}")
        lines.extend(["", "detail:", str(item.get("detail", "") or "")])
        meta = item.get("meta")
        if isinstance(meta, dict) and meta:
            lines.extend(["", "meta:", json.dumps(meta, ensure_ascii=False, indent=2)])
        self._body.setPlainText("\n".join(lines))

    def _render_model(self, model_id: str) -> None:
        model = self._ctx.roles.find_model(model_id) or {}
        self._title.setText(str(model.get("display_name", model_id)))
        self._subtitle.setText(model_id)
        bound = [str(r.get("name", "")) for r in self._ctx.roles.roles if str(r.get("model_id", "")) == model_id]
        lines = [
            f"model_name: {model.get('model_name', '')}",
            f"base_url: {model.get('base_url', '')}",
            f"api_key: {'*' * 8 if model.get('api_key') else '(empty)'}",
            "",
            f"role bindings: {', '.join(bound) or '—'}",
        ]
        self._body.setPlainText("\n".join(lines))
