# -*- coding: utf-8 -*-
"""作息方案：从原文抽出时间段，存进任务数据，再铺到连续几天。"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional


_BLOCK_RE = re.compile(
    r"(\d{1,2})\s*[:：]\s*(\d{2})\s*[-~—–到至]+\s*(\d{1,2})\s*[:：]\s*(\d{2})"
)
_TITLE_EDGE = re.compile(r"^[，,；;。\s]+|[，,；;。\s]+$")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _new_id() -> str:
    return f"routine_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"


def resolve_day(raw: Any, today: Optional[date] = None) -> str:
    base = today or date.today()
    text = str(raw or "").strip().lower()
    if text in ("", "today", "今天"):
        return base.isoformat()
    if text in ("tomorrow", "明天"):
        return (base + timedelta(days=1)).isoformat()
    if text in ("yesterday", "昨天"):
        return (base - timedelta(days=1)).isoformat()
    return str(raw)[:10]


def _clock(hour: int, minute: int, floor: int) -> int:
    total = hour * 60 + minute
    while total < floor:
        total += 12 * 60
    return total


def format_minutes(total: int) -> str:
    if total >= 24 * 60:
        return "24:00"
    hour, minute = divmod(max(0, total), 60)
    return f"{hour:02d}:{minute:02d}"


def parse_routine_text(text: str) -> List[Dict[str, Any]]:
    """按「7:00-7:20起床」切。过了中午后，1:30 这类写法记成下午。"""
    raw = str(text or "")
    matches = list(_BLOCK_RE.finditer(raw))
    blocks: List[Dict[str, Any]] = []
    floor = 0
    for index, match in enumerate(matches):
        start = _clock(int(match.group(1)), int(match.group(2)), floor)
        end = _clock(int(match.group(3)), int(match.group(4)), start + 1)
        title_end = matches[index + 1].start() if index + 1 < len(matches) else len(raw)
        title = _TITLE_EDGE.sub("", raw[match.end() : title_end].strip())
        if not title or end <= start:
            floor = max(floor, end)
            continue
        blocks.append(
            {
                "start": format_minutes(start),
                "end": format_minutes(end),
                "start_min": start,
                "end_min": end,
                "title": title,
            }
        )
        floor = end
    return blocks


def _routines(data: Dict[str, Any]) -> Dict[str, Any]:
    found = data.get("routines")
    if not isinstance(found, dict):
        found = {}
        data["routines"] = found
    schemes = found.get("schemes")
    if not isinstance(schemes, list):
        found["schemes"] = []
    days = found.get("days")
    if not isinstance(days, dict):
        found["days"] = {}
    return found


def list_schemes(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    schemes = _routines(data)["schemes"]
    rows = [row for row in schemes if isinstance(row, dict)]
    rows.sort(key=lambda row: str(row.get("created_at") or ""), reverse=True)
    return [
        {
            "id": str(row.get("id") or ""),
            "name": str(row.get("name") or "未命名方案"),
            "blocks": len(row.get("blocks") or []),
            "created_at": str(row.get("created_at") or ""),
        }
        for row in rows
    ]


def _find_scheme(data: Dict[str, Any], scheme_id: str = "", name: str = "") -> Optional[Dict[str, Any]]:
    wanted_id = str(scheme_id or "").strip()
    wanted_name = str(name or "").strip()
    for row in _routines(data)["schemes"]:
        if not isinstance(row, dict):
            continue
        if wanted_id and str(row.get("id") or "") == wanted_id:
            return row
        if wanted_name and str(row.get("name") or "") == wanted_name:
            return row
    return None


def save_scheme(data: Dict[str, Any], text: str, name: str = "") -> Dict[str, Any]:
    blocks = parse_routine_text(text)
    if not blocks:
        return {"ok": False, "error": "没有认出时间段。按「7:00-7:20起床」这样写。"}
    title = str(name or "").strip() or f"作息方案 {date.today().isoformat()}"
    scheme = {
        "id": _new_id(),
        "name": title,
        "text": str(text or "").strip(),
        "blocks": blocks,
        "created_at": _now(),
    }
    _routines(data)["schemes"].append(scheme)
    return {"ok": True, "changed": True, "scheme_id": scheme["id"], "name": title, "blocks": blocks}


def days_through_sunday(start: date) -> int:
    """含起始日，排到本周日。"""
    return 7 - start.weekday()


def _span_days(start: date, days: Any) -> int:
    text = str(days or "").strip().lower()
    if text in ("week", "this_week", "这周", "本周"):
        return days_through_sunday(start)
    if text in ("next_week", "一个星期", "一周"):
        return 7
    try:
        count = int(text or 0)
    except (TypeError, ValueError):
        count = 0
    return max(1, min(31, count or 7))


def apply_scheme(
    data: Dict[str, Any],
    scheme_id: str = "",
    name: str = "",
    start: Any = None,
    days: Any = 7,
    today: Optional[date] = None,
) -> Dict[str, Any]:
    scheme = _find_scheme(data, scheme_id, name)
    if scheme is None:
        return {"ok": False, "error": "没有这个作息方案"}
    blocks = [dict(row) for row in (scheme.get("blocks") or []) if isinstance(row, dict)]
    if not blocks:
        return {"ok": False, "error": "这个方案里没有时间段"}
    start_key = resolve_day(start, today)
    try:
        start_day = date.fromisoformat(start_key)
    except ValueError:
        return {"ok": False, "error": "开始日期不对"}
    count = _span_days(start_day, days)
    store = _routines(data)["days"]
    written: List[str] = []
    for offset in range(count):
        key = (start_day + timedelta(days=offset)).isoformat()
        store[key] = {
            "scheme_id": str(scheme.get("id") or ""),
            "scheme_name": str(scheme.get("name") or ""),
            "blocks": [dict(row) for row in blocks],
        }
        written.append(key)
    return {
        "ok": True,
        "changed": True,
        "scheme_id": scheme.get("id"),
        "name": scheme.get("name"),
        "days": written,
    }


def day_plan(data: Dict[str, Any], day: Any, today: Optional[date] = None) -> Dict[str, Any]:
    key = resolve_day(day, today)
    row = _routines(data)["days"].get(key)
    if not isinstance(row, dict):
        return {"ok": True, "date": key, "scheme_name": "", "blocks": []}
    blocks = [item for item in (row.get("blocks") or []) if isinstance(item, dict)]
    return {
        "ok": True,
        "date": key,
        "scheme_id": str(row.get("scheme_id") or ""),
        "scheme_name": str(row.get("scheme_name") or ""),
        "blocks": blocks,
    }
