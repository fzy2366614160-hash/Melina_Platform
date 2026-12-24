"""工作系统任务操作 mixin — 供 TaskDetailView 等复用。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from PySide2.QtWidgets import QMessageBox

from app.apps.tasks.task_management_window import (
    _append_progress_history,
    _content_looks_like_html,
    _todo_category,
)
from app.common.time_utils import now_iso


class WorkSystemTaskHostMixin:
    """TaskDetailView 所需的 host 接口。"""

    _data: Dict[str, Any]
    _tasks: List[Dict[str, Any]]
    _selected_task_id: Optional[str]
    _detail_mode: bool
    _detail_save_action: Optional[Any]
    _detail_delete_action: Optional[Any]

    def _task_category_key(self, task: Dict[str, Any]) -> str:
        if task.get("kind") == "company":
            return "work"
        return _todo_category(task)

    def _ensure_meta_lists(self) -> None:
        for key in ("work_projects", "growth_categories", "misc_categories"):
            raw = self._data.get(key)
            if not isinstance(raw, list):
                self._data[key] = []
        groups = self._data.get("project_groups")
        if not isinstance(groups, list) or not groups:
            flat = [str(x).strip() for x in (self._data.get("work_projects") or []) if str(x).strip()]
            known_ops = {"安全环保", "生产技术", "实时联网", "公共服务", "生产调度", "生产技术资料"}
            ops_children = [p for p in flat if p in known_ops or p not in {"技术雷达"}]
            center_children = [p for p in flat if p == "技术雷达"]
            for p in flat:
                if p not in ops_children and p not in center_children:
                    ops_children.append(p)
            self._data["project_groups"] = [
                {"id": "grp_ops", "name": "平台运维组", "children": ops_children or flat},
                {"id": "grp_center", "name": "中心", "children": center_children},
            ]
            self._data["work_projects"] = ops_children + center_children
        for t in self._tasks:
            if t.get("kind") == "company":
                pn = str(t.get("project_name") or "").strip()
                if pn:
                    self._ensure_secondary_project(pn)
                    if not str(t.get("project_group") or "").strip():
                        t["project_group"] = self._project_group_for_name(pn)

    def _project_group_for_name(self, project_name: str) -> str:
        pn = str(project_name or "").strip()
        for g in self._data.get("project_groups") or []:
            if not isinstance(g, dict):
                continue
            children = [str(c).strip() for c in (g.get("children") or []) if str(c).strip()]
            if pn in children:
                return str(g.get("name") or "")
        return "未分类"

    def _ensure_secondary_project(self, name: str) -> None:
        name = str(name or "").strip()
        if not name:
            return
        groups = self._data.setdefault("project_groups", [])
        for g in groups:
            if not isinstance(g, dict):
                continue
            children = g.setdefault("children", [])
            if name in children:
                return
        if groups and isinstance(groups[0], dict):
            children = groups[0].setdefault("children", [])
            if name not in children:
                children.append(name)
        flat = self._data.setdefault("work_projects", [])
        if name not in flat:
            flat.append(name)

    def _meta_group_names(self) -> List[str]:
        self._ensure_meta_lists()
        out: List[str] = []
        for g in self._data.get("project_groups") or []:
            if isinstance(g, dict):
                name = str(g.get("name") or "").strip()
                if name:
                    out.append(name)
        return out or ["未分类"]

    def _meta_items_for_group(self, group_name: str) -> List[str]:
        self._ensure_meta_lists()
        gn = str(group_name or "").strip()
        for g in self._data.get("project_groups") or []:
            if isinstance(g, dict) and str(g.get("name") or "").strip() == gn:
                return [str(c).strip() for c in (g.get("children") or []) if str(c).strip()]
        return []

    def _meta_items(self, filter_key: str) -> List[str]:
        self._ensure_meta_lists()
        lk = {"work": "work_projects", "growth": "growth_categories", "misc": "misc_categories"}.get(filter_key)
        if not lk:
            return []
        return [str(x).strip() for x in (self._data.get(lk) or []) if str(x).strip()]

    def _load_rich_editor(self, editor, raw: Optional[str]) -> None:
        raw = raw or ""
        if _content_looks_like_html(raw):
            editor.load_html_from_storage(str(raw))
        else:
            editor.setPlainText(str(raw))

    def record_submission(
        self,
        task: Dict[str, Any],
        *,
        from_pct: int,
        to_pct: int,
        note: str,
        subtask_id: str = "",
        hours: float = 0,
    ) -> None:
        _append_progress_history(task, from_pct, to_pct, note)
        hist = task.get("progress_history")
        if isinstance(hist, list) and hist:
            last = hist[-1]
            if isinstance(last, dict):
                last["completed"] = int(to_pct) >= 100
                if subtask_id:
                    last["subtask_id"] = subtask_id
        if int(to_pct) >= 100 and not subtask_id:
            task["is_completed"] = True
            task["completed_at"] = now_iso()
        elif int(to_pct) < 100:
            task["is_completed"] = False
            task["completed_at"] = None
        task["progress"] = int(to_pct)
        logs = self._data.setdefault("progress_logs", [])
        if not isinstance(logs, list):
            self._data["progress_logs"] = []
            logs = self._data["progress_logs"]
        project_name = str(task.get("project_name", "") or "未分类")
        project_group = str(task.get("project_group") or "").strip() or self._project_group_for_name(project_name)
        task["project_group"] = project_group
        logs.append(
            {
                "id": f"pl_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
                "task_id": task.get("id", ""),
                "subtask_id": str(subtask_id or ""),
                "kind": task.get("kind", ""),
                "task_title": task.get("title", ""),
                "project_name": project_name,
                "project_group": project_group,
                "from": int(from_pct),
                "to": int(to_pct),
                "note": note.strip(),
                "hours": float(hours or 0),
                "at": now_iso(),
                "date": datetime.now().strftime("%Y-%m-%d"),
            }
        )

    def update_submission_after_weight_change(
        self, task: Dict[str, Any], subtask_id: str, from_pct: int, to_pct: int
    ) -> None:
        sid = str(subtask_id or "").strip()
        if not sid:
            return
        hist = task.get("progress_history")
        if isinstance(hist, list):
            for item in reversed(hist):
                if isinstance(item, dict) and str(item.get("subtask_id") or "") == sid:
                    item["from"] = int(from_pct)
                    item["to"] = int(to_pct)
                    break
        task_id = str(task.get("id", ""))
        logs = self._data.get("progress_logs") or []
        if isinstance(logs, list):
            for item in reversed(logs):
                if (
                    isinstance(item, dict)
                    and str(item.get("task_id") or "") == task_id
                    and str(item.get("subtask_id") or "") == sid
                ):
                    item["from"] = int(from_pct)
                    item["to"] = int(to_pct)
                    break

    def _delete_task(self, task: Dict[str, Any]) -> None:
        title = str(task.get("title", "未命名任务"))
        if QMessageBox.question(self, "确认", f"确定删除任务「{title}」？") != QMessageBox.Yes:
            return
        task_id = task.get("id")
        self._tasks[:] = [t for t in self._tasks if t.get("id") != task_id]
        if self._selected_task_id == task_id:
            self._detail_mode = False
            self._selected_task_id = None
            self._detail_save_action = None
            self._detail_delete_action = None
        self._save()
        self._refresh()

    def _exit_detail_mode(self) -> None:
        self._detail_mode = False
        self._selected_task_id = None
        self._detail_save_action = None
        self._detail_delete_action = None
        self._refresh()

    def _enter_detail_mode(self, task: Dict[str, Any]) -> None:
        self._selected_task_id = task.get("id")
        self._detail_save_action = None
        self._detail_delete_action = None
        self._detail_mode = True
        self._refresh()

    def _toggle_today_task(self, task: Dict[str, Any]) -> None:
        from datetime import date

        if task.get("is_today"):
            task["is_today"] = False
        else:
            td = date.today().isoformat()
            task["is_today"] = True
            task["today_date"] = td
            task["start_date"] = td
            task["end_date"] = td
        task["updated_at"] = now_iso()
        self._save()
        self._refresh()
