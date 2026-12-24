import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _client(tmp_path, monkeypatch):
    monkeypatch.setenv("MELINA_DATA_DIR", str(tmp_path))
    import importlib
    import english_progress_routes
    import settings

    importlib.reload(settings)
    importlib.reload(english_progress_routes)
    app = FastAPI()
    app.include_router(english_progress_routes.router)
    app.include_router(english_progress_routes.books_router)
    app.dependency_overrides[english_progress_routes.require_login] = lambda: {"username": "tester"}
    return TestClient(app)


def test_progress_reports_immediately_and_lists_books(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    empty = client.get("/api/english-progress")
    assert empty.status_code == 200
    posted = client.post("/api/english-progress", json={
        "book_id": "cet4",
        "mode": "filter",
        "cursor": "able",
        "lemma": "abandon",
        "action": "ignore",
        "left_filter": False,
    })
    assert posted.status_code == 200
    assert posted.json()["wordbook_cursor"]["cet4"]["filter"] == "able"
    left = client.post("/api/english-progress", json={
        "book_id": "cet4",
        "cursor": "able",
        "left_filter": True,
        "action": "leave",
    })
    assert left.json()["books"]["cet4"]["left_filter"] is True
    books = client.get("/api/english-wordbooks")
    assert books.status_code == 200
    assert any(item.get("id") == "cet4" for item in books.json().get("books") or [])
