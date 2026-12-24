"""Melina 公网进程：网站、账号库、安装包，以及远程业务后端的挂载口。"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.websockets import WebSocketDisconnect

from account_routes import auth_router, bind_db, bind_menu, current_user, require_admin, users_router
from accounts import AccountDB
from menu_store import MenuStore
from release_repo import ReleaseRepo
from release_routes import bind_repo, router as releases_router
from english_progress_routes import books_router as english_wordbooks_router
from english_progress_routes import router as english_progress_router
from mobile_news import router as mobile_news_router
from mobile_news import start_cloud_pull
from sync_mailbox import SyncMailbox
from sync_routes import bind_mailbox, router as sync_router
from settings import CORS_ALLOW_ORIGINS, data_dir, pid_path, resource_dir
from tunnel_hub import TunnelHub, agent_token
from tunnel_protocol import TYPE_HELLO
from update_routes import router as update_router

app = FastAPI(title="Melina", version="0.1.1")
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(CORS_ALLOW_ORIGINS),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-LLM-Proxy", "X-LLM-Via", "X-LLM-Backend-Via"],
)

_HERE = resource_dir()
_SITE = _HERE / "site"
_DATA = data_dir()
_db = AccountDB(str(_DATA / "melina.db"))
_db.ensure_default_admin()
bind_db(_db)
bind_menu(MenuStore(str(_DATA / "menu.json")))
bind_repo(ReleaseRepo(str(_DATA / "releases")))
bind_mailbox(SyncMailbox(str(_DATA / "sync")))
hub = TunnelHub()

app.include_router(auth_router)
app.include_router(users_router)
app.include_router(releases_router)
app.include_router(sync_router)
app.include_router(mobile_news_router)
app.include_router(english_progress_router)
app.include_router(english_wordbooks_router)
app.include_router(update_router)


@app.on_event("startup")
def _startup_mobile_news() -> None:
    pid_path().write_text(str(os.getpid()), encoding="utf-8")
    start_cloud_pull()


@app.on_event("shutdown")
def _clear_pid() -> None:
    path = pid_path()
    try:
        if path.is_file() and path.read_text(encoding="utf-8").strip() == str(os.getpid()):
            path.unlink()
    except OSError:
        pass


def _site_file(name: str) -> FileResponse:
    root = _SITE.resolve()
    page = (root / name).resolve()
    if root not in page.parents or not page.is_file():
        raise HTTPException(status_code=404, detail="页面不存在")
    return FileResponse(page, headers={"X-LLM-Proxy": "melina", "X-LLM-Via": "site"})


@app.get("/")
def root():
    page = _SITE / "index.html"
    if not page.is_file():
        return JSONResponse({"service": "melina", "remote_mounted": hub.connected()})
    return _site_file("index.html")


@app.get("/work")
def work_page():
    return _site_file("work.html")


@app.get("/client")
def client_page():
    return _site_file("client.html")


@app.get("/account")
def account_page():
    return _site_file("account.html")


@app.get("/workshop")
def workshop_page():
    return _site_file("workshop.html")


@app.get("/sight")
def sight_page():
    return _site_file("sight.html")


@app.get("/think")
def think_page():
    return _site_file("think.html")


@app.get("/program")
def program_page():
    return _site_file("program.html")


@app.get("/m")
@app.get("/m.js")
@app.get("/m.css")
def mobile_moved():
    raise HTTPException(status_code=404, detail="移动端请打开 app 自己的地址")


@app.get("/site.css")
def site_css():
    return _site_file("site.css")


@app.get("/health")
def health() -> JSONResponse:
    mounted = hub.connected()
    return JSONResponse(
        {"status": "ok" if mounted else "degraded", "remote_mounted": mounted},
        headers={"X-LLM-Proxy": "melina", "X-LLM-Via": "site"},
    )


@app.get("/api/system/remote")
def remote_mount(user: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    del user
    mounted = hub.connected()
    return {
        "mounted": mounted,
        "detail": "远程后端已挂上" if mounted else "还没有后端带着口令连上来",
    }


@app.websocket("/ws/tunnel-agent")
async def tunnel_agent(ws: WebSocket) -> None:
    token = agent_token()
    if not token:
        await ws.close(code=4001)
        return
    await ws.accept()
    try:
        first = await ws.receive_json()
    except WebSocketDisconnect:
        return
    if first.get("type") != TYPE_HELLO or str(first.get("token") or "") != token:
        await ws.close(code=4003)
        return
    await hub.register_agent(ws)
    try:
        await hub.agent_reader_loop(ws)
    finally:
        await hub.unregister_agent(ws)


_STATIC_SUFFIXES = {".css", ".js", ".png", ".jpg", ".jpeg", ".svg", ".ico", ".webp", ".txt", ".woff", ".woff2"}


@app.get("/{asset_name}")
async def site_asset(asset_name: str, request: Request):
    suffix = Path(asset_name).suffix.lower()
    if re.fullmatch(r"[A-Za-z0-9._-]+", asset_name or "") and suffix in _STATIC_SUFFIXES:
        root = _SITE.resolve()
        page = (root / asset_name).resolve()
        if root in page.parents and page.is_file():
            return FileResponse(page, headers={"X-LLM-Proxy": "melina", "X-LLM-Via": "site"})
    return await _forward(request)


@app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"])
async def catch_all(full_path: str, request: Request) -> Response:
    if full_path.startswith("ws/"):
        raise HTTPException(status_code=404)
    return await _forward(request)


async def _forward(request: Request) -> Response:
    user = None
    if request.url.path.startswith("/api/"):
        user = current_user(request, _db)
        if not user:
            raise HTTPException(status_code=401, detail="登录已过期，请重新输入密码")
        if request.url.path.startswith("/api/cloud-drive"):
            drive = str(user.get("cloud_drive") or "off")
            if user.get("role") != "admin" and drive != "granted":
                raise HTTPException(status_code=403, detail="云盘还没开通。请先在账号页申请，等管理员开通。")
    return await hub.forward_http(request, user)
