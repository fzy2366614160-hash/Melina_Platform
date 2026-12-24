"""Scene 专用工具（不暴露给 Chat FC）。"""

from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional

from app.agent.tools.daily_report_pipeline import build_daily_report_context
from app.ppt_studio.designer import PptDesignerAgent
from app.ppt_studio.service import PptStudioService


def _task_open(task: Dict[str, Any]) -> bool:
    if task.get("is_completed"):
        return False
    try:
        return int(task.get("progress") or 0) < 100
    except (TypeError, ValueError):
        return True


def _task_line(task: Dict[str, Any]) -> str:
    project = str(task.get("project_name") or "").strip() or "未挂项目"
    note = ""
    history = task.get("progress_history") if isinstance(task.get("progress_history"), list) else []
    for item in reversed(history):
        if isinstance(item, dict) and str(item.get("note") or "").strip():
            note = str(item.get("note") or "").strip().replace("\n", " ")[:80]
            break
    extra = f" | 最近：{note}" if note else ""
    return (
        f"- {task.get('title') or '未命名'} | 项目 {project} | "
        f"{int(task.get('progress') or 0)}% | 截止 {str(task.get('end_date') or '')[:10] or '未排期'}{extra}"
    )


def build_work_task_brief(data: Dict[str, Any], mode: str) -> str:
    """给轻量整理场景的短材料。只列未完成的大任务和随手条，不改数据。"""
    tasks = [t for t in (data.get("tasks") or []) if isinstance(t, dict)]
    today = date.today().isoformat()
    company = [t for t in tasks if t.get("kind") == "company" and not t.get("inbox") and _task_open(t)]
    inbox = [t for t in tasks if t.get("inbox") and _task_open(t)]
    mode_key = mode if mode in ("tidy", "progress", "overdue") else "tidy"
    lines: List[str] = [f"今天 {today}", ""]
    if mode_key == "overdue":
        late = [t for t in company if str(t.get("end_date") or "")[:10] and str(t.get("end_date") or "")[:10] < today]
        lines.append("已过截止日期的大任务：")
        lines.extend(_task_line(t) for t in late[:20])
        if not late:
            lines.append("（没有过期的大任务）")
        return "\n".join(lines)
    if mode_key == "progress":
        lines.append("进行中的大任务：")
        lines.extend(_task_line(t) for t in company[:20])
        if not company:
            lines.append("（没有进行中的大任务）")
        return "\n".join(lines)
    lines.append("大任务：")
    lines.extend(_task_line(t) for t in company[:20])
    if not company:
        lines.append("（没有进行中的大任务）")
    lines.append("")
    lines.append("还没归进台账的随手条：")
    lines.extend(_task_line(t) for t in inbox[:20])
    if not inbox:
        lines.append("（没有随手条）")
    return "\n".join(lines)


def _kind_label(kind: str) -> str:
    return {"daily": "日常", "company": "工作", "normal": "普通"}.get(str(kind), str(kind))


def default_report_date_key() -> str:
    now = datetime.now()
    td = now.date()
    cutoff = datetime.combine(td, time(16, 0))
    if now < cutoff:
        return (td - timedelta(days=1)).isoformat()
    return td.isoformat()


def _plain_full(s: Optional[str], max_len: int = 1600) -> str:
    if not s:
        return ""
    raw = str(s)
    if "<" in raw and ">" in raw:
        raw = re.sub(r"<[^>]+>", " ", raw)
    return " ".join(raw.split())[:max_len]


def _log_day_key(item: Dict[str, Any]) -> str:
    d = str(item.get("date", "") or "").strip()
    if d:
        return d[:10]
    return str(item.get("at", "") or "")[:10]


