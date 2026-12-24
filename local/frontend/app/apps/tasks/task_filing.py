"""随手任务的归类和记进度。提示词在 system_role，界面只负责展示结论和问题。"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from PySide2.QtCore import QThread, Signal

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def _pending_tasks(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    from app.apps.tasks.day_board_bridge import day_board

    board = day_board()
    out: List[Dict[str, Any]] = []
    for task in data.get("tasks") or []:
        if not isinstance(task, dict) or not task.get("inbox") or not task.get("needs_filing"):
            continue
        if board._open_question_for(data, task_id=str(task.get("id") or "")) is not None:
            continue
        out.append(task)
    return out


def _pending_notes(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    notes = data.get("pending_notes")
    if not isinstance(notes, list):
        return []
    return [n for n in notes if isinstance(n, dict) and str(n.get("text") or "").strip()]


def _parse_decisions(text: str) -> Optional[List[Dict[str, Any]]]:
    raw = _FENCE_RE.sub("", str(text or "").strip()).strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        payload = json.loads(raw[start : end + 1])
    except json.JSONDecodeError:
        return None
    decisions = payload.get("decisions") if isinstance(payload, dict) else None
    if not isinstance(decisions, list):
        return None
    return [item for item in decisions if isinstance(item, dict)]


def _parse_object(text: str) -> Optional[Dict[str, Any]]:
    raw = _FENCE_RE.sub("", str(text or "").strip()).strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        payload = json.loads(raw[start : end + 1])
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _open_catalog(tasks: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    catalog = []
    for task in tasks:
        if not isinstance(task, dict):
            continue
        task_id = str(task.get("id") or "")
        title = str(task.get("title") or "")
        if task_id and title and not task.get("is_completed"):
            catalog.append({"id": task_id, "title": title})
    return catalog[:40]


def interpret_new_tasks(text: str, tasks: Optional[List[Dict[str, Any]]] = None) -> Optional[List[Dict[str, Any]]]:
    """模型把一段话拆成任务，或改写同一件事。失败返回 None，调用方再按原句收下。"""
    body = str(text or "").strip()
    if not body:
        return []
    catalog = _open_catalog(tasks or [])
    known = {item["id"] for item in catalog}
    from app.common.agent.job_client import run_job_text
    from app.common.system_role import task_capture_instructions

    try:
        content = run_job_text(
            [
                {"role": "system", "content": task_capture_instructions()},
                {
                    "role": "user",
                    "content": json.dumps({"open_tasks": catalog, "text": body}, ensure_ascii=False),
                },
            ],
            scene="任务识别",
            temperature=0.2,
            max_tokens=800,
        )
    except Exception:
        return None
    payload = _parse_object(content)
    rows = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return None
    items: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = str(row.get("title") or "").strip()
        raw = str(row.get("raw") or title).strip()
        if not title and not raw:
            continue
        action = str(row.get("action") or "create")
        if action not in ("create", "rewrite"):
            action = "create"
        task_id = str(row.get("task_id") or "")
        if task_id not in known:
            task_id = ""
        options = [str(item) for item in (row.get("options") or []) if str(item) in known]
        items.append({
            "action": action,
            "title": title or raw,
            "raw": raw or title,
            "work": bool(row.get("work")),
            "task_id": task_id,
            "reason": str(row.get("reason") or "").strip(),
            "options": options[:6],
        })
    return items


def interpret_progress(text: str, tasks: List[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
    """模型把进度对到已有任务。失败返回 None。"""
    body = str(text or "").strip()
    if not body:
        return []
    catalog = _open_catalog(tasks)
    from app.common.agent.job_client import run_job_text
    from app.common.system_role import task_progress_instructions

    try:
        content = run_job_text(
            [
                {"role": "system", "content": task_progress_instructions()},
                {
                    "role": "user",
                    "content": json.dumps({"open_tasks": catalog, "text": body}, ensure_ascii=False),
                },
            ],
            scene="进度匹配",
            temperature=0.2,
            max_tokens=800,
        )
    except Exception:
        return None
    payload = _parse_object(content)
    rows = payload.get("notes") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return None
    known = {item["id"] for item in catalog}
    notes: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        note = str(row.get("text") or "").strip()
        new_title = str(row.get("title") or "").strip()
        if not note and not new_title:
            continue
        task_id = str(row.get("task_id") or "")
        if task_id not in known:
            task_id = ""
        options = [str(item) for item in (row.get("options") or []) if str(item) in known and str(item) != task_id]
        action = str(row.get("action") or "log")
        if action not in ("log", "rewrite"):
            action = "log"
        notes.append({
            "action": action,
            "text": note or new_title,
            "title": new_title,
            "task_id": task_id,
            "options": options[:6],
        })
    return notes


def _ask_model(storage: Any, tasks: List[Any], pending: List[Dict[str, Any]], notes: List[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
    if not pending and not notes:
        return None
    from app.common.agent.job_client import run_job_text
    from app.common.system_role import task_filing_instructions

    catalog = []
    for task in tasks:
        if not isinstance(task, dict) or task.get("is_completed"):
            continue
        catalog.append(
            {
                "id": task.get("id"),
                "title": task.get("title") or "",
                "kind": task.get("kind") or "",
                "inbox": bool(task.get("inbox")),
                "work": str(task.get("todo_category") or "") == "work" or task.get("kind") == "company",
            }
        )
    user = {
        "open_tasks": catalog,
        "new_items": [
            {
                "task_id": task.get("id"),
                "title": task.get("title") or "",
                "work": str(task.get("todo_category") or "") == "work",
            }
            for task in pending
        ],
        "notes": [{"note_id": note.get("id"), "text": note.get("text") or ""} for note in notes],
    }
    try:
        content = run_job_text(
            [
                {"role": "system", "content": task_filing_instructions()},
                {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
            ],
            scene="任务归类",
            temperature=0.2,
            max_tokens=800,
        )
    except Exception:
        return None
    return _parse_decisions(content)


def _option_rows(raw: Any, tasks: List[Any], *, skip_id: str = "") -> List[Dict[str, str]]:
    titles = {str(t.get("id") or ""): str(t.get("title") or "") for t in tasks if isinstance(t, dict)}
    rows: List[Dict[str, str]] = []
    if not isinstance(raw, list):
        return rows
    for item in raw:
        if isinstance(item, str):
            tid = item
            title = titles.get(tid, "")
        elif isinstance(item, dict):
            tid = str(item.get("task_id") or item.get("id") or "")
            title = str(item.get("title") or titles.get(tid) or "")
        else:
            continue
        if not tid or tid == skip_id or tid not in titles:
            continue
        rows.append({"task_id": tid, "title": title or tid})
    return rows


def _apply_task_decision(data: Dict[str, Any], task: Dict[str, Any], decision: Dict[str, Any]) -> str:
    from app.apps.tasks.day_board_bridge import day_board

    board = day_board()
    tasks = data.get("tasks") if isinstance(data.get("tasks"), list) else []
    tid = str(task.get("id") or "")
    action = str(decision.get("action") or "keep")
    if action == "attach":
        parent_id = str(decision.get("parent_id") or "")
        if parent_id and parent_id != tid and board.attach_inbox(data, tid, parent_id).get("ok"):
            return "attached"
        action = "ask"
    if action == "ask":
        options = _option_rows(decision.get("options"), tasks, skip_id=tid)
        if not options:
            options = board.filing_hint(str(task.get("title") or ""), tasks, skip_id=tid).get("options") or []
        task["needs_filing"] = False
        if not options:
            return "kept"
        question = str(decision.get("question") or "").strip() or f"「{task.get('title') or ''}」归到哪一条？"
        board.queue_question(
            data,
            kind="file",
            question=question,
            options=options,
            task_id=tid,
            title=str(task.get("title") or ""),
        )
        return "asked"
    task["needs_filing"] = False
    return "kept"


def _apply_note_decision(data: Dict[str, Any], note: Dict[str, Any], decision: Dict[str, Any]) -> str:
    from app.apps.tasks.day_board_bridge import day_board

    board = day_board()
    tasks = data.get("tasks") if isinstance(data.get("tasks"), list) else []
    text = str(note.get("text") or "").strip()
    action = str(decision.get("action") or "ask")
    parent_id = str(decision.get("parent_id") or "")
    if action in ("log", "attach") and parent_id:
        logged = board.append_task_note(data, parent_id, text)
        if logged.get("ok"):
            return "logged"
    options = _option_rows(decision.get("options"), tasks)
    if not options:
        hint = board.filing_hint(text, tasks)
        options = list(hint.get("options") or [])
        if hint.get("action") == "attach" and hint.get("parent_id"):
            logged = board.append_task_note(data, str(hint["parent_id"]), text)
            if logged.get("ok"):
                return "logged"
    if not options:
        options = [
            {"task_id": str(task.get("id") or ""), "title": str(task.get("title") or "")}
            for task in tasks
            if isinstance(task, dict) and not task.get("is_completed") and str(task.get("id") or "")
        ][:6]
    if not options:
        return "kept"
    board.queue_question(
        data,
        kind="note",
        question=str(decision.get("question") or "").strip() or "这笔记在哪一条上？",
        options=options,
        note_id=str(note.get("id") or ""),
        note=text,
        title=text,
    )
    return "asked"


def _local_task_decision(task: Dict[str, Any], tasks: List[Any]) -> Dict[str, Any]:
    from app.apps.tasks.day_board_bridge import day_board

    hint = day_board().filing_hint(str(task.get("title") or ""), tasks, skip_id=str(task.get("id") or ""))
    return {
        "task_id": task.get("id"),
        "action": hint.get("action") or "keep",
        "parent_id": hint.get("parent_id") or "",
        "options": hint.get("options") or [],
        "question": f"「{task.get('title') or ''}」归到哪一条？",
    }


def _local_note_decision(note: Dict[str, Any], tasks: List[Any]) -> Dict[str, Any]:
    from app.apps.tasks.day_board_bridge import day_board

    hint = day_board().filing_hint(str(note.get("text") or ""), tasks)
    action = "log" if hint.get("action") == "attach" else "ask"
    return {
        "note_id": note.get("id"),
        "action": action,
        "parent_id": hint.get("parent_id") or "",
        "options": hint.get("options") or [],
        "question": "这笔记在哪一条上？",
    }


def maintain(storage: Any, backend: Any = None) -> Dict[str, Any]:
    """读最新任务，归类还没处理的随手条和进度。模型不可用时按「确定才归入，否则提问」。"""
    from app.apps.tasks.day_board_bridge import day_board
    from app.common.tasks_store import load_tasks_data, save_tasks_data

    data, _src = load_tasks_data(storage, backend)
    pending = _pending_tasks(data)
    notes = _pending_notes(data)
    if not pending and not notes:
        return {"ok": True, "changed": False, "asked": 0, "attached": 0, "logged": 0}
    tasks = data.get("tasks") if isinstance(data.get("tasks"), list) else []
    decisions = _ask_model(storage, tasks, pending, notes)
    by_task = {}
    by_note = {}
    if decisions:
        for item in decisions:
            if item.get("task_id"):
                by_task[str(item.get("task_id"))] = item
            if item.get("note_id"):
                by_note[str(item.get("note_id"))] = item
    asked = attached = logged = 0
    for task in list(pending):
        decision = by_task.get(str(task.get("id") or "")) or _local_task_decision(task, tasks)
        outcome = _apply_task_decision(data, task, decision)
        if outcome == "asked":
            asked += 1
        elif outcome == "attached":
            attached += 1
    remaining_notes: List[Dict[str, Any]] = []
    for note in list(notes):
        decision = by_note.get(str(note.get("id") or "")) or _local_note_decision(note, data.get("tasks") or [])
        outcome = _apply_note_decision(data, note, decision)
        if outcome == "asked":
            asked += 1
        elif outcome == "logged":
            logged += 1
        else:
            remaining_notes.append(note)
    data["pending_notes"] = remaining_notes
    if pending or notes:
        save_tasks_data(storage, data, backend)
    return {
        "ok": True,
        "changed": bool(pending or notes),
        "asked": asked,
        "attached": attached,
        "logged": logged,
        "unplaced": len(remaining_notes),
    }


class InterpretThread(QThread):
    """添加或记进度前先问模型。界面只接收结果。"""

    done = Signal(object)
    failed = Signal(str)

    def __init__(self, mode: str, text: str, tasks: Optional[List[Dict[str, Any]]] = None) -> None:
        super().__init__()
        self._mode = mode
        self._text = text
        self._tasks = list(tasks or [])

    def run(self) -> None:
        try:
            if self._mode == "progress":
                notes = interpret_progress(self._text, self._tasks)
                self.done.emit({"mode": "progress", "notes": notes, "text": self._text})
            else:
                items = interpret_new_tasks(self._text, self._tasks)
                self.done.emit({"mode": "tasks", "items": items, "text": self._text})
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc) or "识别没有完成")


class MaintainThread(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, storage: Any, backend: Any = None) -> None:
        super().__init__()
        self._storage = storage
        self._backend = backend

    def run(self) -> None:
        try:
            self.done.emit(maintain(self._storage, self._backend))
        except Exception as exc:  # noqa: BLE001 — 归类失败要回到界面，不能把随手条弄丢
            self.failed.emit(str(exc) or "归类没有完成")
