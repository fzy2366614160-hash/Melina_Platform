from typing import Any, Dict, List, Optional

from app.common.http_client import BackendHttpClient


class DataBackendClient(BackendHttpClient):
    """通用后端 JSON 客户端（失败自动回退本地）。"""

    def load_data(self, path: str) -> Optional[Dict[str, Any]]:
        return self.request_json_safe("GET", path)

    def save_data(self, path: str, data: Dict[str, Any]) -> bool:
        result = self.request_json_safe("PUT", path, payload={"data": data})
        return result is not None

    def load_system_roles(self) -> Optional[List[Dict[str, Any]]]:
        data = self.request_json_safe("GET", "/api/agent/system-roles")
        roles = data.get("roles") if isinstance(data, dict) else None
        if isinstance(roles, list):
            return [dict(x) for x in roles if isinstance(x, dict)]
        return None

    def save_system_roles(self, roles: List[Dict[str, Any]]) -> bool:
        result = self.request_json_safe("PUT", "/api/agent/system-roles", payload={"roles": list(roles or [])})
        return result is not None
