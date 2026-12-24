"""桌面端登录态。存在用户目录，不进安装包，也不进仓库。"""

from __future__ import annotations

import json
import os
import time
from typing import Dict

LEASE_SECONDS = 7 * 24 * 3600


def session_file() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Melina", "session.json")


def _read() -> Dict:
    try:
        with open(session_file(), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def load_token() -> str:
    return str(_read().get("token") or "").strip()


def load_user() -> Dict:
    user = _read().get("user")
    return user if isinstance(user, dict) else {}


def session_identity() -> tuple:
    """当前登录名和角色。没有会话时两个都是空字符串。"""
    data = _read()
    user = data.get("user") if isinstance(data.get("user"), dict) else {}
    name = str(user.get("username") or data.get("username") or "").strip()
    role = str(user.get("role") or "").strip()
    return name, role


def session_expired() -> bool:
    """没有到期时间的旧会话交给服务器判断。写了到期时间并且过了，就必须重新输入密码。"""
    raw = _read().get("expires_at")
    if raw in (None, ""):
        return False
    try:
        return time.time() >= float(raw)
    except (TypeError, ValueError):
        return False


def uses_local_data() -> bool:
    return load_user().get("data_plane") == "local"


def load_menu() -> list:
    items = _read().get("menu")
    return items if isinstance(items, list) else []


def save_menu(items: list) -> None:
    data = _read()
    data["menu"] = items
    _write(data)


def save_session(token: str, username: str, user: Dict | None = None, expires_at: float | None = None) -> None:
    payload: Dict = {"token": token, "username": username}
    previous = _read().get("menu")
    if isinstance(previous, list):
        payload["menu"] = previous
    if isinstance(user, dict):
        payload["user"] = user
        if expires_at is None and user.get("expires_at") not in (None, ""):
            expires_at = user.get("expires_at")
    if expires_at in (None, ""):
        expires_at = time.time() + LEASE_SECONDS
    try:
        payload["expires_at"] = float(expires_at)
    except (TypeError, ValueError):
        payload["expires_at"] = time.time() + LEASE_SECONDS
    _write(payload)


def _write(payload: Dict) -> None:
    path = session_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False)


def clear_session() -> None:
    try:
        os.remove(session_file())
    except OSError:
        pass


def authorization_headers() -> Dict[str, str]:
    token = load_token()
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}
