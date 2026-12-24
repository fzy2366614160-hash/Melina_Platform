"""日报生成四步流水线：收集 → 整合 → 查询详情 → 格式化。"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple


def _plain_full(s: Optional[str], max_len: int = 2000) -> str:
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


def _project_group_for_task(task: Dict[str, Any], project_groups: List[Dict[str, Any]]) -> str:
    pg = str(task.get("project_group") or "").strip()
    if pg:
        return pg
    pn = str(task.get("project_name") or task.get("category") or "").strip()
    for g in project_groups:
        if not isinstance(g, dict):
            continue
        children = [str(c).strip() for c in (g.get("children") or []) if str(c).strip()]
        if pn in children:
            return str(g.get("name") or "")
    return "未分类"


def step1_collect_logs(
    progress_logs: List[Dict[str, Any]],
    *,
    kind: str,
    report_day: str,
) -> List[Dict[str, Any]]:
    """获取当日提交记录列表。"""
    out: List[Dict[str, Any]] = []
    for item in progress_logs:
        if not isinstance(item, dict):
            continue
        if _log_day_key(item) != report_day:
            continue
        if str(item.get("kind", "") or "") != kind:
            continue
        out.append(
            {
                "task_id": str(item.get("task_id") or ""),
                "subtask_id": str(item.get("subtask_id") or ""),
                "from": int(item.get("from", 0) or 0),
                "to": int(item.get("to", 0) or 0),
                "at": str(item.get("at") or ""),
                "note": str(item.get("note") or ""),
                "task_title": str(item.get("task_title") or ""),
                "work": bool(item.get("work")),
            }
        )
    return out


def step2_merge_by_task(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """同一主任务合并子任务提交与进度变化。"""
    buckets: Dict[str, Dict[str, Any]] = {}
    for r in records:
        tid = str(r.get("task_id") or "")
        if not tid:
            continue
        b = buckets.setdefault(
            tid,
            {
                "task_id": tid,
                "subtask_ids": [],
                "from": r.get("from", 0),
                "to": r.get("to", 0),
            },
        )
        stid = str(r.get("subtask_id") or "")
        if stid and stid not in b["subtask_ids"]:
            b["subtask_ids"].append(stid)
        b["from"] = min(int(b["from"]), int(r.get("from", 0) or 0))
        b["to"] = max(int(b["to"]), int(r.get("to", 0) or 0))
        note = str(r.get("note") or "").strip()
        notes = b.setdefault("notes", [])
        if note and note not in notes:
            notes.append(note)
        if r.get("task_title") and not b.get("task_title"):
            b["task_title"] = r.get("task_title")
    return list(buckets.values())


def _find_subtask(task: Dict[str, Any], sid: str) -> Optional[Dict[str, Any]]:
    for s in task.get("subtasks") or []:
        if isinstance(s, dict) and str(s.get("id")) == sid:
            return s
    return None


def step3_enrich_tasks(
    merged: List[Dict[str, Any]],
    tasks: List[Dict[str, Any]],
    project_groups: List[Dict[str, Any]],
    *,
    kind: str = "",
) -> List[Dict[str, Any]]:
    """查询任务详情与子任务树。"""
    task_map = {str(t.get("id", "")): t for t in tasks if isinstance(t, dict)}
    out: List[Dict[str, Any]] = []
    for m in merged:
        tid = str(m.get("task_id") or "")
        task = task_map.get(tid, {})
        notes = [str(x) for x in (m.get("notes") or []) if str(x).strip()]
        if not task:
            if not notes and not str(m.get("task_title") or "").strip():
                continue
            out.append(
                {
                    "task_id": tid,
                    "task_title": str(m.get("task_title") or "随手工作"),
                    "task_content": "；".join(notes),
                    "subtask_tree": {"nodes": [], "edges": []},
                    "completed_subtasks_today": [],
                    "progress_change": f"{int(m.get('from', 0))}%-{int(m.get('to', 0))}%",
                    "progress_from": int(m.get("from", 0) or 0),
                    "progress_to": int(m.get("to", 0) or 0),
                    "project_group": "未分类",
                    "project_name": "随手工作",
                    "work_notes": notes,
                }
            )
            continue
        cat = str(task.get("todo_category") or "")
        if cat in ("growth", "routine", "misc"):
            continue
        sub_ids = list(m.get("subtask_ids") or [])
        completed_subs = []
        for sid in sub_ids:
            sub = _find_subtask(task, sid)
            if sub:
                completed_subs.append(
                    {
                        "subtask_id": sid,
                        "seq": sub.get("seq"),
                        "title": sub.get("title"),
                        "content": _plain_full(sub.get("content")),
                        "hours": sub.get("hours"),
                    }
                )
        nodes = []
        edges = []
        for s in task.get("subtasks") or []:
            if isinstance(s, dict):
                nodes.append(
                    {
                        "id": s.get("id"),
                        "seq": s.get("seq"),
                        "title": s.get("title"),
                        "weight": s.get("weight"),
                        "status": s.get("status"),
                    }
                )
        for e in task.get("subtask_edges") or []:
            if isinstance(e, dict):
                edges.append({"from": e.get("from"), "to": e.get("to")})
        out.append(
            {
                "task_id": tid,
                "task_title": str(task.get("title") or ""),
                "task_content": _plain_full(task.get("content")),
                "subtask_tree": {"nodes": nodes, "edges": edges},
                "completed_subtasks_today": completed_subs,
                "progress_change": f"{int(m.get('from', 0))}%-{int(m.get('to', 0))}%",
                "progress_from": int(m.get("from", 0) or 0),
                "progress_to": int(m.get("to", 0) or 0),
                "project_group": _project_group_for_task(task, project_groups),
                "project_name": str(task.get("project_name") or task.get("category") or "未归档项目"),
                "work_notes": notes,
            }
        )
    return out


def step4_format_for_llm(enriched: List[Dict[str, Any]]) -> Tuple[str, List[Dict[str, Any]]]:
    """按一级项目分组，生成 LLM 输入与 sections 骨架。"""
    by_group: Dict[str, List[Dict[str, Any]]] = {}
    for item in enriched:
        g = str(item.get("project_group") or "未分类")
        by_group.setdefault(g, []).append(item)

    sections: List[Dict[str, Any]] = []
    blocks: List[str] = []
    for group_name in sorted(by_group.keys()):
        tasks_in_group = by_group[group_name]
        sec_lines = [f"【一级项目】{group_name}"]
        by_project: Dict[str, List[Dict[str, Any]]] = {}
        for t in tasks_in_group:
            pn = str(t.get("project_name") or "未归档项目")
            by_project.setdefault(pn, []).append(t)
        for proj in sorted(by_project.keys()):
            sec_lines.append(f"  【二级项目】{proj}")
            for t in by_project[proj]:
                sec_lines.append(f"    任务：{t.get('task_title','')}")
                sec_lines.append(f"    任务详情：{t.get('task_content','')}")
                sec_lines.append(f"    今日进度变化：{t.get('progress_change','')}")
                notes = t.get("work_notes") or []
                if notes:
                    sec_lines.append("    今日工作记录：" + "；".join(str(x) for x in notes))
                sec_lines.append(f"    子任务树：{json.dumps(t.get('subtask_tree', {}), ensure_ascii=False)}")
                subs = t.get("completed_subtasks_today") or []
                if subs:
                    sec_lines.append("    今日完成子任务：")
                    for s in subs:
                        sec_lines.append(
                            f"      - 序号{s.get('seq','?')} {s.get('title','')} | {s.get('content','')} | {s.get('hours',0)}小时"
                        )
                else:
                    sec_lines.append("    今日完成子任务：（无，主任务直接提交）")
        block = "\n".join(sec_lines)
        blocks.append(block)
        sections.append({"group_name": group_name, "content": ""})
    records_text = "\n\n".join(blocks)
    return records_text, sections


def build_daily_report_context(
    data: Dict[str, Any],
    *,
    kind: str,
    report_day: str,
) -> Dict[str, Any]:
    """执行完整四步流水线。"""
    logs = [x for x in (data.get("progress_logs") or []) if isinstance(x, dict)]
    tasks = [t for t in (data.get("tasks") or []) if isinstance(t, dict)]
    groups = [g for g in (data.get("project_groups") or []) if isinstance(g, dict)]

    raw = step1_collect_logs(logs, kind=kind, report_day=report_day)
    if not raw:
        return {"ok": False, "error": f"{report_day} 无进度提交记录"}
    merged = step2_merge_by_task(raw)
    enriched = step3_enrich_tasks(merged, tasks, groups)
    if not enriched:
        return {"ok": False, "error": "无法匹配任务详情"}
    records_text, sections = step4_format_for_llm(enriched)
    return {
        "ok": True,
        "sources_count": len(raw),
        "report_date": report_day,
        "kind": kind,
        "sources": enriched,
        "sections": sections,
        "records_text": records_text,
    }