class SceneToolRuntime:
    """Scene step 内调用的工具实现。"""

    def __init__(self, *, tasks_repo, observatory_service, personal_repo=None) -> None:
        self._tasks_repo = tasks_repo
        self._observatory = observatory_service
        self._personal_repo = personal_repo
        self._ppt_service = PptStudioService()
        self._ppt_designer = PptDesignerAgent()

    def execute(self, tool_id: str, ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
        tid = str(tool_id or "").strip()
        if tid == "scene_daily_report_collect":
            return self._collect_daily_report_sources(ctx, args)
        if tid == "scene_daily_report_save":
            return self._save_daily_report(ctx, args)
        if tid == "scene_observatory_refresh":
            return self._observatory_refresh(ctx, args)
        if tid == "scene_ppt_analyze_text":
            return self._ppt_analyze_text(ctx, args)
        if tid == "scene_ppt_plan_slides":
            return self._ppt_plan_slides(ctx, args)
        if tid == "scene_ppt_match_images":
            return self._ppt_match_images(ctx, args)
        if tid == "scene_ppt_render":
            return self._ppt_render(ctx, args)
        if tid == "scene_resume_weekly":
            return self._resume_weekly(ctx, args)
        if tid == "scene_work_task_brief":
            return self._work_task_brief(ctx, args)
        return {"ok": False, "error": f"未知 scene 工具: {tid}"}

    def _collect_daily_report_sources(self, ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
        params = dict(ctx.get("params") or {})
        kind = str(args.get("kind") or params.get("kind") or "company")
        report_day = str(args.get("report_date") or params.get("report_date") or "").strip() or default_report_date_key()
        data = self._tasks_repo.load()
        result = build_daily_report_context(data, kind=kind, report_day=report_day)
        if not result.get("ok"):
            return {
                "ok": False,
                "error": str(result.get("error") or f"{report_day} 无进度提交记录"),
                "report_date": report_day,
                "kind": kind,
            }
        ctx["report_date"] = report_day
        ctx["kind"] = kind
        ctx["sources"] = result.get("sources") or []
        ctx["sections"] = result.get("sections") or []
        ctx["records_text"] = result.get("records_text") or ""
        ctx["kind_label"] = _kind_label(kind)
        return {
            "ok": True,
            "sources_count": result.get("sources_count", 0),
            "report_date": report_day,
            "kind": kind,
        }

    def _collect_sources(
        self,
        tasks: List[Dict[str, Any]],
        progress_logs: List[Dict[str, Any]],
        kind: str,
        report_day_key: str,
    ) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        task_map = {str(t.get("id", "")): t for t in tasks}
        if kind == "daily":
            for t in tasks:
                if t.get("kind") != "daily":
                    continue
                if not str(t.get("updated_at", "")).startswith(report_day_key):
                    continue
                wd = int(t.get("weekly_done", 0) or 0)
                out.append(
                    {
                        "task_id": t.get("id"),
                        "task_title": t.get("title"),
                        "project_name": "日常任务",
                        "task_content": _plain_full(t.get("content"), 1200),
                        "progress_change": f"{max(0, wd - 1)}%-{wd}%",
                        "note": "",
                        "at": t.get("updated_at"),
                    }
                )
            return out
        for item in progress_logs:
            if _log_day_key(item) != report_day_key:
                continue
            if str(item.get("kind", "")) != kind:
                continue
            tid = str(item.get("task_id", "") or "")
            task = task_map.get(tid, {})
            out.append(
                {
                    "task_id": tid,
                    "task_title": task.get("title") or item.get("task_title"),
                    "project_name": str(task.get("project_name") or item.get("project_name") or "未归档项目"),
                    "task_content": _plain_full(task.get("content")),
                    "from": item.get("from", 0),
                    "to": item.get("to", 0),
                    "progress_change": f"{int(item.get('from', 0))}%-{int(item.get('to', 0))}%",
                    "note": item.get("note", ""),
                    "at": item.get("at"),
                }
            )
        return out

    def _assign_daily_report_sections(self, content: str, sections: List[Dict[str, Any]]) -> None:
        """将 LLM 输出按【一级项目】名称拆分到 sections。"""
        text = str(content or "").strip()
        if not text:
            return
        if len(sections) == 1:
            sections[0]["content"] = text
            return
        by_name: Dict[str, str] = {}
        chunks = re.split(r"(?=【一级项目】)", text)
        for chunk in chunks:
            piece = chunk.strip()
            if not piece:
                continue
            m = re.match(r"【一级项目】([^\n【]+)", piece)
            if not m:
                continue
            name = m.group(1).strip()
            body = piece[m.end() :].strip()
            by_name[name] = body
        assigned = False
        for sec in sections:
            if not isinstance(sec, dict):
                continue
            name = str(sec.get("group_name") or "").strip()
            if name in by_name:
                sec["content"] = by_name[name]
                assigned = True
        if not assigned:
            parts = [p.strip() for p in re.split(r"\n\n(?=【一级项目】)", text) if p.strip()]
            for i, sec in enumerate(sections):
                if not isinstance(sec, dict):
                    continue
                if i < len(parts):
                    body = parts[i]
                    if body.startswith("【一级项目】"):
                        body = re.sub(r"^【一级项目】[^\n]+\n?", "", body, count=1).strip()
                    sec["content"] = body
                else:
                    sec["content"] = ""

    def _save_daily_report(self, ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
        content = str(args.get("content") or ctx.get("llm_content") or "").strip()
        if not content:
            return {"ok": False, "error": "日报内容为空"}
        params = dict(ctx.get("params") or {})
        kind = str(ctx.get("kind") or params.get("kind") or "company")
        report_day = str(ctx.get("report_date") or params.get("report_date") or default_report_date_key())
        todo_tab = str(params.get("todo_tab", "") or "").strip()
        data = self._tasks_repo.load()
        reports = data.setdefault("daily_reports", [])
        sections = ctx.get("sections") if isinstance(ctx.get("sections"), list) else []
        if sections:
            self._assign_daily_report_sections(content, sections)
        entry = {
            "id": f"dr_{uuid.uuid4().hex[:12]}",
            "date": report_day,
            "kind": kind,
            "content": content,
            "sections": sections,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "source_count": len(ctx.get("sources") or []),
        }
        if todo_tab:
            entry["todo_tab"] = todo_tab
        usage = ctx.get("usage")
        if isinstance(usage, dict):
            entry["usage"] = usage
        reports.append(entry)
        gen_logs = data.setdefault("report_generation_logs", [])
        gen_logs.append(
            {
                "id": entry["id"],
                "kind": kind,
                "date": report_day,
                "generated_at": entry["generated_at"],
                "source_count": entry.get("source_count", 0),
            }
        )
        self._tasks_repo.save(data)
        ctx["saved_report_id"] = entry["id"]
        return {"ok": True, "report_id": entry["id"], "report_date": report_day}

    def _work_task_brief(self, ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
        params = dict(ctx.get("params") or {})
        mode = str(args.get("mode") or params.get("mode") or "tidy").strip()
        data = self._tasks_repo.load()
        text = build_work_task_brief(data if isinstance(data, dict) else {}, mode)
        ctx["records_text"] = text
        ctx["kind_label"] = "工作"
        ctx["report_date"] = date.today().isoformat()
        ctx["sources"] = []
        return {"ok": True, "mode": mode, "chars": len(text)}

    def _observatory_refresh(self, ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
        params = dict(ctx.get("params") or {})
        max_new = int(args.get("max_new_items") or params.get("max_new_items") or 5000)
        llm_limit = int(args.get("llm_limit") or params.get("llm_limit") or 5000)
        from app.observatory.role import crawl_enabled

        if not crawl_enabled():
            from app.observatory.news_sync import sync_once

            repo = getattr(self._observatory, "_observatory_repo", None)
            status = sync_once(repo) if repo is not None else {"ok": False, "detail": "观察库未就绪"}
            ctx["observatory_result"] = status
            return {"ok": bool(status.get("ok")), "result": status, "synced": True}
        result = self._observatory.refresh_once(max_new_items=max_new, llm_limit=llm_limit)
        try:
            from app.observatory.news_sync import publish_snapshot

            repo = getattr(self._observatory, "_observatory_repo", None)
            if repo is not None:
                publish_snapshot(repo)
        except Exception:
            pass
        ctx["observatory_result"] = result
        return {"ok": True, "result": result}

    def _ppt_analyze_text(self, ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
        params = dict(ctx.get("params") or {})
        text = str(args.get("text") or params.get("text") or "").strip()
        if not text:
            return {"ok": False, "error": "text 不能为空"}
        ctx["source_text"] = text
        ctx["outline_title"] = str(args.get("title") or params.get("title") or "").strip()
        return {"ok": True, "text_length": len(text)}

    def _ppt_plan_slides(self, ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
        text = str(ctx.get("source_text") or "").strip()
        if not text:
            return {"ok": False, "error": "缺少 source_text，请先执行 analyze_text"}
        title = str(ctx.get("outline_title") or "")
        plan = self._ppt_designer.plan_from_text(text, title=title)
        ctx["slide_plan"] = plan.model_dump()
        return {"ok": True, "slide_count": len(plan.items), "outline_title": plan.outline_title}

    def _ppt_match_images(self, ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
        plan = ctx.get("slide_plan")
        if not isinstance(plan, dict):
            return {"ok": False, "error": "缺少 slide_plan"}
        ctx["image_matches"] = []
        return {"ok": True, "matched": 0, "message": "Phase 2：图片弱匹配由桌面端 Image Workspace 执行"}

    def _ppt_render(self, ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
        params = dict(ctx.get("params") or {})
        project_id = str(args.get("project_id") or params.get("project_id") or "").strip()
        plan = ctx.get("slide_plan")
        if not project_id:
            return {"ok": False, "error": "project_id 不能为空"}
        if not isinstance(plan, dict):
            return {"ok": False, "error": "缺少 slide_plan"}
        ctx["render_ready"] = True
        return {
            "ok": True,
            "project_id": project_id,
            "message": "Slide Plan 已就绪；桌面端 ProjectStore + Render 导出 pptx",
            "slide_count": len(plan.get("items") or []),
        }

    def _resume_weekly(self, ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
        del args
        if self._personal_repo is None:
            return {"ok": False, "error": "个人档案不可用"}
        import os

        from app.agent.shared_modules import load

        store = load("personal_store")
        resume = load("resume_store")
        data = store.normalize(self._personal_repo.load())
        profile = data.get("profile") if isinstance(data.get("profile"), dict) else {}
        tasks = self._tasks_repo.load() if self._tasks_repo is not None else {}
        journal = tasks.get("work_journal") if isinstance(tasks, dict) else []
        data_dir = os.path.dirname(os.path.dirname(self._personal_repo.path))
        result = resume.run_weekly(data_dir, profile, journal or [])
        if result.get("updated"):
            data["profile"] = profile
            self._personal_repo.save(store.normalize(data))
        ctx["content"] = str(result.get("reason") or ("简历已补上这周的工作" if result.get("updated") else ""))
        return result
