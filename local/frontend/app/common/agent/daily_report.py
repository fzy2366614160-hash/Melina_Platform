"""日报素材聚合与提示词构建（供任务嵌入式工具调用）。"""

from __future__ import annotations

import re
from datetime import datetime, time, timedelta
from typing import Any, Dict, List, Optional


def kind_label(kind: str) -> str:
    return {"daily": "日常", "company": "工作", "normal": "普通"}.get(str(kind), str(kind))


def default_report_date_key() -> str:
    """与界面「生成日报」一致：当日 16:00 前默认汇总「昨日」，否则为「今日」。"""
    now = datetime.now()
    td = now.date()
    cutoff = datetime.combine(td, time(16, 0))
    if now < cutoff:
        return (td - timedelta(days=1)).isoformat()
    return td.isoformat()


def _format_at_display(at_iso: Optional[str]) -> str:
    if not at_iso:
        return ""
    try:
        s = str(at_iso).replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
    except ValueError:
        return str(at_iso)
    return f"{dt.year}/{dt.month}/{dt.day} {dt.strftime('%H:%M:%S')}"


def plain_preview_from_content(s: Optional[str], max_len: int = 40) -> str:
    if not s:
        return ""
    raw = str(s)
    if "<" in raw and ">" in raw:
        raw = re.sub(r"<[^>]+>", " ", raw)
    raw = " ".join(raw.split())
    return raw[:max_len] + ("..." if len(raw) > max_len else "")


def plain_full_from_content(s: Optional[str], max_len: int = 1600) -> str:
    if not s:
        return ""
    raw = str(s)
    if "<" in raw and ">" in raw:
        raw = re.sub(r"<[^>]+>", " ", raw)
    raw = " ".join(raw.split())
    return raw[:max_len]


def collect_report_sources(
    tasks: List[Dict[str, Any]],
    progress_logs: List[Dict[str, Any]],
    kind: str,
    report_day_key: str,
) -> List[Dict[str, Any]]:
    """与 TaskManagementWindow._collect_today_report_sources 对齐。"""
    out: List[Dict[str, Any]] = []
    task_map = {str(t.get("id", "")): t for t in tasks if isinstance(t, dict)}
    if kind == "daily":
        for t in tasks:
            if not isinstance(t, dict) or t.get("kind") != "daily":
                continue
            updated = str(t.get("updated_at", ""))
            if not updated.startswith(report_day_key):
                continue
            wd = int(t.get("weekly_done", 0) or 0)
            out.append(
                {
                    "task_id": t.get("id", ""),
                    "task_title": t.get("title", ""),
                    "project_name": "日常任务",
                    "task_content": plain_full_from_content(t.get("content"), 1200),
                    "from": max(0, wd - 1),
                    "to": wd,
                    "progress_change": f"{max(0, wd - 1)}%-{wd}%",
                    "note": f"本周完成 {wd} / {int(t.get('weekly_target', 0) or 0)}",
                    "at": updated or datetime.now().isoformat(timespec="seconds"),
                }
            )
        return out
    logs = progress_logs if isinstance(progress_logs, list) else []
    for item in logs:
        if not isinstance(item, dict):
            continue
        if item.get("kind") != kind or str(item.get("date", "")) != report_day_key:
            continue
        record = {
            "task_id": str(item.get("task_id", "") or ""),
            "from": int(item.get("from", 0)),
            "to": int(item.get("to", 0)),
            "progress_change": f"{int(item.get('from', 0))}%-{int(item.get('to', 0))}%",
            "note": str(item.get("note", "")),
            "at": item.get("at", ""),
        }
        task = task_map.get(record["task_id"], {})
        if str(task.get("todo_category") or "") in ("growth", "routine", "misc"):
            continue
        if kind == "company" and str(task.get("todo_category") or "") in ("growth", "routine", "misc"):
            continue
        project_name = (
            str(task.get("project_name", "") or task.get("category", "") or item.get("project_name", "")).strip()
            or "未归档项目"
        )
        out.append(
            {
                "task_id": record["task_id"],
                "task_title": str(task.get("title", "") or item.get("task_title", "")),
                "project_name": project_name,
                "task_content": plain_full_from_content(task.get("content"), 1600),
                "from": record["from"],
                "to": record["to"],
                "progress_change": record["progress_change"],
                "note": record["note"],
                "at": record["at"],
            }
        )
    return out


def build_daily_report_prompt(kind: str, sources: List[Dict[str, Any]], report_day_key: str) -> str:
    """与 TaskManagementWindow._build_daily_report_prompt 对齐。"""
    lines: List[str] = []
    for i, s in enumerate(sources, 1):
        progress_change = str(s.get("progress_change", "")).strip()
        if not progress_change:
            progress_change = f"{s.get('from', 0)}%-{s.get('to', 0)}%"
        lines.append(
            f"{i}. task id={s.get('task_id','')} | 项目名称={s.get('project_name','')} | 任务标题={s.get('task_title','')}\n"
            f"   进度变化={progress_change}"
            f" | 本次完成情况={s.get('note','')} | 提交时间={_format_at_display(str(s.get('at') or ''))}\n"
            f"   任务内容={s.get('task_content','')}"
        )
    kl = kind_label(kind)
    return (
        f"你是企业研发团队日报助手。请根据以下{kl}任务在 {report_day_key} 的进度提交记录，"
        "生成中文日报。\n"
        "硬性要求：\n"
        "1) 仅使用给定信息，不要编造。\n"
        "2) 按项目名称分组输出，不允许把一个项目的工作写到其他项目名下。\n"
        "3) 先对每个项目估算工时，工时使用 0.x天 表示，且各项目工时之和严格等于 1.0天。\n"
        "4) 整体日报条数控制在 6-12 条，优先 6 条及以上，禁止少于 6 条。\n"
        "5) 必须先识别任务内容中的编号（如 bug63632、BUG-5521、需求5431、需求-210）。\n"
        "   若识别到编号，该任务当日全部进度需合并成 1-2 条，且每条必须显式带编号：\n"
        "   - 开发需求（编号）：需求内容概括，今天完成了什么；\n"
        "   - 修复bug（编号）：bug内容概括，今天修复了什么。\n"
        "6) 若任务内容没有 bug/需求编号，需根据进度变化与开发性质合并为 1-2 条；"
        "不能原样照抄「本次完成情况」。\n"
        "7) 每条工作项写成完整动作句，内容具体，避免空话。\n"
        "8) 若某条记录项目名称为空，统一归到“未归档项目”，禁止并入其他项目。\n"
        "9) 输出正文，不要解释，不要补充未提供的信息。\n\n"
        "输出示例（完整示例，需参考其结构与工时合计）：\n"
        "生产技术 0.6天\n"
        "1.完成需求5431：【矿领导】增加校验查询机制，补充动态查询条件并联调导出逻辑。\n"
        "2.完成bug63081：修复外部传真收文字段映射错误，重构独立页面展示逻辑。\n"
        "3.优化抽采台账tab交互与表单校验，提升录入稳定性。\n"
        "公共服务 0.4天\n"
        "1.完善时间组件可选范围与默认值，避免跨日查询误差。\n"
        "2.同步更新页面状态管理，解决切换后数据残留问题。\n"
        "（以上仅示例格式；真实内容必须来自提交记录）\n\n"
        "提交记录：\n"
        + "\n".join(lines)
    )
