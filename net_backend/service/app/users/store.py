"""用户与角色权限存储（JSON 单文件，与本项目其他业务数据一致）。

角色只有三个，页面和标签的名单在 shared/product_access.py：
- admin  管理员：全部接口、全部页面
- tester 测试：日常接口，默认只开英语页面
- user   用户：日常接口，默认开日常页面

旧的 viewer 会在启动时收成 user。页面授权存在用户记录的 pages / tabs 字段，
不另建一张用户表。
"""

from __future__ import annotations

import os
import re
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.repositories.json_repo import JsonRepository
from app.users.security import hash_password, new_token, verify_password

_DAILY = ["agent.chat", "agent.scene", "data.read", "data.write"]
ROLE_PERMISSIONS: Dict[str, List[str]] = {
    "admin": ["*"],
    "tester": list(_DAILY),
    "user": list(_DAILY),
}

SESSION_TTL_SEC = 7 * 24 * 3600


def has_permission(user: Dict[str, Any], permission: str) -> bool:
    perms: List[str] = []
    for role in user.get("roles") or []:
        perms.extend(ROLE_PERMISSIONS.get(str(role), []))
    return "*" in perms or permission in perms


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class UserStore:
    """用户 + 会话的持久化；线程安全由 JsonRepository 的原子写保证。"""

    def __init__(self, path: str) -> None:
        self._repo = JsonRepository(path, default_data={"version": 1, "users": [], "sessions": {}})

    # ------------------------------------------------------------------ 用户
    @staticmethod
    def _access_module():
        from app.agent.shared_modules import load

        return load("product_access")

    @classmethod
    def _public(cls, user: Dict[str, Any]) -> Dict[str, Any]:
        access = cls._access_module().resolve_access(user)
        return {
            "id": user.get("id"),
            "username": user.get("username"),
            "display_name": user.get("display_name", ""),
            "roles": [access["role"]],
            "disabled": bool(user.get("disabled")),
            "pending": bool(user.get("pending")),
            "created_at": user.get("created_at", ""),
            "role": access["role"],
            "role_label": access["role_label"],
            "pages": access["pages"],
            "tabs": access["tabs"],
        }

    def list_users(self) -> List[Dict[str, Any]]:
        return [self._public(u) for u in self._repo.load().get("users", [])]

    def get_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        for u in self._repo.load().get("users", []):
            if u.get("id") == user_id:
                return u
        return None

    @staticmethod
    def _find_by_name(data: Dict[str, Any], username: str) -> Optional[Dict[str, Any]]:
        for u in data.get("users", []):
            if u.get("username") == username:
                return u
        return None

    def create_user(
        self,
        username: str,
        password: str,
        *,
        roles: Optional[List[str]] = None,
        display_name: str = "",
    ) -> Dict[str, Any]:
        username = (username or "").strip()
        if not username or not password:
            raise ValueError("用户名与密码不能为空")
        roles = [self._access_module().normalize_role(roles or ["user"])]
        data = self._repo.load()
        if self._find_by_name(data, username):
            raise ValueError("用户名已存在")
        user = {
            "id": f"u_{uuid.uuid4().hex[:12]}",
            "username": username,
            "display_name": display_name or username,
            "password_hash": hash_password(password),
            "roles": roles,
            "disabled": False,
            "pending": False,
            "created_at": _now_iso(),
        }
        data.setdefault("users", []).append(user)
        self._repo.save(data)
        return self._public(user)

    def update_user(
        self,
        user_id: str,
        *,
        roles=None,
        display_name=None,
        disabled=None,
        pages=None,
        tabs=None,
    ) -> Optional[Dict[str, Any]]:
        access = self._access_module()
        data = self._repo.load()
        for u in data.get("users", []):
            if u.get("id") != user_id:
                continue
            if roles is not None:
                role = access.normalize_role(roles)
                u["roles"] = [role]
                if pages is None:
                    u["pages"] = None if role == "admin" else access.default_page_ids(role)
                    u["tabs"] = {}
            if pages is not None:
                u["pages"] = access.sanitize_pages(pages)
            if tabs is not None:
                page_list = u.get("pages")
                if not isinstance(page_list, list):
                    page_list = access.default_page_ids(access.normalize_role(u.get("roles")))
                u["tabs"] = access.sanitize_tabs(tabs, page_list)
            if display_name is not None:
                u["display_name"] = str(display_name)
            if disabled is not None:
                u["disabled"] = bool(disabled)
                if u["disabled"]:
                    self._drop_sessions_for_user(data, user_id)
                else:
                    u["pending"] = False
            self._repo.save(data)
            return self._public(u)
        return None

    def delete_user(self, user_id: str) -> bool:
        data = self._repo.load()
        users = data.get("users", [])
        kept = [u for u in users if u.get("id") != user_id]
        if len(kept) == len(users):
            return False
        data["users"] = kept
        self._drop_sessions_for_user(data, user_id)
        self._repo.save(data)
        return True

    def change_password(self, user_id: str, new_password: str) -> bool:
        data = self._repo.load()
        for u in data.get("users", []):
            if u.get("id") == user_id:
                u["password_hash"] = hash_password(new_password)
                self._drop_sessions_for_user(data, user_id)
                self._repo.save(data)
                return True
        return False

    # ------------------------------------------------------------------ 会话
    @staticmethod
    def _drop_sessions_for_user(data: Dict[str, Any], user_id: str) -> None:
        sessions = data.get("sessions") or {}
        data["sessions"] = {t: s for t, s in sessions.items() if s.get("user_id") != user_id}

    def register_account(
        self,
        username: str,
        password: str,
        *,
        display_name: str = "",
        pending: bool = True,
    ) -> Dict[str, Any]:
        """公开注册。默认待开通：管理员把 disabled 改回 false 后才能登录。"""
        username = (username or "").strip()
        if not re.fullmatch(r"[\w\-]{3,32}", username):
            raise ValueError("用户名需要 3 到 32 位，只能含字母、数字、下划线和连字符")
        if username.lower() == "admin":
            raise ValueError("这个用户名不可注册")
        if len(password or "") < 6:
            raise ValueError("密码至少 6 位")
        user = self.create_user(username, password, roles=["user"], display_name=display_name)
        if not pending:
            return user
        data = self._repo.load()
        for stored in data.get("users", []):
            if stored.get("id") == user["id"]:
                stored["pending"] = True
                stored["disabled"] = True
                break
        self._repo.save(data)
        user["pending"] = True
        user["disabled"] = True
        return user

    def authenticate(self, username: str, password: str) -> Tuple[str, Optional[str]]:
        """返回 (ok|bad|pending|disabled, token)。口令不对时不区分账号是否存在。"""
        data = self._repo.load()
        user = self._find_by_name(data, (username or "").strip())
        if not user or not verify_password(password, str(user.get("password_hash", ""))):
            return "bad", None
        if user.get("pending"):
            return "pending", None
        if user.get("disabled"):
            return "disabled", None
        token = new_token()
        now = time.time()
        sessions = data.get("sessions") or {}
        sessions = {t: s for t, s in sessions.items() if now - float(s.get("issued_at", 0)) < SESSION_TTL_SEC}
        sessions[token] = {"user_id": user["id"], "issued_at": now}
        data["sessions"] = sessions
        self._repo.save(data)
        return "ok", token

    def login(self, username: str, password: str) -> Optional[str]:
        status, token = self.authenticate(username, password)
        return token if status == "ok" else None

    def logout(self, token: str) -> None:
        data = self._repo.load()
        sessions = data.get("sessions") or {}
        if sessions.pop(token, None) is not None:
            data["sessions"] = sessions
            self._repo.save(data)

    def user_for_token(self, token: str) -> Optional[Dict[str, Any]]:
        data = self._repo.load()
        session = (data.get("sessions") or {}).get(token)
        if not session:
            return None
        if time.time() - float(session.get("issued_at", 0)) >= SESSION_TTL_SEC:
            return None
        user = self.get_user(str(session.get("user_id", "")))
        if not user or user.get("disabled"):
            return None
        return user

    @staticmethod
    def token_from_request(authorization: str) -> Optional[str]:
        if not authorization:
            return None
        parts = authorization.split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return parts[1].strip() or None
        return None

    # ------------------------------------------------------------------ 初始化
    def normalize_roles(self) -> None:
        """把旧的 viewer 和其他杂项角色收成 admin / tester / user。"""
        access = self._access_module()
        data = self._repo.load()
        changed = False
        for user in data.get("users") or []:
            role = access.normalize_role(user.get("roles"))
            if user.get("roles") != [role]:
                user["roles"] = [role]
                changed = True
        if changed:
            self._repo.save(data)

    def ensure_default_admin(self) -> None:
        """保证至少有一个可用的管理员。已有管理员时不改密码。

        用户名、密码、显示名可用 LLM_ADMIN_USER / LLM_ADMIN_PASSWORD / LLM_ADMIN_NAME 覆盖。
        指定的用户名如果已经存在，会被提升为管理员并解除停用。
        """
        self.normalize_roles()
        access = self._access_module()
        data = self._repo.load()
        users = [u for u in (data.get("users") or []) if isinstance(u, dict)]
        explicit = os.getenv("LLM_ADMIN_USER", "").strip()
        username = explicit or "admin"
        named = self._find_by_name(data, username)

        def _is_active_admin(record: Dict[str, Any]) -> bool:
            return access.normalize_role(record.get("roles")) == "admin" and not record.get("disabled")

        if explicit and named is not None and not _is_active_admin(named):
            self.update_user(str(named.get("id")), roles=["admin"], disabled=False)
            print(f"[users] 已将 {username!r} 设为管理员")
            return
        if any(_is_active_admin(u) for u in users):
            return
        if named is not None:
            self.update_user(str(named.get("id")), roles=["admin"], disabled=False)
            print(f"[users] 已恢复管理员 {username!r}")
            return
        password = os.getenv("LLM_ADMIN_PASSWORD", "admin123")
        display = os.getenv("LLM_ADMIN_NAME", "管理员") or "管理员"
        self.create_user(username, password, roles=["admin"], display_name=display)
        print(f"[users] 已创建管理员 {username!r}（请尽快修改密码）")
