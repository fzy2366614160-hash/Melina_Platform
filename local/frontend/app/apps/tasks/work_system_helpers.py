"""工作系统任务筛选、统计与日期工具。"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from app.common.time_utils import now_iso

URGENCY_ORDER = {"紧急": 0, "一般": 1, "不紧急": 2}
PERIOD_LABELS = {"weekly": "每周", "monthly": "每月", "quarterly": "每季度"}


def new_task_id() -> str:
    return f"task_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"


def today() -> date:
    return datetime.now().date()


def work_completed(t: Dict[str, Any]) -> bool:
    if "is_completed" in t:
        return bool(t.get("is_completed"))
    return int(t.get("progress") or 0) >= 100


def ordered_range(t: Dict[str, Any]) -> Tuple[Optional[date], Optional[date]]:
    lo = hi = None
    for key in ("start_date", "end_date"):
        raw = str(t.get(key) or "").strip()[:10]
        if not raw:
            continue
        try:
            d = datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError:
            continue
        if key == "start_date":
            lo = d
        else:
            hi = d
    if lo and hi and lo > hi:
        lo, hi = hi, lo
    return lo, hi


def task_is_overdue(task: Dict[str, Any]) -> bool:
    if work_completed(task):
        return False
    td = today()
    if task.get("is_today"):
        set_day = str(task.get("today_date") or "")[:10]
        if set_day and set_day < td.isoformat():
            return True
    _, hi = ordered_range(task)
    return hi is not None and hi < td


def task_status(task: Dict[str, Any]) -> Tuple[str, str]:
    """返回 (状态文案, 颜色)。"""
    if work_completed(task):
        return ("已完成", "#10B981")
    prog = int(task.get("progress") or 0)
    if task_is_overdue(task):
        return ("延期", "#EF4444")
    if prog > 0:
        return ("进行中", "#3B82F6")
    return ("待办", "#9CA3AF")


def deadline_text(task: Dict[str, Any]) -> str:
    td = today()
    if task_is_overdue(task):
        _, hi = ordered_range(task)
        if task.get("is_today"):
            set_day = str(task.get("today_date") or "")[:10]
            if set_day:
                try:
                    sd = datetime.strptime(set_day, "%Y-%m-%d").date()
                    days = (td - sd).days
                    if days > 0:
                        return f"延期 {days} 天"
                except ValueError:
                    pass
        if hi:
            days = (td - hi).days
            return f"延期 {days} 天"
        return "已延期"
    _, hi = ordered_range(task)
    if hi is None:
        return ""
    if hi == td:
        return "今天截止"
    if hi == td + timedelta(days=1):
        return "明天截止"
    return f"{hi.month}/{hi.day} 截止"


def company_tasks(tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [t for t in tasks if isinstance(t, dict) and t.get("kind") == "company"]


def today_tasks(tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    td = today().isoformat()
    out = []
    for t in company_tasks(tasks):
        if work_completed(t):
            continue
        if t.get("is_today") and str(t.get("today_date", ""))[:10] == td:
            out.append(t)
    return sort_tasks(out)


def overdue_tasks(tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = [t for t in company_tasks(tasks) if not work_completed(t) and task_is_overdue(t)]
    return sort_tasks(out, overdue_first=True)


def filter_by_project(tasks: List[Dict[str, Any]], project: Optional[str]) -> List[Dict[str, Any]]:
    items = company_tasks(tasks)
    if not project or project == "__all__":
        return items
    return [t for t in items if str(t.get("project_name") or "未分类") == project]


def filter_by_status(tasks: List[Dict[str, Any]], status_key: str) -> List[Dict[str, Any]]:
    if status_key == "all":
        return list(tasks)
    out = []
    for t in tasks:
        st, _ = task_status(t)
        if status_key == "pending" and st == "待办":
            out.append(t)
        elif status_key == "progress" and st == "进行中":
            out.append(t)
        elif status_key == "done" and st == "已完成":
            out.append(t)
        elif status_key == "overdue" and st == "延期":
            out.append(t)
    return out


def sort_tasks(tasks: List[Dict[str, Any]], *, overdue_first: bool = False) -> List[Dict[str, Any]]:
    def key(t: Dict[str, Any]):
        urg = URGENCY_ORDER.get(str(t.get("urgency") or "一般"), 1)
        od = 0 if task_is_overdue(t) else 1
        if not overdue_first:
            od = 0
        return (od, urg, str(t.get("created_at", "")))

    return sorted(tasks, key=key)


def week_range() -> Tuple[date, date]:
    td = today()
    start = td - timedelta(days=td.weekday())
    return start, start + timedelta(days=6)


def month_range() -> Tuple[date, date]:
    td = today()
    start = td.replace(day=1)
    if td.month == 12:
        end = td.replace(year=td.year + 1, month=1, day=1) - timedelta(days=1)
    else:
        end = td.replace(month=td.month + 1, day=1) - timedelta(days=1)
    return start, end


def stats_summary(tasks: List[Dict[str, Any]], projects: List[str]) -> Dict[str, Any]:
    td = today()
    week_start, week_end = week_range()
    month_start, month_end = month_range()
    company = company_tasks(tasks)
    today_n = len(today_tasks(tasks))
    overdue_n = len(overdue_tasks(tasks))
    week_all = [
        t for t in company
        if _in_range(t, week_start, week_end) or not work_completed(t)
    ]
    week_done = sum(1 for t in company if work_completed(t) and _completed_in_range(t, week_start, week_end))
    month_all = [
        t for t in company
        if _in_range(t, month_start, month_end) or not work_completed(t)
    ]
    month_done = sum(1 for t in company if work_completed(t) and _completed_in_range(t, month_start, month_end))
    active_projects = len({str(t.get("project_name") or "未分类") for t in company if not work_completed(t)})
    return {
        "today": today_n,
        "overdue": overdue_n,
        "week_total": len([t for t in company if not work_completed(t) and _task_active_in_range(t, week_start, week_end)]),
        "week_done": week_done,
        "month_total": len([t for t in company if not work_completed(t) and _task_active_in_range(t, month_start, month_end)]),
        "month_done": month_done,
        "projects": active_projects or len(projects),
    }


def _in_range(t: Dict[str, Any], lo: date, hi: date) -> bool:
    s, e = ordered_range(t)
    if s and lo <= s <= hi:
        return True
    if e and lo <= e <= hi:
        return True
    return False


def _task_active_in_range(t: Dict[str, Any], lo: date, hi: date) -> bool:
    s, e = ordered_range(t)
    if s and e:
        return not (e < lo or s > hi)
    return True


def _completed_in_range(t: Dict[str, Any], lo: date, hi: date) -> bool:
    raw = str(t.get("completed_at") or t.get("updated_at") or "")[:10]
    try:
        d = datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return False
    return lo <= d <= hi


def collect_projects(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """汇总项目卡片信息。"""
    tasks = company_tasks(data.get("tasks") or [])
    project_map: Dict[str, Dict[str, Any]] = {}
    for i, pn in enumerate(data.get("work_projects") or []):
        name = str(pn).strip()
        if name:
            project_map.setdefault(name, {"name": name, "color_idx": i, "tasks": [], "group": ""})
    for g in data.get("project_groups") or []:
        if not isinstance(g, dict):
            continue
        gname = str(g.get("name") or "")
        for c in g.get("children") or []:
            cn = str(c).strip()
            if not cn:
                continue
            ent = project_map.setdefault(cn, {"name": cn, "color_idx": len(project_map), "tasks": [], "group": gname})
            ent["group"] = gname
    for t in tasks:
        pn = str(t.get("project_name") or "未分类")
        ent = project_map.setdefault(pn, {"name": pn, "color_idx": len(project_map), "tasks": [], "group": ""})
        ent["tasks"].append(t)
    result = []
    for name, info in project_map.items():
        active = [x for x in info["tasks"] if not work_completed(x)]
        result.append({
            "name": name,
            "group": info["group"],
            "color_idx": info["color_idx"],
            "total": len(info["tasks"]),
            "pending": len(active),
            "in_progress": sum(1 for x in active if int(x.get("progress") or 0) > 0),
            "overdue": sum(1 for x in active if task_is_overdue(x)),
        })
    result.sort(key=lambda x: (-x["pending"], x["name"]))
    return result


def rollover_today_tasks(tasks: List[Dict[str, Any]]) -> bool:
    """今日未完成 → 次日变延期。返回是否有变更。"""
    td = today()
    changed = False
    for t in tasks:
        if t.get("kind") != "company" or work_completed(t):
            continue
        if not t.get("is_today"):
            continue
        set_day = str(t.get("today_date") or "")[:10]
        if not set_day:
            continue
        try:
            sd = datetime.strptime(set_day, "%Y-%m-%d").date()
        except ValueError:
            continue
        if sd < td:
            t["is_today"] = False
            if not t.get("end_date") or str(t.get("end_date")) >= td.isoformat():
                t["end_date"] = set_day
            changed = True
    return changed
