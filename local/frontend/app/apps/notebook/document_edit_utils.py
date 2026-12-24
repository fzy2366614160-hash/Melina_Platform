"""文稿 diff 应用：局部替换，保留未改动区域的富文本与缩进。"""

from __future__ import annotations

from html import escape
from typing import Any, Dict, List

from PySide2.QtWidgets import QTextEdit


def editor_plain_text(editor: QTextEdit) -> str:
    """与编辑器一致的纯文本（保留行首 Tab/空格，供 Agent 与 diff 校验）。"""
    return editor.document().toPlainText().replace("\r\n", "\n").replace("\r", "\n")


def apply_replacements(plain_text: str, replacements: List[Dict[str, Any]]) -> str:
    result = str(plain_text or "")
    for item in replacements or []:
        if not isinstance(item, dict):
            continue
        old_text = str(item.get("old_text", "") or "")
        new_text = str(item.get("new_text", "") or "")
        if not old_text or old_text not in result:
            continue
        result = result.replace(old_text, new_text, 1)
    return result


def apply_replacements_in_editor(editor: QTextEdit, replacements: List[Dict[str, Any]]) -> int:
    """在文稿内定位 old_text 并替换，不调用 setPlainText，避免破坏树模式等格式。"""
    applied = 0
    for item in replacements or []:
        if not isinstance(item, dict):
            continue
        old_text = str(item.get("old_text", "") or "")
        new_text = str(item.get("new_text", "") or "")
        if not old_text:
            continue
        cursor = editor.document().find(old_text, 0)
        if cursor.isNull():
            continue
        cursor.insertText(new_text)
        applied += 1
    return applied


def build_diff_preview_html(action: Dict[str, Any]) -> str:
    summary = escape(str(action.get("summary", "") or "文稿修改"))
    parts = [
        f"<p style='color:#93c5fd;font-weight:700;margin:0 0 8px 0;'>{summary}</p>",
    ]
    for idx, item in enumerate(action.get("replacements") or []):
        if not isinstance(item, dict):
            continue
        old_text = escape(str(item.get("old_text", "") or ""))
        new_text = escape(str(item.get("new_text", "") or ""))
        parts.append(
            f"<div style='margin:6px 0;padding:6px 8px;background:#0f172a;border-radius:6px;'>"
            f"<div style='color:#64748b;font-size:20px;margin-bottom:4px;'>改动 {idx + 1}</div>"
            f"<div style='color:#fca5a5;background:#450a0a;padding:4px 6px;border-radius:4px;"
            f"white-space:pre-wrap;font-family:Consolas,monospace;'>− {old_text}</div>"
            f"<div style='color:#86efac;background:#052e16;padding:4px 6px;border-radius:4px;margin-top:4px;"
            f"white-space:pre-wrap;font-family:Consolas,monospace;'>+ {new_text}</div>"
            f"</div>"
        )
    if len(parts) == 1:
        parts.append("<p style='color:#94a3b8;'>（无有效替换块）</p>")
    return "".join(parts)
