"""用户认证与用户管理 API。

- ``POST /api/auth/register`` 公开注册（默认待开通，无需认证）
- ``POST /api/auth/login``   登录，返回 Bearer Token（无需认证）
- ``POST /api/auth/logout``  注销当前会话
- ``GET  /api/auth/me``      当前用户信息
- ``/api/users/**``          用户管理（需 admin）

鉴权策略：仅当请求带 Bearer Token 时进行身份/权限校验；
不带 Token 视为匿名——匿名是否放行由 ``main.py`` 的全局鉴权中间件
（``LLM_AUTH_REQUIRED``）统一决定。
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from starlette.requests import Request

from app.users.store import ROLE_PERMISSIONS, UserStore, has_permission

auth_router = APIRouter(prefix="/api/auth", tags=["auth"])
users_router = APIRouter(prefix="/api/users", tags=["users"])

PUBLIC_AUTH_PATHS = {"/api/auth/login", "/api/auth/register", "/api/auth/policy"}


def is_public_api(path: str) -> bool:
    """未登录也能访问的接口。强制鉴权时中间件靠这个放行。"""
    return path in PUBLIC_AUTH_PATHS

_store: Optional[UserStore] = None


def bind_store(store: UserStore) -> None:
    """由应用入口（main.py）在启动时注入唯一 UserStore 实例。"""
    global _store
    _store = store


def get_store() -> UserStore:
    if _store is None:
        raise HTTPException(status_code=503, detail="用户系统未初始化")
    return _store


def current_user(request: Request, store: UserStore = Depends(get_store)) -> Optional[Dict[str, Any]]:
    token = store.token_from_request(request.headers.get("Authorization", ""))
    if not token:
        return None
    return store.user_for_token(token)


def require_login(user: Optional[Dict[str, Any]] = Depends(current_user)) -> Dict[str, Any]:
    if not user:
        raise HTTPException(status_code=401, detail="未认证或会话已过期")
    return user


def require_admin(user: Optional[Dict[str, Any]] = Depends(current_user)) -> Dict[str, Any]:
    if not user:
        raise HTTPException(status_code=401, detail="未认证或会话已过期")
    if not has_permission(user, "users.manage"):
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return user


class LoginPayload(BaseModel):
    username: str
    password: str


class RegisterPayload(BaseModel):
    username: str
    password: str
    display_name: str = ""
    invite_code: str = ""


class UserCreatePayload(BaseModel):
    username: str
    password: str
    roles: Optional[List[str]] = None
    display_name: str = ""


class UserUpdatePayload(BaseModel):
    roles: Optional[List[str]] = None
    display_name: Optional[str] = None
    disabled: Optional[bool] = None
    pages: Optional[List[str]] = None
    tabs: Optional[Dict[str, List[str]]] = None


class PasswordChangePayload(BaseModel):
    password: str


@auth_router.post("/register", status_code=201)
def register(payload: RegisterPayload, store: UserStore = Depends(get_store)) -> Dict[str, Any]:
    """公开注册。默认待开通；LLM_REGISTER_MODE=open 时立即可用。

    设了 LLM_REGISTER_INVITE 时，请求必须带同样的邀请码。
    """
    invite = os.getenv("LLM_REGISTER_INVITE", "").strip()
    if invite and (payload.invite_code or "").strip() != invite:
        raise HTTPException(status_code=403, detail="邀请码不正确")
    pending = os.getenv("LLM_REGISTER_MODE", "approval").strip().lower() != "open"
    try:
        user = store.register_account(
            payload.username,
            payload.password,
            display_name=payload.display_name,
            pending=pending,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"user": user, "pending": bool(user.get("pending"))}


@auth_router.get("/policy")
def policy() -> Dict[str, Any]:
    """登录前就能读到的版本和是否强制登录。页面名单不在这里。"""
    from app.agent.shared_modules import load

    access = load("product_access")
    required = os.getenv("LLM_AUTH_REQUIRED", "").strip().lower() in ("1", "true", "yes")
    return {
        "auth_required": required,
        "version": access.APP_VERSION,
        "min_client": access.MIN_CLIENT_VERSION,
    }


@auth_router.get("/catalog")
def catalog(_: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    from app.agent.shared_modules import load

    return load("product_access").catalog_payload()


@auth_router.post("/login")
def login(payload: LoginPayload, request: Request, store: UserStore = Depends(get_store)) -> Dict[str, Any]:
    client_ver = (request.headers.get("x-melina-client") or "").strip()
    if client_ver:
        from app.agent.shared_modules import load

        access = load("product_access")
        if not access.version_ok(client_ver, access.MIN_CLIENT_VERSION):
            raise HTTPException(
                status_code=403,
                detail=f"客户端版本过低，请安装 {access.MIN_CLIENT_VERSION} 或更新的版本",
            )
    status, token = store.authenticate(payload.username, payload.password)
    if status == "pending":
        raise HTTPException(status_code=403, detail="账号已提交，等待管理员开通")
    if status == "disabled":
        raise HTTPException(status_code=403, detail="账号已停用")
    if status != "ok" or not token:
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    user = store.user_for_token(token)
    return {"token": token, "user": UserStore._public(user) if user else None}


@auth_router.post("/logout")
def logout(request: Request, store: UserStore = Depends(get_store)) -> Dict[str, bool]:
    token = store.token_from_request(request.headers.get("Authorization", ""))
    if token:
        store.logout(token)
    return {"ok": True}


@auth_router.get("/me")
def me(user: Dict[str, Any] = Depends(require_login)) -> Dict[str, Any]:
    return UserStore._public(user)


@auth_router.get("/permissions")
def permissions() -> Dict[str, Any]:
    return {"roles": ROLE_PERMISSIONS}


@users_router.get("")
def list_users(store: UserStore = Depends(get_store), _: Dict[str, Any] = Depends(require_admin)) -> List[Dict[str, Any]]:
    return store.list_users()


@users_router.post("", status_code=201)
def create_user(
    payload: UserCreatePayload,
    store: UserStore = Depends(get_store),
    _: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, Any]:
    try:
        return store.create_user(
            payload.username, payload.password, roles=payload.roles, display_name=payload.display_name
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@users_router.patch("/{user_id}")
def update_user(
    user_id: str,
    payload: UserUpdatePayload,
    store: UserStore = Depends(get_store),
    _: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, Any]:
    user = store.update_user(
        user_id,
        roles=payload.roles,
        display_name=payload.display_name,
        disabled=payload.disabled,
        pages=payload.pages,
        tabs=payload.tabs,
    )
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    return user


@users_router.delete("/{user_id}")
def delete_user(
    user_id: str,
    store: UserStore = Depends(get_store),
    admin: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, bool]:
    if user_id == admin.get("id"):
        raise HTTPException(status_code=400, detail="不能删除当前登录用户")
    if not store.delete_user(user_id):
        raise HTTPException(status_code=404, detail="用户不存在")
    return {"ok": True}


@users_router.post("/{user_id}/password")
def change_password(
    user_id: str,
    payload: PasswordChangePayload,
    store: UserStore = Depends(get_store),
    admin: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, bool]:
    if len(payload.password or "") < 6:
        raise HTTPException(status_code=400, detail="密码长度至少 6 位")
    if not store.change_password(user_id, payload.password):
        raise HTTPException(status_code=404, detail="用户不存在")
    return {"ok": True}
