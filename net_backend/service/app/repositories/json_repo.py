import json
import os
import stat
import tempfile
from typing import Any, Dict, Optional


class JsonRepository:
    def __init__(
        self,
        file_path: str,
        default_data: Dict[str, Any],
        *,
        legacy_path: Optional[str] = None,
    ) -> None:
        self.path = os.path.abspath(file_path)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.legacy_path = legacy_path
        self.default_data = dict(default_data)

    def _normalize(self, data: Any) -> Dict[str, Any]:
        if not isinstance(data, dict):
            return dict(self.default_data)
        out = dict(self.default_data)
        out.update(data)
        return out

    def load(self) -> Dict[str, Any]:
        if not os.path.exists(self.path):
            if self.legacy_path and os.path.exists(self.legacy_path):
                try:
                    with open(self.legacy_path, "r", encoding="utf-8") as f:
                        legacy = json.load(f)
                    return self.save(self._normalize(legacy))
                except Exception:
                    pass
            d = dict(self.default_data)
            self.save(d)
            return d
        with open(self.path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return self._normalize(data)

    def save(self, data: Dict[str, Any]) -> Dict[str, Any]:
        payload = self._normalize(data)
        try:
            from app.agent.shared_modules import load

            load("data_owner").ensure_owner(payload)
        except Exception:
            pass
        directory = os.path.dirname(self.path) or "."
        os.makedirs(directory, exist_ok=True)
        if os.path.exists(self.path):
            os.chmod(self.path, stat.S_IWRITE | stat.S_IREAD)
        fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except Exception:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
        return payload
