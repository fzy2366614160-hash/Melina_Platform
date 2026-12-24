"""主页选用和客户端版本。只记这两件事，不搬笔记本和聊天。"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _version_key(text: str) -> tuple:
    parts = []
    for piece in str(text or "").split("."):
        digits = ""
        for ch in piece:
            if ch.isdigit():
                digits += ch
            else:
                break
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) or (0,)


class ServerStore:
    def __init__(self, path: str) -> None:
        self.path = os.path.abspath(path)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS frontends (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    path TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS releases (
                    version TEXT PRIMARY KEY,
                    file_name TEXT NOT NULL,
                    notes TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    is_current INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def ensure_default(self, site_dir: str) -> None:
        site_dir = os.path.abspath(site_dir)
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM frontends").fetchone()
            if int(row["n"]) == 0 and os.path.isdir(site_dir):
                frontend_id = "builtin"
                conn.execute(
                    "INSERT INTO frontends (id, name, path, created_at) VALUES (?, ?, ?, ?)",
                    (frontend_id, "当前主页", site_dir, _now()),
                )
                conn.execute(
                    "INSERT INTO settings (key, value) VALUES ('active_frontend', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (frontend_id,),
                )

    def list_frontends(self) -> List[Dict[str, Any]]:
        active = self.active_frontend_id()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, name, path, created_at FROM frontends ORDER BY created_at"
            ).fetchall()
        return [
            {
                "id": row["id"],
                "name": row["name"],
                "path": row["path"],
                "created_at": row["created_at"],
                "active": row["id"] == active,
            }
            for row in rows
        ]

    def add_frontend(self, name: str, path: str) -> Dict[str, Any]:
        folder = os.path.abspath(path)
        if not os.path.isfile(os.path.join(folder, "index.html")):
            raise ValueError("这个目录里没有 index.html，不能当作主页")
        frontend_id = uuid.uuid4().hex[:12]
        title = (name or "").strip() or os.path.basename(folder)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO frontends (id, name, path, created_at) VALUES (?, ?, ?, ?)",
                (frontend_id, title, folder, _now()),
            )
        return {"id": frontend_id, "name": title, "path": folder, "active": False}

    def set_active_frontend(self, frontend_id: str) -> None:
        with self._connect() as conn:
            row = conn.execute("SELECT id FROM frontends WHERE id = ?", (frontend_id,)).fetchone()
            if row is None:
                raise ValueError("没有这个主页")
            conn.execute(
                "INSERT INTO settings (key, value) VALUES ('active_frontend', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (frontend_id,),
            )

    def active_frontend_id(self) -> str:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = 'active_frontend'"
            ).fetchone()
        return str(row["value"]) if row else ""

    def active_path(self) -> str:
        frontend_id = self.active_frontend_id()
        with self._connect() as conn:
            if frontend_id:
                row = conn.execute(
                    "SELECT path FROM frontends WHERE id = ?", (frontend_id,)
                ).fetchone()
                if row and os.path.isdir(row["path"]):
                    return str(row["path"])
            row = conn.execute(
                "SELECT path FROM frontends ORDER BY created_at LIMIT 1"
            ).fetchone()
        if row and os.path.isdir(row["path"]):
            return str(row["path"])
        return ""

    def add_release(self, version: str, file_name: str, notes: str, *, make_current: bool) -> None:
        version = (version or "").strip()
        file_name = (file_name or "").strip()
        if not version or not file_name:
            raise ValueError("版本号和安装包文件名都不能空")
        with self._connect() as conn:
            if make_current:
                conn.execute("UPDATE releases SET is_current = 0")
            conn.execute(
                """
                INSERT INTO releases (version, file_name, notes, created_at, is_current)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(version) DO UPDATE SET
                    file_name = excluded.file_name,
                    notes = excluded.notes,
                    created_at = excluded.created_at,
                    is_current = excluded.is_current
                """,
                (version, file_name, notes or "", _now(), 1 if make_current else 0),
            )

    def set_current_release(self, version: str) -> None:
        with self._connect() as conn:
            row = conn.execute("SELECT version FROM releases WHERE version = ?", (version,)).fetchone()
            if row is None:
                raise ValueError("没有这个版本")
            conn.execute("UPDATE releases SET is_current = 0")
            conn.execute("UPDATE releases SET is_current = 1 WHERE version = ?", (version,))

    def list_releases(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT version, file_name, notes, created_at, is_current FROM releases"
            ).fetchall()
        items = [
            {
                "version": row["version"],
                "file": row["file_name"],
                "notes": row["notes"],
                "created_at": row["created_at"],
                "current": bool(row["is_current"]),
            }
            for row in rows
        ]
        items.sort(key=lambda item: _version_key(item["version"]), reverse=True)
        return items

    def catalog(self) -> Dict[str, Any]:
        releases = self.list_releases()
        current = next((item for item in releases if item["current"]), None)
        if current is None and releases:
            current = releases[0]
        return {
            "ready": current is not None,
            "version": "" if current is None else current["version"],
            "file": "" if current is None else current["file"],
            "notes": "" if current is None else current["notes"],
            "versions": [
                {"version": item["version"], "file": item["file"], "notes": item["notes"]}
                for item in releases
            ],
        }

    def write_release_file(self, folder: str) -> None:
        if not folder or not os.path.isdir(folder):
            return
        path = os.path.join(folder, "release.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(self.catalog(), handle, ensure_ascii=False, indent=2)
            handle.write("\n")
