from typing import Any, Dict, Optional
from urllib.parse import urlencode

from app.common.http_client import BackendHttpClient


class TaskBackendClient(BackendHttpClient):
    """任务管理后端客户端（失败自动回退本地）。"""

    def load_tasks(self) -> Optional[Dict[str, Any]]:
        data = self.request_json_safe("GET", "/api/tasks")
        if not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
            return None
        data.setdefault("version", 1)
        data.setdefault("tasks", [])
        return data

    def save_tasks(self, tasks_data: Dict[str, Any]) -> bool:
        return self.request_json_safe("PUT", "/api/tasks", payload=tasks_data) is not None

    def add_task(self, task_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        return self.request_json_safe("POST", "/api/tasks/add", payload=task_data)

    def list_tasks_by_day(self, day: str = "today", include_completed: bool = False) -> Optional[Dict[str, Any]]:
        query = urlencode({"day": str(day or "today"), "include_completed": str(bool(include_completed)).lower()})
        return self.request_json_safe("GET", f"/api/tasks/by-day?{query}")

    def list_tasks_by_range(
        self, start: str, end: str, include_completed: bool = False
    ) -> Optional[Dict[str, Any]]:
        query = urlencode(
            {"start": str(start or ""), "end": str(end or ""), "include_completed": str(bool(include_completed)).lower()}
        )
        return self.request_json_safe("GET", f"/api/tasks/by-range?{query}")
