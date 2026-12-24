"""公开注册：默认待开通，管理员启用后可登录，停用后会话作废。"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.users.routes import PUBLIC_AUTH_PATHS, auth_router, bind_store, is_public_api
from app.users.store import UserStore


def _client(tmp_path, monkeypatch, *, mode="approval", invite=""):
    monkeypatch.setenv("LLM_REGISTER_MODE", mode)
    monkeypatch.setenv("LLM_REGISTER_INVITE", invite)
    store = UserStore(str(tmp_path / "users.json"))
    bind_store(store)
    app = FastAPI()
    app.include_router(auth_router)
    return TestClient(app), store


def test_register_waits_for_approval_then_can_be_disabled(tmp_path, monkeypatch):
    client, store = _client(tmp_path, monkeypatch)
    created = client.post("/api/auth/register", json={"username": "ada", "password": "secret1", "display_name": "Ada"})
    assert created.status_code == 201
    assert created.json()["pending"] is True

    waiting = client.post("/api/auth/login", json={"username": "ada", "password": "secret1"})
    assert waiting.status_code == 403

    user_id = store.list_users()[0]["id"]
    assert store.update_user(user_id, disabled=False)["pending"] is False
    logged = client.post("/api/auth/login", json={"username": "ada", "password": "secret1"})
    assert logged.status_code == 200
    token = logged.json()["token"]

    assert store.update_user(user_id, disabled=True)["disabled"] is True
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 401


def test_open_mode_can_login_immediately(tmp_path, monkeypatch):
    client, _store = _client(tmp_path, monkeypatch, mode="open")
    assert client.post("/api/auth/register", json={"username": "bea", "password": "secret1"}).status_code == 201
    assert client.post("/api/auth/login", json={"username": "bea", "password": "secret1"}).status_code == 200


def test_invite_code_rejects_strangers(tmp_path, monkeypatch):
    client, _store = _client(tmp_path, monkeypatch, invite="melina-test")
    denied = client.post("/api/auth/register", json={"username": "cyd", "password": "secret1"})
    assert denied.status_code == 403
    ok = client.post(
        "/api/auth/register",
        json={"username": "cyd", "password": "secret1", "invite_code": "melina-test"},
    )
    assert ok.status_code == 201


def test_register_path_stays_public():
    assert is_public_api("/api/auth/register")
    assert "/api/auth/login" in PUBLIC_AUTH_PATHS
    assert not is_public_api("/api/users")
