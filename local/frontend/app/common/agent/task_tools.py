"""任务相关嵌入式工具：供大模型通过 OpenAI tools / function calling 调用（本机/后端数据）。"""

from __future__ import annotations

import json
import subprocess
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from app.common.agent.daily_report import (
    build_daily_report_prompt,
    collect_report_sources,
    default_report_date_key,
    kind_label,
)
from app.common.llm_client import LlmClient
from app.common.storage import JsonStorage
from app.common.task_backend_client import TaskBackendClient
from app.common.tasks_store import load_tasks_data, save_tasks_data
from app.common.time_utils import now_iso
from app.common.token_counter import normalize_usage

BUILTIN_DAILY_REPORT_ROLE_ID = "builtin_daily_report_role"
BUILTIN_BUTLER_MODEL_ID = "builtin_butler_model"


def _new_task_id() -> str:
    return f"task_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"


def _week_key() -> str:
    y, w, _ = datetime.now().date().isocalendar()
    return f"{y}-W{w:02d}"


def _ensure_daily_week_task(t: Dict[str, Any]) -> None:
    wk = _week_key()
    if t.get("week_key") != wk:
        t["week_key"] = wk
        t["weekly_done"] = 0


def _git_commits_for_range(project_root: str, start_d: date, end_d: date) -> Dict[str, Any]:
    root = str(project_root or "").strip()
    if not root:
        return {"ok": False, "error": "project_root missing", "commits": []}
    try:
        chk = subprocess.run(
            ["git", "-C", root, "rev-parse", "--is-inside-work-tree"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if chk.returncode != 0 or chk.stdout.strip() != "true":
            return {"ok": True, "commits": [], "message": "not a git repository"}
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return {"ok": False, "error": "git unavailable", "commits": []}
    since = f"{start_d.isoformat()} 00:00:00"
    until = f"{(end_d + timedelta(days=1)).isoformat()} 00:00:00"
    fmt = "%H%x00%an%x00%ci%x00%s%x00"
    try:
        proc = subprocess.run(
            [
                "git",
                "-C",
                root,
                "log",
                f"--since={since}",
                f"--until={until}",
                f"--pretty=format:{fmt}",
                "--no-merges",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as e:
        return {"ok": False, "error": str(e), "commits": []}
    if proc.returncode != 0:
        return {"ok": False, "error": (proc.stderr or proc.stdout or "git log failed").strip(), "commits": []}
    commits: List[Dict[str, Any]] = []
    raw = (proc.stdout or "").split("\x00")
    i = 0
    while i + 4 <= len(raw):
        full_hash, author, ci, subject = raw[i], raw[i + 1], raw[i + 2], raw[i + 3]
        i += 4
        if not full_hash.strip():
            continue
        commits.append(
            {
                "hash": full_hash.strip(),
                "author": author.strip(),
                "date_iso": ci.strip(),
                "subject": subject.strip(),
            }
        )
    return {"ok": True, "count": len(commits), "commits": commits}


def _date_to_iso(d: date) -> str:
    return d.isoformat()


def _normalize_work_dates(start_raw: str, end_raw: str) -> Tuple[str, str]:
    """将起止日期规范为 YYYY-MM-DD；单侧缺省则与另一侧对齐；起止反了则交换。
    若截止日为「今天」且区间超过 180 天，视为模型误填起始年，将起始压到与截止同一天（「今天完成」类任务）。"""
    sd = _parse_date_str(str(start_raw or "").strip()) if str(start_raw or "").strip() else None
    ed = _parse_date_str(str(end_raw or "").strip()) if str(end_raw or "").strip() else None
    if sd is None and ed is not None:
        sd = ed
    if ed is None and sd is not None:
        ed = sd
    if sd is not None and ed is not None and sd > ed:
        sd, ed = ed, sd
    today = datetime.now().date()
    if sd is not None and ed is not None and ed == today and (ed - sd).days > 180:
        sd = ed
    ss = _date_to_iso(sd) if sd else ""
    es = _date_to_iso(ed) if ed else ""
    return ss, es


def _parse_date_str(raw: str) -> Optional[date]:
    s = str(raw or "").strip().lower()
    if not s:
        return None
    today = datetime.now().date()
    if s == "today":
        return today
    if s == "tomorrow":
        return today + timedelta(days=1)
    if s == "yesterday":
        return today - timedelta(days=1)
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def _task_date_range(task: Dict[str, Any]) -> Tuple[Optional[date], Optional[date]]:
    sd = _parse_date_str(str(task.get("start_date", "")))
    ed = _parse_date_str(str(task.get("end_date", "")))
    if sd is None and ed is None:
        due = _parse_date_str(str(task.get("due_date", "")))
        return due, due
    if sd is None:
        return ed, ed
    if ed is None:
        return sd, sd
    if ed < sd:
        return ed, sd
    return sd, ed


def _task_overlaps_day(task: Dict[str, Any], day: date) -> bool:
    sd, ed = _task_date_range(task)
    if sd is None and ed is None:
        return False
    start = sd or ed
    end = ed or sd
    if start is None or end is None:
        return False
    return start <= day <= end


def _task_overlaps_range(task: Dict[str, Any], start: date, end: date) -> bool:
    sd, ed = _task_date_range(task)
    if sd is None and ed is None:
        return False
    task_start = sd or ed
    task_end = ed or sd
    if task_start is None or task_end is None:
        return False
    return task_start <= end and task_end >= start


def _work_completed(t: Dict[str, Any]) -> bool:
    if t.get("kind") == "daily":
        tgt = max(1, int(t.get("weekly_target", 1) or 1))
        return int(t.get("weekly_done", 0) or 0) >= tgt
    if "is_completed" in t:
        return bool(t.get("is_completed"))
    return int(t.get("progress") or 0) >= 100


def _task_matches_day(task: Dict[str, Any], day: date, include_completed: bool) -> bool:
    if not include_completed and _work_completed(task):
        return False
    if str(task.get("kind")) == "daily":
        return True
    return _task_overlaps_day(task, day)


def _task_matches_range(task: Dict[str, Any], start: date, end: date, include_completed: bool) -> bool:
    if not include_completed and _work_completed(task):
        return False
    if str(task.get("kind")) == "daily":
        return True
    return _task_overlaps_range(task, start, end)


def mcp_task_tool_definitions() -> List[Dict[str, Any]]:
    """OpenAI Chat Completions `tools` 条目（与 MCP tools/list 的 inputSchema 语义对齐）。"""
    return [
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_create",
                "description": "在任务平台新建一条任务（普通/工作/日常）。标题必填。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string", "description": "任务标题"},
                        "content": {"type": "string", "description": "任务说明，可空"},
                        "kind": {
                            "type": "string",
                            "enum": ["normal", "company", "daily"],
                            "description": "normal=普通，company=工作，daily=日常（周频次）",
                        },
                        "project_name": {"type": "string"},
                        "category": {"type": "string"},
                        "urgency": {"type": "string", "description": "如：一般 / 紧急"},
                        "start_date": {
                            "type": "string",
                            "description": "YYYY-MM-DD，或 today / tomorrow / yesterday；「今天完成」请 start 与 end 同为 today",
                        },
                        "end_date": {
                            "type": "string",
                            "description": "YYYY-MM-DD 或 today 等；勿填无关的往年日期",
                        },
                        "progress": {"type": "integer", "description": "0-100，创建时可选，默认 0"},
                        "weekly_target": {
                            "type": "integer",
                            "description": "kind=daily 时每周目标次数，默认 3",
                        },
                    },
                    "required": ["title"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_set_progress",
                "description": "按任务 id 更新进度：普通/工作为 0-100（支持 set / increment）；日常任务可改 weekly_done 或按 increment 增加次数。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "task_id": {"type": "string", "description": "任务 id"},
                        "mode": {
                            "type": "string",
                            "enum": ["set", "increment"],
                            "description": "set=将 progress/weekly_done 设为给定值；increment=将 progress 或 weekly_done 增加给定数值",
                        },
                        "progress": {
                            "type": "integer",
                            "description": "普通/工作：目标进度或与 increment 联用作为增量；日常：可与 increment 联用作为本周次数增量",
                        },
                        "weekly_done": {"type": "integer", "description": "仅日常任务：直接设为本周完成次数（mode=set 或未写 mode 时）"},
                        "note": {"type": "string", "description": "进度说明，可空"},
                    },
                    "required": ["task_id"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_query_day",
                "description": "查询某一天覆盖到的任务。day 支持 today、tomorrow、yesterday 或 YYYY-MM-DD。日常任务在任意一天都会列出。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "day": {"type": "string", "description": "默认 today"},
                        "include_completed": {"type": "boolean", "description": "是否包含已完成", "default": False},
                    },
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_query_range",
                "description": "查询日期区间内与任务日期范围有交集的任务（起止含 today 等别名）。日常任务始终纳入。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "start": {"type": "string"},
                        "end": {"type": "string"},
                        "include_completed": {"type": "boolean", "default": False},
                    },
                    "required": ["start", "end"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_query_progress_logs",
                "description": "查询进度「提交记录」（progress_logs）：可按日期区间与任务类型筛选，含项目名、进度变化、备注。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "date": {
                            "type": "string",
                            "description": "单日 YYYY-MM-DD 或 today/yesterday；与 start_date/end_date 二选一",
                        },
                        "start_date": {"type": "string"},
                        "end_date": {"type": "string"},
                        "kind": {
                            "type": "string",
                            "enum": ["daily", "company", "normal"],
                            "description": "不传则返回全部类型",
                        },
                    },
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_query_progress_days",
                "description": "汇总最近若干自然日的工作进展：按 progress_logs 的 date 字段统计条数与进度变化量（普通/工作为百分比差之和；日常为次数差之和）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "days": {
                            "type": "array",
                            "items": {"type": "integer"},
                            "description": "相对今天的天数偏移，如 [1,2,3] 表示昨天、前天、大前天",
                        }
                    },
                    "required": ["days"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_list_overdue",
                "description": "列出未完成且已超过计划结束日的工作/普通任务，含当前进度与延期天数。",
                "parameters": {"type": "object", "properties": {}, "required": []},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_delete",
                "description": "删除任务：按 task_ids 或 title_keyword（唯一匹配时）。必须 confirm=true。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "task_ids": {"type": "array", "items": {"type": "string"}},
                        "title_keyword": {"type": "string"},
                        "confirm": {"type": "boolean", "description": "必须为 true 才执行删除"},
                    },
                    "required": ["confirm"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_increment_daily",
                "description": "按标题关键词定位日常任务，将本周完成次数 +increment（默认 1），自动处理周切换。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "title_keyword": {"type": "string"},
                        "increment": {"type": "integer", "default": 1},
                    },
                    "required": ["title_keyword"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_get_daily_report",
                "description": "读取已保存的日报（daily_reports）。可按日期与 kind 过滤。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "date": {"type": "string", "description": "YYYY-MM-DD 或 yesterday"},
                        "kind": {"type": "string", "enum": ["daily", "company", "normal"]},
                    },
                    "required": ["date"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_generate_daily_report",
                "description": "调用大模型生成日报并写入 daily_reports（与任务管理界面规则一致）。需配置 API Key。report_date 可空：与界面相同按 16:00 切今日/昨日。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string", "enum": ["daily", "company", "normal"]},
                        "report_date": {"type": "string", "description": "YYYY-MM-DD 或 yesterday，可空"},
                        "regenerate": {"type": "boolean", "description": "若该日该类型已有日报是否覆盖", "default": False},
                    },
                    "required": ["kind"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_ingest_day_list",
                "description": "收下今日清单。编号，或 (工)/（工作）/句尾「工作」，都算一条。只有新句子明确属于某一条已有任务才归成子任务；不确定就记成随手条并在结果里要求追问，不要猜，不要新建工作台账项目。没写工作标记的不是工作。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "description": "用户原文，保留编号和括号"},
                        "date": {"type": "string", "description": "YYYY-MM-DD，可空表示今天"},
                    },
                    "required": ["text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_list_today",
                "description": "列出今日任务板：含从之前延续下来的未完成任务、今天完成的，以及今天的随手记录。",
                "parameters": {
                    "type": "object",
                    "properties": {"date": {"type": "string", "description": "YYYY-MM-DD 或 today，可空"}},
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_log_work",
                "description": "记下用户随手说的已做工作。能对上任务就挂上并写进度说明，但不关闭任务。只有工作性质进入日报。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "work": {"type": "boolean", "description": "是否工作性质。不传则按关联任务自动判断"},
                        "task_id": {"type": "string"},
                        "date": {"type": "string"},
                    },
                    "required": ["text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_complete_match",
                "description": "用户明确说完成任务时，按原话关闭最接近的子任务或任务。工作性质写入日报素材。对不上不要新建。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "description": "用户原话"},
                        "date": {"type": "string"},
                    },
                    "required": ["text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_routine_list",
                "description": "列出已保存的作息方案。用户要沿用上一周的作息时，先列出方案名，再调用 mcp_tasks_routine_apply。",
                "parameters": {"type": "object", "properties": {}, "required": []},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_routine_get_day",
                "description": "读取某一天已经排好的作息时间轴。date 可以是 today、tomorrow 或 YYYY-MM-DD。",
                "parameters": {
                    "type": "object",
                    "properties": {"date": {"type": "string"}},
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_routine_save",
                "description": "把用户贴出的作息原文保存成方案。text 必须用用户原文，不要改时间。name 用住处或场景。若还要排进日历，同时传 start 和 days：这周用 days=week，再执行一个星期用 days=7。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "name": {"type": "string"},
                        "start": {"type": "string"},
                        "days": {"type": "string"},
                    },
                    "required": ["text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_routine_apply",
                "description": "把已保存的作息方案铺到连续几天，覆盖这些日期上的旧作息。scheme_id 或 name 二选一。这周：start=today，days=week。再执行一个星期：start=tomorrow，days=7。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "scheme_id": {"type": "string"},
                        "name": {"type": "string"},
                        "start": {"type": "string"},
                        "days": {"type": "string"},
                    },
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_query_git_commits",
                "description": "在项目根目录执行 git log，查询某日的代码提交记录（与任务 progress_logs 无关）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "date": {"type": "string", "description": "单日：YYYY-MM-DD 或 yesterday"},
                        "start_date": {"type": "string"},
                        "end_date": {"type": "string"},
                    },
                    "required": [],
                },
            },
        },
    ]


