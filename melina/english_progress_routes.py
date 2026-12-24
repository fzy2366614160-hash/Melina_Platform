"""云端英语进度。手机和电脑直接报到 Melina，不经过手动同步按钮。"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict

from fastapi import APIRouter, Depends

from account_routes import require_login
from settings import data_dir, frozen, resource_dir

if frozen():
    _SHARED = resource_dir() / "shared"
else:
    _SHARED = Path(__file__).resolve().parents[1] / "shared"
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))

from english_progress import apply_report, normalize_progress

router = APIRouter(prefix="/api/english-progress", tags=["english-progress"])
books_router = APIRouter(prefix="/api/english-wordbooks", tags=["english-wordbooks"])


def _user_key(user: Dict[str, Any]) -> str:
    name = str(user.get("username") or user.get("id") or "user").strip() or "user"
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in name)[:40]
    return safe or "user"


def _path(user: Dict[str, Any]) -> Path:
    folder = data_dir() / "english-progress"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{_user_key(user)}.json"


def _read(user: Dict[str, Any]) -> Dict[str, Any]:
    path = _path(user)
    if not path.is_file():
        return normalize_progress({})
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raw = {}
    return normalize_progress(raw)


def _write(user: Dict[str, Any], progress: Dict[str, Any]) -> None:
    _path(user).write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")


@router.get("")
def get_progress(user: Dict[str, Any] = Depends(require_login)) -> Dict[str, Any]:
    return _read(user)


@router.post("")
def post_progress(payload: Dict[str, Any], user: Dict[str, Any] = Depends(require_login)) -> Dict[str, Any]:
    progress = apply_report(_read(user), payload if isinstance(payload, dict) else {})
    _write(user, progress)
    return progress


def _books_path() -> Path:
    return Path(__file__).resolve().parents[1] / "local" / "frontend" / "app" / "apps" / "english_learning" / "data" / "word_books.json"


def _load_books() -> list:
    path = _books_path()
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    books = raw.get("books") if isinstance(raw, dict) else []
    return [book for book in books if isinstance(book, dict)]


@books_router.get("")
def list_wordbooks(user: Dict[str, Any] = Depends(require_login)) -> Dict[str, Any]:
    del user
    rows = []
    for book in _load_books():
        words = book.get("words") if isinstance(book.get("words"), list) else []
        rows.append(
            {
                "id": str(book.get("id") or ""),
                "name": str(book.get("name") or ""),
                "count": int(book.get("count") or len(words)),
            }
        )
    return {"books": rows}


@books_router.get("/{book_id}")
def get_wordbook(book_id: str, user: Dict[str, Any] = Depends(require_login)) -> Dict[str, Any]:
    del user
    target = str(book_id or "").strip()
    for book in _load_books():
        if str(book.get("id") or "") != target:
            continue
        words = []
        for raw in book.get("words") or []:
            if isinstance(raw, dict):
                lem = str(raw.get("lemma") or raw.get("word") or "").strip().lower()
            else:
                lem = str(raw or "").strip().lower()
            if lem:
                words.append(lem)
        return {"id": target, "name": str(book.get("name") or ""), "words": words}
    return {"id": target, "name": "", "words": []}
