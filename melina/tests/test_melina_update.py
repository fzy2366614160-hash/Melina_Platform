"""只有管理员能上传 Melina 程序。首页默认不把上传区露出来。"""

import io
import sys
import zipfile
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _client(tmp_path, monkeypatch, role="admin"):
    monkeypatch.setenv("MELINA_DATA_DIR", str(tmp_path))
    import importlib
    import account_routes
    import settings
    import update_routes

    importlib.reload(settings)
    importlib.reload(update_routes)
    app = FastAPI()
    app.include_router(update_routes.router)
    app.dependency_overrides[update_routes.require_admin] = (
        (lambda: {"username": "boss", "role": "admin"})
        if role == "admin"
        else None
    )
    if role != "admin":
        from fastapi import HTTPException

        def deny():
            raise HTTPException(status_code=403, detail="需要管理员权限")

        app.dependency_overrides[account_routes.require_admin] = deny
        app.dependency_overrides[update_routes.require_admin] = deny
    return TestClient(app), update_routes


def test_admin_can_upload_exe(tmp_path, monkeypatch):
    client, update_routes = _client(tmp_path, monkeypatch, role="admin")
    response = client.post(
        "/api/melina/update",
        data={"version": "0.1.1"},
        files={"file": ("Melina.exe", b"new-exe-bytes", "application/octet-stream")},
    )
    assert response.status_code == 200
    assert response.json()["pending"] is True
    assert response.json()["version"] == "0.1.1"
    stored = Path(update_routes.incoming_exe_path()).read_bytes()
    assert stored == b"new-exe-bytes"
    from version_store import required_client_version

    assert required_client_version() == "0.1.1"


def test_admin_can_upload_zip_with_exe(tmp_path, monkeypatch):
    client, update_routes = _client(tmp_path, monkeypatch, role="admin")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("Melina.exe", b"zip-exe")
    response = client.post(
        "/api/melina/update",
        data={"version": "0.1.1"},
        files={"file": ("Melina.zip", buf.getvalue(), "application/zip")},
    )
    assert response.status_code == 200
    assert Path(update_routes.incoming_exe_path()).read_bytes() == b"zip-exe"


def test_non_admin_cannot_upload(tmp_path, monkeypatch):
    client, _ = _client(tmp_path, monkeypatch, role="user")
    response = client.post(
        "/api/melina/update",
        data={"version": "0.1.1"},
        files={"file": ("Melina.exe", b"nope", "application/octet-stream")},
    )
    assert response.status_code == 403


def test_admin_upload_requires_version(tmp_path, monkeypatch):
    client, _ = _client(tmp_path, monkeypatch, role="admin")
    response = client.post(
        "/api/melina/update",
        files={"file": ("Melina.exe", b"new-exe-bytes", "application/octet-stream")},
    )
    assert response.status_code == 422


def test_homepage_hides_upload_until_admin():
    html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    assert 'id="admin-update" hidden' in html
    assert 'user.role === "admin"' in html
    assert 'id="admin-version"' in html
