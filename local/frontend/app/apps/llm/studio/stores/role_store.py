"""Role 状态 — system_roles + active role。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide2.QtCore import QObject, Signal

from app.common.storage import JsonStorage


class RoleStore(QObject):
    changed = Signal()
    active_changed = Signal(str)

    def __init__(self, storage: JsonStorage) -> None:
        super().__init__()
        self._storage = storage
        self._roles: List[Dict[str, Any]] = []
        self._models: List[Dict[str, Any]] = []
        self._active_id: str = ""
        self.reload()

    def reload(self) -> None:
        self._roles = self._storage.load_system_roles()
        self._models = self._storage.load_models()
        if not self._active_id and self._roles:
            self._active_id = str(self._roles[0].get("id", "") or "")
        self.changed.emit()

    @property
    def roles(self) -> List[Dict[str, Any]]:
        return list(self._roles)

    @property
    def models(self) -> List[Dict[str, Any]]:
        return list(self._models)

    @property
    def active_id(self) -> str:
        return self._active_id

    def set_active(self, role_id: str) -> None:
        rid = str(role_id or "")
        if rid == self._active_id:
            return
        self._active_id = rid
        self.active_changed.emit(rid)
        self.changed.emit()

    def find(self, role_id: str) -> Optional[Dict[str, Any]]:
        rid = str(role_id or "")
        for r in self._roles:
            if str(r.get("id", "")) == rid:
                return dict(r)
        return None

    def active_role(self) -> Optional[Dict[str, Any]]:
        return self.find(self._active_id)

    def save_roles(self) -> None:
        self._storage.save_system_roles(self._roles)
        self.changed.emit()

    def save_models(self) -> None:
        self._storage.save_models(self._models)
        self.changed.emit()

    def upsert_role(self, role: Dict[str, Any]) -> None:
        rid = str(role.get("id", "") or "")
        if not rid:
            return
        for i, r in enumerate(self._roles):
            if str(r.get("id", "")) == rid:
                self._roles[i] = dict(role)
                self.save_roles()
                return
        self._roles.append(dict(role))
        self.save_roles()

    def delete_role(self, role_id: str) -> bool:
        rid = str(role_id or "")
        before = len(self._roles)
        self._roles = [r for r in self._roles if str(r.get("id", "")) != rid]
        if len(self._roles) == before:
            return False
        if self._active_id == rid:
            self._active_id = str(self._roles[0].get("id", "")) if self._roles else ""
            self.active_changed.emit(self._active_id)
        self.save_roles()
        return True

    def upsert_model(self, model: Dict[str, Any]) -> None:
        mid = str(model.get("id", "") or "").strip()
        if not mid:
            return
        for i, m in enumerate(self._models):
            if str(m.get("id", "")) == mid:
                self._models[i] = dict(model)
                self.save_models()
                return
        self._models.append(dict(model))
        self.save_models()

    def delete_model(self, model_id: str) -> None:
        mid = str(model_id or "")
        self._models = [m for m in self._models if str(m.get("id", "")) != mid]
        self.save_models()

    def find_model(self, model_id: str) -> Optional[Dict[str, Any]]:
        mid = str(model_id or "")
        for m in self._models:
            if str(m.get("id", "")) == mid:
                return dict(m)
        return None

    def roles_using_tool(self, tool_id: str) -> List[str]:
        tid = str(tool_id or "")
        out: List[str] = []
        for r in self._roles:
            ids = [str(x) for x in (r.get("tool_ids") or [])]
            if tid in ids:
                out.append(str(r.get("name", r.get("id", ""))))
        return out

    def roles_using_skill(self, skill_id: str) -> List[str]:
        sid = str(skill_id or "")
        out: List[str] = []
        for r in self._roles:
            ids = [str(x) for x in (r.get("skill_ids") or [])]
            if sid in ids:
                out.append(str(r.get("name", r.get("id", ""))))
        return out
