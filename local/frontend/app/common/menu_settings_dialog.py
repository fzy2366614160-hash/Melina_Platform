"""管理员开关功能菜单。关掉的项，其他账号下次启动就进不去。管理员自己不受这个限制。"""

from __future__ import annotations

from PySide2.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from app.common.auth_session import save_menu
from app.common.backend_http_base import auth_http_base
from app.common.http_client import BackendHttpClient
from app.common.typography import FONT_BODY, FONT_H3, FONT_XS, button_css, font, label_css

_INK = "#12151c"
_PAPER = "#f4efe6"
_MUTED = "#b7ad9f"
_LINE = "#3d4658"
_ROW = int(FONT_BODY * 1.6 + 12)


class MenuSettingsDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("MenuSettings")
        self.setWindowTitle("功能菜单")
        self.setMinimumWidth(420)
        self.setStyleSheet(
            "#MenuSettings { background:%s; }"
            "#MenuSettings QLabel, #MenuSettings QCheckBox { background:transparent; border:none; color:%s; }"
            % (_INK, _PAPER)
        )
        self._boxes: dict = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(10)
        title = QLabel("功能菜单")
        title.setFont(font(FONT_H3))
        title.setStyleSheet(label_css(FONT_H3, _PAPER, weight=600))
        root.addWidget(title)
        hint = QLabel("关掉的功能，其他账号下次打开程序就不会再看到。管理员账号不受这个开关限制。主页不能关。")
        hint.setWordWrap(True)
        hint.setFont(font(FONT_XS))
        hint.setStyleSheet(label_css(FONT_XS, _MUTED))
        root.addWidget(hint)
        self._checks = QVBoxLayout()
        self._checks.setSpacing(6)
        root.addLayout(self._checks)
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
        return BackendHttpClient(auth_http_base(), timeout_sec=20)

    def _load(self) -> None:
        try:
            data = self._client().request_json_strict("GET", "/api/auth/menu", timeout_sec=20)
        except RuntimeError as exc:
            self._error.setText(str(exc).split("\n")[-1][:180])
            return
        for item in data.get("items") or []:
            pid = str(item.get("id") or "")
            if not pid:
                continue
            box = QCheckBox(str(item.get("title") or pid))
            box.setFont(font(FONT_BODY))
            box.setMinimumHeight(_ROW)
            box.setChecked(bool(item.get("enabled", True)))
            if item.get("locked"):
                box.setEnabled(False)
            self._boxes[pid] = box
            self._checks.addWidget(box)

    def _save(self) -> None:
        enabled = {pid: box.isChecked() for pid, box in self._boxes.items()}
        try:
            data = self._client().request_json_strict("PUT", "/api/auth/menu", {"enabled": enabled}, timeout_sec=20)
        except RuntimeError as exc:
            self._error.setStyleSheet(label_css(FONT_XS, "#e7a090"))
            self._error.setText(str(exc).split("\n")[-1][:180])
            return
        items = data.get("items") if isinstance(data.get("items"), list) else []
        save_menu(items)
        parent = self.parent()
        if parent is not None and hasattr(parent, "_apply_page_access"):
            parent._apply_page_access()
        self._error.setStyleSheet(label_css(FONT_XS, "#b7d7c4"))
        self._error.setText("已保存。其他账号下次打开程序会按这个菜单显示。")
