"""Agent 思考/工具调用轨迹的 HTML 展示（可折叠）。"""

from __future__ import annotations

from html import escape
from typing import Any, Dict, List, Optional


def trace_steps_from_message(message: Dict[str, Any]) -> List[str]:
    raw_steps = message.get("trace_steps")
    if isinstance(raw_steps, list):
        steps = [str(x).strip() for x in raw_steps if str(x).strip()]
        if steps:
            return steps
    trace = str(message.get("execution_trace", "") or "").strip()
    if not trace:
        return []
    return [ln.strip() for ln in trace.splitlines() if ln.strip()]


def _shown_steps(steps: List[str]) -> List[str]:
    from app.common import shared_modules

    present = shared_modules.load("trace_focus").present_trace_step
    shown = [present(step) for step in steps]
    return [step for step in shown if step]


def format_trace_block_html(
    msg_index: int,
    steps: List[str],
    *,
    expanded: bool,
    muted: str = "#94A3B8",
    border: str = "#334155",
    bg: str = "#0f172a",
) -> str:
    if not steps:
        return ""
    n = len(steps)
    key = int(msg_index)
    if expanded:
        rows = "".join(
            f"<div style='margin:6px 0;padding:6px 0;border-top:1px solid {border};'>{escape(step)}</div>"
            for step in _shown_steps(steps)
        )
        return (
            f"<div style='margin:6px 0 10px 16px; padding:8px 10px; background:{bg}; "
            f"border:1px solid {border}; border-radius:8px; line-height:1.55; "
            f"color:{muted}; font-family:Consolas,\"Microsoft YaHei UI\",monospace;'>"
            f"<div style='font-weight:700;color:#64748b;margin-bottom:6px;'>思考与工具调用</div>"
            f"{rows}</div>"
            f"<div style='margin:0 0 10px 16px;'>"
            f"<a href='trace:collapse:{key}' style='color:#64748b;text-decoration:none;'>▾ 收起思考过程</a>"
            f"</div>"
        )
    return (
        f"<div style='margin:4px 0 10px 16px;'>"
        f"<a href='trace:expand:{key}' style='color:{muted};text-decoration:none;'>"
        f"▸ 思考与工具调用 ({n} 步)</a></div>"
    )


def format_live_steps_html(
    steps: List[str],
    *,
    think: str = "",
    accent: str = "#93c5fd",
    muted: str = "#94A3B8",
) -> str:
    shown = _shown_steps(steps)
    think_text = str(think or "").strip()
    if not shown and not think_text:
        return ""
    think_html = ""
    if think_text:
        think_html = f"<div style='margin:0 0 8px;color:#e2e8f0;white-space:pre-wrap;'>{escape(think_text)}</div>"
    rows = "".join(
        f"<div style='margin:4px 0;color:#cbd5e1;'><span style='color:{accent};font-weight:700;'>{index}.</span> {escape(step)}</div>"
        for index, step in enumerate(shown, 1)
    )
    return (
        f"<div style='color:{muted}; line-height:1.5; padding:8px 10px; "
        f"background:#0f172a; border:1px solid #334155; border-radius:8px;'>{think_html}{rows}</div>"
    )


def format_live_trace_html(line: str, *, accent: str = "#93c5fd", muted: str = "#94A3B8") -> str:
    text = escape(str(line or "").strip() or "正在思考…")
    return (
        f"<div style='color:{muted}; line-height:1.5; padding:6px 8px; "
        f"background:#0f172a; border:1px solid #334155; border-radius:8px;'>"
        f"<span style='color:{accent}; font-weight:700;'>进行中</span> "
        f"<span style='color:#cbd5e1;'>{text}</span></div>"
    )
