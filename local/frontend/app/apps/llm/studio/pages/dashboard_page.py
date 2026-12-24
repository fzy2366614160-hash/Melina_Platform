"""Dashboard — Runtime Workspace。"""

from __future__ import annotations

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.apps.llm.studio.context import StudioContext
from app.apps.llm.studio.widgets.cards import PipelineWidget, badge, status_dot, studio_card


class DashboardPage(QWidget):
    def __init__(self, ctx: StudioContext, parent=None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self.setObjectName("StudioPage")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._nav_cb = None

        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(20, 16, 20, 16)
        self._lay.setSpacing(14)

        ctx.roles.changed.connect(self.refresh)
        ctx.catalog.loaded.connect(self.refresh)
        ctx.trace.changed.connect(self.refresh)
        self.refresh()

    def set_navigate(self, cb) -> None:
        self._nav_cb = cb

    @staticmethod
    def _expand_card(card: QWidget) -> None:
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def refresh(self) -> None:
        while self._lay.count():
            item = self._lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
            elif item.layout():
                self._clear_layout(item.layout())

        title = QLabel("运行时总览")
        title.setStyleSheet("font-size:22px;font-weight:800;color:#e6edf3;")
        self._lay.addWidget(title)

        role = self._ctx.roles.active_role() or {}
        role_card, role_lay = studio_card("当前角色", str(role.get("name", "未选择")))
        self._expand_card(role_card)
        tool_ids = self._ctx.catalog.default_tool_ids_for_role(role) if role else []
        skill_ids = role.get("skill_ids") or []
        model = self._ctx.roles.find_model(str(role.get("model_id", ""))) if role else None
        row = QHBoxLayout()
        row.addWidget(badge(f"模型：{(model or {}).get('display_name', '—')}", "#21262d"))
        row.addWidget(badge(f"工具：{len(tool_ids)}", "#21262d"))
        row.addWidget(badge(f"技能：{len(skill_ids)}", "#21262d"))
        row.addStretch(1)
        role_lay.addLayout(row)
        btn_row = QHBoxLayout()
        btn_edit = QPushButton("编辑角色")
        btn_edit.setObjectName("StudioGhostBtn")
        btn_edit.clicked.connect(lambda: self._go("roles"))
        btn_pg = QPushButton("打开调试")
        btn_pg.setObjectName("StudioPrimaryBtn")
        btn_pg.clicked.connect(lambda: self._go("playground"))
        btn_row.addWidget(btn_edit)
        btn_row.addWidget(btn_pg)
        btn_row.addStretch(1)
        role_lay.addLayout(btn_row)
        role_lay.addStretch(1)
        role_card.mousePressEvent = lambda _e: self._ctx.selection.select("role", str(role.get("id", "")))
        self._lay.addWidget(role_card, 0)

        grid_host = QWidget()
        grid_host.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(12)
        grid.setRowStretch(0, 1)
        grid.setRowStretch(1, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        chat_tools = self._ctx.catalog.chat_tools()
        healthy = sum(1 for t in chat_tools if t.get("handler_status", "ok") == "ok")

        status_card, status_lay = studio_card("运行状态")
        self._expand_card(status_card)
        status_lay.addWidget(QLabel(f"场景：{len(self._ctx.catalog.scenes)}"))
        status_lay.addWidget(QLabel(f"工具：{healthy}/{len(chat_tools)} 正常"))
        status_lay.addWidget(QLabel(f"技能：{len(self._ctx.catalog.skills)}"))
        status_lay.addWidget(QLabel(f"记忆轮次：{role.get('memory_turns', 10) if role else '—'}"))
        status_lay.addStretch(1)
        grid.addWidget(status_card, 0, 0)

        scene_card, scene_lay = studio_card("场景快捷入口")
        self._expand_card(scene_card)
        for sc in self._ctx.catalog.scenes[:4]:
            if not isinstance(sc, dict):
                continue
            sid = str(sc.get("id", ""))
            b = QPushButton(str(sc.get("title", sid)))
            b.setObjectName("StudioGhostBtn")
            b.clicked.connect(lambda _=False, x=sid: self._open_scene(x))
            scene_lay.addWidget(b)
        if not self._ctx.catalog.scenes:
            scene_lay.addWidget(QLabel("无场景 — 请先启动后端"))
        scene_lay.addStretch(1)
        grid.addWidget(scene_card, 0, 1)

        trace_card, trace_lay = studio_card("最近执行追踪")
        self._expand_card(trace_card)
        for tr in self._ctx.trace.items[:8]:
            line = QLabel(f"{tr.get('time', '')}  {tr.get('title', '')}  [{tr.get('status', '')}]")
            line.setStyleSheet("color:#c9d1d9;font-size:16px;")
            trace_lay.addWidget(line)
        if not self._ctx.trace.items:
            trace_lay.addWidget(QLabel("暂无追踪记录 — 运行场景或使用调试页"))
        btn_trace = QPushButton("查看全部追踪")
        btn_trace.setObjectName("StudioGhostBtn")
        btn_trace.clicked.connect(lambda: self._go("trace"))
        trace_lay.addWidget(btn_trace)
        trace_lay.addStretch(1)
        grid.addWidget(trace_card, 1, 0)

        tools_card, tools_lay = studio_card("工具状态")
        self._expand_card(tools_card)
        for t in chat_tools:
            row_t = QHBoxLayout()
            row_t.addWidget(status_dot(t.get("handler_status", "ok") == "ok"))
            row_t.addWidget(QLabel(str(t.get("id", ""))))
            wrap = QWidget()
            wrap.setLayout(row_t)
            tools_lay.addWidget(wrap)
        tools_lay.addStretch(1)
        grid.addWidget(tools_card, 1, 1)

        if self._ctx.trace.items:
            latest = self._ctx.trace.items[0]
            spans = latest.get("spans") or []
            labels = [str(s.get("label", s.get("type", ""))) for s in spans if isinstance(s, dict)]
            if labels:
                pipe = PipelineWidget(labels[:6])
                self._expand_card(pipe)
                grid.addWidget(pipe, 2, 0, 1, 2)
                grid.setRowStretch(2, 0)

        self._lay.addWidget(grid_host, 1)

    @staticmethod
    def _clear_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

    def _go(self, page_id: str) -> None:
        if self._nav_cb:
            self._nav_cb(page_id)

    def _open_scene(self, scene_id: str) -> None:
        self._ctx.selection.select("scene", scene_id)
        self._go("scenes")
