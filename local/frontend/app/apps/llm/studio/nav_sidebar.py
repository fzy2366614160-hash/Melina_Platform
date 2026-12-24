"""左侧 Runtime 导航。"""

from __future__ import annotations

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import QListWidget, QListWidgetItem, QVBoxLayout, QWidget, QLabel


NAV_ITEMS = [
    ("dashboard", "总览", 0),
    ("section", "运行时", -1),
    ("scenes", "  场景", 1),
    ("workflows", "  工作流", 1),
    ("scheduler", "  调度器", 1),
    ("section", "角色", -1),
    ("roles", "  角色配置", 1),
    ("section", "模型", -1),
    ("models", "  模型管理", 1),
    ("multimodal", "  多模态", 1),
    ("section", "工具", -1),
    ("tools", "  工具注册表", 1),
    ("section", "技能", -1),
    ("skills", "  技能库", 1),
    ("section", "可观测性", -1),
    ("trace", "  运行追踪", 1),
    ("observe", "  事件与成本", 1),
    ("section", "调试", -1),
    ("playground", "  Agent 调试", 1),
]


class NavSidebar(QWidget):
    page_selected = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("StudioNav")
        self.setMinimumWidth(200)
        self.setMaximumWidth(240)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Agent 运行时工作台")
        title.setObjectName("StudioTitle")
        lay.addWidget(title)
        self._list = QListWidget()
        self._list.setObjectName("StudioNavList")
        lay.addWidget(self._list, 1)
        self._page_ids: list[str] = []
        for page_id, label, level in NAV_ITEMS:
            if page_id == "section":
                item = QListWidgetItem(label)
                item.setFlags(Qt.NoItemFlags)
                item.setForeground(Qt.gray)
                self._list.addItem(item)
                self._page_ids.append("")
                continue
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, page_id)
            self._list.addItem(item)
            self._page_ids.append(page_id)
        self._list.currentRowChanged.connect(self._on_row)
        for i, pid in enumerate(self._page_ids):
            if pid == "dashboard":
                self._list.setCurrentRow(i)
                break

    def _on_row(self, row: int) -> None:
        item = self._list.item(row)
        if item is None:
            return
        page_id = str(item.data(Qt.UserRole) or "")
        if page_id:
            self.page_selected.emit(page_id)

    def select_page(self, page_id: str) -> None:
        pid = str(page_id or "")
        for i in range(self._list.count()):
            item = self._list.item(i)
            if item and str(item.data(Qt.UserRole) or "") == pid:
                self._list.setCurrentRow(i)
                return
