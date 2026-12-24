"""设置中心 — 支付宝同步与预算习惯配置。"""

from __future__ import annotations

from typing import Any, Dict, Optional

from PySide2.QtCore import QThread, Signal
from PySide2.QtWidgets import (
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.apps.budget.api_client import BudgetApiClient
from app.apps.budget.theme import TEXT, TEXT_MUTED, bm_btn_primary, bm_card_qss
from app.apps.budget.workers import is_any_running, run_worker


class _ConfigLoadWorker(QThread):
    finished = Signal(dict)
    error = Signal(str)

    def __init__(self, client: BudgetApiClient) -> None:
        super().__init__()
        self._client = client

    def run(self) -> None:
        try:
            self.finished.emit(self._client.get_config())
        except Exception as e:
            self.error.emit(str(e))


class _ConfigSaveWorker(QThread):
    finished = Signal(dict)
    error = Signal(str)

    def __init__(self, client: BudgetApiClient, data: Dict[str, Any]) -> None:
        super().__init__()
        self._client = client
        self._data = data

    def run(self) -> None:
        try:
            self.finished.emit(self._client.save_config(self._data))
        except Exception as e:
            self.error.emit(str(e))


class SettingsPage(QWidget):
    def __init__(self, client: BudgetApiClient, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._client = client
        self._workers: list = []
        self._save_workers: list = []
        self._build_ui()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        title = QLabel("设置中心")
        title.setStyleSheet(f"font-size:20px; font-weight:700; color:{TEXT};")
        lay.addWidget(title)
        hint = QLabel("配置支付宝账单邮箱后，系统可自动同步收支并更新预算执行情况。")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color:{TEXT_MUTED}; font-size:13px;")
        lay.addWidget(hint)

        card = QWidget()
        card.setStyleSheet(bm_card_qss())
        form = QFormLayout(card)
        form.setContentsMargins(16, 16, 16, 16)
        self._email = QLineEdit()
        self._email.setPlaceholderText("绑定支付宝的邮箱（QQ/163 等）")
        self._auth = QLineEdit()
        self._auth.setPlaceholderText("邮箱授权码（非登录密码）")
        self._auth.setEchoMode(QLineEdit.Password)
        self._interval = QSpinBox()
        self._interval.setRange(5, 1440)
        self._interval.setSuffix(" 分钟")
        self._auto_hour = QSpinBox()
        self._auto_hour.setRange(0, 23)
        self._auto_hour.setSuffix(" 点")
        self._habit = QPlainTextEdit()
        self._habit.setPlaceholderText(
            "描述你的长期预算习惯，例如：工作日公司就餐、周五聚餐、每月淘宝购物…"
        )
        self._habit.setMaximumHeight(100)
        self._profile = QPlainTextEdit()
        self._profile.setPlaceholderText("预算画像（AI 长期记忆，Phase 2 由 AI 自动维护）")
        self._profile.setMaximumHeight(80)
        form.addRow("支付宝邮箱", self._email)
        form.addRow("邮箱授权码", self._auth)
        form.addRow("同步间隔", self._interval)
        form.addRow("自动确认预算", self._auto_hour)
        form.addRow("长期预算习惯", self._habit)
        form.addRow("预算画像", self._profile)
        lay.addWidget(card)

        self._save_btn = QPushButton("保存配置")
        self._save_btn.setStyleSheet(bm_btn_primary())
        self._save_btn.clicked.connect(self._save)
        lay.addWidget(self._save_btn)
        lay.addStretch(1)

    def refresh(self) -> None:
        if is_any_running(self._workers):
            return
        worker = _ConfigLoadWorker(self._client)
        worker.finished.connect(self._on_loaded)
        worker.error.connect(lambda m: QMessageBox.warning(self, "加载失败", m))
        run_worker(self._workers, worker)

    def _on_loaded(self, data: Dict[str, Any]) -> None:
        self._email.setText(str(data.get("alipay_email", "")))
        self._auth.setText(str(data.get("alipay_auth_code", "")))
        self._interval.setValue(int(data.get("sync_interval_minutes", 60) or 60))
        self._auto_hour.setValue(int(data.get("auto_confirm_hour", 20) or 20))
        self._habit.setPlainText(str(data.get("budget_habit_text", "")))
        self._profile.setPlainText(str(data.get("budget_profile", "")))

    def _save(self) -> None:
        if is_any_running(self._save_workers):
            return
        payload = {
            "alipay_email": self._email.text().strip(),
            "alipay_auth_code": self._auth.text().strip(),
            "sync_interval_minutes": self._interval.value(),
            "auto_confirm_hour": self._auto_hour.value(),
            "budget_habit_text": self._habit.toPlainText().strip(),
            "budget_profile": self._profile.toPlainText().strip(),
        }
        self._save_btn.setEnabled(False)
        worker = _ConfigSaveWorker(self._client, payload)
        worker.finished.connect(self._on_saved)
        worker.error.connect(self._on_save_err)
        run_worker(self._save_workers, worker)

    def _on_saved(self, _data: Dict[str, Any]) -> None:
        self._save_btn.setEnabled(True)
        QMessageBox.information(self, "提示", "配置已保存。")

    def _on_save_err(self, msg: str) -> None:
        self._save_btn.setEnabled(True)
        QMessageBox.warning(self, "保存失败", msg)
