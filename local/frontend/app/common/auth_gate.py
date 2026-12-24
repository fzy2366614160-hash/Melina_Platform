"""桌面启动时先向 Melina 核对账号。核对之后，业务数据走本机后端。"""

from __future__ import annotations

import os
import socket

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from app.common.auth_session import clear_session, load_token, load_user, save_session, session_expired
from app.common.backend_http_base import auth_http_base
from app.common.http_client import BackendHttpClient
from app.common.product_access_loader import client_version, product_access
from app.common.typography import FONT_BODY, FONT_H3, FONT_XS, button_css, font, input_css, label_css

_INK = "#12151c"
_PAPER = "#f4efe6"
_MUTED = "#b7ad9f"
_LINE = "#3d4658"
_FIELD = "#1c2230"
_ACCENT = "#c4513a"


def _row_height() -> int:
    return int(FONT_BODY * 1.6 + 16)


class LoginDialog(QDialog):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("MelinaLogin")
        self.setWindowTitle("登录 Melina")
        self.setModal(True)
        self.setMinimumWidth(440)
        self.setStyleSheet(
            "#MelinaLogin { background:%s; }"
            "#MelinaLogin QLabel { background:transparent; border:none; }"
            % _INK
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 28, 28, 24)
        root.setSpacing(12)

        self._title = QLabel("登录后才能使用这台客户端")
        self._title.setFont(font(FONT_H3))
        self._title.setStyleSheet(label_css(FONT_H3, _PAPER, weight=600))
        root.addWidget(self._title)

        hint = QLabel("每次打开都会向 Melina 核对账号。核对不过，或连不上，就不能进入。密码大约 7 天要重新输入一次。")
        hint.setWordWrap(True)
        hint.setFont(font(FONT_XS))
        hint.setStyleSheet(label_css(FONT_XS, _MUTED))
        root.addWidget(hint)

        self._display = QLineEdit()
        self._display.setPlaceholderText("怎么称呼你，可以不填")
        self._user = QLineEdit()
        self._user.setPlaceholderText("用户名")
        self._pass = QLineEdit()
        self._pass.setPlaceholderText("密码")
        self._pass.setEchoMode(QLineEdit.Password)
        self._invite = QLineEdit()
        self._invite.setPlaceholderText("邀请码，没有要求就留空")
        for edit in (self._display, self._user, self._pass, self._invite):
            edit.setFont(font(FONT_BODY))
            edit.setMinimumHeight(_row_height())
            edit.setStyleSheet(input_css(FONT_BODY, _PAPER, _FIELD, _LINE, padding="8px 12px"))
            root.addWidget(edit)
        self._display.hide()
        self._invite.hide()

        self._error = QLabel("")
        self._error.setWordWrap(True)
        self._error.setFont(font(FONT_XS))
        self._error.setStyleSheet(label_css(FONT_XS, "#e7a090"))
        root.addWidget(self._error)

        row = QHBoxLayout()
        row.setSpacing(8)
        self._switch = QPushButton("注册账号")
        cancel = QPushButton("退出")
        self._ok = QPushButton("登录")
        for button in (self._switch, cancel, self._ok):
            button.setFont(font(FONT_BODY))
            button.setMinimumHeight(_row_height())
        quiet = button_css(FONT_BODY, _PAPER, bg="transparent", border="1px solid " + _LINE, padding="8px 16px")
        self._switch.setStyleSheet(quiet)
        cancel.setStyleSheet(quiet)
        self._ok.setStyleSheet(button_css(FONT_BODY, "#fffaf6", bg=_ACCENT, border="none", padding="8px 16px"))
        self._switch.clicked.connect(self._toggle_mode)
        cancel.clicked.connect(self.reject)
        self._ok.clicked.connect(self._submit)
        self._pass.returnPressed.connect(self._submit)
        row.addWidget(self._switch, 1)
        row.addWidget(cancel, 1)
        row.addWidget(self._ok, 1)
        root.addLayout(row)
        self._mode = "login"

    def _toggle_mode(self) -> None:
        if self._mode == "login":
            self._mode = "register"
            self._title.setText("注册一个 Melina 账号")
            self._switch.setText("返回登录")
            self._ok.setText("提交注册")
            self._display.show()
            self._invite.show()
        else:
            self._mode = "login"
            self._title.setText("登录后才能使用这台客户端")
            self._switch.setText("注册账号")
            self._ok.setText("登录")
            self._display.hide()
            self._invite.hide()
        self._error.setText("")

    def _submit(self) -> None:
        if self._mode == "register":
            self._register()
            return
        self._login()

    def _register(self) -> None:
        username = self._user.text().strip()
        password = self._pass.text()
        if len(username) < 3 or len(password) < 6:
            self._error.setText("用户名至少 3 位，密码至少 6 位。")
            return
        self._error.setText("正在提交…")
        client = BackendHttpClient(auth_http_base(), timeout_sec=20)
        try:
            data = client.request_json_strict(
                "POST",
                "/api/auth/register",
                {
                    "username": username,
                    "password": password,
                    "display_name": self._display.text().strip(),
                    "invite_code": self._invite.text().strip(),
                },
                timeout_sec=20,
            )
        except RuntimeError as exc:
            self._error.setText(str(exc).split("\n")[-1][:180])
            return
        self._pass.clear()
        self._toggle_mode()
        if data.get("pending"):
            self._error.setText("已提交，等开通后用同一套用户名和密码登录。")
        else:
            self._error.setText("已开通，请登录。")

    def _login(self) -> None:
        username = self._user.text().strip()
        password = self._pass.text()
        if not username or not password:
            self._error.setText("请填写用户名和密码。")
            return
        self._error.setText("正在登录…")
        client = BackendHttpClient(auth_http_base(), timeout_sec=20)
        try:
            data = client.request_json_strict(
                "POST",
                "/api/auth/login",
                {"username": username, "password": password},
                timeout_sec=20,
            )
        except RuntimeError as exc:
            self._error.setText(str(exc).split("\n")[-1][:180])
            return
        token = str(data.get("token") or "")
        if not token:
            self._error.setText("服务器没有返回登录凭证。")
            return
        user = data.get("user") if isinstance(data.get("user"), dict) else {}
        user = settle_data_plane(user)
        save_session(token, username, user, expires_at=_expires_at(data, user))
        self.accept()


