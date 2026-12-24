"""订阅源管理窗口。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from PySide2.QtCore import Qt, QThread, Signal
from PySide2.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.apps.global_observatory import theme as go_theme
from app.apps.global_observatory.subscriptions import (
    SOURCE_KIND_OPTIONS,
    load_subscriptions_file,
    normalize_subscription,
    save_subscriptions_file,
    source_kind_label,
    test_feed_url,
    validate_subscription_url,
)
from app.common.shared_modules import load
from app.common.typography import FONT_BODY, FONT_XS, label_css

_CATEGORY_OPTIONS = [
    ("global_news", "国际新闻"),
    ("china_sources", "中文源"),
    ("official_sources", "官方源"),
    ("tech_sources", "科技"),
]


class _UrlTestThread(QThread):
    done = Signal(bool, str)

    def __init__(self, url: str) -> None:
        super().__init__()
        self._url = url

    def run(self) -> None:  # type: ignore[override]
        url = (self._url or "").strip()
        if not url:
            self.done.emit(False, "URL 为空")
            return
        ok, msg = test_feed_url(url)
        self.done.emit(ok, msg)


class SubscriptionManagerDialog(QDialog):
    """RSS 信息源管理。关闭后 parent 可根据 Accepted 触发「获取数据」。"""

    def __init__(self, subscriptions_path: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._path = subscriptions_path
        self._data = load_subscriptions_file(self._path)
        self._subs: List[Dict[str, Any]] = list(self._data.get("subscriptions") or [])
        self._url_test_thread: Optional[_UrlTestThread] = None
        self.fetch_after_save = False
        self.setWindowTitle("信息源管理")
        self.resize(1180, 560)
        self.setStyleSheet(go_theme.dialog_qss())
        self._build_ui()
        self._reload_table()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(16)
        hint = QLabel(
            "管理 RSS 信息源（与左侧「内容分类树」不同）。"
            "仅「启用」的源会在「获取数据」时被抓取；「抓取间隔」决定自动获取的最小周期。"
            "「测试 URL」必须解析出至少一条 RSS/Atom 标题，只返回网页不算通过。"
            "列表同时显示最近错误、连续失败和是否熔断。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(label_css(FONT_BODY, go_theme.MUTED))
        lay.addWidget(hint)
        bar = QHBoxLayout()
        btn_add = QPushButton("新增")
        btn_add.clicked.connect(self._add_row)
        btn_edit = QPushButton("编辑")
        btn_edit.clicked.connect(self._edit_row)
        btn_del = QPushButton("删除")
        btn_del.clicked.connect(self._delete_row)
        btn_test = QPushButton("测试 URL")
        btn_test.clicked.connect(self._test_selected_url)
        for b in (btn_add, btn_edit, btn_del, btn_test):
            bar.addWidget(b)
        bar.addStretch(1)
        lay.addLayout(bar)
        self._table = QTableWidget(0, 10)
        self._table.setHorizontalHeaderLabels(
            ["名称", "来源类型", "RSS 分组", "URL", "间隔(分)", "启用", "最近错误", "连续失败", "熔断", "测通"]
        )
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(6, QHeaderView.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(8, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(9, QHeaderView.ResizeToContents)
        self._table.setSelectionBehavior(QTableWidget.SelectRows)
        self._table.setSelectionMode(QTableWidget.SingleSelection)
        self._table.setEditTriggers(QTableWidget.NoEditTriggers)
        lay.addWidget(self._table, 1)
        box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        box.accepted.connect(self._save_and_close)
        box.rejected.connect(self.reject)
        lay.addWidget(box)

    def _reload_table(self) -> None:
        self._table.setRowCount(len(self._subs))
        cat_labels = {k: v for k, v in _CATEGORY_OPTIONS}
        for r, s in enumerate(self._subs):
            self._table.setItem(r, 0, QTableWidgetItem(str(s.get("name", ""))))
            self._table.setItem(r, 1, QTableWidgetItem(source_kind_label(str(s.get("source_kind") or "news"))))
            cat = str(s.get("category", ""))
            self._table.setItem(r, 2, QTableWidgetItem(cat_labels.get(cat, cat)))
            self._table.setItem(r, 3, QTableWidgetItem(str(s.get("url", ""))))
            self._table.setItem(r, 4, QTableWidgetItem(str(int(s.get("fetch_interval_minutes") or 30))))
            en = QTableWidgetItem("是" if s.get("enabled", True) else "否")
            en.setTextAlignment(Qt.AlignCenter)
            self._table.setItem(r, 5, en)
            err = str(s.get("last_fetch_error") or "")
            self._table.setItem(r, 6, QTableWidgetItem(err or "—"))
            self._table.setItem(r, 7, QTableWidgetItem(str(int(s.get("fail_streak") or 0))))
            tripped = False
            try:
                tripped = bool(load("observatory_lens").circuit_open(s))
            except Exception:
                tripped = int(s.get("fail_streak") or 0) >= 3
            self._table.setItem(r, 8, QTableWidgetItem("是" if tripped else "否"))
            if "last_url_test_ok" in s:
                test_txt = "OK" if s.get("last_url_test_ok") else "失败"
            else:
                test_txt = "—"
            self._table.setItem(r, 9, QTableWidgetItem(test_txt))

    def _selected_index(self) -> int:
        rows = self._table.selectionModel().selectedRows()
        if not rows:
            return -1
        return int(rows[0].row())

    def _url_taken(self, url: str, *, exclude_idx: int = -1) -> bool:
        u = url.strip().lower()
        for i, s in enumerate(self._subs):
            if i == exclude_idx:
                continue
            if str(s.get("url", "") or "").strip().lower() == u:
                return True
        return False

    def _edit_dialog(self, existing: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        d = QDialog(self)
        d.setWindowTitle("编辑信息源" if existing else "新增信息源")
        d.setStyleSheet(self.styleSheet())
        form = QFormLayout(d)
        name = QLineEdit(str(existing.get("name", "") if existing else ""))
        url = QLineEdit(str(existing.get("url", "") if existing else ""))
        kind = QComboBox()
        for key, lab in SOURCE_KIND_OPTIONS:
            kind.addItem(lab, key)
        if existing:
            kind_idx = kind.findData(str(existing.get("source_kind") or "news"))
            if kind_idx >= 0:
                kind.setCurrentIndex(kind_idx)
        cat = QComboBox()
        for key, lab in _CATEGORY_OPTIONS:
            cat.addItem(lab, key)
        if existing:
            idx = cat.findData(str(existing.get("category", "global_news")))
            if idx >= 0:
                cat.setCurrentIndex(idx)
        interval = QSpinBox()
        interval.setRange(5, 24 * 60)
        interval.setValue(int(existing.get("fetch_interval_minutes") or 30) if existing else 30)
        enabled = QCheckBox("启用（参与「获取数据」）")
        enabled.setChecked(bool(existing.get("enabled", True)) if existing else True)
        form.addRow("名称", name)
        form.addRow("URL", url)
        form.addRow("来源类型", kind)
        form.addRow("RSS 分组", cat)
        form.addRow("抓取间隔(分)", interval)
        form.addRow("", enabled)
        tip = QLabel("微信和 GitHub 只接受公开 RSS/Atom 地址，不登录，也不打开登录页。RSS 分组仅用于抓取归类，不是左侧内容分类树。")
        tip.setStyleSheet(label_css(FONT_XS, go_theme.MUTED))
        form.addRow("", tip)
        test_row = QHBoxLayout()
        btn_test = QPushButton("测试连接")
        test_lbl = QLabel("")
        test_lbl.setStyleSheet(label_css(FONT_XS, go_theme.MUTED))
        test_row.addWidget(btn_test)
        test_row.addWidget(test_lbl, 1)
        test_wrap = QWidget()
        test_wrap.setLayout(test_row)
        form.addRow("", test_wrap)
        test_state: Dict[str, Any] = {
            "ok": existing.get("last_url_test_ok") if existing else None,
            "msg": str(existing.get("last_url_test_msg", "") if existing else ""),
            "at": str(existing.get("last_url_test_at", "") if existing else ""),
        }

        def _run_test() -> None:
            u = url.text().strip()
            if not u:
                test_lbl.setText("请先填写 URL")
                return
            btn_test.setEnabled(False)
            test_lbl.setText("测试中…")

            th = _UrlTestThread(u)
            self._url_test_thread = th

            def _done(ok: bool, msg: str) -> None:
                btn_test.setEnabled(True)
                test_lbl.setText(msg)
                test_lbl.setStyleSheet(label_css(FONT_XS, go_theme.OK if ok else go_theme.DANGER))
                test_state["ok"] = ok
                test_state["msg"] = msg
                test_state["at"] = datetime.now().isoformat(timespec="seconds")

            th.done.connect(_done)
            th.start()

        btn_test.clicked.connect(_run_test)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        form.addRow(buttons)
        if d.exec_() != QDialog.Accepted:
            return None
        if not name.text().strip():
            QMessageBox.warning(self, "提示", "请填写名称。")
            return None
        url_error = validate_subscription_url(url.text(), str(kind.currentData() or "news"))
        if url_error:
            QMessageBox.warning(self, "提示", url_error)
            return None
        exclude = -1
        if existing:
            for i, s in enumerate(self._subs):
                if str(s.get("id")) == str(existing.get("id")):
                    exclude = i
                    break
        if self._url_taken(url.text(), exclude_idx=exclude):
            QMessageBox.warning(self, "提示", "该 URL 已存在于其他信息源。")
            return None
        raw = {
            "id": str(existing.get("id") if existing else uuid.uuid4()),
            "name": name.text().strip(),
            "url": url.text().strip(),
            "category": str(cat.currentData() or "global_news"),
            "enabled": enabled.isChecked(),
            "fetch_interval_minutes": interval.value(),
            "type": str(existing.get("type", "news") if existing else "news"),
            "bias": str(existing.get("bias", "neutral") if existing else "neutral"),
            "source_kind": str(kind.currentData() or "news"),
        }
        if test_state["ok"] is not None:
            raw["last_url_test_ok"] = bool(test_state["ok"])
            raw["last_url_test_msg"] = str(test_state["msg"] or "")
            raw["last_url_test_at"] = str(test_state["at"] or "")
        elif existing:
            for k in ("last_url_test_ok", "last_url_test_msg", "last_url_test_at"):
                if k in existing:
                    raw[k] = existing[k]
        return normalize_subscription(raw)

    def _add_row(self) -> None:
        row = self._edit_dialog(None)
        if row:
            self._subs.append(row)
            self._reload_table()
            self._table.selectRow(len(self._subs) - 1)

    def _edit_row(self) -> None:
        idx = self._selected_index()
        if idx < 0:
            QMessageBox.information(self, "提示", "请先选择一行。")
            return
        row = self._edit_dialog(dict(self._subs[idx]))
        if row:
            self._subs[idx] = row
            self._reload_table()
            self._table.selectRow(idx)

    def _delete_row(self) -> None:
        idx = self._selected_index()
        if idx < 0:
            QMessageBox.information(self, "提示", "请先选择一行。")
            return
        if QMessageBox.question(self, "确认", "确定删除该信息源？") != QMessageBox.Yes:
            return
        del self._subs[idx]
        self._reload_table()

    def _test_selected_url(self) -> None:
        idx = self._selected_index()
        if idx < 0:
            QMessageBox.information(self, "提示", "请先选择一行。")
            return
        url = str(self._subs[idx].get("url", "") or "")
        th = _UrlTestThread(url)
        self._url_test_thread = th

        def _done(ok: bool, msg: str) -> None:
            self._subs[idx]["last_url_test_ok"] = ok
            self._subs[idx]["last_url_test_msg"] = msg
            self._subs[idx]["last_url_test_at"] = datetime.now().isoformat(timespec="seconds")
            self._subs[idx] = normalize_subscription(self._subs[idx])
            self._reload_table()
            self._table.selectRow(idx)
            if ok:
                QMessageBox.information(self, "测试 URL", f"{msg}\n结果已记入该源，保存后写入 subscriptions.json。")
            else:
                QMessageBox.warning(self, "测试 URL", f"{msg}\n结果已记入该源，保存后写入 subscriptions.json。")

        th.done.connect(_done)
        th.start()

    def _save_and_close(self) -> None:
        save_subscriptions_file(self._path, {"version": 1, "subscriptions": self._subs})
        reply = QMessageBox.question(
            self,
            "信息源已保存",
            "已写入 subscriptions.json。\n是否立即「获取数据」（触发 RSS 抓取）？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        self.fetch_after_save = reply == QMessageBox.Yes
        self.accept()
