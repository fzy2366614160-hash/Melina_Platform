"""交易记录 — 人工补录与列表。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from PySide2.QtCore import QThread, Signal
from PySide2.QtWidgets import (
    QComboBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.apps.budget.api_client import BudgetApiClient
from app.apps.budget.theme import CATEGORIES, DANGER, TEXT, TEXT_MUTED, bm_btn_primary, bm_card_qss, fen_to_yuan
from app.apps.budget.workers import is_any_running, run_worker


class _TxLoadWorker(QThread):
    finished = Signal(list)
    error = Signal(str)

    def __init__(self, client: BudgetApiClient, date_str: Optional[str]) -> None:
        super().__init__()
        self._client = client
        self._date = date_str

    def run(self) -> None:
        try:
            self.finished.emit(self._client.list_transactions(self._date))
        except Exception as e:
            self.error.emit(str(e))


class TransactionsPage(QWidget):
    def __init__(self, client: BudgetApiClient, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._client = client
        self._workers: list = []
        self._build_ui()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        title = QLabel("交易记录")
        title.setStyleSheet(f"font-size:20px; font-weight:700; color:{TEXT};")
        lay.addWidget(title)
        hint = QLabel("支付宝自动同步与人工补录统一计入统计；详情中显示来源 AUTO / MANUAL。")
        hint.setStyleSheet(f"color:{TEXT_MUTED}; font-size:13px;")
        lay.addWidget(hint)

        form_card = QWidget()
        form_card.setStyleSheet(bm_card_qss())
        form = QFormLayout(form_card)
        form.setContentsMargins(16, 16, 16, 16)
        self._type = QComboBox()
        self._type.addItems(["expense", "income"])
        self._amount = QLineEdit()
        self._amount.setPlaceholderText("金额（分）")
        self._category = QComboBox()
        self._category.addItems(list(CATEGORIES))
        self._merchant = QLineEdit()
        self._remark = QLineEdit()
        form.addRow("类型", self._type)
        form.addRow("金额(分)", self._amount)
        form.addRow("分类", self._category)
        form.addRow("商户", self._merchant)
        form.addRow("备注", self._remark)
        add_btn = QPushButton("补录交易")
        add_btn.setStyleSheet(bm_btn_primary())
        add_btn.clicked.connect(self._add_manual)
        form.addRow("", add_btn)
        lay.addWidget(form_card)

        self._table = QTableWidget(0, 7)
        self._table.setHorizontalHeaderLabels(
            ["时间", "类型", "金额", "分类", "商户", "来源", "操作"]
        )
        self._table.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self._table, 1)

    def _clear_table(self) -> None:
        rows = self._table.rowCount()
        for row in range(rows):
            w = self._table.cellWidget(row, 6)
            if w is not None:
                self._table.removeCellWidget(row, 6)
                w.setParent(None)
                w.deleteLater()
        self._table.setRowCount(0)

    def refresh(self) -> None:
        if is_any_running(self._workers):
            return
        worker = _TxLoadWorker(self._client, None)
        worker.finished.connect(self._fill_table)
        worker.error.connect(lambda m: QMessageBox.warning(self, "加载失败", m))
        run_worker(self._workers, worker)

    def _fill_table(self, items: List[Dict[str, Any]]) -> None:
        self._clear_table()
        for tx in items[:200]:
            row = self._table.rowCount()
            self._table.insertRow(row)
            self._table.setItem(row, 0, QTableWidgetItem(str(tx.get("trade_time", ""))))
            self._table.setItem(row, 1, QTableWidgetItem(str(tx.get("type", ""))))
            amt = int(tx.get("amount", 0) or 0)
            self._table.setItem(row, 2, QTableWidgetItem(fen_to_yuan(amt)))
            self._table.setItem(row, 3, QTableWidgetItem(str(tx.get("category", ""))))
            self._table.setItem(row, 4, QTableWidgetItem(str(tx.get("merchant", ""))))
            self._table.setItem(row, 5, QTableWidgetItem(str(tx.get("source", ""))))
            del_btn = QPushButton("删除")
            del_btn.setStyleSheet(f"color:{DANGER}; border:none;")
            tx_id = int(tx.get("id", 0))
            del_btn.clicked.connect(lambda _=False, tid=tx_id: self._delete(tid))
            self._table.setCellWidget(row, 6, del_btn)

    def _add_manual(self) -> None:
        try:
            amount = int(self._amount.text().strip())
        except ValueError:
            QMessageBox.warning(self, "提示", "请输入有效金额（分）。")
            return
        payload = {
            "trade_time": datetime.now().isoformat(sep=" ", timespec="seconds"),
            "type": self._type.currentText(),
            "amount": amount,
            "category": self._category.currentText(),
            "merchant": self._merchant.text().strip(),
            "remark": self._remark.text().strip(),
            "source": "MANUAL",
        }
        try:
            self._client.create_transaction(payload)
            self._amount.clear()
            self._merchant.clear()
            self._remark.clear()
            self.refresh()
        except Exception as e:
            QMessageBox.warning(self, "失败", str(e))

    def _delete(self, tx_id: int) -> None:
        if tx_id <= 0:
            return
        try:
            self._client.delete_transaction(tx_id)
            self.refresh()
        except Exception as e:
            QMessageBox.warning(self, "失败", str(e))