def _local_backend_up() -> bool:
    port = 8765
    raw = os.getenv("LLM_BACKEND_URL", "")
    if ":" in raw.rsplit("/", 1)[-1]:
        try:
            port = int(raw.rsplit(":", 1)[-1])
        except ValueError:
            port = 8765
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.3)
    try:
        return sock.connect_ex(("127.0.0.1", port)) == 0
    except OSError:
        return False
    finally:
        sock.close()


def local_install_allowed(user: dict) -> bool:
    """本地安装包只给开通了本地后端的账号和管理员。"""
    record = user if isinstance(user, dict) else {}
    if str(record.get("role") or "") == "admin":
        return True
    return record.get("local_backend") == "granted"


def settle_data_plane(user: dict) -> dict:
    """Melina 确认账号之后，业务请求走本机后端，不再绕隧道。"""
    record = dict(user or {})
    record["data_plane"] = "local" if _local_backend_up() else "remote"
    return record


def _expires_at(payload: dict, user: dict):
    if payload.get("expires_at") not in (None, ""):
        return payload.get("expires_at")
    return user.get("expires_at")


def fetch_policy() -> dict:
    client = BackendHttpClient(auth_http_base(), timeout_sec=6)
    try:
        return client.request_json_strict("GET", "/api/auth/policy", timeout_sec=6)
    except RuntimeError:
        return {}


def client_is_current(policy: dict | None = None) -> tuple[bool, str]:
    """返回 (可以登录, 给用户看的说明)。服务器没有版本接口时放行。"""
    info = policy if isinstance(policy, dict) else fetch_policy()
    minimum = str(info.get("min_client") or "")
    if not minimum:
        return True, ""
    try:
        ok = bool(product_access().version_ok(client_version(), minimum))
    except Exception:
        return True, ""
    if ok:
        return True, ""
    return False, f"当前版本 {client_version()} 低于服务器要求的 {minimum}。请到 melina.com.cn 下载新版本。"


def may_enter_without_melina(error_text: str, *, expired: bool, data_plane: str) -> bool:
    """本地前端每次进入都要在 Melina 上核对。连不上、过期、停用都不能先进入。"""
    del error_text, expired, data_plane
    return False


def should_require_login() -> bool:
    """桌面每次进入都先向 Melina 确认账号。"""
    return True


def refresh_menu() -> None:
    """每次进入程序都向 Melina 要一次功能菜单。失败时沿用上次记下的菜单。"""
    from app.common.auth_session import save_menu

    client = BackendHttpClient(auth_http_base(), timeout_sec=8)
    try:
        data = client.request_json_strict("GET", "/api/auth/menu", timeout_sec=8)
    except RuntimeError:
        return
    items = data.get("items") if isinstance(data, dict) else None
    if isinstance(items, list):
        save_menu(items)


def ensure_login() -> bool:
    """每次打开都向 Melina 核对。会话没过期时不用重输密码，但核对失败就不能进入。"""
    ok, reason = client_is_current()
    if not ok:
        QMessageBox.critical(None, "需要更新", reason)
        return False
    if load_token() and session_expired():
        clear_session()
    client = BackendHttpClient(auth_http_base(), timeout_sec=8)
    notice = ""
    if load_token():
        try:
            user = client.request_json_strict("GET", "/api/auth/me", timeout_sec=8)
            user = settle_data_plane(user if isinstance(user, dict) else {})
            save_session(load_token(), str(user.get("username") or ""), user, expires_at=_expires_at({}, user))
            refresh_menu()
            return _finish_login()
        except RuntimeError as exc:
            text = str(exc)
            if may_enter_without_melina(
                text,
                expired=session_expired(),
                data_plane=str(load_user().get("data_plane") or ""),
            ):
                return True
            if "无法连接" in text:
                notice = "连不上 Melina，这次没有核对成功，不能进入。"
            else:
                clear_session()
    dialog = LoginDialog()
    if notice:
        dialog._error.setText(notice)
    dialog.setWindowFlag(Qt.WindowCloseButtonHint, True)
    if dialog.exec_() != QDialog.Accepted:
        return False
    refresh_menu()
    return _finish_login()


def _finish_login() -> bool:
    from app.common.runtime_mode import local_package_root

    if local_package_root() and not local_install_allowed(load_user()):
        QMessageBox.critical(
            None,
            "不能使用本地版",
            "这个账号没有本地后端权限。请改用网站上的客户端，或让管理员开通本地权限。",
        )
        return False
    return True
