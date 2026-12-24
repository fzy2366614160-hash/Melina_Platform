"""全局功能菜单。缺省是开启。新页面没写进文件时也开启，避免一次更新把新菜单关掉。"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List


class MenuStore:
    def __init__(self, path: str) -> None:
        self.path = path

    def _flags(self) -> Dict[str, bool]:
        try:
            with open(self.path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return {}
        raw = data.get("enabled") if isinstance(data, dict) else None
        if not isinstance(raw, dict):
            return {}
        return {str(key): bool(value) for key, value in raw.items()}

    def items(self) -> List[Dict[str, Any]]:
        import product_access

        flags = self._flags()
        rows = []
        for page in product_access.PAGES:
            locked = bool(page.get("locked"))
            enabled = True if locked else flags.get(str(page["id"]), True)
            rows.append({
                "id": page["id"],
                "title": page["title"],
                "locked": locked,
                "enabled": enabled,
            })
        return rows

    def save(self, enabled: Dict[str, Any]) -> List[Dict[str, Any]]:
        import product_access

        known = {str(page["id"]): bool(page.get("locked")) for page in product_access.PAGES}
        flags: Dict[str, bool] = {}
        for key, value in (enabled or {}).items():
            pid = str(key)
            if pid not in known or known[pid]:
                continue
            flags[pid] = bool(value)
        folder = os.path.dirname(self.path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        temp = self.path + ".tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump({"enabled": flags}, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temp, self.path)
        return self.items()
