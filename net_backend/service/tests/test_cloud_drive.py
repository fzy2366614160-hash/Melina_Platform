"""云盘文件按账号分目录，落在云端后端数据根下。"""

import os
import sys

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))


def _client(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_BACKEND_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MELINA_BACKEND_ROLE", "cloud")
    from app.cloud_drive import router

    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_drive_keeps_accounts_apart(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    up = client.post(
        "/api/cloud-drive/files",
        headers={"X-Melina-User": "ada"},
        files={"file": ("note.txt", b"ada-file", "text/plain")},
    )
    assert up.status_code == 200
    ada = client.get("/api/cloud-drive/files", headers={"X-Melina-User": "ada"})
    bob = client.get("/api/cloud-drive/files", headers={"X-Melina-User": "bob"})
    assert [item["name"] for item in ada.json()["files"]] == ["note.txt"]
    assert bob.json()["files"] == []
    stolen = client.get("/api/cloud-drive/files/note.txt", headers={"X-Melina-User": "bob"})
    assert stolen.status_code == 404
    saved = tmp_path / "cloud_drive" / "ada" / "note.txt"
    assert saved.read_bytes() == b"ada-file"


def test_drive_requires_account_header(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    missing = client.get("/api/cloud-drive/files")
    assert missing.status_code == 401
