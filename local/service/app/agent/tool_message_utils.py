"""工具调用消息序列化（兼容 DashScope / qwen function.arguments 必须为合法 JSON）。"""

from __future__ import annotations

import json
from typing import Any, Dict, List


def normalize_tool_arguments(raw: Any) -> str:
    if raw is None:
        return "{}"
    if isinstance(raw, dict):
        return json.dumps(raw, ensure_ascii=False)
    text = str(raw).strip()
    if not text:
        return "{}"
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return json.dumps(parsed, ensure_ascii=False)
    except Exception:
        pass
    return "{}"


def serialize_tool_calls_for_api(tool_calls: Any) -> List[Dict[str, Any]]:
    if not tool_calls:
        return []
    out: List[Dict[str, Any]] = []
    for tc in tool_calls:
        if isinstance(tc, dict):
            fn = tc.get("function") if isinstance(tc.get("function"), dict) else {}
            name = str(fn.get("name", "") or "")
            args = normalize_tool_arguments(fn.get("arguments"))
            out.append(
                {
                    "id": str(tc.get("id", "") or ""),
                    "type": "function",
                    "function": {"name": name, "arguments": args},
                }
            )
            continue
        fn = getattr(tc, "function", None)
        if fn is None:
            continue
        out.append(
            {
                "id": str(getattr(tc, "id", "") or ""),
                "type": "function",
                "function": {
                    "name": str(getattr(fn, "name", "") or ""),
                    "arguments": normalize_tool_arguments(getattr(fn, "arguments", None)),
                },
            }
        )
    return out
