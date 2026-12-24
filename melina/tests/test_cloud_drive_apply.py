"""云盘要先申请，管理员开通后才能经 Melina 使用。"""

import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from account_routes import auth_router, bind_db, users_router
from accounts import AccountDB


def _client(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_REGISTER_MODE", "open")
    monkeypatch.setenv("LLM_REGISTER_INVITE", "")
    db = AccountDB(str(tmp_path / "melina.db"))
    bind_db(db)
    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(users_router)
    return TestClient(app), db


def test_user_applies_then_admin_grants_drive(tmp_path, monkeypatch):
    client, db = _client(tmp_path, monkeypatch)
    created = client.post("/api/auth/register", json={"username": "ada", "password": "secret1"})
    assert created.status_code == 201
    user_id = db.list_users()[0]["id"]
    db.update_user(user_id, disabled=False)
    logged = client.post("/api/auth/login", json={"username": "ada", "password": "secret1"})
    token = logged.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/api/auth/me", headers=headers)
    assert me.json()["cloud_drive"] == "off"
    applied = client.post("/api/auth/cloud-drive/apply", headers=headers)
    assert applied.status_code == 200
    assert applied.json()["cloud_drive"] == "pending"
    granted = db.update_user(user_id, cloud_drive="granted")
    assert granted["cloud_drive"] == "granted"
