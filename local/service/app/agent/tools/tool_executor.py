"""Tool Executor：标准注册 + 重试 + refresh_apps。"""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Set

from app.agent import shared_modules
from app.agent.tools.notebook_ops import execute_notebook_tool, parse_notebook_action, roots_from_context
from app.agent.tools.tool_registry import ToolRegistry
from app.ppt_studio.designer import PptDesignerAgent
from app.ppt_studio.service import PptStudioService
from app.repositories.json_repo import JsonRepository
from app.repositories.tasks_repo import TasksRepository


def _resolve_day(raw: str) -> str:
    s = str(raw or "").strip().lower()
    today = date.today()
    if s in ("today", "今天", ""):
        return today.isoformat()
    if s in ("yesterday", "昨天"):
        return (today - timedelta(days=1)).isoformat()
    if s in ("tomorrow", "明天"):
        return (today + timedelta(days=1)).isoformat()
    return str(raw)[:10]


def _walk_kb(nodes: List[Any], path: List[str]) -> List[tuple[List[str], Dict[str, Any]]]:
    out: List[tuple[List[str], Dict[str, Any]]] = []
    for n in nodes:
        if not isinstance(n, dict):
            continue
        title = str(n.get("title", "") or "")
        here = path + [title]
        out.append((here, n))
        ch = n.get("children")
        if isinstance(ch, list):
            out.extend(_walk_kb(ch, here))
    return out