class TaskMcpRuntime:
    """优先走 HTTP（melina），失败则读写 backend/data/task_mgmt/tasks.json。"""

    def __init__(self, project_root: str) -> None:
        self._project_root = str(project_root or "").strip()
        self._storage = JsonStorage(project_root)
        self._client = TaskBackendClient()

    def _tasks_payload(self) -> Dict[str, Any]:
        data, _src = load_tasks_data(self._storage, self._client)
        return dict(data)

    def _persist(self, data: Dict[str, Any]) -> bool:
        save_tasks_data(self._storage, data, self._client)
        return True

    def create_task(self, args: Dict[str, Any]) -> Dict[str, Any]:
        title = str(args.get("title", "")).strip()
        if not title:
            return {"ok": False, "error": "title is required"}
        kind = str(args.get("kind", "normal") or "normal").strip()
        if kind not in ("daily", "company", "normal"):
            kind = "normal"
        raw_start = str(args.get("start_date", "") or "")
        raw_end = str(args.get("end_date", "") or "")
        norm_start, norm_end = ("", "")
        if kind != "daily":
            norm_start, norm_end = _normalize_work_dates(raw_start, raw_end)
        payload: Dict[str, Any] = {
            "title": title,
            "content": str(args.get("content", "") or ""),
            "kind": kind,
            "project_name": str(args.get("project_name", "") or ""),
            "category": str(args.get("category", "") or ""),
            "urgency": str(args.get("urgency", "一般") or "一般"),
            "start_date": norm_start if kind != "daily" else "",
            "end_date": norm_end if kind != "daily" else "",
            "progress": max(0, min(100, int(args.get("progress", 0) or 0))),
        }
        if kind == "daily":
            payload["weekly_target"] = max(1, int(args.get("weekly_target", 3) or 3))

        created = self._client.add_task(payload)
        if isinstance(created, dict) and created.get("ok") and isinstance(created.get("task"), dict):
            return created

        now = now_iso()
        if kind == "daily":
            task: Dict[str, Any] = {
                "id": _new_task_id(),
                "kind": "daily",
                "title": title,
                "content": str(args.get("content", "") or "")[:100],
                "weekly_target": max(1, int(args.get("weekly_target", 3) or 3)),
                "weekly_done": 0,
                "week_key": _week_key(),
                "created_at": now,
                "updated_at": now,
            }
        else:
            prog = max(0, min(100, int(args.get("progress", 0) or 0)))
            task = {
                "id": _new_task_id(),
                "kind": kind,
                "title": title,
                "content": str(args.get("content", "") or ""),
                "project_name": str(args.get("project_name", "") or ""),
                "category": str(args.get("category", "") or ""),
                "urgency": str(args.get("urgency", "一般") or "一般"),
                "start_date": norm_start,
                "end_date": norm_end,
                "progress": prog,
                "is_completed": prog >= 100,
                "created_at": now,
                "updated_at": now,
                "completed_at": now if prog >= 100 else None,
                "progress_history": [],
            }
        data = self._tasks_payload()
        tasks = data.get("tasks")
        if not isinstance(tasks, list):
            tasks = []
        tasks.append(task)
        data["tasks"] = tasks
        self._persist(data)
        return {"ok": True, "task": task, "total": len(tasks), "via": "local"}

    def set_progress(self, args: Dict[str, Any]) -> Dict[str, Any]:
        tid = str(args.get("task_id", "") or "").strip()
        if not tid:
            return {"ok": False, "error": "task_id is required"}
        note = str(args.get("note", "") or "")
        data = self._tasks_payload()
        tasks = data.get("tasks")
        if not isinstance(tasks, list):
            return {"ok": False, "error": "no tasks"}
        found: Optional[Dict[str, Any]] = None
        for t in tasks:
            if isinstance(t, dict) and str(t.get("id")) == tid:
                found = t
                break
        if found is None:
            return {"ok": False, "error": "task not found", "task_id": tid}

        kind = str(found.get("kind", "normal") or "normal")
        mode = str(args.get("mode", "set") or "set").strip().lower()
        if mode not in ("set", "increment"):
            mode = "set"
        log_from: int
        log_to: int
        if kind == "daily":
            _ensure_daily_week_task(found)
            old_done = int(found.get("weekly_done", 0) or 0)
            if mode == "increment":
                delta = int(args.get("progress", 0) or 0)
                new_done = max(0, old_done + delta)
            elif "weekly_done" in args and args.get("weekly_done") is not None:
                new_done = max(0, int(args.get("weekly_done") or 0))
            else:
                new_done = max(0, int(args.get("progress", old_done) or 0))
            log_from, log_to = old_done, new_done
            found["weekly_done"] = new_done
            found["updated_at"] = now_iso()
            hist = found.setdefault("progress_history", [])
            if isinstance(hist, list):
                hist.append({"from": old_done, "to": new_done, "note": note, "at": now_iso()})
        else:
            old_p = max(0, min(100, int(found.get("progress", 0) or 0)))
            if mode == "increment":
                delta = int(args.get("progress", 0) or 0)
                new_p = max(0, min(100, old_p + delta))
            else:
                new_p = max(0, min(100, int(args.get("progress", old_p) or 0)))
            log_from, log_to = old_p, new_p
            found["progress"] = new_p
            found["updated_at"] = now_iso()
            hist = found.setdefault("progress_history", [])
            if isinstance(hist, list):
                hist.append({"from": old_p, "to": new_p, "note": note, "at": now_iso()})
                if hist:
                    hist[-1]["completed"] = new_p >= 100
            if new_p >= 100:
                found["is_completed"] = True
                found["completed_at"] = now_iso()
            else:
                found["is_completed"] = False
                found["completed_at"] = None

        logs = data.setdefault("progress_logs", [])
        if isinstance(logs, list):
            logs.append(
                {
                    "id": f"pl_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
                    "task_id": tid,
                    "kind": kind,
                    "task_title": found.get("title", ""),
                    "project_name": (str(found.get("project_name", "") or found.get("category", "")).strip() or "未归档项目"),
                    "from": log_from,
                    "to": log_to,
                    "note": note,
                    "at": now_iso(),
                    "date": datetime.now().strftime("%Y-%m-%d"),
                }
            )

        used_remote = self._client.load_tasks() is not None
        self._persist(data)
        return {"ok": True, "task": found, "storage": "remote" if used_remote else "local"}

    def query_day(self, args: Dict[str, Any]) -> Dict[str, Any]:
        day_raw = str(args.get("day", "today") or "today")
        include_completed = bool(args.get("include_completed", False))
        r = self._client.list_tasks_by_day(day_raw, include_completed)
        if r is not None and isinstance(r.get("tasks"), list):
            return r
        target = _parse_date_str(day_raw)
        if target is None:
            return {"ok": False, "error": "invalid day, use today/tomorrow/yesterday/YYYY-MM-DD"}
        data = self._tasks_payload()
        items = data.get("tasks")
        if not isinstance(items, list):
            items = []
        out = [t for t in items if isinstance(t, dict) and _task_matches_day(t, target, include_completed)]
        return {"day": target.isoformat(), "count": len(out), "tasks": out, "via": "local"}

    def query_range(self, args: Dict[str, Any]) -> Dict[str, Any]:
        start_raw = str(args.get("start", "") or "")
        end_raw = str(args.get("end", "") or "")
        include_completed = bool(args.get("include_completed", False))
        r = self._client.list_tasks_by_range(start_raw, end_raw, include_completed)
        if r is not None and isinstance(r.get("tasks"), list):
            return r
        sd = _parse_date_str(start_raw)
        ed = _parse_date_str(end_raw)
        if sd is None or ed is None:
            return {"ok": False, "error": "invalid start/end, use today/tomorrow/yesterday/YYYY-MM-DD"}
        if ed < sd:
            sd, ed = ed, sd
        data = self._tasks_payload()
        items = data.get("tasks")
        if not isinstance(items, list):
            items = []
        out = [t for t in items if isinstance(t, dict) and _task_matches_range(t, sd, ed, include_completed)]
        return {"start": sd.isoformat(), "end": ed.isoformat(), "count": len(out), "tasks": out, "via": "local"}

    def query_progress_logs(self, args: Dict[str, Any]) -> Dict[str, Any]:
        data = self._tasks_payload()
        logs = data.get("progress_logs")
        if not isinstance(logs, list):
            logs = []
        day_raw = str(args.get("date", "") or "").strip()
        start_raw = str(args.get("start_date", "") or "").strip()
        end_raw = str(args.get("end_date", "") or "").strip()
        kind_filter = str(args.get("kind", "") or "").strip()
        if day_raw:
            d0 = _parse_date_str(day_raw)
            if d0 is None:
                return {"ok": False, "error": "invalid date"}
            start_d = end_d = d0
        else:
            start_d = _parse_date_str(start_raw)
            end_d = _parse_date_str(end_raw)
            if start_d is None or end_d is None:
                return {"ok": False, "error": "need date=... or start_date+end_date"}
            if end_d < start_d:
                start_d, end_d = end_d, start_d
        out: List[Dict[str, Any]] = []
        cur = start_d
        allowed_days = set()
        while cur <= end_d:
            allowed_days.add(cur.isoformat())
            cur = cur + timedelta(days=1)
        for item in logs:
            if not isinstance(item, dict):
                continue
            if str(item.get("date", "")) not in allowed_days:
                continue
            if kind_filter and str(item.get("kind", "")) != kind_filter:
                continue
            out.append(dict(item))
        out.sort(key=lambda x: str(x.get("at", "")), reverse=True)
        return {
            "ok": True,
            "start": start_d.isoformat(),
            "end": end_d.isoformat(),
            "count": len(out),
            "logs": out,
        }

    def query_progress_days(self, args: Dict[str, Any]) -> Dict[str, Any]:
        raw_days = args.get("days")
        if not isinstance(raw_days, list) or not raw_days:
            return {"ok": False, "error": "days must be a non-empty array"}
        try:
            offsets = sorted({int(x) for x in raw_days if int(x) > 0})
        except (TypeError, ValueError):
            return {"ok": False, "error": "days must be integers"}
        if not offsets:
            return {"ok": False, "error": "days must contain positive integers"}
        today = datetime.now().date()
        data = self._tasks_payload()
        logs = data.get("progress_logs")
        if not isinstance(logs, list):
            logs = []
        days_out: List[Dict[str, Any]] = []
        for off in offsets:
            d = today - timedelta(days=off)
            key = d.isoformat()
            day_logs = [x for x in logs if isinstance(x, dict) and str(x.get("date", "")) == key]
            delta_sum = 0
            for x in day_logs:
                k = str(x.get("kind", "") or "")
                fr = int(x.get("from", 0) or 0)
                to = int(x.get("to", 0) or 0)
                if k in ("company", "normal"):
                    delta_sum += to - fr
                elif k == "daily":
                    delta_sum += to - fr
            days_out.append(
                {
                    "day_offset": off,
                    "date": key,
                    "log_count": len(day_logs),
                    "progress_delta_sum": delta_sum,
                    "logs": day_logs,
                }
            )
        return {"ok": True, "days": days_out}

    def list_overdue(self, _args: Dict[str, Any]) -> Dict[str, Any]:
        today = datetime.now().date()
        data = self._tasks_payload()
        items = data.get("tasks")
        if not isinstance(items, list):
            items = []
        overdue: List[Dict[str, Any]] = []
        for t in items:
            if not isinstance(t, dict):
                continue
            if str(t.get("kind")) not in ("normal", "company"):
                continue
            if _work_completed(t):
                continue
            sd, ed = _task_date_range(t)
            if ed is None:
                continue
            if ed >= today:
                continue
            prog = int(t.get("progress", 0) or 0)
            days_late = (today - ed).days
            overdue.append(
                {
                    "task_id": t.get("id", ""),
                    "title": t.get("title", ""),
                    "kind": t.get("kind", ""),
                    "project_name": t.get("project_name", "") or t.get("category", ""),
                    "progress": prog,
                    "end_date": ed.isoformat(),
                    "days_overdue": days_late,
                }
            )
        overdue.sort(key=lambda x: (-int(x.get("days_overdue", 0)), str(x.get("title", ""))))
        return {"ok": True, "count": len(overdue), "tasks": overdue}

    def delete_tasks(self, args: Dict[str, Any]) -> Dict[str, Any]:
        if args.get("confirm") is not True:
            return {"ok": False, "error": "confirm must be true"}
        ids_in: List[str] = []
        raw_ids = args.get("task_ids")
        if isinstance(raw_ids, list):
            ids_in = [str(x).strip() for x in raw_ids if str(x).strip()]
        kw = str(args.get("title_keyword", "") or "").strip()
        data = self._tasks_payload()
        tasks = data.get("tasks")
        if not isinstance(tasks, list):
            return {"ok": False, "error": "no tasks"}
        if not ids_in and kw:
            hits = [t for t in tasks if isinstance(t, dict) and kw.lower() in str(t.get("title", "")).lower()]
            if len(hits) != 1:
                return {
                    "ok": False,
                    "error": "title_keyword must match exactly one task",
                    "match_count": len(hits),
                    "titles": [str(t.get("title", "")) for t in hits[:20]],
                }
            ids_in = [str(hits[0].get("id", ""))]
        if not ids_in:
            return {"ok": False, "error": "task_ids or resolvable title_keyword required"}
        id_set = set(ids_in)
        before = len(tasks)
        tasks[:] = [t for t in tasks if isinstance(t, dict) and str(t.get("id", "")) not in id_set]
        removed = before - len(tasks)
        data["tasks"] = tasks
        self._persist(data)
        return {"ok": True, "removed": removed, "task_ids": ids_in}

    def increment_daily(self, args: Dict[str, Any]) -> Dict[str, Any]:
        kw = str(args.get("title_keyword", "") or "").strip()
        if not kw:
            return {"ok": False, "error": "title_keyword is required"}
        inc = int(args.get("increment", 1) or 1)
        data = self._tasks_payload()
        tasks = data.get("tasks")
        if not isinstance(tasks, list):
            return {"ok": False, "error": "no tasks"}
        hits = [
            t
            for t in tasks
            if isinstance(t, dict) and str(t.get("kind")) == "daily" and kw.lower() in str(t.get("title", "")).lower()
        ]
        if len(hits) != 1:
            return {
                "ok": False,
                "error": "must match exactly one daily task",
                "match_count": len(hits),
                "titles": [str(t.get("title", "")) for t in hits[:20]],
            }
        tid = str(hits[0].get("id", ""))
        return self.set_progress(
            {"task_id": tid, "mode": "increment", "progress": max(1, inc), "note": f"日常完成 +{max(1, inc)}（MCP）"}
        )

    def get_daily_report(self, args: Dict[str, Any]) -> Dict[str, Any]:
        day_raw = str(args.get("date", "") or "").strip()
        kind_f = str(args.get("kind", "") or "").strip()
        d0 = _parse_date_str(day_raw)
        if d0 is None:
            return {"ok": False, "error": "invalid date"}
        key = d0.isoformat()
        data = self._tasks_payload()
        rpts = data.get("daily_reports")
        if not isinstance(rpts, list):
            rpts = []
        out = [
            dict(x)
            for x in rpts
            if isinstance(x, dict) and str(x.get("date", "")) == key and (not kind_f or str(x.get("kind", "")) == kind_f)
        ]
        return {"ok": True, "date": key, "count": len(out), "reports": out}

    def generate_daily_report(self, args: Dict[str, Any]) -> Dict[str, Any]:
        kind = str(args.get("kind", "") or "").strip()
        if kind not in ("daily", "company", "normal"):
            return {"ok": False, "error": "kind must be daily|company|normal"}
        rd_raw = str(args.get("report_date", "") or "").strip()
        if rd_raw:
            rday = _parse_date_str(rd_raw)
            if rday is None:
                return {"ok": False, "error": "invalid report_date"}
            report_key = rday.isoformat()
        else:
            report_key = default_report_date_key()
        regenerate = bool(args.get("regenerate", False))
        data = self._tasks_payload()
        rpts = data.get("daily_reports")
        if not isinstance(rpts, list):
            rpts = []
        existed = any(
            isinstance(x, dict) and x.get("kind") == kind and str(x.get("date", "")) == report_key for x in rpts
        )
        if existed and not regenerate:
            return {
                "ok": False,
                "error": "report already exists for this kind/date; pass regenerate=true to overwrite",
                "date": report_key,
                "kind": kind,
            }
        tasks = data.get("tasks")
        if not isinstance(tasks, list):
            tasks = []
        logs = data.get("progress_logs")
        if not isinstance(logs, list):
            logs = []
        sources = collect_report_sources(tasks, logs, kind, report_key)
        if not sources:
            return {
                "ok": False,
                "error": f"no progress submissions for {kind_label(kind)} on {report_key}",
                "date": report_key,
                "kind": kind,
            }
        if existed and regenerate:
            rpts = [
                x
                for x in rpts
                if not (isinstance(x, dict) and x.get("kind") == kind and str(x.get("date", "")) == report_key)
            ]
        prompt = build_daily_report_prompt(kind, sources, report_key)
        cfg = self._storage.load_config()
        models = self._storage.load_models()
        if not isinstance(models, list):
            models = []
        model_id = str(cfg.get("current_model_id", "") or "")
        candidates: List[Dict[str, Any]] = []
        cur = next((m for m in models if isinstance(m, dict) and str(m.get("id", "")) == model_id), None)
        if isinstance(cur, dict):
            candidates.append(cur)
        butler = next((m for m in models if isinstance(m, dict) and str(m.get("id", "")) == BUILTIN_BUTLER_MODEL_ID), None)
        if isinstance(butler, dict) and butler not in candidates:
            candidates.append(butler)
        for m in models:
            if isinstance(m, dict) and m not in candidates:
                candidates.append(m)
        model_info: Dict[str, Any] = {}
        for m in candidates:
            if str(m.get("api_key", "") or "").strip():
                model_info = m
                break
        api_key = str(model_info.get("api_key", "") or "").strip()
        if not api_key:
            return {"ok": False, "error": "no API key in models config"}
        model_name = str(model_info.get("model_name", "qwen-plus") or "qwen-plus")
        base_url = str(model_info.get("base_url", "https://dashscope.aliyuncs.com/compatible-mode/v1") or "").strip()
        cap = int(cfg.get("llm_output_token_limit", 2000) or 2000)
        cap = max(256, min(8000, cap))
        temp = float(cfg.get("temperature", 0.35) or 0.35)
        roles = self._storage.load_roles()
        if not isinstance(roles, list):
            roles = []
        report_role = next(
            (r for r in roles if isinstance(r, dict) and str(r.get("id", "")) == BUILTIN_DAILY_REPORT_ROLE_ID),
            None,
        )
        if report_role is None:
            report_role = {
                "id": BUILTIN_DAILY_REPORT_ROLE_ID,
                "name": "日报生成助手（系统）",
                "description": "你是日报生成专用角色。仅基于进度记录生成中文日报，禁止编造。",
            }
            roles.append(report_role)
            self._storage.save_roles(roles)
        system_prompt = str(report_role.get("description", "") or "你是严谨的中文项目日报助手。")
        try:
            client = LlmClient(api_key=api_key, base_url=base_url, model=model_name, temperature=temp)
            resp = client.chat(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                ],
                tools=None,
                max_tokens=cap,
            )
            content = (resp.choices[0].message.content or "").strip()
            usage = normalize_usage(getattr(resp, "usage", None))
        except Exception as e:
            return {"ok": False, "error": str(e)}
        if not content:
            return {"ok": False, "error": "model returned empty content"}
        report = {
            "id": f"report_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
            "kind": kind,
            "date": report_key,
            "generated_at": now_iso(),
            "content": content,
            "usage": usage,
            "source_count": len(sources),
            "model": model_name,
        }
        rpts.append(report)
        data["daily_reports"] = rpts
        gen_logs = data.setdefault("report_generation_logs", [])
        if not isinstance(gen_logs, list):
            data["report_generation_logs"] = []
            gen_logs = data["report_generation_logs"]
        gen_logs.append(
            {
                "id": report["id"],
                "kind": kind,
                "date": report_key,
                "generated_at": report["generated_at"],
                "model": model_name,
                "usage": usage,
            }
        )
        self._storage.append_log(
            {
                "event": "llm_usage",
                "scene": "任务MCP-生成日报",
                "model": model_name,
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "usage": usage,
            }
        )
        self._persist(data)
        return {"ok": True, "report": report}

    def query_git_commits(self, args: Dict[str, Any]) -> Dict[str, Any]:
        day_raw = str(args.get("date", "") or "").strip()
        start_raw = str(args.get("start_date", "") or "").strip()
        end_raw = str(args.get("end_date", "") or "").strip()
        if not day_raw and not start_raw and not end_raw:
            return {"ok": False, "error": "provide date=... or start_date and end_date"}
        if day_raw:
            d0 = _parse_date_str(day_raw)
            if d0 is None:
                return {"ok": False, "error": "invalid date"}
            start_d = end_d = d0
        else:
            start_d = _parse_date_str(start_raw)
            end_d = _parse_date_str(end_raw)
            if start_d is None or end_d is None:
                return {"ok": False, "error": "need date or start_date+end_date"}
            if end_d < start_d:
                start_d, end_d = end_d, start_d
        payload = _git_commits_for_range(self._project_root, start_d, end_d)
        payload.setdefault("start", start_d.isoformat())
        payload.setdefault("end", end_d.isoformat())
        return payload

    def _day_board(self):
        from app.apps.tasks.day_board_bridge import day_board

        return day_board()

    def ingest_day_list(self, args: Dict[str, Any]) -> Dict[str, Any]:
        data = self._tasks_payload()
        result = self._day_board().ingest_day_list(data, str(args.get("text") or ""), args.get("date"))
        if result.get("changed"):
            self._persist(data)
        return result

    def list_today_board(self, args: Dict[str, Any]) -> Dict[str, Any]:
        data = self._tasks_payload()
        board = self._day_board().list_today(data, args.get("date"))
        board["ok"] = True
        return board

    def log_work_note(self, args: Dict[str, Any]) -> Dict[str, Any]:
        data = self._tasks_payload()
        work = args.get("work")
        result = self._day_board().log_work(
            data,
            str(args.get("text") or ""),
            args.get("date"),
            work=None if work is None else bool(work),
            task_id=str(args.get("task_id") or ""),
        )
        if result.get("changed"):
            self._persist(data)
        return result

    def _routine(self):
        from app.common.shared_modules import load as load_shared

        return load_shared("day_routine")

    def list_routines(self, _args: Dict[str, Any]) -> Dict[str, Any]:
        return {"ok": True, "schemes": self._routine().list_schemes(self._tasks_payload())}

    def routine_day(self, args: Dict[str, Any]) -> Dict[str, Any]:
        return self._routine().day_plan(self._tasks_payload(), args.get("date"))

    def save_routine(self, args: Dict[str, Any]) -> Dict[str, Any]:
        data = self._tasks_payload()
        routine = self._routine()
        result = routine.save_scheme(data, str(args.get("text") or ""), str(args.get("name") or ""))
        days = str(args.get("days") or "").strip()
        if result.get("ok") and days not in ("", "0"):
            result = routine.apply_scheme(
                data,
                scheme_id=str(result.get("scheme_id") or ""),
                start=args.get("start") or "today",
                days=days,
            )
        if result.get("changed"):
            self._persist(data)
        return result

    def apply_routine(self, args: Dict[str, Any]) -> Dict[str, Any]:
        data = self._tasks_payload()
        result = self._routine().apply_scheme(
            data,
            scheme_id=str(args.get("scheme_id") or ""),
            name=str(args.get("name") or ""),
            start=args.get("start") or "today",
            days=args.get("days") or 7,
        )
        if result.get("changed"):
            self._persist(data)
        return result

    def complete_from_text(self, args: Dict[str, Any]) -> Dict[str, Any]:
        data = self._tasks_payload()
        result = self._day_board().complete_match(data, str(args.get("text") or ""), args.get("date"))
        if result.get("changed"):
            self._persist(data)
        return result


