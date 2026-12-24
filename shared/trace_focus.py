"""工具轨迹只保留工具名和结果，不带正文。"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List


def tool_step_lines(name: str, args: Dict[str, Any], result: str) -> List[str]:
    payload = args if isinstance(args, dict) else {}
    title = str(payload.get("title") or "").strip()
    language = str(payload.get("language") or "").strip()
    module = str(payload.get("module") or "").strip()
    focus = " · ".join(part for part in (language, title, module) if part)
    call = f"调用 {name}"
    if focus:
        call += f"：{focus}"
    ok = None
    error = ""
    try:
        data = json.loads(result) if result else {}
    except (TypeError, ValueError):
        data = {}
    if isinstance(data, dict):
        if "ok" in data:
            ok = bool(data.get("ok"))
        error = str(data.get("error") or "").strip()
        if not title:
            written = data.get("title") or data.get("chapter")
            if isinstance(written, str) and written.strip():
                call += f"：{written.strip()}"
    if ok is False:
        outcome = "结果：没有写成"
        if error:
            outcome += f"（{error[:80]}）"
    elif ok is True:
        outcome = "结果：已写入"
    else:
        outcome = "结果已返回"
    return [call, outcome]


def present_trace_step(line: str) -> str:
    text = re.sub(r"\s+", " ", str(line or "")).strip()
    if not text:
        return ""
    if "参数=" in text:
        head, _, blob = text.partition("参数=")
        name_match = re.search(r"「([^」]+)」", head) or re.search(r"工具\s+([A-Za-z0-9_]+)", head)
        name = name_match.group(1) if name_match else "工具"
        title_match = re.search(r'"title"\s*:\s*"([^"\\]{1,40})"', blob)
        shown = f"调用 {name}"
        if title_match:
            shown += f"：{title_match.group(1)}"
        if "ok:false" in blob or '"ok": false' in blob or '"ok":false' in blob:
            shown += " → 没有写成"
        elif "ok:true" in blob or '"ok": true' in blob or '"ok":true' in blob:
            shown += " → 已写入"
        return shown
    if text.startswith("↳") or "返回：" in text[:12]:
        if "ok:false" in text or '"ok": false' in text or '"ok":false' in text:
            err = re.search(r'error["\s:=]+([^"\\]{1,80})', text)
            return "结果：没有写成" + (f"（{err.group(1).strip()}）" if err else "")
        if "ok:true" in text or '"ok": true' in text or '"ok":true' in text:
            return "结果：已写入"
        return "结果已返回"
    if len(text) > 80:
        return text[:80] + "…"
    return text
