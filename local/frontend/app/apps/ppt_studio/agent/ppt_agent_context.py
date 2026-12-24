"""PPT Studio → 平台 Agent Chat 上下文。"""

from __future__ import annotations

from typing import Any, Dict, Optional

from app.apps.ppt_studio.model.project_model import PptProject


def compose_ppt_chat_storage_key(role_id: str, chat_key: str) -> str:
    """按项目隔离 Agent 对话存储键。"""
    rid = str(role_id or "").strip()
    ck = str(chat_key or "").strip()
    if ck:
        return f"{rid}::{ck}"
    return rid


def default_agent_context(
    workspace: Dict[str, Any],
    project: Optional[PptProject] = None,
) -> Dict[str, Any]:
    """根据 workspace + 当前项目生成 Agent 注入上下文。"""
    ws = dict(workspace or {})
    project_id = str(ws.get("current_project_id") or "").strip()
    project_title = str(ws.get("current_project_title") or "").strip()
    if not project_id:
        return {
            "chat_key": "",
            "title": "",
            "plain_text": "当前未打开 PPT 项目。可通过 PPT Studio 新建或打开项目。",
        }

    chat_key = f"ppt:{project_id}"
    title = project_title or "未命名演示文稿"
    slide_count = project.slide_count if project else 0
    state = str((project.meta or {}).get("editor_state") if project else "blank")

    plain = (
        f"【PPT 项目 · Phase 2】\n"
        f"- 标识: {chat_key}\n"
        f"- 标题: {title}\n"
        f"- 页数: {slide_count}\n"
        f"- 状态: {state}\n"
        f"- 数据: Slide Structure Model（project.json）\n"
        f"- 生成须走 Scene 流水线 ppt_generate_full，禁止直接写 pptx"
    )
    return {
        "chat_key": chat_key,
        "title": title,
        "plain_text": plain,
        "project_id": project_id,
        "slide_count": slide_count,
    }
