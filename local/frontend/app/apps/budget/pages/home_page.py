"""主页 — 预算执行仪表盘。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional

from PySide2.QtCore import Qt, QThread, Signal
from PySide2.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.apps.budget.api_client import BudgetApiClient
from app.apps.budget.theme import (
    DANGER,
    PRIMARY,
    SUCCESS,
    TEXT,
    TEXT_MUTED,
    TEXT_LIGHT,
    bm_btn_primary,
    bm_card_qss,
    CATEGORY_COLORS,
    fen_to_yuan,
)
from app.apps.budget.workers import is_any_running, run_worker


class _DashboardWorker(QThread):
    finished = Signal(dict)
    error = Signal(str)

    def __init__(self, client: BudgetApiClient, date_str: str) -> None:
        super().__init__()
        self._client = client
        self._date = date_str

    def run(self) -> None:
        try:
            data = self._client.dashboard(self._date)
            self.finished.emit(data)
        except Exception as e:
            self.error.emit(str(e))


class _SyncWorker(QThread):
    finished = Signal(dict)
    error = Signal(str)

    def __init__(self, client: BudgetApiClient) -> None:
        super().__init__()
        self._client = client

    def run(self) -> None:
        try:
            data = self._client.sync_alipay()
            self.finished.emit(data)
        except Exception as e:
            self.error.emit(str(e))


class HomePage(QWidget):
    def __init__(self, client: BudgetApiClient, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._client = client
        self._view_date = date.today().isoformat()
        self._workers: list = []
        self._sync_workers: list = []
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        self._body_layout = QVBoxLayout(body)
        self._body_layout.setContentsMargins(20, 16, 20, 16)
        self._body_layout.setSpacing(16)
        scroll.setWidget(body)
        outer.addWidget(scroll)

        header = QHBoxLayout()
        self._greeting = QLabel("加载中…")
        self._greeting.setStyleSheet(f"font-size:22px; font-weight:700; color:{TEXT};")
        header.addWidget(self._greeting)
        header.addStretch(1)
        self._sync_label = QLabel()
        self._sync_label.setStyleSheet(f"color:{TEXT_MUTED}; font-size:12px;")
        header.addWidget(self._sync_label)
        self._sync_btn = QPushButton("立即同步")
        self._sync_btn.setStyleSheet(bm_btn_primary())
        self._sync_btn.clicked.connect(self._on_sync)
        header.addWidget(self._sync_btn)
        self._body_layout.addLayout(header)

        grid = QGridLayout()
        grid.setSpacing(16)
        self._body_layout.addLayout(grid)

        self._exec_card = self._make_card()
        exec_l = self._exec_card.layout()
        exec_title = QLabel("今日预算执行")
        exec_title.setStyleSheet(f"font-size:15px; font-weight:700; color:{TEXT};")
        exec_l.addWidget(exec_title)
        stats = QHBoxLayout()
        self._budget_val = QLabel()
        self._spent_val = QLabel()
        self._remain_val = QLabel()
        for lab in (self._budget_val, self._spent_val, self._remain_val):
            lab.setStyleSheet(f"font-size:13px; color:{TEXT_MUTED};")
            stats.addWidget(lab)
        stats.addStretch(1)
        exec_l.addLayout(stats)
        self._exec_bar = QProgressBar()
        self._exec_bar.setTextVisible(True)
        exec_l.addWidget(self._exec_bar)
        self._status_tag = QLabel()
        self._status_tag.setStyleSheet(
            f"background:#EFF6FF; color:{PRIMARY}; padding:4px 10px; border-radius:6px; font-size:12px;"
        )
        exec_l.addWidget(self._status_tag)
        grid.addWidget(self._exec_card, 0, 0, 1, 2)

        self._cat_card = self._make_card()
        self._cat_layout = self._cat_card.layout()
        cat_title = QLabel("分类预算进度")
        cat_title.setStyleSheet(f"font-size:15px; font-weight:700; color:{TEXT};")
        self._cat_layout.addWidget(cat_title)
        self._cat_rows_wrap = QWidget()
        self._cat_rows_layout = QVBoxLayout(self._cat_rows_wrap)
        self._cat_rows_layout.setContentsMargins(0, 0, 0, 0)
        self._cat_layout.addWidget(self._cat_rows_wrap)
        grid.addWidget(self._cat_card, 1, 0)

        self._analysis_card = self._make_card()
        anal_l = self._analysis_card.layout()
        anal_title = QLabel("预算日分析")
        anal_title.setStyleSheet(f"font-size:15px; font-weight:700; color:{TEXT};")
        anal_l.addWidget(anal_title)
        self._analysis_text = QLabel()
        self._analysis_text.setWordWrap(True)
        self._analysis_text.setStyleSheet(f"color:{TEXT_MUTED}; font-size:13px;")
        anal_l.addWidget(self._analysis_text)
        grid.addWidget(self._analysis_card, 1, 1)

        self._tx_card = self._make_card()
        tx_l = self._tx_card.layout()
        tx_title = QLabel("今日消费明细")
        tx_title.setStyleSheet(f"font-size:15px; font-weight:700; color:{TEXT};")
        tx_l.addWidget(tx_title)
        self._tx_list_wrap = QWidget()
        self._tx_list_layout = QVBoxLayout(self._tx_list_wrap)
        self._tx_list_layout.setContentsMargins(0, 0, 0, 0)
        tx_l.addWidget(self._tx_list_wrap)
        grid.addWidget(self._tx_card, 2, 0, 1, 2)

        self._alert_card = self._make_card()
        alert_l = self._alert_card.layout()
        alert_title = QLabel("预算提醒")
        alert_title.setStyleSheet(f"font-size:15px; font-weight:700; color:{TEXT};")
        alert_l.addWidget(alert_title)
        self._alert_wrap = QWidget()
        self._alert_layout = QVBoxLayout(self._alert_wrap)
        self._alert_layout.setContentsMargins(0, 0, 0, 0)
        alert_l.addWidget(self._alert_wrap)
        grid.addWidget(self._alert_card, 3, 0, 1, 2)

    def _make_card(self) -> QFrame:
        card = QFrame()
        card.setStyleSheet(bm_card_qss())
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        return card

    def _clear_layout_widgets(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    def set_view_date(self, date_str: str) -> None:
        self._view_date = date_str
        self.refresh()

    def refresh(self) -> None:
        if is_any_running(self._workers):
            return
        worker = _DashboardWorker(self._client, self._view_date)
        worker.finished.connect(self._on_data)
        worker.error.connect(self._on_error)
        run_worker(self._workers, worker)

    def _on_error(self, msg: str) -> None:
        self._greeting.setText("无法加载数据")
        self._analysis_text.setText(f"后端连接失败：{msg}")

    def _on_data(self, data: Dict[str, Any]) -> None:
        d = data.get("date", self._view_date)
        hour = datetime.now().hour
        greet = "早上好" if hour < 12 else ("下午好" if hour < 18 else "晚上好")
        self._greeting.setText(f"{greet} · {d}")

        sync = data.get("sync_status") or {}
        last = sync.get("last_sync_time", "") or "未同步"
        if "T" in str(last):
            last = str(last).replace("T", " ").split(".")[0]
        status = sync.get("last_sync_status", "")
        self._sync_label.setText(f"上次同步 {last[-8:] if len(last) > 8 else last}  {status}")

        total_b = int(data.get("total_budget", 0) or 0)
        total_s = int(data.get("total_spent", 0) or 0)
        remain = int(data.get("remaining", 0) or 0)
        rate = float(data.get("execution_rate", 0) or 0)
        self._budget_val.setText(f"今日预算 ¥{fen_to_yuan(total_b)}")
        self._spent_val.setText(f"已花费 ¥{fen_to_yuan(total_s)}")
        self._remain_val.setText(f"剩余 ¥{fen_to_yuan(remain)}")
        self._exec_bar.setRange(0, 100)
        self._exec_bar.setValue(min(100, int(rate)))
        self._exec_bar.setFormat(f"执行率 {rate:.1f}%")
        chunk_color = DANGER if rate > 100 else PRIMARY
        self._exec_bar.setStyleSheet(
            f"QProgressBar {{ background:#E5E7EB; border:none; border-radius:4px; height:8px; }}"
            f"QProgressBar::chunk {{ background:{chunk_color}; border-radius:4px; }}"
        )

        bstatus = str(data.get("budget_status", ""))
        status_map = {
            "WAIT_CONFIRM": "待确认预算",
            "CONFIRMED": "已确认",
            "NONE": "未设置预算",
        }
        self._status_tag.setText(status_map.get(bstatus, bstatus))
        self._analysis_text.setText(str(data.get("analysis", "")))

        self._clear_layout_widgets(self._cat_rows_layout)
        categories: List[Dict[str, Any]] = list(data.get("categories") or [])
        for cat in categories:
            name = cat.get("category", "")
            b = int(cat.get("budget", 0) or 0)
            s = int(cat.get("spent", 0) or 0)
            cr = float(cat.get("rate", 0) or 0)
            color = CATEGORY_COLORS.get(name, PRIMARY)
            row_w = QWidget()
            row = QHBoxLayout(row_w)
            row.setContentsMargins(0, 0, 0, 0)
            lbl = QLabel(name)
            lbl.setFixedWidth(48)
            lbl.setStyleSheet(f"font-size:13px; color:{TEXT};")
            bar = QProgressBar()
            bar.setRange(0, max(100, int(cr)))
            bar.setValue(min(int(cr), bar.maximum()))
            bar.setTextVisible(False)
            bar.setFixedHeight(8)
            bar.setStyleSheet(
                f"QProgressBar {{ background:#E5E7EB; border:none; border-radius:4px; }}"
                f"QProgressBar::chunk {{ background:{color}; border-radius:4px; }}"
            )
            amt = QLabel(f"¥{fen_to_yuan(s)} / ¥{fen_to_yuan(b)}")
            amt.setStyleSheet(f"font-size:12px; color:{TEXT_MUTED};")
            row.addWidget(lbl)
            row.addWidget(bar, 1)
            row.addWidget(amt)
            self._cat_rows_layout.addWidget(row_w)

        self._clear_layout_widgets(self._tx_list_layout)
        txs: List[Dict[str, Any]] = list(data.get("transactions") or [])
        if not txs:
            self._tx_list_layout.addWidget(QLabel("暂无消费记录"))
        for tx in txs[:12]:
            row_w = QWidget()
            row = QHBoxLayout(row_w)
            row.setContentsMargins(0, 0, 0, 0)
            time_str = str(tx.get("trade_time", ""))[-8:] if tx.get("trade_time") else ""
            merchant = str(tx.get("merchant", "") or tx.get("remark", "") or "—")
            amt = int(tx.get("amount", 0) or 0)
            cat = str(tx.get("category", ""))
            src = str(tx.get("source", ""))
            t_lab = QLabel(time_str)
            t_lab.setStyleSheet(f"color:{TEXT_LIGHT}; font-size:12px;")
            t_lab.setFixedWidth(70)
            m_lab = QLabel(merchant[:24])
            m_lab.setStyleSheet(f"color:{TEXT}; font-size:13px;")
            c_lab = QLabel(cat)
            c_lab.setStyleSheet(
                f"background:#F3F4F6; color:{TEXT_MUTED}; padding:2px 8px; border-radius:4px; font-size:11px;"
            )
            a_lab = QLabel(f"-¥{fen_to_yuan(amt)}")
            a_lab.setStyleSheet(f"color:{DANGER}; font-size:13px; font-weight:600;")
            s_lab = QLabel(src)
            s_lab.setStyleSheet(f"color:{TEXT_LIGHT}; font-size:11px;")
            row.addWidget(t_lab)
            row.addWidget(m_lab, 1)
            row.addWidget(c_lab)
            row.addWidget(a_lab)
            row.addWidget(s_lab)
            self._tx_list_layout.addWidget(row_w)

        self._clear_layout_widgets(self._alert_layout)
        alerts: List[tuple[str, str, str]] = []
        for cat in categories:
            if cat.get("over"):
                alerts.append(
                    (
                        DANGER,
                        "#FEE2E2",
                        f"{cat.get('category')} 超预算 ¥{fen_to_yuan(int(cat.get('spent', 0)) - int(cat.get('budget', 0)))}",
                    )
                )
        if remain > 0:
            alerts.append((SUCCESS, "#D1FAE5", f"今日剩余预算 ¥{fen_to_yuan(remain)}"))
        if not alerts:
            alerts.append((PRIMARY, "#EFF6FF", "预算执行正常，继续保持。"))
        for fg, bg, text in alerts:
            lab = QLabel(text)
            lab.setStyleSheet(
                f"background:{bg}; color:{fg}; padding:8px 12px; border-radius:8px; font-size:13px;"
            )
            self._alert_layout.addWidget(lab)

    def _on_sync(self) -> None:
        if is_any_running(self._sync_workers):
            return
        self._sync_btn.setEnabled(False)
        self._sync_btn.setText("同步中…")
        worker = _SyncWorker(self._client)
        worker.finished.connect(self._on_sync_done)
        worker.error.connect(self._on_sync_err)
        run_worker(self._sync_workers, worker)

    def _on_sync_done(self, _data: Dict[str, Any]) -> None:
        self._sync_btn.setEnabled(True)
        self._sync_btn.setText("立即同步")
        self.refresh()

    def _on_sync_err(self, msg: str) -> None:
        self._sync_btn.setEnabled(True)
        self._sync_btn.setText("立即同步")
        self._sync_label.setText(f"同步失败：{msg}")
