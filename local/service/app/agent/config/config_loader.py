"""Agent 配置加载：platform / scenes / skills / prompts / app_layers / tools。"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


def _agent_config_root() -> str:
    here = os.path.abspath(os.path.dirname(__file__))
    service_dir = os.path.abspath(os.path.join(here, "..", "..", ".."))
    return os.path.join(service_dir, "agent_config")


@dataclass
class SkillDef:
    id: str
    name: str
    description: str
    apps: List[str] = field(default_factory=list)
    required_tools: List[str] = field(default_factory=list)
    capabilities: List[str] = field(default_factory=list)
    trigger_rules: List[str] = field(default_factory=list)
    memory_policy: str = "session"
    token_policy: str = "default"
    body: str = ""


@dataclass
class SceneDef:
    id: str
    title: str
    description: str
    app_id: str
    role_id: str
    trigger: str
    refresh_apps: List[str]
    params_schema: Dict[str, Any]
    prompt_template_id: str = ""
    steps: List[Dict[str, Any]] = field(default_factory=list)
    schedule_interval_sec: int = 0


class AgentConfigLoader:
    def __init__(self, root: Optional[str] = None) -> None:
        self.root = root or _agent_config_root()

    def platform_policy(self) -> str:
        path = os.path.join(self.root, "layers", "platform_policy.md")
        if not os.path.isfile(path):
            path = os.path.join(self.root, "platform_policy.md")
        if not os.path.isfile(path):
            return ""
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()

    def app_layers(self) -> Dict[str, Any]:
        path = os.path.join(self.root, "layers", "app_layers.json")
        if not os.path.isfile(path):
            path = os.path.join(self.root, "app_layers.json")
        if not os.path.isfile(path):
            return {}
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        apps = raw.get("apps") if isinstance(raw, dict) else {}
        return apps if isinstance(apps, dict) else {}

    def app_layer(self, app_id: str) -> Dict[str, Any]:
        return dict(self.app_layers().get(str(app_id or ""), {}) or {})

    def load_prompt_template(self, template_id: str) -> str:
        tid = str(template_id or "").strip()
        if not tid:
            return ""
        for sub in ("scene", "skills", "system", ""):
            base = os.path.join(self.root, "prompts", sub) if sub else os.path.join(self.root, "prompts")
            path = os.path.join(base, f"{tid}.txt")
            if os.path.isfile(path):
                with open(path, "r", encoding="utf-8") as f:
                    return f.read()
        path = os.path.join(self.root, "prompts", f"{tid}.txt")
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                return f.read()
        return ""

    def load_tool_registry(self) -> Dict[str, Any]:
        path = os.path.join(self.root, "tools", "registry.json")
        if not os.path.isfile(path):
            return {"tools": []}
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return raw if isinstance(raw, dict) else {"tools": []}

    def list_scenes(self) -> List[SceneDef]:
        d = os.path.join(self.root, "scenes")
        out: List[SceneDef] = []
        if not os.path.isdir(d):
            return out
        for name in sorted(os.listdir(d)):
            if not name.endswith(".json"):
                continue
            with open(os.path.join(d, name), "r", encoding="utf-8") as f:
                raw = json.load(f)
            if not isinstance(raw, dict):
                continue
            steps = raw.get("steps") if isinstance(raw.get("steps"), list) else []
            out.append(
                SceneDef(
                    id=str(raw.get("id", "") or ""),
                    title=str(raw.get("title", "") or ""),
                    description=str(raw.get("description", "") or ""),
                    app_id=str(raw.get("app_id", "") or ""),
                    role_id=str(raw.get("role_id", "") or ""),
                    trigger=str(raw.get("trigger", "manual") or "manual"),
                    refresh_apps=[str(x) for x in (raw.get("refresh_apps") or []) if str(x).strip()],
                    params_schema=raw.get("params_schema") if isinstance(raw.get("params_schema"), dict) else {},
                    prompt_template_id=str(raw.get("prompt_template_id", "") or ""),
                    steps=[dict(s) for s in steps if isinstance(s, dict)],
                    schedule_interval_sec=int(raw.get("schedule_interval_sec") or 0),
                )
            )
        return out

    def get_scene(self, scene_id: str) -> Optional[SceneDef]:
        sid = str(scene_id or "").strip()
        for s in self.list_scenes():
            if s.id == sid:
                return s
        return None

    def list_skills(self) -> List[SkillDef]:
        d = os.path.join(self.root, "skills")
        out: List[SkillDef] = []
        if not os.path.isdir(d):
            return d_fallback_skills(self.root, out)
        for name in sorted(os.listdir(d)):
            if not name.endswith(".md"):
                continue
            path = os.path.join(d, name)
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
            meta, body = _parse_skill_frontmatter(text)
            sid = str(meta.get("id", "") or name[:-3])
            out.append(
                SkillDef(
                    id=sid,
                    name=str(meta.get("name", sid) or sid),
                    description=str(meta.get("description", "") or ""),
                    apps=[str(x) for x in (meta.get("apps") or []) if str(x).strip()],
                    required_tools=[str(x) for x in (meta.get("required_tools") or []) if str(x).strip()],
                    capabilities=[str(x) for x in (meta.get("capabilities") or []) if str(x).strip()],
                    trigger_rules=[str(x) for x in (meta.get("trigger_rules") or []) if str(x).strip()],
                    memory_policy=str(meta.get("memory_policy", "session") or "session"),
                    token_policy=str(meta.get("token_policy", "default") or "default"),
                    body=body.strip(),
                )
            )
        return out

    def get_skill(self, skill_id: str) -> Optional[SkillDef]:
        sid = str(skill_id or "").strip()
        for s in self.list_skills():
            if s.id == sid:
                return s
        return None

    def save_skill(self, skill: SkillDef) -> None:
        sid = str(skill.id or "").strip()
        if not sid:
            raise ValueError("skill id required")
        d = os.path.join(self.root, "skills")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, f"{sid}.md")
        meta = {
            "id": sid,
            "name": skill.name,
            "description": skill.description,
            "apps": skill.apps,
            "required_tools": skill.required_tools,
            "capabilities": skill.capabilities,
            "trigger_rules": skill.trigger_rules,
            "memory_policy": skill.memory_policy,
            "token_policy": skill.token_policy,
        }
        with open(path, "w", encoding="utf-8") as f:
            f.write(_skill_to_markdown(meta, skill.body))

    def delete_skill(self, skill_id: str) -> bool:
        sid = str(skill_id or "").strip()
        if not sid:
            return False
        path = os.path.join(self.root, "skills", f"{sid}.md")
        if not os.path.isfile(path):
            return False
        os.remove(path)
        return True


def d_fallback_skills(root: str, out: List[SkillDef]) -> List[SkillDef]:
    return out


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


def _skill_to_markdown(meta: Dict[str, Any], body: str) -> str:
    order = [
        "id", "name", "description", "apps", "required_tools",
        "capabilities", "trigger_rules", "memory_policy", "token_policy",
    ]
    lines = ["---"]
    for k in order:
        v = meta.get(k)
        if v is None or v == "":
            continue
        if isinstance(v, list):
            inner = ", ".join(str(x) for x in v if str(x).strip())
            lines.append(f"{k}: [{inner}]")
        else:
            lines.append(f"{k}: {v}")
    lines.append("---")
    lines.append("")
    lines.append(str(body or "").strip())
    lines.append("")
    return "\n".join(lines)


def skill_def_to_dict(s: SkillDef, *, include_body: bool = False) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "id": s.id,
        "name": s.name,
        "description": s.description,
        "apps": s.apps,
        "required_tools": s.required_tools,
        "capabilities": s.capabilities,
        "trigger_rules": s.trigger_rules,
        "memory_policy": s.memory_policy,
        "token_policy": s.token_policy,
    }
    if include_body:
        out["body"] = s.body
    else:
        preview = s.body.strip().replace("\n", " ")
        out["body_preview"] = preview[:160] + ("…" if len(preview) > 160 else "")
    return out
