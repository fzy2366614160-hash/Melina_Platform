"""服务器要求的版本来自上传时填写的版本号，不是写死的 0.3.0。"""

import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_policy_uses_uploaded_version(tmp_path, monkeypatch):
    monkeypatch.setenv("MELINA_DATA_DIR", str(tmp_path))
    import importlib
    import account_routes
    import settings
    import version_store

    importlib.reload(settings)
    importlib.reload(version_store)
    importlib.reload(account_routes)
    version_store.save_required_version("0.1.1")
    app = FastAPI()
    app.include_router(account_routes.auth_router)
    client = TestClient(app)
    policy = client.get("/api/auth/policy")
    assert policy.status_code == 200
    assert policy.json()["min_client"] == "0.1.1"
    assert policy.json()["version"] == "0.1.1"


def test_policy_falls_back_to_catalog_current(tmp_path, monkeypatch):
    monkeypatch.setenv("MELINA_DATA_DIR", str(tmp_path))
    releases = tmp_path / "releases"
    releases.mkdir()
    (releases / "catalog.json").write_text('{"current": "0.1.1", "items": []}', encoding="utf-8")
    import importlib
    import account_routes
    import settings
    import version_store

    importlib.reload(settings)
    importlib.reload(version_store)
    importlib.reload(account_routes)
    app = FastAPI()
    app.include_router(account_routes.auth_router)
    client = TestClient(app)
    assert client.get("/api/auth/policy").json()["min_client"] == "0.1.1"
