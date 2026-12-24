"""任务数据单路径读写：后端优先，失败仅写本地（不同时双写）。"""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from app.common.storage import JsonStorage
from app.common.task_backend_client import TaskBackendClient


def load_tasks_data(
    storage: JsonStorage,
    backend: Optional[TaskBackendClient] = None,
) -> Tuple[Dict[str, Any], str]:
    """加载任务 JSON。返回 (data, source) source 为 backend 或 local。"""
    client = backend or TaskBackendClient()
    remote = client.load_tasks()
    if remote is not None:
        remote.setdefault("version", 1)
        remote.setdefault("tasks", [])
        return remote, "backend"
    local = storage.load_tasks()
    if not isinstance(local, dict):
        local = {"version": 1, "tasks": []}
    return local, "local"


def save_tasks_data(
    storage: JsonStorage,
    data: Dict[str, Any],
    backend: Optional[TaskBackendClient] = None,
) -> Tuple[bool, str]:
    """保存任务 JSON。成功写后端则不再写本地；否则仅写本地。"""
    client = backend or TaskBackendClient()
    if client.save_tasks(data):
        return True, "backend"
    storage.save_tasks(data)
    return False, "local"


def merge_local_task_aux_fields(
    remote: Dict[str, Any],
    local: Dict[str, Any],
) -> bool:
    """后端缺 daily_reports 等辅助字段时，从本地补齐（只补空，不覆盖）。"""
    patched = False
    for key in ("daily_reports", "report_generation_logs", "progress_logs"):
        remote_v = remote.get(key)
        local_v = local.get(key)
        if (not isinstance(remote_v, list) or not remote_v) and isinstance(local_v, list) and local_v:
            remote[key] = local_v
            patched = True
    return patched
