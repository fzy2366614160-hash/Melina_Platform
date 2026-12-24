"""代码训练营每日计划：出题时刻、批改时刻、今天的题目。

到点只记录该做的事。后端不在线时不算出已经出过题。
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional

_TIME = re.compile(r"^(\d{1,2}):(\d{2})$")


def default_schedule() -> Dict[str, Any]:
    return {
        "enabled": True,
        "pick_time": "09:00",
        "grade_time": "21:30",
        "algorithm_count": 1,
        "scenario_count": 1,
        "weekdays": [1, 2, 3, 4, 5, 6, 7],
    }


def default_state() -> Dict[str, Any]:
    return {"schedule": default_schedule(), "today": {}, "queue": []}


def normalize(raw: Any) -> Dict[str, Any]:
    data = raw if isinstance(raw, dict) else {}
    schedule = data.get("schedule") if isinstance(data.get("schedule"), dict) else {}
    base = default_schedule()
    weekdays = []
    for item in schedule.get("weekdays") or base["weekdays"]:
        try:
            day = int(item)
        except (TypeError, ValueError):
            continue
        if 1 <= day <= 7 and day not in weekdays:
            weekdays.append(day)
    today = data.get("today") if isinstance(data.get("today"), dict) else {}
    tasks = [dict(t) for t in (today.get("tasks") or []) if isinstance(t, dict)]
    queue = [dict(q) for q in (data.get("queue") or []) if isinstance(q, dict)]
    return {
        "schedule": {
            "enabled": bool(schedule.get("enabled", True)),
            "pick_time": _clock(schedule.get("pick_time"), "09:00"),
            "grade_time": _clock(schedule.get("grade_time"), "21:30"),
            "algorithm_count": _count(schedule.get("algorithm_count"), 1),
            "scenario_count": _count(schedule.get("scenario_count"), 1),
            "weekdays": weekdays,
        },
        "today": {
            "date": str(today.get("date") or "")[:10],
            "picked": bool(today.get("picked")),
            "graded": bool(today.get("graded")),
            "note": str(today.get("note") or "")[:1200],
            "tasks": tasks,
        },
        "messages": _messages(data.get("messages")),
        "queue": queue[-8:],
    }


def pending_actions(state: Dict[str, Any], now: Optional[datetime] = None) -> List[str]:
    """今天该出题、该批改，且还没做完的动作。顺序先出题再批改。"""
    current = now or datetime.now()
    plan = normalize(state)
    schedule = plan["schedule"]
    if not schedule["enabled"] or current.isoweekday() not in schedule["weekdays"]:
        return []
    day = current.date().isoformat()
    today = plan["today"]
    actions: List[str] = []
    picked_today = today.get("date") == day and today.get("picked")
    if _reached(current, schedule["pick_time"]) and not picked_today:
        actions.append("pick")
    graded_today = today.get("date") == day and today.get("graded")
    if _reached(current, schedule["grade_time"]) and picked_today and not graded_today:
        actions.append("grade")
    return actions


def mark_waiting(state: Dict[str, Any], actions: List[str], now: Optional[datetime] = None) -> Dict[str, Any]:
    plan = normalize(state)
    stamp = (now or datetime.now()).isoformat(timespec="seconds")
    kept = [q for q in plan["queue"] if str(q.get("action") or "") not in actions]
    for action in actions:
        kept.append({"action": action, "status": "waiting_backend", "since": stamp})
    plan["queue"] = kept[-8:]
    return plan


def clear_waiting(state: Dict[str, Any], action: str) -> Dict[str, Any]:
    plan = normalize(state)
    plan["queue"] = [q for q in plan["queue"] if str(q.get("action") or "") != action]
    return plan


def apply_pick(state: Dict[str, Any], day: str, problems: Dict[str, Any]) -> Dict[str, Any]:
    plan = clear_waiting(state, "pick")
    tasks: List[Dict[str, Any]] = []
    for pillar in ("algorithm", "scenario"):
        rows = problems.get(pillar) if isinstance(problems, dict) else None
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            path = str(row.get("path") or "").strip()
            if not path:
                continue
            tasks.append(
                {
                    "path": path,
                    "title": str(row.get("title") or path),
                    "module": str(row.get("module") or ""),
                    "pillar": pillar,
                    "status": "todo",
                    "passed": 0,
                    "total": 0,
                    "output": "",
                }
            )
    plan["today"] = {"date": day[:10], "picked": True, "graded": False, "note": "", "tasks": tasks}
    return plan


def set_note(state: Dict[str, Any], note: str) -> Dict[str, Any]:
    plan = normalize(state)
    plan["today"]["note"] = str(note or "").strip()[:1200]
    return plan


def append_message(state: Dict[str, Any], role: str, text: str) -> Dict[str, Any]:
    plan = normalize(state)
    body = str(text or "").strip()
    if not body:
        return plan
    plan["messages"].append({"role": "coach" if role == "coach" else "user", "text": body[:2000]})
    plan["messages"] = plan["messages"][-30:]
    return plan


def apply_grades(state: Dict[str, Any], results: List[Dict[str, Any]]) -> Dict[str, Any]:
    plan = clear_waiting(state, "grade")
    by_path = {str(item.get("path") or ""): item for item in results if isinstance(item, dict)}
    for task in plan["today"]["tasks"]:
        found = by_path.get(str(task.get("path") or ""))
        if not found:
            continue
        task["passed"] = int(found.get("passed") or 0)
        task["total"] = int(found.get("total") or 0)
        task["output"] = str(found.get("output") or "")[-500:]
        task["status"] = "passed" if found.get("ok") else "graded"
    plan["today"]["graded"] = True
    return plan


def _messages(raw: Any) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    if not isinstance(raw, list):
        return out
    for item in raw[-30:]:
        if not isinstance(item, dict):
            continue
        body = str(item.get("text") or "").strip()
        if not body:
            continue
        role = "coach" if str(item.get("role") or "") == "coach" else "user"
        out.append({"role": role, "text": body[:2000]})
    return out


def _clock(value: Any, fallback: str) -> str:
    text = str(value or "").strip()
    match = _TIME.match(text)
    if not match:
        return fallback
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        return fallback
    return f"{hour:02d}:{minute:02d}"


def _count(value: Any, fallback: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return fallback
    return max(0, min(5, number))


def _reached(now: datetime, hhmm: str) -> bool:
    hour, minute = (int(part) for part in hhmm.split(":"))
    return (now.hour, now.minute) >= (hour, minute)
