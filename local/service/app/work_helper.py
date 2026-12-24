"""工作系统辅助：自然语言解析任务、工作总结查询。"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from app.agent.config.config_loader import AgentConfigLoader
from app.agent.context.layer_builder import LayerBuilder
from app.agent.jobs import run_job


def _llm_complete(llm_repo, system: str, user: str, *, max_tokens: int = 800) -> str:
    result = run_job(
        llm_repo,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        scene="工作系统",
        temperature=0.2,
        max_tokens=max_tokens,
    )
    if not result.get("ok"):
        raise ValueError(str(result.get("error") or "未配置 LLM API Key"))
    return str(result.get("text") or "")


def _extract_json(text: str) -> Dict[str, Any]:
    text = text.strip()
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        return {}
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}


def parse_task_from_text(
    llm_repo,
    *,
    text: str,
    project_hint: str = "",
    projects: Optional[List[str]] = None,
) -> Dict[str, Any]:
    projects = projects or []
    proj_list = "、".join(projects[:30]) if projects else "（暂无项目列表）"
    hint = f"\n用户指定项目倾向：{project_hint}" if project_hint.strip() else ""
    system = (
        "你是工作任务解析助手。根据用户输入的自然语言，提取工作任务信息。"
        "只输出 JSON，不要解释。字段：title(任务标题)、project_name(所属项目，从给定列表中选最匹配的，"
        "无法匹配时用「未分类」)、urgency(一般|紧急)、content(可选补充说明)。"
    )
    user = f"可选项目：{proj_list}{hint}\n\n用户输入：{text.strip()}"
    raw = _llm_complete(llm_repo, system, user, max_tokens=400)
    parsed = _extract_json(raw)
    title = str(parsed.get("title", "") or text.strip()[:80])
    project_name = str(parsed.get("project_name", "") or project_hint or "未分类").strip()
    if project_name == "自动识别项目":
        project_name = "未分类"
    return {
        "title": title,
        "project_name": project_name,
        "urgency": str(parsed.get("urgency", "一般") or "一般"),
        "content": str(parsed.get("content", "") or text.strip()),
    }


def _collect_completed_work(tasks_data: Dict[str, Any], range_days: int = 90) -> str:
    cutoff = date.today() - timedelta(days=max(1, range_days))
    lines: List[str] = []
    for t in tasks_data.get("tasks") or []:
        if not isinstance(t, dict) or str(t.get("kind", "")) != "company":
            continue
        if not t.get("is_completed") and int(t.get("progress", 0) or 0) < 100:
            continue
        done_raw = str(t.get("completed_at") or t.get("updated_at") or "")[:10]
        try:
            done_day = datetime.strptime(done_raw, "%Y-%m-%d").date()
        except ValueError:
            continue
        if done_day < cutoff:
            continue
        proj = str(t.get("project_name", "") or "未分类")
        title = str(t.get("title", "") or "")
        hist = t.get("progress_history") or []
        notes = [str(h.get("note", "")) for h in hist if isinstance(h, dict) and h.get("note")]
        note_text = "；".join(notes[:3]) if notes else str(t.get("content", ""))[:200]
        lines.append(f"- [{done_raw}] [{proj}] {title}：{note_text}")
    logs = tasks_data.get("progress_logs") or []
    for lg in logs:
        if not isinstance(lg, dict):
            continue
        if str(lg.get("kind", "")) not in ("company", ""):
            continue
        day = str(lg.get("date") or lg.get("at", ""))[:10]
        try:
            d = datetime.strptime(day, "%Y-%m-%d").date()
        except ValueError:
            continue
        if d < cutoff:
            continue
        lines.append(
            f"- [{day}] [{lg.get('project_name', '')}] {lg.get('task_title', '')}：{lg.get('note', '')}"
        )
    return "\n".join(lines[:120]) if lines else "（该时间范围内无已完成工作记录）"


def query_periodic_report(
    llm_repo,
    tasks_data: Dict[str, Any],
    *,
    period: str = "weekly",
    user_hint: str = "",
    range_days: Optional[int] = None,
) -> str:
    """生成周报/月报/季度报告摘要。"""
    if range_days is None:
        range_days = {"weekly": 7, "monthly": 30, "quarterly": 90}.get(period, 30)
    records = _collect_completed_work(tasks_data, range_days)
    periodic_lines: List[str] = []
    for pt in tasks_data.get("periodic_tasks") or []:
        if not isinstance(pt, dict):
            continue
        p_label = {"weekly": "每周", "monthly": "每月", "quarterly": "每季度"}.get(str(pt.get("period", "")), "")
        title = str(pt.get("title", ""))
        recs = pt.get("records") or []
        if recs:
            latest = recs[0] if isinstance(recs[0], dict) else {}
            periodic_lines.append(
                f"- [{p_label}] {title}：最近 [{latest.get('date', '')}] {latest.get('content', '')}"
            )
        else:
            periodic_lines.append(f"- [{p_label}] {title}：（暂无汇报记录）")
    period_label = {"weekly": "周报", "monthly": "月报", "quarterly": "季度报告"}.get(period, "工作报告")
    hint = f"\n用户补充要求：{user_hint.strip()}" if user_hint.strip() else ""
    system = (
        f"你是工作{period_label}助手。基于真实工作记录与周期任务汇报，生成结构清晰的中文{period_label}。"
        "禁止编造未记录的工作。分「本周/本月完成事项」「进行中任务」「周期汇报事项」「下周/下月计划」等章节。"
    )
    user = (
        f"近 {range_days} 天已完成工作：\n{records}\n\n"
        f"周期任务状态：\n" + ("\n".join(periodic_lines) if periodic_lines else "（无）") + hint
    )
    return _llm_complete(llm_repo, system, user, max_tokens=2500)


def query_work_summary(
    llm_repo,
    tasks_data: Dict[str, Any],
    *,
    question: str,
    range_days: int = 90,
) -> str:
    records = _collect_completed_work(tasks_data, range_days)
    loader = AgentConfigLoader()
    layers = LayerBuilder(loader)
    system = layers.build(
        system_role={
            "prompt_template": "你是工作回顾助手，基于真实工作记录回答用户关于已完成工作的问题。禁止编造。",
            "tool_prompt": "",
            "mcp_doc": "",
            "conditional_prompts": [],
        },
        app_id="work_system",
        scene_hint="工作总结查询",
        user_prefs={"temperature": 0.3, "output_token_limit": 2000},
    )
    user = (
        f"用户问题：{question.strip()}\n\n"
        f"近 {range_days} 天已完成工作记录（含进度提交）：\n{records}\n\n"
        "请用中文分点回答，仅基于上述记录。"
    )
    return _llm_complete(llm_repo, system, user, max_tokens=2000)

