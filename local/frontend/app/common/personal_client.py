"""个人系统数据单路径读写：后端 /api/personal 优先，失败仅写本地。"""

from __future__ import annotations

import json
import os
from types import ModuleType
from typing import Any, Dict, Optional, Tuple

from app.common import shared_modules
from app.common.data_backend_client import DataBackendClient
from app.common.data_paths import app_data_path

API_PATH = "/api/personal"


def personal_store() -> ModuleType:
    return shared_modules.load("personal_store")


def _local_path(data_dir: str) -> str:
    return app_data_path(data_dir, "personal", "personal.json")


def load_personal(data_dir: str, backend: Optional[DataBackendClient] = None) -> Tuple[Dict[str, Any], str]:
    store = personal_store()
    remote = (backend or DataBackendClient()).load_data(API_PATH)
    if isinstance(remote, dict):
        return store.normalize(remote), "backend"
    path = _local_path(data_dir)
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return store.normalize(json.load(f)), "local"
        except (OSError, ValueError):
            pass
    return store.default_data(), "local"


def save_personal(
    data_dir: str, data: Dict[str, Any], backend: Optional[DataBackendClient] = None
) -> Tuple[bool, str]:
    store = personal_store()
    payload = store.normalize(data)
    if (backend or DataBackendClient()).save_data(API_PATH, payload):
        return True, "backend"
    path = _local_path(data_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return False, "local"
