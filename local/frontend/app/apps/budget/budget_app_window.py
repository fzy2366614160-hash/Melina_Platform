"""AI 预算管理系统 — 主窗口（Phase 0）。"""

from __future__ import annotations

from typing import Any, Dict, Optional

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.budget.api_client import BudgetApiClient
from app.apps.budget.pages.budget_page import BudgetManagePage
from app.apps.budget.pages.home_page import HomePage
from app.apps.budget.pages.settings_page import SettingsPage
from app.apps.budget.pages.transactions_page import TransactionsPage
from app.apps.budget.theme import BG_CARD, BORDER, PRIMARY, SIDEBAR_W, TEXT, TEXT_MUTED, bm_global_qss, bm_sidebar_btn
from app.common.storage import JsonStorage


_NAV_ITEMS = (
    ("home", "主页"),
    ("budget", "预算管理"),
    ("transactions", "交易记录"),
    ("settings", "设置中心"),
)


class BudgetAppWindow(QWidget):
    """嵌入主 Shell 的预算管理应用。"""

    def __init__(
        self,
        budget_data: Optional[Dict[str, Any]] = None,
        storage: Optional[JsonStorage] = None,
        parent: Optional[QWidget] = None,
        embedded: bool = True,
    ) -> None:
        super().__init__(parent)
        self._storage = storage
        self._legacy_data = budget_data
        self.setObjectName("budgetRoot")
        self.setStyleSheet(bm_global_qss())
        if embedded:
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._client = BudgetApiClient()
        self._nav_buttons: Dict[str, QPushButton] = {}
        self._pages: Dict[str, QWidget] = {}
        self._active = "home"
        self._build_ui()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        sidebar = QFrame()
        sidebar.setFixedWidth(SIDEBAR_W)
        sidebar.setStyleSheet(f"background:{BG_CARD}; border-right:1px solid {BORDER};")
        sb_lay = QVBoxLayout(sidebar)
        sb_lay.setContentsMargins(12, 20, 12, 12)
        logo = QLabel("AI 预算管理")
        logo.setStyleSheet(f"font-size:16px; font-weight:800; color:{PRIMARY}; padding:0 4px 12px 4px;")
        sb_lay.addWidget(logo)
        sub = QLabel("Budget Manager")
        sub.setStyleSheet(f"font-size:11px; color:{TEXT_MUTED}; padding:0 4px 16px 4px;")
        sb_lay.addWidget(sub)

        for nav_id, label in _NAV_ITEMS:
            btn = QPushButton(label)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, nid=nav_id: self._switch_nav(nid))
            self._nav_buttons[nav_id] = btn
            sb_lay.addWidget(btn)
        sb_lay.addStretch(1)
        root.addWidget(sidebar)

        self._stack = QStackedWidget()
        self._stack.setStyleSheet(f"background:#F3F4F6;")
        root.addWidget(self._stack, 1)

        self._pages["home"] = HomePage(self._client)
        self._pages["budget"] = BudgetManagePage(self._client)
        self._pages["transactions"] = TransactionsPage(self._client)
        self._pages["settings"] = SettingsPage(self._client)
        for page in self._pages.values():
            self._stack.addWidget(page)
        # 仅加载当前页数据，避免 4 个页面同时起线程导致崩溃
        self._switch_nav("home")

    def _switch_nav(self, nav_id: str) -> None:
        self._active = nav_id
        for nid, btn in self._nav_buttons.items():
            btn.setStyleSheet(bm_sidebar_btn(nid == nav_id))
        page = self._pages.get(nav_id)
        if page:
            self._stack.setCurrentWidget(page)
            if hasattr(page, "refresh"):
                page.refresh()


# 向后兼容旧入口名
BudgetExpenseWindow = BudgetAppWindow
