"""PPT Studio 左侧栏：项目库 + 我的模板。"""

from __future__ import annotations

from typing import Any, Callable, Dict, List

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QFrame,
    QLabel,
    QPushButton,
    QScrollArea,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.apps.ppt_studio.ppt_studio_theme import PPT_SIDEBAR, ppt_ghost_link
from app.apps.ppt_studio.ui.ppt_click_frame import PptClickFrame

TEMPLATE_CATEGORIES: List[tuple] = [
    ("favorites", "我的收藏", "★", None),
    ("recent_tpl", "最近使用", "◷", None),
    ("all", "全部模板", "▦", 256),
    ("cover", "封面页", "▣", 12),
    ("catalog", "目录页", "☰", 18),
    ("divider", "过渡页", "➜", 24),
    ("content", "内容页", "▤", 156),
    ("chart", "图表页", "📊", 32),
    ("ending", "结束页", "◉", 14),
    ("custom", "自定义模板", "✎", 8),
]

_DEMO_RECENT: List[Dict[str, str]] = [
    {"id": "demo_1", "title": "智能制造解决方案汇报", "time": "2024-04-14 18:20"},
    {"id": "demo_2", "title": "2024年度工作总结", "time": "2024-04-12 15:30"},
    {"id": "demo_3", "title": "产品发布会演示", "time": "2024-04-10 09:45"},
    {"id": "demo_4", "title": "市场分析报告", "time": "2024-04-08 14:15"},
    {"id": "demo_5", "title": "项目进度汇报", "time": "2024-04-05 11:00"},
]


class _RecentRow(PptClickFrame):
    def __init__(self, title: str, time_text: str, on_click: Callable[[], None], parent=None) -> None:
        super().__init__(on_click, parent)
        self.setStyleSheet(
            "QFrame { background:transparent; border:none; border-radius:8px; }"
            "QFrame:hover { background:#1a1d26; }"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(2)
        t = QLabel(title)
        t.setStyleSheet("font-size:13px;font-weight:600;color:#e2e8f0;")
        t.setWordWrap(True)
        tm = QLabel(time_text)
        tm.setStyleSheet("font-size:11px;color:#64748b;")
        lay.addWidget(t)
        lay.addWidget(tm)


class PptLeftSidebar(QFrame):
    recent_project_clicked = Signal(str, str)
    view_more_projects_clicked = Signal()
    template_category_clicked = Signal(str, str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("pptLeftSidebar")
        self.setMinimumWidth(220)
        self.setMaximumWidth(260)
        self.setStyleSheet(f"QFrame#pptLeftSidebar {{ background:{PPT_SIDEBAR}; border-right:1px solid #2A3446; }}")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(16)

        lay.addWidget(self._section_title("项目库"))
        lay.addWidget(self._muted_label("最近项目"))

        self._recent_container = QVBoxLayout()
        self._recent_container.setSpacing(2)
        lay.addLayout(self._recent_container)

        self._btn_more = QPushButton("查看更多")
        self._btn_more.setCursor(Qt.PointingHandCursor)
        self._btn_more.setStyleSheet(ppt_ghost_link())
        self._btn_more.clicked.connect(self.view_more_projects_clicked.emit)
        lay.addWidget(self._btn_more)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet("background:#2A3446;")
        lay.addWidget(sep)

        lay.addWidget(self._section_title("我的模板"))

        self._tree = QTreeWidget()
        self._tree.setHeaderHidden(True)
        self._tree.setIndentation(16)
        self._tree.setFocusPolicy(Qt.NoFocus)
        self._build_template_tree()
        self._tree.itemClicked.connect(self._on_tree_click)
        lay.addWidget(self._tree, 1)

        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        self.set_recent_projects([])

    @staticmethod
    def _section_title(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet("font-size:14px;font-weight:700;color:#ffffff;")
        return lbl

    @staticmethod
    def _muted_label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet("font-size:12px;color:#64748b;")
        return lbl

    def _build_template_tree(self) -> None:
        self._tree.clear()
        for cat_id, label, icon, count in TEMPLATE_CATEGORIES:
            text = f"{icon}  {label}"
            if count is not None:
                text += f"  ({count})"
            item = QTreeWidgetItem([text])
            item.setData(0, Qt.UserRole, cat_id)
            item.setData(0, Qt.UserRole + 1, label)
            self._tree.addTopLevelItem(item)

    def _on_tree_click(self, item: QTreeWidgetItem, _col: int) -> None:
        cat_id = str(item.data(0, Qt.UserRole) or "")
        label = str(item.data(0, Qt.UserRole + 1) or "")
        if cat_id:
            self.template_category_clicked.emit(cat_id, label)

    def set_recent_projects(self, projects: List[Dict[str, Any]]) -> None:
        while self._recent_container.count():
            item = self._recent_container.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        rows = projects if projects else _DEMO_RECENT
        for i, p in enumerate(rows[:5]):
            if not isinstance(p, dict):
                continue
            title = str(p.get("title") or p.get("name") or "未命名")
            time_text = str(p.get("time") or p.get("updated_at") or "")
            pid = str(p.get("id") or f"demo_{i}")

            def _mk_click(project_id: str, project_title: str) -> Callable[[], None]:
                return lambda: self.recent_project_clicked.emit(project_id, project_title)

            self._recent_container.addWidget(_RecentRow(title, time_text, _mk_click(pid, title)))
