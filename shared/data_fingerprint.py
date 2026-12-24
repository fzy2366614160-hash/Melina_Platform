"""按文件指纹同步应用数据。没变的文件不传。模型权重和浏览器缓存不算数据。"""

from __future__ import annotations

import hashlib
import os
from typing import Dict, List


def _parts(rel: str) -> List[str]:
    text = str(rel or "").replace("\\", "/").strip("/")
    return [part for part in text.split("/") if part not in ("", ".")]


def is_skipped(rel: str) -> bool:
    """语音识别权重、网页登录现场、备份和同步自己的目录都不进数据包。"""
    parts = _parts(rel)
    if not parts or any(part == ".." for part in parts):
        return True
    if parts[:2] == ["models", "faster-whisper"]:
        return True
    if parts[:2] == ["web_agent", "sessions"]:
        return True
    if "backups" in parts or parts[0] == "_sync":
        return True
    return False


def safe_relative(rel: str) -> str:
    parts = _parts(rel)
    if not parts or is_skipped("/".join(parts)):
        raise ValueError("这个路径不能放进数据包")
    return "/".join(parts)


def file_sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def fingerprint_tree(root: str) -> List[Dict[str, object]]:
    """列出要同步的文件。演示文稿在 data 里，会算进指纹。"""
    base = os.path.abspath(root)
    found: List[Dict[str, object]] = []
    if not os.path.isdir(base):
        return found
    for dirpath, dirnames, filenames in os.walk(base):
        rel_dir = os.path.relpath(dirpath, base)
        if rel_dir == ".":
            rel_dir = ""
        kept = []
        for name in dirnames:
            rel = "/".join(part for part in (rel_dir.replace("\\", "/"), name) if part)
            if not is_skipped(rel):
                kept.append(name)
        dirnames[:] = kept
        for name in filenames:
            rel = "/".join(part for part in (rel_dir.replace("\\", "/"), name) if part)
            if is_skipped(rel):
                continue
            full = os.path.join(dirpath, name)
            if not os.path.isfile(full):
                continue
            found.append({
                "path": rel.replace("\\", "/"),
                "sha256": file_sha256(full),
                "size": os.path.getsize(full),
            })
    found.sort(key=lambda item: str(item["path"]))
    return found


def destination_for(root: str, rel: str) -> str:
    safe = safe_relative(rel)
    base = os.path.abspath(root)
    dest = os.path.abspath(os.path.join(base, *safe.split("/")))
    if dest != base and not dest.startswith(base + os.sep):
        raise ValueError("路径越出了数据目录")
    return dest
