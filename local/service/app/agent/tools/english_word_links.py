"""英语联系组工具：读写真的是英语 workspace，和桌面同一份数据。"""

from __future__ import annotations

import json
from typing import Any, Dict, List

from app.agent import shared_modules


def definitions() -> List[Dict[str, Any]]:
    return list(shared_modules.load("word_links").TOOL_DEFINITIONS)


def execute_english_word_link_tool(name: str, arguments: Dict[str, Any]) -> str:
    from app.english_workspace_store import load_active, save_active

    links = shared_modules.load("word_links")
    ws = load_active()
    result = links.apply_tool(ws, name, arguments if isinstance(arguments, dict) else {})
    if isinstance(result, dict) and result.get("changed"):
        save_active(ws)
    return json.dumps(result, ensure_ascii=False)


def _add_usage(total: Dict[str, int], resp: Any) -> None:
    usage = getattr(resp, "usage", None)
    if usage is None:
        return
    if isinstance(usage, dict):
        prompt = int(usage.get("prompt_tokens", 0) or 0)
        completion = int(usage.get("completion_tokens", 0) or 0)
        summed = int(usage.get("total_tokens", 0) or (prompt + completion))
    else:
        prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion = int(getattr(usage, "completion_tokens", 0) or 0)
        summed = int(getattr(usage, "total_tokens", 0) or (prompt + completion))
    total["prompt_tokens"] += prompt
    total["completion_tokens"] += completion
    total["total_tokens"] += summed


def complete_with_tools(messages: List[Dict[str, Any]], chat, ws: Dict[str, Any], *, max_rounds: int = 4) -> tuple[str, bool, Dict[str, int]]:
    """chat(messages, tools) 返回带 choices[0].message 的响应。写过组则 changed 为 True。"""
    from app.agent.tool_message_utils import normalize_tool_arguments, serialize_tool_calls_for_api

    links = shared_modules.load("word_links")
    tools = definitions()
    changed = False
    usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    working = [dict(item) for item in messages if isinstance(item, dict)]
    rounds = max(1, int(max_rounds))
    for _ in range(rounds):
        resp = chat(working, tools)
        _add_usage(usage, resp)
        message = resp.choices[0].message
        calls = getattr(message, "tool_calls", None) or []
        if not calls:
            return str(getattr(message, "content", None) or "").strip(), changed, usage
        working.append(
            {
                "role": "assistant",
                "content": getattr(message, "content", None) or "",
                "tool_calls": serialize_tool_calls_for_api(calls),
            }
        )
        for call in calls:
            fn = getattr(call, "function", None)
            name = str(getattr(fn, "name", "") or "")
            try:
                args = json.loads(normalize_tool_arguments(getattr(fn, "arguments", None)))
            except Exception:
                args = {}
            result = links.apply_tool(ws, name, args if isinstance(args, dict) else {})
            changed = changed or bool(isinstance(result, dict) and result.get("changed"))
            working.append(
                {
                    "role": "tool",
                    "tool_call_id": str(getattr(call, "id", "") or ""),
                    "name": name,
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )
    resp = chat(working, None)
    _add_usage(usage, resp)
    message = resp.choices[0].message
    return str(getattr(message, "content", None) or "").strip(), changed, usage
