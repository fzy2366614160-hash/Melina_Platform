"""没开通云盘时，Melina 不把云盘请求转到云端后端。"""

import importlib.util
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _load_melina_app():
    spec = importlib.util.spec_from_file_location("melina_server_app", ROOT / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ungranted_drive_is_blocked(tmp_path, monkeypatch):
    monkeypatch.setenv("MELINA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("LLM_REGISTER_MODE", "open")
    import settings

    settings.data_dir()
    melina_app = _load_melina_app()
    client = TestClient(melina_app.app)
    created = client.post("/api/auth/register", json={"username": "ada", "password": "secret1"})
    assert created.status_code == 201
    users = melina_app._db.list_users()
    user_id = next(item["id"] for item in users if item["username"] == "ada")
    melina_app._db.update_user(user_id, disabled=False)
    logged = client.post("/api/auth/login", json={"username": "ada", "password": "secret1"})
    token = logged.json()["token"]
    blocked = client.get("/api/cloud-drive/files", headers={"Authorization": f"Bearer {token}"})
    assert blocked.status_code == 403
    assert "云盘" in blocked.json()["detail"]
