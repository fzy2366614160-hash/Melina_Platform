"""手机管家：从一句话里找出项目和计划。不接触 Cursor 密钥。"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_PLAN_PATTERNS = (
    re.compile(r"(?:让|请|叫)\s*(.+?)\s*(?:执行|运行|去做|做)\s*(.+)"),
    re.compile(r"(.+?)\s*(?:执行|运行)\s*(?:计划)?\s*(.+)"),
)


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "")).casefold()


def match_project(text: str, projects: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    blob = _norm(text)
    if not blob:
        return None
    ranked: List[Tuple[int, Dict[str, Any]]] = []
    for project in projects:
        if not isinstance(project, dict):
            continue
        name = str(project.get("name") or "").strip()
        pid = str(project.get("id") or "").strip()
        keys = [name, pid]
        for key in keys:
            token = _norm(key)
            if token and token in blob:
                ranked.append((len(token), project))
                break
    if not ranked:
        return None
    ranked.sort(key=lambda item: item[0], reverse=True)
    return ranked[0][1]


def parse_plan(text: str, project_name: str = "") -> str:
    raw = str(text or "").strip()
    for pattern in _PLAN_PATTERNS:
        hit = pattern.search(raw)
        if not hit:
            continue
        plan = str(hit.group(2) or "").strip(" 。.!！")
        if plan:
            return plan
    if project_name:
        leftover = raw.replace(project_name, "").strip(" ，,。")
        leftover = re.sub(r"^(让|请|叫|执行|运行|计划)", "", leftover).strip()
        if leftover:
            return leftover
    return raw


def butler_intent(text: str, projects: List[Dict[str, Any]]) -> Dict[str, Any]:
    project = match_project(text, projects)
    plan = parse_plan(text, str((project or {}).get("name") or ""))
    return {
        "project": project,
        "plan": plan,
        "matched": bool(project),
    }
