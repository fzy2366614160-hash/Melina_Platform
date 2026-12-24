"""指纹同步：云端保留账号数据包，家里的后端确认后也不删。"""

from __future__ import annotations

import hashlib
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "shared"))

from fastapi import FastAPI
from fastapi.testclient import TestClient

from account_routes import auth_router, bind_db
from accounts import AccountDB
from data_fingerprint import fingerprint_tree, is_skipped
from sync_mailbox import SyncMailbox
from sync_routes import bind_mailbox, router as sync_router


def test_fingerprint_skips_weights_and_browser(tmp_path):
    root = tmp_path / "data"
    (root / "notebook").mkdir(parents=True)
    (root / "notebook" / "workspace.json").write_text("{}", encoding="utf-8")
    (root / "ppt_studio").mkdir()
    (root / "ppt_studio" / "deck.pptx").write_bytes(b"ppt")
    (root / "models" / "faster-whisper").mkdir(parents=True)
    (root / "models" / "faster-whisper" / "model.bin").write_bytes(b"weight")
    (root / "web_agent" / "sessions" / "doubao").mkdir(parents=True)
    (root / "web_agent" / "sessions" / "doubao" / "cache").write_bytes(b"browser")
    paths = [item["path"] for item in fingerprint_tree(str(root))]
    assert paths == ["notebook/workspace.json", "ppt_studio/deck.pptx"]
    assert is_skipped("models/faster-whisper/model.bin")
    assert is_skipped("web_agent/sessions/doubao/cache")


def test_download_keeps_blob_until_home_acks(tmp_path, monkeypatch):
    monkeypatch.setenv("TUNNEL_AGENT_TOKEN", "tunnel-secret")
    monkeypatch.setenv("LLM_ADMIN_PASSWORD", "secret1")
    db = AccountDB(str(tmp_path / "melina.db"))
    db.ensure_default_admin()
    bind_db(db)
    box = SyncMailbox(str(tmp_path / "sync"))
    bind_mailbox(box)
    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(sync_router)
    client = TestClient(app)
    login = client.post("/api/auth/login", json={"username": "admin", "password": "secret1"})
    token = login.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    body = b"hello-note"
    sha = hashlib.sha256(body).hexdigest()
    bad = client.post("/api/sync/mailbox/begin", headers=headers, json={
        "files": [{"path": "notebook/workspace.json", "sha256": "abc", "size": 1}],
    })
    assert bad.status_code == 400
    skipped = client.post("/api/sync/mailbox/begin", headers=headers, json={
        "files": [{"path": "models/faster-whisper/model.bin", "sha256": sha, "size": 1}],
    })
    assert skipped.status_code == 400
    begun = client.post("/api/sync/mailbox/begin", headers=headers, json={
        "files": [{"path": "notebook/workspace.json", "sha256": sha, "size": len(body)}],
    })
    assert begun.status_code == 200
    assert begun.json()["missing"] == [sha]
    sent = client.put(f"/api/sync/mailbox/blob/{sha}", headers=headers, content=body)
    assert sent.status_code == 200
    done = client.post("/api/sync/mailbox/commit", headers=headers)
    assert done.status_code == 200
    assert done.json()["revision"] == 1
    fetched = client.get(f"/api/sync/mailbox/blob/{sha}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.content == body
    still = client.get("/api/sync/mailbox/manifest", headers=headers)
    assert still.json()["stored"] is True
    pending = client.get("/api/sync/mailbox/pending", headers={"X-Melina-Tunnel-Token": "tunnel-secret"})
    assert pending.json()["users"] == ["admin"]
    acked = client.post("/api/sync/mailbox/ack", headers={"X-Melina-Tunnel-Token": "tunnel-secret"}, json={"user": "admin"})
    assert acked.status_code == 200
    kept_blob = client.get(f"/api/sync/mailbox/blob/{sha}", headers=headers)
    assert kept_blob.status_code == 200
    assert kept_blob.content == body
    kept = client.get("/api/sync/mailbox/manifest", headers=headers)
    assert kept.json()["revision"] == 1
    assert kept.json()["stored"] is True
    assert kept.json()["acked"] is True
    io.BytesIO(b"")
