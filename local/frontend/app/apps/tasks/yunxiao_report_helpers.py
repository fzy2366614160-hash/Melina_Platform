"""日报创建 / 工时汇总辅助（云效填报 demo）。"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Set

from app.common.time_utils import now_iso


def _today() -> date:
    return datetime.now().date()


def default_report_day_key() -> str:
    now = datetime.now()
    td = _today()
    cutoff = datetime.combine(td, time(16, 0))
    if now < cutoff:
        return (td - timedelta(days=1)).isoformat()
    return td.isoformat()


def collect_group_names_for_day(data: Dict[str, Any], report_day: str) -> List[str]:
    """当日有提交记录的一级项目 + 已配置的一级项目。"""
    names: Set[str] = set()
    for g in data.get("project_groups") or []:
        if isinstance(g, dict):
            n = str(g.get("name") or "").strip()
            if n:
                names.add(n)
    for item in data.get("progress_logs") or []:
        if not isinstance(item, dict):
            continue
        d = str(item.get("date") or item.get("at") or "")[:10]
        if d != report_day:
            continue
        pg = str(item.get("project_group") or "").strip()
        if pg:
            names.add(pg)
    return sorted(names)


def hours_for_project_group(data: Dict[str, Any], report_day: str, group_name: str) -> float:
    total = 0.0
    gn = str(group_name or "").strip()
    for item in data.get("progress_logs") or []:
        if not isinstance(item, dict):
            continue
        d = str(item.get("date") or item.get("at") or "")[:10]
        if d != report_day:
            continue
        if str(item.get("project_group") or "").strip() != gn:
            continue
        try:
            total += float(item.get("hours") or 0)
        except (TypeError, ValueError):
            pass
    return round(total, 2)


def hours_to_work_duration_label(hours: float) -> str:
    """将小时数映射为云效「工作时长」下拉常见选项（按 8h=1天）。"""
    if hours <= 0:
        return "1天"
    days = hours / 8.0
    options = [
        (1.0, "1天"),
        (0.875, "0.875天"),
        (0.75, "0.75天"),
        (0.625, "0.625天"),
        (0.5, "0.5天"),
        (0.375, "0.375天"),
        (0.25, "0.25天"),
        (0.125, "0.125天"),
    ]
    best = options[0]
    for threshold, label in options:
        if days >= threshold - 0.001:
            best = (threshold, label)
            break
    return best[1]


def create_manual_daily_report(
    data: Dict[str, Any],
    *,
    report_day: str,
    todo_tab: str,
    group_names: List[str],
) -> Dict[str, Any]:
    sections = [{"group_name": str(g).strip(), "content": ""} for g in group_names if str(g).strip()]
    kind = "company" if todo_tab == "work" else "normal" if todo_tab in ("growth", "misc") else "daily"
    return {
        "id": f"dr_manual_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
        "date": report_day,
        "kind": kind,
        "todo_tab": todo_tab,
        "content": "",
        "sections": sections,
        "generated_at": now_iso(),
        "source_count": 0,
        "manual": True,
    }


def section_fill_payload(
    data: Dict[str, Any],
    report: Dict[str, Any],
    section: Dict[str, Any],
) -> Dict[str, Any]:
    report_day = str(report.get("date") or default_report_day_key())[:10]
    group_name = str(section.get("group_name") or "").strip()
    content = str(section.get("content") or "").strip()
    hours = hours_for_project_group(data, report_day, group_name)
    return {
        "report_date": report_day,
        "project_group": group_name,
        "work_duration": hours_to_work_duration_label(hours),
        "hours": hours,
        "today_work": content,
        "tomorrow_plan": content,
        "yesterday_plan": "",
        "issues": "",
    }


def find_report_sections(report: Dict[str, Any]) -> List[Dict[str, Any]]:
    sections = report.get("sections")
    if isinstance(sections, list) and sections:
        return [s for s in sections if isinstance(s, dict)]
    content = str(report.get("content") or "").strip()
    if content:
        return [{"group_name": "未分类", "content": content}]
    return []
