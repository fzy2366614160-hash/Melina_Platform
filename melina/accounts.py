"""Melina 上的账号库。只存账号、会话和本地后端开通，不存笔记和对话。"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from security import hash_password, new_token, verify_password
from settings import SESSION_TTL_SEC

_NAME = re.compile(r"[\w\-]{3,32}")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _access():
    import product_access

    return product_access


class AccountDB:
    def __init__(self, path: str) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.path = path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init()

    def _ensure_cloud_drive_column(self) -> None:
        rows = self._conn.execute("PRAGMA table_info(users)").fetchall()
        if not rows:
            return
        names = {str(row[1]) for row in rows}
        if "cloud_drive" not in names:
            self._conn.execute("ALTER TABLE users ADD COLUMN cloud_drive TEXT NOT NULL DEFAULT 'off'")
            self._conn.commit()

    def _init(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                display_name TEXT NOT NULL DEFAULT '',
                role TEXT NOT NULL,
                disabled INTEGER NOT NULL DEFAULT 0,
                pending INTEGER NOT NULL DEFAULT 0,
                pages_json TEXT,
                tabs_json TEXT,
                local_backend TEXT NOT NULL DEFAULT 'remote',
                cloud_drive TEXT NOT NULL DEFAULT 'off',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                issued_at REAL NOT NULL,
                expires_at REAL NOT NULL
            );
            """
        )
        self._conn.commit()
        self._ensure_cloud_drive_column()

    def close(self) -> None:
        self._conn.close()

    def _user_row(self, username: str) -> Optional[sqlite3.Row]:
        return self._conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()

    def _by_id(self, user_id: str) -> Optional[sqlite3.Row]:
        return self._conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

    def public_user(self, row: sqlite3.Row, *, expires_at: Optional[float] = None) -> Dict[str, Any]:
        access = _access()
        pages = json.loads(row["pages_json"]) if row["pages_json"] else None
        tabs = json.loads(row["tabs_json"]) if row["tabs_json"] else None
        record = {"roles": [row["role"]], "pages": pages, "tabs": tabs if isinstance(tabs, dict) else None}
        resolved = access.resolve_access(record)
        local_backend = row["local_backend"] if row["local_backend"] in ("remote", "pending", "granted") else "remote"
        if resolved["role"] == "admin":
            local_backend = "granted"
        data_plane = "local" if local_backend == "granted" else "remote"
        try:
            cloud_drive = row["cloud_drive"]
        except (IndexError, KeyError):
            cloud_drive = "off"
        if cloud_drive not in ("off", "pending", "granted"):
            cloud_drive = "off"
        if resolved["role"] == "admin":
            cloud_drive = "granted"
        out = {
            "id": row["id"],
            "username": row["username"],
            "display_name": row["display_name"] or row["username"],
            "roles": [resolved["role"]],
            "role": resolved["role"],
            "role_label": resolved["role_label"],
            "disabled": bool(row["disabled"]),
            "pending": bool(row["pending"]),
            "created_at": row["created_at"],
            "pages": resolved["pages"],
            "tabs": resolved["tabs"],
            "local_backend": local_backend,
            "data_plane": data_plane,
            "cloud_drive": cloud_drive,
        }
        if expires_at is not None:
            out["expires_at"] = expires_at
        return out

    def list_users(self) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM users ORDER BY created_at").fetchall()
        return [self.public_user(row) for row in rows]

    def register_account(self, username: str, password: str, *, display_name: str = "", pending: bool = True) -> Dict[str, Any]:
        username = (username or "").strip()
        if not _NAME.fullmatch(username):
            raise ValueError("用户名需要 3 到 32 位，只能含字母、数字、下划线和连字符")
        if username.lower() == "admin":
            raise ValueError("这个用户名不可注册")
        if len(password or "") < 6:
            raise ValueError("密码至少 6 位")
        with self._lock:
            if self._user_row(username) is not None:
                raise ValueError("用户名已存在")
            user_id = f"u_{uuid.uuid4().hex[:12]}"
            self._conn.execute(
                """INSERT INTO users
                   (id, username, password_hash, display_name, role, disabled, pending, local_backend, created_at)
                   VALUES (?, ?, ?, ?, 'user', ?, ?, 'remote', ?)""",
                (user_id, username, hash_password(password), display_name or username, 1 if pending else 0, 1 if pending else 0, _now()),
            )
            self._conn.commit()
            row = self._by_id(user_id)
        return self.public_user(row)

    def authenticate(self, username: str, password: str) -> tuple[str, Optional[str], Optional[float]]:
        """返回 (ok|bad|pending|disabled, token, expires_at)。"""
        now = time.time()
        with self._lock:
            row = self._user_row((username or "").strip())
            if row is None or not verify_password(password, str(row["password_hash"])):
                return "bad", None, None
            if row["pending"]:
                return "pending", None, None
            if row["disabled"]:
                return "disabled", None, None
            token = new_token()
            expires = now + SESSION_TTL_SEC
            self._conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
            self._conn.execute(
                "INSERT INTO sessions (token, user_id, issued_at, expires_at) VALUES (?, ?, ?, ?)",
                (token, row["id"], now, expires),
            )
            self._conn.commit()
        return "ok", token, expires

    def logout(self, token: str) -> None:
        if not token:
            return
        with self._lock:
            self._conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            self._conn.commit()

    def user_for_token(self, token: str) -> Optional[Dict[str, Any]]:
        if not token:
            return None
        now = time.time()
        with self._lock:
            session = self._conn.execute("SELECT * FROM sessions WHERE token = ?", (token,)).fetchone()
            if session is None or float(session["expires_at"]) <= now:
                if session is not None:
                    self._conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                    self._conn.commit()
                return None
            row = self._by_id(str(session["user_id"]))
            if row is None or row["disabled"] or row["pending"]:
                return None
            expires = float(session["expires_at"])
        return self.public_user(row, expires_at=expires)

    def update_user(
        self,
        user_id: str,
        *,
        roles=None,
        display_name=None,
        disabled=None,
        pages=None,
        tabs=None,
        local_backend=None,
        cloud_drive=None,
    ) -> Optional[Dict[str, Any]]:
        access = _access()
        with self._lock:
            row = self._by_id(user_id)
            if row is None:
                return None
            role = row["role"]
            pages_json = row["pages_json"]
            tabs_json = row["tabs_json"]
            if roles is not None:
                role = access.normalize_role(roles)
                if pages is None:
                    pages_json = None
                    tabs_json = None
            if pages is not None:
                pages_json = json.dumps(access.sanitize_pages(pages), ensure_ascii=False)
            if tabs is not None:
                page_list = json.loads(pages_json) if pages_json else access.default_page_ids(role)
                tabs_json = json.dumps(access.sanitize_tabs(tabs, page_list), ensure_ascii=False)
            name = row["display_name"] if display_name is None else str(display_name)
            is_disabled = int(row["disabled"]) if disabled is None else int(bool(disabled))
            is_pending = int(row["pending"])
            if disabled is False:
                is_pending = 0
            local = row["local_backend"]
            if local_backend in ("remote", "pending", "granted"):
                local = local_backend
            if role == "admin":
                local = "granted"
            drive = row["cloud_drive"] if "cloud_drive" in row.keys() else "off"
            if cloud_drive in ("off", "pending", "granted"):
                drive = cloud_drive
            if role == "admin":
                drive = "granted"
            self._conn.execute(
                """UPDATE users
                   SET role = ?, display_name = ?, disabled = ?, pending = ?,
                       pages_json = ?, tabs_json = ?, local_backend = ?, cloud_drive = ?
                   WHERE id = ?""",
                (role, name, is_disabled, is_pending, pages_json, tabs_json, local, drive, user_id),
            )
            if is_disabled:
                self._conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            self._conn.commit()
            row = self._by_id(user_id)
        return self.public_user(row)

    def apply_local(self, user_id: str) -> Dict[str, Any]:
        with self._lock:
            row = self._by_id(user_id)
            if row is None:
                raise ValueError("用户不存在")
            if row["role"] == "admin" or row["local_backend"] == "granted":
                return self.public_user(row)
            self._conn.execute("UPDATE users SET local_backend = 'pending' WHERE id = ?", (user_id,))
            self._conn.commit()
            row = self._by_id(user_id)
        return self.public_user(row)

    def apply_drive(self, user_id: str) -> Dict[str, Any]:
        with self._lock:
            row = self._by_id(user_id)
            if row is None:
                raise ValueError("用户不存在")
            drive = row["cloud_drive"] if "cloud_drive" in row.keys() else "off"
            if row["role"] == "admin" or drive == "granted":
                return self.public_user(row)
            self._conn.execute("UPDATE users SET cloud_drive = 'pending' WHERE id = ?", (user_id,))
            self._conn.commit()
            row = self._by_id(user_id)
        return self.public_user(row)

    def ensure_default_admin(self) -> None:
        explicit = os.getenv("LLM_ADMIN_USER", "").strip()
        username = explicit or "admin"
        with self._lock:
            rows = self._conn.execute("SELECT * FROM users").fetchall()

            def active_admin(record: sqlite3.Row) -> bool:
                return record["role"] == "admin" and not record["disabled"] and not record["pending"]

            named = next((row for row in rows if row["username"] == username), None)
            if explicit and named is not None and not active_admin(named):
                self._conn.execute(
                    "UPDATE users SET role = 'admin', disabled = 0, pending = 0, local_backend = 'granted', cloud_drive = 'granted' WHERE id = ?",
                    (named["id"],),
                )
                self._conn.commit()
                print(f"[melina] 已将 {username!r} 设为管理员")
                return
            if any(active_admin(row) for row in rows):
                return
            if named is not None:
                self._conn.execute(
                    "UPDATE users SET role = 'admin', disabled = 0, pending = 0, local_backend = 'granted', cloud_drive = 'granted' WHERE id = ?",
                    (named["id"],),
                )
                self._conn.commit()
                print(f"[melina] 已恢复管理员 {username!r}")
                return
            password = os.getenv("LLM_ADMIN_PASSWORD", "admin123")
            display = os.getenv("LLM_ADMIN_NAME", "管理员") or "管理员"
            user_id = f"u_{uuid.uuid4().hex[:12]}"
            self._conn.execute(
                """INSERT INTO users
                   (id, username, password_hash, display_name, role, disabled, pending, local_backend, created_at)
                   VALUES (?, ?, ?, ?, 'admin', 0, 0, 'granted', ?)""",
                (user_id, username, hash_password(password), display, _now()),
            )
            self._conn.commit()
            print(f"[melina] 已创建管理员 {username!r}（请尽快修改密码）")


def token_from_header(authorization: str) -> str:
    parts = (authorization or "").split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return ""