def execute_mcp_task_tool(name: str, arguments: Dict[str, Any], runtime: Optional[TaskMcpRuntime]) -> Optional[str]:
    if runtime is None:
        return None
    if name == "mcp_tasks_create":
        payload = runtime.create_task(arguments or {})
    elif name == "mcp_tasks_set_progress":
        payload = runtime.set_progress(arguments or {})
    elif name == "mcp_tasks_query_day":
        payload = runtime.query_day(arguments or {})
    elif name == "mcp_tasks_query_range":
        payload = runtime.query_range(arguments or {})
    elif name == "mcp_tasks_query_progress_logs":
        payload = runtime.query_progress_logs(arguments or {})
    elif name == "mcp_tasks_query_progress_days":
        payload = runtime.query_progress_days(arguments or {})
    elif name == "mcp_tasks_list_overdue":
        payload = runtime.list_overdue(arguments or {})
    elif name == "mcp_tasks_delete":
        payload = runtime.delete_tasks(arguments or {})
    elif name == "mcp_tasks_increment_daily":
        payload = runtime.increment_daily(arguments or {})
    elif name == "mcp_tasks_get_daily_report":
        payload = runtime.get_daily_report(arguments or {})
    elif name == "mcp_tasks_generate_daily_report":
        payload = runtime.generate_daily_report(arguments or {})
    elif name == "mcp_tasks_query_git_commits":
        payload = runtime.query_git_commits(arguments or {})
    elif name == "mcp_tasks_ingest_day_list":
        payload = runtime.ingest_day_list(arguments or {})
    elif name == "mcp_tasks_list_today":
        payload = runtime.list_today_board(arguments or {})
    elif name == "mcp_tasks_log_work":
        payload = runtime.log_work_note(arguments or {})
    elif name == "mcp_tasks_complete_match":
        payload = runtime.complete_from_text(arguments or {})
    elif name == "mcp_tasks_routine_list":
        payload = runtime.list_routines(arguments or {})
    elif name == "mcp_tasks_routine_get_day":
        payload = runtime.routine_day(arguments or {})
    elif name == "mcp_tasks_routine_save":
        payload = runtime.save_routine(arguments or {})
    elif name == "mcp_tasks_routine_apply":
        payload = runtime.apply_routine(arguments or {})
    else:
        return None
    try:
        return json.dumps(payload, ensure_ascii=False)
    except TypeError:
        return json.dumps({"ok": False, "error": "serialization failed"}, ensure_ascii=False)
