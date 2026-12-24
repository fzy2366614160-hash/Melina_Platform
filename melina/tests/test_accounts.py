"""账号库：注册默认远程，开通后才是本地，会话 7 天作废。"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import FastAPI
from fastapi.testclient import TestClient

from account_routes import auth_router, bind_db, users_router
from accounts import AccountDB


def _client(tmp_path, monkeypatch, *, mode="approval"):
    monkeypatch.setenv("LLM_REGISTER_MODE", mode)
    monkeypatch.setenv("LLM_REGISTER_INVITE", "")
    db = AccountDB(str(tmp_path / "melina.db"))
    bind_db(db)
    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(users_router)
    return TestClient(app), db


def test_register_stays_remote_until_granted(tmp_path, monkeypatch):
    client, db = _client(tmp_path, monkeypatch)
    created = client.post("/api/auth/register", json={"username": "ada", "password": "secret1", "display_name": "Ada"})
    assert created.status_code == 201
    assert created.json()["pending"] is True
    assert created.json()["user"]["local_backend"] == "remote"
    assert created.json()["user"]["data_plane"] == "remote"

    waiting = client.post("/api/auth/login", json={"username": "ada", "password": "secret1"})
    assert waiting.status_code == 403

    user_id = db.list_users()[0]["id"]
    assert db.update_user(user_id, disabled=False)["pending"] is False
    logged = client.post("/api/auth/login", json={"username": "ada", "password": "secret1"})
    assert logged.status_code == 200
    body = logged.json()
    assert body["expires_at"] > time.time() + 6 * 24 * 3600
    token = body["token"]

    applied = client.post("/api/auth/local-backend/apply", headers={"Authorization": f"Bearer {token}"})
    assert applied.status_code == 200
    assert applied.json()["local_backend"] == "pending"

    granted = db.update_user(user_id, local_backend="granted")
    assert granted["local_backend"] == "granted"
    assert granted["data_plane"] == "local"

    db.update_user(user_id, disabled=True)
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 401


def test_expired_session_is_rejected(tmp_path):
    db = AccountDB(str(tmp_path / "melina.db"))
    db.register_account("bea", "secret1", pending=False)
    status, token, _expires = db.authenticate("bea", "secret1")
    assert status == "ok"
    db._conn.execute("UPDATE sessions SET expires_at = ? WHERE token = ?", (time.time() - 10, token))
    db._conn.commit()
    assert db.user_for_token(token) is None


def test_default_admin_can_use_local(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_ADMIN_USER", raising=False)
    monkeypatch.setenv("LLM_ADMIN_PASSWORD", "secret1")
    db = AccountDB(str(tmp_path / "melina.db"))
    db.ensure_default_admin()
    status, token, _expires = db.authenticate("admin", "secret1")
    assert status == "ok"
    user = db.user_for_token(token)
    assert user["role"] == "admin"
    assert user["local_backend"] == "granted"
    assert user["data_plane"] == "local"


def test_menu_stays_open_for_new_pages_and_admin(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_ADMIN_PASSWORD", "secret1")
    monkeypatch.setenv("LLM_REGISTER_MODE", "open")
    monkeypatch.setenv("LLM_REGISTER_INVITE", "")
    from account_routes import bind_menu
    from menu_store import MenuStore

    bind_menu(MenuStore(str(tmp_path / "menu.json")))
    db = AccountDB(str(tmp_path / "melina.db"))
    db.ensure_default_admin()
    db.register_account("ada", "secret1", pending=False)
    bind_db(db)
    app = FastAPI()
    app.include_router(auth_router)
    client = TestClient(app)

    admin = client.post("/api/auth/login", json={"username": "admin", "password": "secret1"})
    headers = {"Authorization": f"Bearer {admin.json()['token']}"}
    saved = client.put(
        "/api/auth/menu",
        headers=headers,
        json={"enabled": {"personal": False, "home": False, "not_a_page": False}},
    )
    assert saved.status_code == 200
    flags = {item["id"]: item["enabled"] for item in saved.json()["items"]}
    assert flags["personal"] is False
    assert flags["home"] is True
    assert flags["news"] is True
    assert "not_a_page" not in flags

    user = client.post("/api/auth/login", json={"username": "ada", "password": "secret1"})
    user_headers = {"Authorization": f"Bearer {user.json()['token']}"}
    assert client.put("/api/auth/menu", headers=user_headers, json={"enabled": {"news": False}}).status_code == 403
    seen = {item["id"]: item["enabled"] for item in client.get("/api/auth/menu", headers=user_headers).json()["items"]}
    assert seen["personal"] is False
    assert seen["home"] is True


def test_catalog_matches_shared_contract():
    import importlib.util

    shared = Path(__file__).resolve().parents[2] / "shared" / "product_access.py"
    spec = importlib.util.spec_from_file_location("shared_product_access", shared)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    import product_access

    assert product_access.APP_VERSION == module.APP_VERSION
    assert product_access.page_ids() == module.page_ids()
