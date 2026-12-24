"""把模型流式分片收成正文和工具调用。"""

from __future__ import annotations

from typing import Any, Dict, Iterator, List, Optional, Tuple


def iter_stream_events(chunks: Any) -> Iterator[Tuple[str, Any]]:
    content: List[str] = []
    calls: Dict[int, Dict[str, str]] = {}
    usage = None
    announced = set()
    for chunk in chunks:
        chunk_usage = getattr(chunk, "usage", None)
        if chunk_usage is not None:
            usage = chunk_usage
        choices = getattr(chunk, "choices", None) or []
        if not choices:
            continue
        delta = getattr(choices[0], "delta", None)
        if delta is None:
            continue
        text = getattr(delta, "content", None) or ""
        if text:
            content.append(str(text))
            yield ("text", str(text))
        for tool_call in getattr(delta, "tool_calls", None) or []:
            index = int(getattr(tool_call, "index", 0) or 0)
            slot = calls.setdefault(index, {"id": "", "name": "", "arguments": ""})
            call_id = getattr(tool_call, "id", None)
            if call_id:
                slot["id"] = str(call_id)
            fn = getattr(tool_call, "function", None)
            if fn is None:
                continue
            name = getattr(fn, "name", None) or ""
            if name:
                slot["name"] += str(name)
                if slot["name"] not in announced:
                    announced.add(slot["name"])
                    yield ("tool", slot["name"])
            arguments = getattr(fn, "arguments", None) or ""
            if arguments:
                slot["arguments"] += str(arguments)
    yield (
        "done",
        {
            "content": "".join(content),
            "calls": [calls[index] for index in sorted(calls)],
            "usage": usage,
        },
    )


def keep_rows(previous: Optional[List[Dict[str, Any]]], incoming: Optional[List[Dict[str, Any]]], key: str) -> List[Dict[str, Any]]:
    """新列表缺项时保留内存里已有的行。空响应不覆盖。"""
    old = [row for row in (previous or []) if isinstance(row, dict)]
    new = [row for row in (incoming or []) if isinstance(row, dict)]
    if not new:
        return list(old)
    merged: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for row in old + new:
        ident = str(row.get(key) or "").strip()
        if not ident:
            continue
        if ident not in merged:
            order.append(ident)
        merged[ident] = row
    return [merged[ident] for ident in order]
