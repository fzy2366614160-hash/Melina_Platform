"""Skill Studio — 能力模块库（卡片概览 + 右侧详情）。"""

from __future__ import annotations

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.apps.llm.studio.context import StudioContext
from app.apps.llm.studio.widgets.cards import badge


class _SkillCard(QFrame):
    """可点击的 Skill 卡片。"""

    def __init__(self, skill: dict, on_click, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("StudioCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._skill = skill
        self._on_click = on_click
        sid = str(skill.get("id", ""))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        head = QLabel(str(skill.get("name", sid)))
        head.setStyleSheet("font-size:16px;font-weight:700;color:#e6edf3;")
        lay.addWidget(head)
        desc = str(skill.get("description", "") or "")
        if desc:
            sub = QLabel(desc)
            sub.setObjectName("StudioMuted")
            sub.setWordWrap(True)
            lay.addWidget(sub)
        apps = skill.get("apps") or []
        lay.addWidget(badge(f"{' · '.join(apps) if apps else '通用'}", "#21262d"))
        preview = str(skill.get("body_preview") or "").strip()
        if preview:
            prev = QLabel(preview)
            prev.setWordWrap(True)
            prev.setStyleSheet("font-size:12px;color:#8b949e;")
            lay.addWidget(prev)
        triggers = skill.get("trigger_rules") or []
        if triggers:
            tlb = QLabel(f"触发词：{', '.join(str(t) for t in triggers[:5])}")
            tlb.setObjectName("StudioMuted")
            tlb.setStyleSheet("font-size:11px;")
            lay.addWidget(tlb)
        self._roles_line = QLabel("")
        self._roles_line.setObjectName("StudioMuted")
        self._roles_line.setStyleSheet("font-size:11px;")
        lay.addWidget(self._roles_line)
        hint = QLabel("点击查看详情 →")
        hint.setStyleSheet("font-size:11px;color:#484f58;")
        lay.addWidget(hint)
        lay.addStretch(1)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._on_click(self._skill)
        super().mousePressEvent(event)

    def set_roles_text(self, text: str) -> None:
        self._roles_line.setText(text)


class SkillStudioPage(QWidget):
    def __init__(self, ctx: StudioContext, parent=None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._selected_id = ""
        self.setObjectName("StudioPage")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(12)

        header = QHBoxLayout()
        title = QLabel("技能库")
        title.setStyleSheet("font-size:20px;font-weight:700;color:#e6edf3;")
        header.addWidget(title)
        header.addStretch(1)
        self._btn_new = QPushButton("新建 Skill")
        self._btn_new.setObjectName("StudioPrimaryBtn")
        self._btn_new.clicked.connect(self._new_skill)
        header.addWidget(self._btn_new)
        outer.addLayout(header)

        hint = QLabel(
            "卡片仅展示摘要；完整规范正文在右侧检查器查看与编辑。"
            "模型检索时只见 id 与描述，绑定或 load_skill 后才会注入全文。"
        )
        hint.setObjectName("StudioMuted")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        self._grid = QGridLayout(body)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(12)

        ctx.catalog.loaded.connect(self.refresh)
        ctx.roles.changed.connect(self.refresh)
        ctx.skills.changed.connect(self._on_skills_changed)
        ctx.selection.changed.connect(self._on_selection)
        self.refresh()

    def _on_skills_changed(self) -> None:
        self._ctx.catalog.reload()
        self.refresh()

    def _on_selection(self, sel: dict) -> None:
        sid = str(sel.get("id", "") or "")
        if str(sel.get("type", "")) == "skill":
            self._selected_id = sid
            self._highlight_selected()

    def _highlight_selected(self) -> None:
        for i in range(self._grid.count()):
            item = self._grid.itemAt(i)
            w = item.widget() if item else None
            if isinstance(w, _SkillCard):
                sid = str(w._skill.get("id", ""))
                selected = sid == self._selected_id
                w.setStyleSheet(
                    "QFrame#StudioCard{border:2px solid #388bfd;border-radius:8px;}"
                    if selected
                    else ""
                )

    def refresh(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        skills = self._ctx.catalog.skills
        if not skills:
            empty = QLabel("暂无 Skill — 点击「新建 Skill」或启动后端后刷新。")
            empty.setObjectName("StudioMuted")
            self._grid.addWidget(empty, 0, 0)
            return
        row, col = 0, 0
        for s in skills:
            sid = str(s.get("id", ""))
            card = _SkillCard(s, self._select_skill)
            roles = self._ctx.roles.roles_using_skill(sid)
            card.set_roles_text(f"绑定角色：{', '.join(roles) or '—'}")
            self._grid.addWidget(card, row, col)
            col += 1
            if col > 1:
                col = 0
                row += 1
        self._highlight_selected()

    def _select_skill(self, skill: dict) -> None:
        sid = str(skill.get("id", ""))
        self._selected_id = sid
        self._highlight_selected()
        self._ctx.selection.select("skill", sid, skill)

    def _new_skill(self) -> None:
        from PySide2.QtWidgets import QInputDialog

        sid, ok = QInputDialog.getText(self, "新建 Skill", "Skill ID（英文下划线，如 my_skill）：")
        if not ok:
            return
        sid = str(sid or "").strip()
        if not sid:
            return
        for s in self._ctx.catalog.skills:
            if str(s.get("id", "")) == sid:
                QMessageBox.warning(self, "Skill", f"ID「{sid}」已存在")
                return
        draft = {
            "id": sid,
            "name": sid,
            "description": "",
            "apps": [],
            "required_tools": [],
            "capabilities": [],
            "trigger_rules": [],
            "memory_policy": "session",
            "token_policy": "default",
            "body": "## 工作流\n\n在此编写 Skill 详细规范…\n",
        }
        ok_save, err = self._ctx.skills.save(draft)
        if not ok_save:
            QMessageBox.warning(self, "Skill", err or "创建失败")
            return
        self._ctx.catalog.reload()
        self._select_skill(draft)
