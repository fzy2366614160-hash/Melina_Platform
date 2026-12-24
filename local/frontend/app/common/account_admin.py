"""管理员在桌面里改角色、页面和标签。名单来自服务器上的产品目录。"""

from __future__ import annotations

from typing import Dict, List, Tuple

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.common.http_client import BackendHttpClient
from app.common.typography import FONT_BODY, FONT_H3, FONT_XS, button_css, font, label_css

_INK = "#12151c"
_PAPER = "#f4efe6"
_MUTED = "#b7ad9f"
_LINE = "#3d4658"
_ROW = int(FONT_BODY * 1.6 + 12)


class AccountAdminDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("AccountAdmin")
        self.setWindowTitle("账号权限")
        self.setMinimumSize(760, 560)
        self.setStyleSheet(
            "#AccountAdmin { background:%s; }"
            "#AccountAdmin QLabel, #AccountAdmin QCheckBox { background:transparent; border:none; color:%s; }"
            % (_INK, _PAPER)
        )
        self._users: List[dict] = []
        self._catalog: dict = {}
        self._page_boxes: Dict[str, QCheckBox] = {}
        self._tab_boxes: Dict[Tuple[str, str], QCheckBox] = {}
        self._locked_pages = set()

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(10)
        title = QLabel("账号权限")
        title.setFont(font(FONT_H3))
        title.setStyleSheet(label_css(FONT_H3, _PAPER, weight=600))
        root.addWidget(title)
        hint = QLabel("管理员可以使用全部页面。测试和用户只看见勾选的页面和标签。")
        hint.setWordWrap(True)
        hint.setFont(font(FONT_XS))
        hint.setStyleSheet(label_css(FONT_XS, _MUTED))
        root.addWidget(hint)

        body = QHBoxLayout()
        body.setSpacing(16)
        self._list = QListWidget()
        self._list.setFont(font(FONT_BODY))
        self._list.setStyleSheet(
            "QListWidget { background:#1c2230; color:%s; border:1px solid %s; border-radius:8px; padding:4px; }"
            "QListWidget::item { min-height:%dpx; padding:4px 8px; }"
            "QListWidget::item:selected { background:#3a2a28; }"
            % (_PAPER, _LINE, _ROW)
        )
        self._list.currentRowChanged.connect(self._show_user)
        body.addWidget(self._list, 1)

        form = QVBoxLayout()
        self._role = QComboBox()
        self._role.setFont(font(FONT_BODY))
        self._role.setMinimumHeight(_ROW)
        self._role.currentIndexChanged.connect(self._on_role_changed)
        form.addWidget(self._role)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        host = QWidget()
        self._checks = QVBoxLayout(host)
        self._checks.setContentsMargins(0, 0, 0, 0)
        self._checks.setSpacing(6)
        scroll.setWidget(host)
        form.addWidget(scroll, 1)
        body.addLayout(form, 2)
        root.addLayout(body, 1)

        self._error = QLabel("")
        self._error.setWordWrap(True)
        self._error.setFont(font(FONT_XS))
        self._error.setStyleSheet(label_css(FONT_XS, "#e7a090"))
        root.addWidget(self._error)

        row = QHBoxLayout()
        close = QPushButton("关闭")
        save = QPushButton("保存")
        for btn, primary in ((close, False), (save, True)):
            btn.setFont(font(FONT_BODY))
            btn.setMinimumHeight(_ROW)
            btn.setStyleSheet(button_css(
                FONT_BODY,
                "#fffaf6" if primary else _PAPER,
                bg="#c4513a" if primary else "transparent",
                border="none" if primary else "1px solid " + _LINE,
                padding="8px 16px",
            ))
        close.clicked.connect(self.reject)
        save.clicked.connect(self._save)
        row.addWidget(close, 1)
        row.addWidget(save, 1)
        root.addLayout(row)
        self._load()

    def _client(self) -> BackendHttpClient:
        return BackendHttpClient(timeout_sec=20)

    def _load(self) -> None:
        client = self._client()
        try:
            self._catalog = client.request_json_strict("GET", "/api/auth/catalog", timeout_sec=20)
            users = client.request_api("GET", "/api/users", timeout_sec=20)
        except RuntimeError as exc:
            self._error.setText(str(exc).split("\n")[-1][:180])
            return
        self._users = users if isinstance(users, list) else []
        self._role.blockSignals(True)
        self._role.clear()
        for role in self._catalog.get("roles") or []:
            self._role.addItem(str(role.get("label") or role.get("id")), str(role.get("id")))
        self._role.blockSignals(False)
        self._build_checks()
        self._list.clear()
        for user in self._users:
            label = f"{user.get('display_name') or user.get('username')}  ·  {user.get('role_label') or ''}"
            self._list.addItem(label)
        if self._users:
            self._list.setCurrentRow(0)

    def _build_checks(self) -> None:
        while self._checks.count():
            item = self._checks.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._page_boxes.clear()
        self._tab_boxes.clear()
        self._locked_pages.clear()
        for page in self._catalog.get("pages") or []:
            pid = str(page.get("id") or "")
            box = QCheckBox(str(page.get("title") or pid))
            box.setFont(font(FONT_BODY))
            if page.get("locked"):
                box.setChecked(True)
                box.setEnabled(False)
                self._locked_pages.add(pid)
            self._page_boxes[pid] = box
            self._checks.addWidget(box)
            for tab in page.get("tabs") or []:
                tid = str(tab.get("id") or "")
                child = QCheckBox("    " + str(tab.get("title") or tid))
                child.setFont(font(FONT_XS))
                self._tab_boxes[(pid, tid)] = child
                self._checks.addWidget(child)
        self._checks.addStretch(1)

    def _show_user(self, row: int) -> None:
        if row < 0 or row >= len(self._users):
            return
        user = self._users[row]
        role = str(user.get("role") or "user")
        idx = self._role.findData(role)
        self._role.blockSignals(True)
        self._role.setCurrentIndex(max(0, idx))
        self._role.blockSignals(False)
        pages = set(user.get("pages") or [])
        tabs = user.get("tabs") if isinstance(user.get("tabs"), dict) else {}
        admin = role == "admin"
        for pid, box in self._page_boxes.items():
            box.setChecked(True if admin or pid in self._locked_pages else pid in pages)
            box.setEnabled(not admin and pid not in self._locked_pages)
        for (pid, tid), box in self._tab_boxes.items():
            allowed = tabs.get(pid)
            box.setChecked(admin or not isinstance(allowed, list) or tid in allowed)
            box.setEnabled(not admin)

    def _on_role_changed(self) -> None:
        admin = self._role.currentData() == "admin"
        for pid, box in self._page_boxes.items():
            if admin:
                box.setChecked(True)
            box.setEnabled(not admin and pid not in self._locked_pages)
        for box in self._tab_boxes.values():
            if admin:
                box.setChecked(True)
            box.setEnabled(not admin)
        if admin:
            return
        defaults = ((self._catalog.get("defaults") or {}).get(self._role.currentData()) or {})
        pages = set(defaults.get("pages") or [])
        tabs = defaults.get("tabs") if isinstance(defaults.get("tabs"), dict) else {}
        for pid, box in self._page_boxes.items():
            if pid not in self._locked_pages:
                box.setChecked(pid in pages)
        for (pid, tid), box in self._tab_boxes.items():
            allowed = tabs.get(pid)
            box.setChecked(not isinstance(allowed, list) or tid in allowed)

    def _save(self) -> None:
        row = self._list.currentRow()
        if row < 0 or row >= len(self._users):
            return
        user = self._users[row]
        role = str(self._role.currentData() or "user")
        payload: dict = {"roles": [role]}
        if role != "admin":
            pages = [pid for pid, box in self._page_boxes.items() if box.isChecked()]
            tabs = {}
            for (pid, tid), box in self._tab_boxes.items():
                if pid not in pages:
                    continue
                tabs.setdefault(pid, [])
                if box.isChecked():
                    tabs[pid].append(tid)
            payload["pages"] = pages
            payload["tabs"] = tabs
        try:
            saved = self._client().request_json_strict(
                "PATCH", f"/api/users/{user.get('id')}", payload, timeout_sec=20,
            )
        except RuntimeError as exc:
            self._error.setStyleSheet(label_css(FONT_XS, "#e7a090"))
            self._error.setText(str(exc).split("\n")[-1][:180])
            return
        self._users[row] = saved
        self._list.item(row).setText(
            f"{saved.get('display_name') or saved.get('username')}  ·  {saved.get('role_label') or ''}"
        )
        self._error.setStyleSheet(label_css(FONT_XS, "#b7d7c4"))
        self._error.setText("已保存。对方重新登录后按新的页面生效。")