class ToolExecutor:
    def __init__(
        self,
        tasks_repo: TasksRepository,
        knowledge_repo: JsonRepository,
        loaded_skills: Optional[Set[str]] = None,
        skill_loader=None,
        registry: Optional[ToolRegistry] = None,
        document_context: Optional[Dict[str, Any]] = None,
        notebook_repo: Optional[JsonRepository] = None,
        personal_repo: Optional[JsonRepository] = None,
        user_message: str = "",
    ) -> None:
        self._tasks_repo = tasks_repo
        self._personal_repo = personal_repo
        self._user_message = str(user_message or "")
        self._knowledge_repo = knowledge_repo
        self._loaded_skills = loaded_skills if loaded_skills is not None else set()
        self._skill_loader = skill_loader
        self._registry = registry or ToolRegistry()
        self._document_context = dict(document_context or {})
        self._notebook_repo = notebook_repo
        self._notebook_dirty = False
        self._notebook_roots: List[Dict[str, Any]] = []
        self._ppt_service = PptStudioService()
        self._ppt_designer = PptDesignerAgent()

    def execute(self, name: str, arguments: Dict[str, Any]) -> tuple[str, List[str]]:
        blocked = shared_modules.load("tool_policy").guard(
            name, arguments, self._user_message, self._registry.risk_of(name)
        )
        if blocked is not None:
            return json.dumps(blocked, ensure_ascii=False), []
        max_attempts = self._registry.max_attempts(name)
        last_result = ""
        refresh: List[str] = list(self._registry.refresh_apps_for(name))
        for attempt in range(max_attempts):
            last_result = self._execute_once(name, arguments)
            if not last_result.startswith("工具返回：未知工具"):
                break
            if attempt + 1 < max_attempts:
                continue
        return last_result, refresh

    def _execute_once(self, name: str, arguments: Dict[str, Any]) -> str:
        if name == "get_time_info":
            tz = str(arguments.get("timezone", "Asia/Shanghai"))
            return f"工具返回：当前请求时区为 {tz}。"
        if name == "load_skill":
            sid = str(arguments.get("skill_id", "") or "").strip()
            if not sid:
                return "工具返回：skill_id 不能为空。"
            if self._skill_loader is None:
                return "工具返回：Skill 加载器未配置。"
            sk = self._skill_loader.get(sid)
            if sk is None:
                return f"工具返回：未找到 Skill「{sid}」。"
            self._loaded_skills.add(sid)
            return f"工具返回：已加载 Skill「{sk.name}」。\n\n{sk.body}"
        if name == "mcp_tasks_query_day":
            return self._tasks_query_day(arguments)
        if name == "mcp_tasks_query_progress_logs":
            return self._tasks_query_progress_logs(arguments)
        if name == "mcp_tasks_create":
            return self._tasks_create(arguments)
        if name == "mcp_tasks_set_progress":
            return self._tasks_set_progress(arguments)
        if name == "mcp_tasks_get_daily_report":
            return self._tasks_get_daily_report(arguments)
        if name == "mcp_tasks_ingest_day_list":
            return self._tasks_day_board("ingest_day_list", arguments)
        if name == "mcp_tasks_list_today":
            return self._tasks_day_board("list_today", arguments)
        if name == "mcp_tasks_log_work":
            return self._tasks_day_board("log_work", arguments)
        if name == "mcp_tasks_complete_match":
            return self._tasks_day_board("complete_match", arguments)
        if name.startswith("mcp_tasks_routine_"):
            return self._tasks_routine(name, arguments)
        if name.startswith("mcp_personal_"):
            return self._personal_tool(name, arguments)
        if name == "mcp_kb_search":
            return self._kb_search(arguments)
        if name.startswith("mcp_notebook"):
            return self._notebook_tool(name, arguments)
        if name == "mcp_ppt_get_project":
            return self._ppt_get_project(arguments)
        if name == "mcp_ppt_plan_from_text":
            return self._ppt_plan_from_text(arguments)
        if name == "mcp_observatory_summary":
            from app.observatory.summary import build_recent_summary

            payload = build_recent_summary()
            return "工具返回：\n" + str(payload.get("text") or "")
        if name.startswith("mcp_websearch_"):
            from app.agent.tools.platform_search import run_web_search

            return run_web_search(name, arguments)
        if name.startswith("code_camp_"):
            return self._code_camp_tool(name, arguments)
        if name.startswith("english_word_groups_"):
            from app.agent.tools.english_word_links import execute_english_word_link_tool

            return execute_english_word_link_tool(name, arguments)
        return f"工具返回：未知工具「{name}」。"

    def _tasks_payload(self) -> Dict[str, Any]:
        return dict(self._tasks_repo.load())

    def _save_tasks(self, data: Dict[str, Any]) -> None:
        self._tasks_repo.save(data)

    def _tasks_query_day(self, args: Dict[str, Any]) -> str:
        day = _resolve_day(str(args.get("date", "today")))
        kind = str(args.get("kind", "") or "").strip()
        data = self._tasks_payload()
        tasks = [t for t in (data.get("tasks") or []) if isinstance(t, dict)]
        out = []
        for t in tasks:
            if kind and str(t.get("kind", "")) != kind:
                continue
            sd = str(t.get("start_date", "") or "")
            ed = str(t.get("end_date", "") or "")
            if str(t.get("kind")) == "daily" or (sd <= day <= ed) or day in str(t.get("updated_at", "")):
                out.append(t)
        return json.dumps({"ok": True, "date": day, "tasks": out}, ensure_ascii=False)

    def _tasks_query_progress_logs(self, args: Dict[str, Any]) -> str:
        day = _resolve_day(str(args.get("date", "today")))
        kind = str(args.get("kind", "") or "").strip()
        data = self._tasks_payload()
        logs = [x for x in (data.get("progress_logs") or []) if isinstance(x, dict)]
        out = []
        for item in logs:
            at = str(item.get("at", "") or "")
            item_day = str(item.get("date", "") or "")[:10] or at[:10]
            if item_day != day:
                continue
            if kind and str(item.get("kind", "")) != kind:
                continue
            out.append(item)
        return json.dumps({"ok": True, "date": day, "logs": out}, ensure_ascii=False)

    def _tasks_create(self, args: Dict[str, Any]) -> str:
        title = str(args.get("title", "") or "").strip()
        if not title:
            return json.dumps({"ok": False, "error": "title required"}, ensure_ascii=False)
        data = self._tasks_payload()
        tasks = data.setdefault("tasks", [])
        tid = f"task_{uuid.uuid4().hex[:12]}"
        now = datetime.now().isoformat(timespec="seconds")
        kind = str(args.get("kind", "normal") or "normal")
        task = {
            "id": tid,
            "title": title,
            "content": str(args.get("content", "") or ""),
            "kind": kind,
            "created_at": now,
            "updated_at": now,
        }
        if kind != "daily":
            task["project_name"] = str(args.get("project_name", "") or "")
            task["progress"] = 0
        tasks.append(task)
        self._save_tasks(data)
        return json.dumps({"ok": True, "task_id": tid, "title": title}, ensure_ascii=False)

    def _tasks_set_progress(self, args: Dict[str, Any]) -> str:
        tid = str(args.get("task_id", "") or "").strip()
        progress = max(0, min(100, int(args.get("progress", 0) or 0)))
        note = str(args.get("note", "") or "")
        data = self._tasks_payload()
        tasks = data.get("tasks") or []
        task = next((t for t in tasks if isinstance(t, dict) and str(t.get("id")) == tid), None)
        if not task:
            return json.dumps({"ok": False, "error": "task not found"}, ensure_ascii=False)
        old = int(task.get("progress", 0) or 0)
        task["progress"] = progress
        task["updated_at"] = datetime.now().isoformat(timespec="seconds")
        logs = data.setdefault("progress_logs", [])
        logs.append(
            {
                "id": f"pl_{uuid.uuid4().hex[:10]}",
                "task_id": tid,
                "kind": str(task.get("kind", "normal")),
                "task_title": str(task.get("title", "")),
                "project_name": str(task.get("project_name", "") or ""),
                "from": old,
                "to": progress,
                "note": note,
                "at": datetime.now().isoformat(timespec="seconds"),
                "date": date.today().isoformat(),
            }
        )
        self._save_tasks(data)
        return json.dumps({"ok": True, "task_id": tid, "from": old, "to": progress}, ensure_ascii=False)

    def _day_board_module(self):
        return shared_modules.load("day_board")

    def _personal_tool(self, name: str, args: Dict[str, Any]) -> str:
        store = shared_modules.load("personal_store")
        if self._personal_repo is None:
            return json.dumps({"ok": False, "error": "个人系统未配置"}, ensure_ascii=False)
        data = store.normalize(self._personal_repo.load())

        def create_task(fields: Dict[str, Any]) -> Optional[str]:
            payload = json.loads(self._tasks_create(fields))
            return payload.get("task_id") if payload.get("ok") else None

        result, changed = store.execute_tool(data, name, args, create_task=create_task)
        if changed:
            self._personal_repo.save(data)
        return store.dumps(result)

    def _tasks_day_board(self, action: str, args: Dict[str, Any]) -> str:
        board = self._day_board_module()
        data = self._tasks_payload()
        day = args.get("date")
        if action == "ingest_day_list":
            result = board.ingest_day_list(data, str(args.get("text") or ""), day)
        elif action == "list_today":
            result = board.list_today(data, day)
            result["ok"] = True
        elif action == "log_work":
            work = args.get("work")
            result = board.log_work(
                data,
                str(args.get("text") or ""),
                day,
                work=None if work is None else bool(work),
                task_id=str(args.get("task_id") or ""),
            )
        elif action == "complete_match":
            result = board.complete_match(data, str(args.get("text") or ""), day)
        else:
            return json.dumps({"ok": False, "error": "unknown day board action"}, ensure_ascii=False)
        if result.get("changed"):
            self._save_tasks(data)
        return json.dumps(result, ensure_ascii=False)

    def _tasks_routine(self, name: str, args: Dict[str, Any]) -> str:
        routine = shared_modules.load("day_routine")
        data = self._tasks_payload()
        if name == "mcp_tasks_routine_list":
            return json.dumps({"ok": True, "schemes": routine.list_schemes(data)}, ensure_ascii=False)
        if name == "mcp_tasks_routine_get_day":
            return json.dumps(routine.day_plan(data, args.get("date")), ensure_ascii=False)
        if name == "mcp_tasks_routine_save":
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
                self._save_tasks(data)
            return json.dumps(result, ensure_ascii=False)
        if name == "mcp_tasks_routine_apply":
            result = routine.apply_scheme(
                data,
                scheme_id=str(args.get("scheme_id") or ""),
                name=str(args.get("name") or ""),
                start=args.get("start") or "today",
                days=args.get("days") or 7,
            )
            if result.get("changed"):
                self._save_tasks(data)
            return json.dumps(result, ensure_ascii=False)
        return json.dumps({"ok": False, "error": "unknown routine tool"}, ensure_ascii=False)

    def _tasks_get_daily_report(self, args: Dict[str, Any]) -> str:
        day = _resolve_day(str(args.get("date", "today")))
        kind = str(args.get("kind", "") or "").strip()
        data = self._tasks_payload()
        reports = [x for x in (data.get("daily_reports") or []) if isinstance(x, dict)]
        out = [r for r in reports if str(r.get("date", "")) == day and (not kind or str(r.get("kind", "")) == kind)]
        return json.dumps({"ok": True, "date": day, "reports": out}, ensure_ascii=False)

    def _kb_search(self, args: Dict[str, Any]) -> str:
        q = str(args.get("query", "") or "").strip().lower()
        limit = max(1, min(20, int(args.get("limit", 8) or 8)))
        if not q:
            return json.dumps({"ok": False, "error": "query required"}, ensure_ascii=False)
        tree = self._knowledge_repo.load()
        roots = tree.get("roots") if isinstance(tree, dict) else []
        if not isinstance(roots, list):
            roots = []
        hits = []
        for path, node in _walk_kb(roots, []):
            if str(node.get("type", "")) != "article":
                continue
            title = str(node.get("title", "") or "")
            body = str(node.get("content", "") or "")
            if q in title.lower() or q in body.lower():
                hits.append({"path": " / ".join(path), "id": node.get("id"), "title": title, "preview": body[:200]})
            if len(hits) >= limit:
                break
        return json.dumps({"ok": True, "query": q, "hits": hits}, ensure_ascii=False)

    def _ensure_notebook_roots(self) -> List[Dict[str, Any]]:
        if self._notebook_roots:
            return self._notebook_roots
        fallback: List[Dict[str, Any]] = []
        if self._notebook_repo is not None:
            tree = self._notebook_repo.load()
            if isinstance(tree, dict):
                roots = tree.get("roots")
                if isinstance(roots, list):
                    fallback = roots
        self._notebook_roots = roots_from_context(self._document_context, fallback)
        return self._notebook_roots

    def flush_notebook(self) -> None:
        if not self._notebook_dirty or self._notebook_repo is None:
            return
        data = self._notebook_repo.load()
        if not isinstance(data, dict):
            data = {}
        data["roots"] = self._notebook_roots
        self._notebook_repo.save(data)
        self._notebook_dirty = False

    def _notebook_tool(self, name: str, args: Dict[str, Any]) -> str:
        roots = self._ensure_notebook_roots()
        result = execute_notebook_tool(name, args, self._document_context, roots)
        try:
            payload = json.loads(result)
        except Exception:
            return result
        if isinstance(payload, dict) and payload.get("ok"):
            action = str(payload.get("action", "") or "")
            if action in ("create_folder", "create_document", "write_document", "rename_node", "delete_node"):
                self._notebook_dirty = True
        return result

    def _code_camp_tool(self, name: str, args: Dict[str, Any]) -> str:
        from app.code_camp.agent_tools import run_code_camp_tool

        return run_code_camp_tool(name, args)

    def _ppt_get_project(self, args: Dict[str, Any]) -> str:
        pid = str(args.get("project_id", "") or "").strip()
        if not pid:
            return json.dumps({"ok": False, "error": "project_id required"}, ensure_ascii=False)
        project = self._ppt_service.load_project(pid)
        if project is None:
            return json.dumps({"ok": False, "error": "project not found"}, ensure_ascii=False)
        return json.dumps({"ok": True, "project": project.model_dump()}, ensure_ascii=False)

    def _ppt_plan_from_text(self, args: Dict[str, Any]) -> str:
        text = str(args.get("text", "") or "").strip()
        if not text:
            return json.dumps({"ok": False, "error": "text required"}, ensure_ascii=False)
        title = str(args.get("title", "") or "").strip()
        plan = self._ppt_designer.plan_from_text(text, title=title)
        return json.dumps({"ok": True, "plan": plan.model_dump()}, ensure_ascii=False)
