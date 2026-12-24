"""预算管理 — 默认预算与当日预算。"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

from PySide2.QtCore import QThread, Signal
from PySide2.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.budget.api_client import BudgetApiClient
from app.apps.budget.theme import CATEGORIES, TEXT, TEXT_MUTED, bm_btn_primary, bm_btn_ghost, bm_card_qss
from app.apps.budget.workers import is_any_running, run_worker


class _BudgetLoadWorker(QThread):
    finished = Signal(object, list)
    error = Signal(str)

    def __init__(self, client: BudgetApiClient, date_str: Optional[str], token: str) -> None:
        super().__init__()
        self._client = client
        self._date = date_str
        self._token = token

    def run(self) -> None:
        try:
            items = self._client.list_budgets(self._date)
            self.finished.emit(self._token, items)
        except Exception as e:
            self.error.emit(str(e))


class BudgetManagePage(QWidget):
    def __init__(self, client: BudgetApiClient, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._client = client
        self._edits_default: Dict[str, QSpinBox] = {}
        self._edits_today: Dict[str, QSpinBox] = {}
        self._workers: list = []
        self._build_ui()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        title = QLabel("预算管理")
        title.setStyleSheet(f"font-size:20px; font-weight:700; color:{TEXT};")
        lay.addWidget(title)
        hint = QLabel("维护默认预算习惯；系统每日据此生成当日预算（Phase 2 将由 AI 生成）。")
        hint.setStyleSheet(f"color:{TEXT_MUTED}; font-size:13px;")
        lay.addWidget(hint)

        self._tabs = QTabWidget()
        self._default_page = self._build_budget_form(self._edits_default, "保存默认预算", None)
        self._today_page = self._build_budget_form(self._edits_today, "保存今日预算", date.today().isoformat())
        self._tabs.addTab(self._default_page, "默认预算")
        self._tabs.addTab(self._today_page, "今日预算")
        lay.addWidget(self._tabs)

        row = QHBoxLayout()
        self._confirm_btn = QPushButton("确认今日预算")
        self._confirm_btn.setStyleSheet(bm_btn_primary())
        self._confirm_btn.clicked.connect(self._confirm_today)
        self._regen_btn = QPushButton("重新生成今日预算")
        self._regen_btn.setStyleSheet(bm_btn_ghost())
        self._regen_btn.clicked.connect(self._regen_today)
        row.addWidget(self._confirm_btn)
        row.addWidget(self._regen_btn)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)

    def _build_budget_form(
        self,
        edits: Dict[str, QSpinBox],
        save_label: str,
        date_str: Optional[str],
    ) -> QWidget:
        page = QWidget()
        page.setStyleSheet(bm_card_qss())
        lay = QVBoxLayout(page)
        lay.setContentsMargins(16, 16, 16, 16)
        for cat in CATEGORIES:
            row = QHBoxLayout()
            lab = QLabel(cat)
            lab.setFixedWidth(60)
            sp = QSpinBox()
            sp.setRange(0, 1000000)
            sp.setSingleStep(100)
            sp.setSuffix(" 分")
            edits[cat] = sp
            row.addWidget(lab)
            row.addWidget(sp, 1)
            lay.addLayout(row)
        btn = QPushButton(save_label)
        btn.setStyleSheet(bm_btn_primary())
        btn.clicked.connect(lambda: self._save_budget(edits, date_str))
        lay.addWidget(btn)
        lay.addStretch(1)
        return page

    def refresh(self) -> None:
        if is_any_running(self._workers):
            return
        for token, date_str, edits in (
            ("default", None, self._edits_default),
            ("today", date.today().isoformat(), self._edits_today),
        ):
            worker = _BudgetLoadWorker(self._client, date_str, token)
            worker.finished.connect(lambda t, items, e=edits: self._fill_edits(e, items))
            worker.error.connect(lambda m: QMessageBox.warning(self, "加载失败", m))
            run_worker(self._workers, worker)

    def _fill_edits(self, edits: Dict[str, QSpinBox], items: List[Dict[str, Any]]) -> None:
        mapping = {b.get("category"): int(b.get("amount", 0) or 0) for b in items}
        for cat, sp in edits.items():
            sp.blockSignals(True)
            sp.setValue(mapping.get(cat, 0))
            sp.blockSignals(False)

    def _save_budget(self, edits: Dict[str, QSpinBox], date_str: Optional[str]) -> None:
        for cat, sp in edits.items():
            try:
                self._client.upsert_budget(
                    {
                        "date": date_str,
                        "category": cat,
                        "amount": sp.value(),
                        "source": "USER",
                        "status": "CONFIRMED",
                    }
                )
            except Exception as e:
                QMessageBox.warning(self, "保存失败", str(e))
                return
        QMessageBox.information(self, "提示", "预算已保存。")
        self.refresh()

    def _confirm_today(self) -> None:
        try:
            self._client.confirm_budget(date.today().isoformat())
            QMessageBox.information(self, "提示", "今日预算已确认。")
        except Exception as e:
            QMessageBox.warning(self, "失败", str(e))

    def _regen_today(self) -> None:
        try:
            self._client.generate_budget(date.today().isoformat())
            self.refresh()
            QMessageBox.information(self, "提示", "已重新生成今日预算（待确认）。")
        except Exception as e:
            QMessageBox.warning(self, "失败", str(e))
