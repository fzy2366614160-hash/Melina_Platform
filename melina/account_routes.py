"""账号接口。登录签发 7 天使用权，过期必须重新输入密码。"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from starlette.requests import Request

from accounts import AccountDB, token_from_header

auth_router = APIRouter(prefix="/api/auth", tags=["auth"])
users_router = APIRouter(prefix="/api/users", tags=["users"])

_db: Optional[AccountDB] = None
_menu = None


def bind_db(db: AccountDB) -> None:
    global _db
    _db = db


def bind_menu(store) -> None:
    global _menu
    _menu = store


def get_menu():
    if _menu is None:
        from menu_store import MenuStore

        return MenuStore(os.path.join(os.path.dirname(__file__), "data", "menu.json"))
    return _menu


def get_db() -> AccountDB:
    if _db is None:
        raise HTTPException(status_code=503, detail="账号库还没准备好")
    return _db


def current_user(request: Request, db: AccountDB = Depends(get_db)) -> Optional[Dict[str, Any]]:
    return db.user_for_token(token_from_header(request.headers.get("authorization", "")))


def require_login(user: Optional[Dict[str, Any]] = Depends(current_user)) -> Dict[str, Any]:
    if not user:
        raise HTTPException(status_code=401, detail="登录已过期，请重新输入密码")
    return user


def require_admin(user: Dict[str, Any] = Depends(require_login)) -> Dict[str, Any]:
    if user.get("role") != "admin":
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


class MenuPayload(BaseModel):
    enabled: Dict[str, bool] = {}


class UserUpdatePayload(BaseModel):
    roles: Optional[List[str]] = None
    display_name: Optional[str] = None
    disabled: Optional[bool] = None
    pages: Optional[List[str]] = None
    tabs: Optional[Dict[str, List[str]]] = None
    local_backend: Optional[str] = None
    cloud_drive: Optional[str] = None


@auth_router.get("/policy")
def policy() -> Dict[str, Any]:
    import product_access
    from version_store import required_client_version

    minimum = required_client_version()
    return {
        "auth_required": False,
        "version": minimum or product_access.APP_VERSION,
        "min_client": minimum,
        "session_days": 7,
    }


@auth_router.get("/menu")
def menu(user: Dict[str, Any] = Depends(require_login)) -> Dict[str, Any]:
    return {"role": user.get("role"), "items": get_menu().items()}


@auth_router.put("/menu")
def save_menu(payload: MenuPayload, _: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    items = get_menu().save(payload.enabled)
    return {"role": "admin", "items": items}


@auth_router.get("/catalog")
def catalog(_: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    import product_access

    return product_access.catalog_payload()


@auth_router.post("/register", status_code=201)
def register(payload: RegisterPayload, db: AccountDB = Depends(get_db)) -> Dict[str, Any]:
    invite = os.getenv("LLM_REGISTER_INVITE", "").strip()
    if invite and (payload.invite_code or "").strip() != invite:
        raise HTTPException(status_code=403, detail="邀请码不正确")
    pending = os.getenv("LLM_REGISTER_MODE", "approval").strip().lower() != "open"
    try:
        user = db.register_account(payload.username, payload.password, display_name=payload.display_name, pending=pending)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"user": user, "pending": bool(user.get("pending"))}


@auth_router.post("/login")
def login(payload: LoginPayload, request: Request, db: AccountDB = Depends(get_db)) -> Dict[str, Any]:
    client_ver = (request.headers.get("x-melina-client") or "").strip()
    if client_ver:
        import product_access
        from version_store import required_client_version

        minimum = required_client_version()
        if not product_access.version_ok(client_ver, minimum):
            raise HTTPException(status_code=403, detail=f"客户端版本过低，请安装 {minimum} 或更新的版本")
    status, token, expires = db.authenticate(payload.username, payload.password)
    if status == "pending":
        raise HTTPException(status_code=403, detail="账号已提交，等待管理员开通")
    if status == "disabled":
        raise HTTPException(status_code=403, detail="账号已停用")
    if status != "ok" or not token:
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    user = db.user_for_token(token)
    return {"token": token, "expires_at": expires, "user": user}


@auth_router.post("/logout")
def logout(request: Request, db: AccountDB = Depends(get_db)) -> Dict[str, bool]:
    db.logout(token_from_header(request.headers.get("authorization", "")))
    return {"ok": True}


@auth_router.get("/me")
def me(user: Dict[str, Any] = Depends(require_login)) -> Dict[str, Any]:
    return user


@auth_router.post("/local-backend/apply")
def apply_local(user: Dict[str, Any] = Depends(require_login), db: AccountDB = Depends(get_db)) -> Dict[str, Any]:
    try:
        saved = db.apply_local(str(user.get("id") or ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    saved["expires_at"] = user.get("expires_at")
    return saved


@auth_router.post("/cloud-drive/apply")
def apply_drive(user: Dict[str, Any] = Depends(require_login), db: AccountDB = Depends(get_db)) -> Dict[str, Any]:
    try:
        saved = db.apply_drive(str(user.get("id") or ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    saved["expires_at"] = user.get("expires_at")
    return saved


@users_router.get("")
def list_users(db: AccountDB = Depends(get_db), _: Dict[str, Any] = Depends(require_admin)) -> List[Dict[str, Any]]:
    return db.list_users()


@users_router.patch("/{user_id}")
def update_user(
    user_id: str,
    payload: UserUpdatePayload,
    db: AccountDB = Depends(get_db),
    _: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, Any]:
    if payload.local_backend not in (None, "remote", "pending", "granted"):
        raise HTTPException(status_code=400, detail="本地后端状态不正确")
    if payload.cloud_drive not in (None, "off", "pending", "granted"):
        raise HTTPException(status_code=400, detail="云盘状态不正确")
    user = db.update_user(
        user_id,
        roles=payload.roles,
        display_name=payload.display_name,
        disabled=payload.disabled,
        pages=payload.pages,
        tabs=payload.tabs,
        local_backend=payload.local_backend,
        cloud_drive=payload.cloud_drive,
    )
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    return user
