"""Skill CRUD — 通过后端 API 或本地 markdown 文件。"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from PySide2.QtCore import QObject, Signal

from app.common.backend_http_base import backend_http_base
from app.common.project_paths import repo_root


def _parse_skill_frontmatter(text: str) -> tuple[Dict[str, Any], str]:
    raw = str(text or "")
    if not raw.startswith("---"):
        return {}, raw
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", raw, re.DOTALL)
    if not m:
        return {}, raw
    meta: Dict[str, Any] = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k = k.strip()
        v = v.strip()
        if v.startswith("[") and v.endswith("]"):
            inner = v[1:-1]
            meta[k] = [x.strip().strip('"').strip("'") for x in inner.split(",") if x.strip()]
        else:
            meta[k] = v.strip('"').strip("'")
    return meta, m.group(2)


def _load_local_skills() -> List[Dict[str, Any]]:
    d = os.path.join(repo_root(), "shared", "service", "agent_config", "skills")
    out: List[Dict[str, Any]] = []
    if not os.path.isdir(d):
        return out
    for name in sorted(os.listdir(d)):
        if not name.endswith(".md"):
            continue
        path = os.path.join(d, name)
        try:
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
            meta, body = _parse_skill_frontmatter(text)
            sid = str(meta.get("id", "") or name[:-3])
            preview = body.strip().replace("\n", " ")
            out.append(
                {
                    "id": sid,
                    "name": str(meta.get("name", sid) or sid),
                    "description": str(meta.get("description", "") or ""),
                    "apps": meta.get("apps") if isinstance(meta.get("apps"), list) else [],
                    "required_tools": meta.get("required_tools") if isinstance(meta.get("required_tools"), list) else [],
                    "capabilities": meta.get("capabilities") if isinstance(meta.get("capabilities"), list) else [],
                    "trigger_rules": meta.get("trigger_rules") if isinstance(meta.get("trigger_rules"), list) else [],
                    "memory_policy": str(meta.get("memory_policy", "session") or "session"),
                    "token_policy": str(meta.get("token_policy", "default") or "default"),
                    "body_preview": preview[:160] + ("…" if len(preview) > 160 else ""),
                }
            )
        except Exception:
            pass
    return out


def _load_local_skill(skill_id: str) -> Optional[Dict[str, Any]]:
    sid = str(skill_id or "").strip()
    path = os.path.join(repo_root(), "shared", "service", "agent_config", "skills", f"{sid}.md")
    if not os.path.isfile(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    meta, body = _parse_skill_frontmatter(text)
    return {
        "id": sid,
        "name": str(meta.get("name", sid) or sid),
        "description": str(meta.get("description", "") or ""),
        "apps": meta.get("apps") if isinstance(meta.get("apps"), list) else [],
        "required_tools": meta.get("required_tools") if isinstance(meta.get("required_tools"), list) else [],
        "capabilities": meta.get("capabilities") if isinstance(meta.get("capabilities"), list) else [],
        "trigger_rules": meta.get("trigger_rules") if isinstance(meta.get("trigger_rules"), list) else [],
        "memory_policy": str(meta.get("memory_policy", "session") or "session"),
        "token_policy": str(meta.get("token_policy", "default") or "default"),
        "body": body.strip(),
    }


def _save_local_skill(skill: Dict[str, Any]) -> Dict[str, Any]:
    sid = str(skill.get("id", "") or "").strip()
    d = os.path.join(repo_root(), "shared", "service", "agent_config", "skills")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"{sid}.md")
    lines = ["---"]
    for k in ("id", "name", "description"):
        if skill.get(k):
            lines.append(f"{k}: {skill[k]}")
    for k in ("apps", "required_tools", "capabilities", "trigger_rules"):
        vals = skill.get(k) or []
        if isinstance(vals, list) and vals:
            lines.append(f"{k}: [{', '.join(str(x) for x in vals)}]")
    for k in ("memory_policy", "token_policy"):
        if skill.get(k):
            lines.append(f"{k}: {skill[k]}")
    lines.append("---")
    lines.append("")
    lines.append(str(skill.get("body") or "").strip())
    lines.append("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return dict(skill)


class SkillStore(QObject):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._cache: Dict[str, Dict[str, Any]] = {}

    def _api(self, method: str, path: str, body: Optional[dict] = None) -> Optional[dict]:
        base = backend_http_base().rstrip("/")
        if not base:
            return None
        url = f"{base}{path}"
        data = None
        from app.common.auth_session import authorization_headers

        headers = {"Content-Type": "application/json", **authorization_headers()}
        if body is not None:
            data = json.dumps({"data": body}).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            try:
                detail = e.read().decode("utf-8")
                return {"error": detail, "status": e.code}
            except Exception:
                return {"error": str(e), "status": e.code}
        except Exception as e:
            return {"error": str(e)}

    def fetch_detail(self, skill_id: str) -> Optional[Dict[str, Any]]:
        sid = str(skill_id or "").strip()
        if not sid:
            return None
        if sid in self._cache and self._cache[sid].get("body"):
            return dict(self._cache[sid])
        resp = self._api("GET", f"/api/agent/config/skills/{sid}")
        if resp and resp.get("skill"):
            self._cache[sid] = dict(resp["skill"])
            return dict(resp["skill"])
        local = _load_local_skill(sid)
        if local:
            self._cache[sid] = local
        return local

    def save(self, skill: Dict[str, Any]) -> tuple[bool, str]:
        sid = str(skill.get("id", "") or "").strip()
        if not sid:
            return False, "缺少 skill id"
        existing = self.fetch_detail(sid)
        method = "PUT" if existing else "POST"
        path = f"/api/agent/config/skills/{sid}" if existing else "/api/agent/config/skills"
        resp = self._api(method, path, skill)
        if resp and resp.get("ok"):
            saved = resp.get("skill") or skill
            self._cache[sid] = dict(saved)
            self.changed.emit()
            return True, ""
        if resp is None:
            _save_local_skill(skill)
            self._cache[sid] = dict(skill)
            self.changed.emit()
            return True, ""
        return False, str(resp.get("error") or "保存失败")

    def delete(self, skill_id: str) -> tuple[bool, str]:
        sid = str(skill_id or "").strip()
        resp = self._api("DELETE", f"/api/agent/config/skills/{sid}")
        if resp and resp.get("ok"):
            self._cache.pop(sid, None)
            self.changed.emit()
            return True, ""
        if resp is None:
            path = os.path.join(repo_root(), "shared", "service", "agent_config", "skills", f"{sid}.md")
            if os.path.isfile(path):
                os.remove(path)
                self._cache.pop(sid, None)
                self.changed.emit()
                return True, ""
            return False, "文件不存在"
        return False, str(resp.get("error") or "删除失败")

    def invalidate(self, skill_id: str = "") -> None:
        if skill_id:
            self._cache.pop(str(skill_id), None)
        else:
            self._cache.clear()
