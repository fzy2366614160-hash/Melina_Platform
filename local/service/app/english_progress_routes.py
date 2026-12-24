"""英语过滤进度。电脑和手机每过滤一个词就报到这里。"""

from __future__ import annotations

import os
import sys
from typing import Any, Dict

from fastapi import APIRouter

from app.english_workspace_store import load_active, save_active

_SHARED = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "shared"))
if _SHARED not in sys.path:
    sys.path.insert(0, _SHARED)

from english_progress import apply_progress_to_workspace, apply_report, normalize_progress

router = APIRouter(prefix="/api/english-progress", tags=["english-progress"])


def _progress_from_workspace(workspace: Dict[str, Any]) -> Dict[str, Any]:
    stored = workspace.get("english_progress") if isinstance(workspace, dict) else None
    progress = normalize_progress(stored)
    if isinstance(workspace, dict):
        if isinstance(workspace.get("wordbook_cursor"), dict) and not progress["wordbook_cursor"]:
            progress["wordbook_cursor"] = workspace.get("wordbook_cursor") or {}
        if isinstance(workspace.get("wordbook_ignore"), dict) and not progress["wordbook_ignore"]:
            progress["wordbook_ignore"] = workspace.get("wordbook_ignore") or {}
        if isinstance(workspace.get("wordbook_filter_today"), dict):
            progress["wordbook_filter_today"] = workspace.get("wordbook_filter_today") or progress["wordbook_filter_today"]
    return normalize_progress(progress)


@router.get("")
def get_english_progress() -> Dict[str, Any]:
    workspace = load_active()
    return _progress_from_workspace(workspace if isinstance(workspace, dict) else {})


@router.post("")
def post_english_progress(payload: Dict[str, Any]) -> Dict[str, Any]:
    workspace = load_active()
    if not isinstance(workspace, dict):
        workspace = {"version": 3, "words": []}
    progress = apply_report(_progress_from_workspace(workspace), payload if isinstance(payload, dict) else {})
    workspace["english_progress"] = progress
    apply_progress_to_workspace(workspace, progress)
    save_active(workspace)
    return progress
