"""服务器要求的客户端版本。以管理员上传时填写的版本号为准。"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict

from settings import data_dir

_VERSION = re.compile(r"[0-9A-Za-z][0-9A-Za-z._-]{0,31}")


def version_path() -> str:
    return str(data_dir() / "required_version.json")


def normalize_version(value: str) -> str:
    text = str(value or "").strip()
    if not _VERSION.fullmatch(text):
        raise ValueError("版本号只能含字母、数字、点和连字符")
    return text


def save_required_version(value: str) -> str:
    version = normalize_version(value)
    path = version_path()
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump({"version": version}, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temp, path)
    return version


def _stored() -> str:
    path = version_path()
    if not os.path.isfile(path):
        return ""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return ""
    if not isinstance(data, dict):
        return ""
    return str(data.get("version") or "").strip()


def _catalog_current() -> str:
    path = data_dir() / "releases" / "catalog.json"
    if not path.is_file():
        return ""
    try:
        raw: Dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    if not isinstance(raw, dict):
        return ""
    return str(raw.get("current") or raw.get("current_local") or "").strip()


def required_client_version() -> str:
    stored = _stored()
    if stored:
        return stored
    catalog = _catalog_current()
    if catalog:
        return catalog
    import product_access

    return str(product_access.APP_VERSION or "0.1.1")
