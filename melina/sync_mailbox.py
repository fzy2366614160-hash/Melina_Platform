"""Melina 上的账号数据包。每个账号留最新一份，家里的后端接走后仍留在云端。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from datetime import datetime
from typing import Any, Dict, List

_LOCK = threading.Lock()
_USER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _user_key(username: str) -> str:
    name = str(username or "").strip()
    if not _USER.fullmatch(name):
        raise ValueError("账号名不能用来保存数据包")
    return name


class SyncMailbox:
    def __init__(self, root: str) -> None:
        self.root = os.path.abspath(root)
        os.makedirs(self.root, exist_ok=True)

    def _dir(self, username: str) -> str:
        folder = os.path.join(self.root, _user_key(username))
        os.makedirs(folder, exist_ok=True)
        return folder

    def _read(self, path: str) -> Dict[str, Any]:
        if not os.path.isfile(path):
            return {}
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, path: str, data: Dict[str, Any]) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temp = path + ".tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temp, path)

    def manifest(self, username: str) -> Dict[str, Any]:
        data = self._read(os.path.join(self._dir(username), "manifest.json"))
        files = data.get("files") if isinstance(data.get("files"), list) else []
        return {
            "revision": int(data.get("revision") or 0),
            "files": files,
            "stored": bool(data.get("stored")),
            "acked": bool(data.get("acked")),
            "created_at": str(data.get("created_at") or ""),
        }

    def begin(self, username: str, files: List[Dict[str, Any]]) -> Dict[str, Any]:
        clean = _clean_files(files)
        folder = self._dir(username)
        current = self.manifest(username)
        missing = [
            item["sha256"] for item in clean
            if not os.path.isfile(self._blob_file(username, item["sha256"]))
        ]
        self._write(os.path.join(folder, "pending.json"), {
            "files": clean,
            "base_revision": current["revision"],
        })
        return {"revision": current["revision"], "missing": missing}

    def write_blob(self, username: str, sha256: str, source) -> None:
        digest = _sha_name(sha256)
        dest = self._blob_file(username, digest)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        hasher = hashlib.sha256()
        temp = dest + ".partial"
        with open(temp, "wb") as handle:
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                hasher.update(chunk)
                handle.write(chunk)
        if hasher.hexdigest() != digest:
            os.remove(temp)
            raise ValueError("文件内容和指纹不一致")
        os.replace(temp, dest)

    def commit(self, username: str) -> Dict[str, Any]:
        folder = self._dir(username)
        pending = self._read(os.path.join(folder, "pending.json"))
        files = pending.get("files") if isinstance(pending.get("files"), list) else None
        if files is None:
            raise ValueError("还没有待提交的指纹")
        for item in files:
            if not os.path.isfile(self._blob_file(username, str(item.get("sha256") or ""))):
                raise ValueError("还有文件没上传完")
        current = self.manifest(username)
        revision = int(current["revision"]) + 1
        data = {
            "revision": revision,
            "files": files,
            "stored": True,
            "acked": False,
            "created_at": _now(),
        }
        with _LOCK:
            self._write(os.path.join(folder, "manifest.json"), data)
            pending_path = os.path.join(folder, "pending.json")
            if os.path.isfile(pending_path):
                os.remove(pending_path)
        data["missing"] = []
        return data

    def blob_path(self, username: str, sha256: str) -> str:
        path = self._blob_file(username, _sha_name(sha256))
        if not os.path.isfile(path):
            raise ValueError("这份文件不在中转柜里")
        return path

    def pending_users(self) -> List[str]:
        names: List[str] = []
        if not os.path.isdir(self.root):
            return names
        for name in os.listdir(self.root):
            manifest = self._read(os.path.join(self.root, name, "manifest.json"))
            if manifest.get("stored") and not manifest.get("acked"):
                names.append(name)
        return names

    def acknowledge(self, username: str) -> Dict[str, Any]:
        folder = self._dir(username)
        data = self._read(os.path.join(folder, "manifest.json"))
        if not data:
            raise ValueError("还没有可接走的数据包")
        data["stored"] = True
        data["acked"] = True
        self._write(os.path.join(folder, "manifest.json"), data)
        return self.manifest(username)

    def _blob_file(self, username: str, sha256: str) -> str:
        return os.path.join(self._dir(username), "blobs", _sha_name(sha256))


def _sha_name(value: str) -> str:
    text = str(value or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", text):
        raise ValueError("指纹格式不对")
    return text


def _safe_relative(rel: str) -> str:
    """和 shared/data_fingerprint.safe_relative 同一套限制，但不去加载那个文件。

    公网上的 Melina 目录旁边没有 shared，一 import 就会让开始上传变成 500。
    """
    text = str(rel or "").replace("\\", "/").strip("/")
    parts = [part for part in text.split("/") if part not in ("", ".")]
    if (
        not parts
        or any(part == ".." for part in parts)
        or parts[:2] == ["models", "faster-whisper"]
        or parts[:2] == ["web_agent", "sessions"]
        or "backups" in parts
        or parts[0] == "_sync"
    ):
        raise ValueError("这个路径不能放进数据包")
    return "/".join(parts)


def _clean_files(files: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    clean: List[Dict[str, Any]] = []
    seen = set()
    for item in files or []:
        if not isinstance(item, dict):
            continue
        rel = _safe_relative(str(item.get("path") or ""))
        if rel in seen:
            raise ValueError("数据包里有重复文件")
        seen.add(rel)
        size = int(item.get("size") or 0)
        if size < 0:
            raise ValueError("文件大小不对")
        clean.append({"path": rel, "sha256": _sha_name(str(item.get("sha256") or "")), "size": size})
    return clean
