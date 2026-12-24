import json
import os
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.data_layout import DataLayout


class TasksRepository:
    def __init__(self, layout: Optional[DataLayout] = None) -> None:
        self._layout = layout or DataLayout()
        self.data_dir = os.path.dirname(self._layout.task_mgmt_tasks())
        self.tasks_path = self._layout.task_mgmt_tasks()
        backend_dir = os.path.abspath(os.path.join(self._layout.root, ".."))
        project_root = os.path.abspath(os.path.join(backend_dir, ".."))
        self.legacy_tasks_path = os.path.join(project_root, "data", "tasks.json")

    def _default(self) -> Dict[str, Any]:
        return {"version": 1, "tasks": []}

    def _normalize_task(self, task: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(task or {})
        kind = str(out.get("kind", "normal") or "normal")
        if kind not in ("daily", "company", "normal"):
            kind = "normal"
        out["kind"] = kind
        out["id"] = str(out.get("id", "") or "")
        out["title"] = str(out.get("title", "") or "")
        out["content"] = str(out.get("content", "") or "")
        out["created_at"] = str(out.get("created_at", "") or "")
        out["updated_at"] = str(out.get("updated_at", "") or "")
        if kind == "daily":
            out["weekly_target"] = max(1, int(out.get("weekly_target", 1) or 1))
            out["weekly_done"] = max(0, int(out.get("weekly_done", 0) or 0))
            out["week_key"] = str(out.get("week_key", "") or "")
        else:
            out["project_name"] = str(out.get("project_name", "") or "")
            out["category"] = str(out.get("category", "") or "")
            out["urgency"] = str(out.get("urgency", "一般") or "一般")
            out["start_date"] = str(out.get("start_date", "") or "")
            out["end_date"] = str(out.get("end_date", "") or "")
            out["progress"] = max(0, min(100, int(out.get("progress", 0) or 0)))
            out["is_completed"] = bool(out.get("is_completed", out["progress"] >= 100))
            if out["is_completed"] and not out.get("completed_at"):
                out["completed_at"] = out.get("updated_at", "")
            if not out["is_completed"]:
                out["completed_at"] = out.get("completed_at") or None
            ph = out.get("progress_history")
            if not isinstance(ph, list):
                ph = []
            normalized_ph: List[Dict[str, Any]] = []
            for it in ph:
                if not isinstance(it, dict):
                    continue
                one = {
                    "from": max(0, min(100, int(it.get("from", 0) or 0))),
                    "to": max(0, min(100, int(it.get("to", 0) or 0))),
                    "note": str(it.get("note", "") or ""),
                    "at": str(it.get("at", "") or ""),
                }
                if "completed" in it:
                    one["completed"] = bool(it.get("completed"))
                normalized_ph.append(one)
            out["progress_history"] = normalized_ph
        return out

    def _backfill_progress_logs_from_history(self, payload: Dict[str, Any]) -> None:
        logs = payload.get("progress_logs")
        if not isinstance(logs, list) or logs:
            return
        tasks = payload.get("tasks")
        if not isinstance(tasks, list):
            return
        out: List[Dict[str, Any]] = []
        seq = 0
        for t in tasks:
            if not isinstance(t, dict):
                continue
            kind = str(t.get("kind", "") or "")
            if kind not in ("company", "normal", "daily"):
                continue
            hist = t.get("progress_history")
            if not isinstance(hist, list):
                continue
            for h in hist:
                if not isinstance(h, dict):
                    continue
                at = str(h.get("at", "") or "")
                day = at[:10] if len(at) >= 10 else ""
                seq += 1
                out.append(
                    {
                        "id": f"pl_backfill_{seq:06d}",
                        "task_id": str(t.get("id", "") or ""),
                        "kind": kind,
                        "task_title": str(t.get("title", "") or ""),
                        "project_name": str(t.get("project_name", "") or t.get("category", "") or ""),
                        "from": max(0, min(100, int(h.get("from", 0) or 0))),
                        "to": max(0, min(100, int(h.get("to", 0) or 0))),
                        "note": str(h.get("note", "") or ""),
                        "at": at,
                        "date": day,
                    }
                )
        if out:
            out.sort(key=lambda x: str(x.get("at", "")))
            payload["progress_logs"] = out

    def _normalize_payload(self, data: Dict[str, Any]) -> Dict[str, Any]:
        payload = dict(data or {})
        payload.setdefault("version", 1)
        payload["version"] = int(payload.get("version", 1) or 1)
        tasks = payload.get("tasks")
        if not isinstance(tasks, list):
            tasks = []
        payload["tasks"] = [self._normalize_task(t) for t in tasks if isinstance(t, dict)]
        for k in ("progress_logs", "daily_reports", "report_generation_logs"):
            v = payload.get(k)
            payload[k] = v if isinstance(v, list) else []
        pt = payload.get("periodic_tasks")
        payload["periodic_tasks"] = pt if isinstance(pt, list) else []
        for k in ("work_projects", "project_groups", "work_project_meta", "growth_categories", "misc_categories"):
            v = payload.get(k)
            if v is not None and not isinstance(v, list):
                payload[k] = []
        self._backfill_progress_logs_from_history(payload)
        return payload

    def _read_existing_payload(self) -> Dict[str, Any]:
        if not os.path.exists(self.tasks_path):
            return self._default()
        try:
            with open(self.tasks_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else self._default()
        except Exception:
            return self._default()

    def _backup_current_file(self) -> None:
        if not os.path.exists(self.tasks_path):
            return
        backup_dir = self._layout.task_mgmt_backups_dir()
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = os.path.join(backup_dir, f"tasks_{ts}.json")
        try:
            with open(self.tasks_path, "r", encoding="utf-8") as src:
                content = src.read()
            with open(backup_path, "w", encoding="utf-8") as dst:
                dst.write(content)
        except Exception:
            return
        try:
            files = sorted(
                [x for x in os.listdir(backup_dir) if x.startswith("tasks_") and x.endswith(".json")],
                reverse=True,
            )
            for old in files[30:]:
                try:
                    os.remove(os.path.join(backup_dir, old))
                except Exception:
                    pass
        except Exception:
            pass

    def load(self) -> Dict[str, Any]:
        if not os.path.exists(self.tasks_path):
            flat_legacy = os.path.join(self._layout.root, "tasks.json")
            for legacy_path in (self.legacy_tasks_path, flat_legacy):
                if os.path.exists(legacy_path):
                    try:
                        with open(legacy_path, "r", encoding="utf-8") as f:
                            legacy = json.load(f)
                        migrated = self.save(legacy if isinstance(legacy, dict) else self._default())
                        return migrated
                    except Exception:
                        pass
            d = self._default()
            self.save(d)
            return d
        try:
            with open(self.tasks_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = self._default()
        if not isinstance(data, dict):
            data = self._default()
        return self._normalize_payload(data)

    def save(self, data: Dict[str, Any]) -> Dict[str, Any]:
        raw = dict(data or {})
        if not all(k in raw for k in ("progress_logs", "daily_reports", "report_generation_logs")):
            existing = self._read_existing_payload()
            for k in ("progress_logs", "daily_reports", "report_generation_logs"):
                if k not in raw and isinstance(existing.get(k), list):
                    raw[k] = existing.get(k)
        payload = self._normalize_payload(raw)
        self._backup_current_file()
        with open(self.tasks_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return payload
