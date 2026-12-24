"""Agent refresh_apps 统一分发（桌面端）。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional


def normalize_refresh_apps(meta: Optional[Dict[str, Any]]) -> List[str]:
    if not isinstance(meta, dict):
        return []
    apps = meta.get("refresh_apps")
    if not isinstance(apps, list):
        return []
    return [str(x).strip() for x in apps if str(x).strip()]


def dispatch_desktop_refresh(main_window: Any, apps: List[str]) -> None:
    """根据 refresh_apps 刷新已挂载应用，禁止各页面自行刷新。"""
    for app_id in apps:
        aid = str(app_id or "").strip()
        if not aid:
            continue
        if aid in ("task_mgmt", "work_system"):
            _refresh_task_mgmt(main_window, aid)
        elif aid == "news":
            _refresh_news(main_window)
        elif aid == "knowledge":
            _refresh_knowledge(main_window)
        elif aid == "scratchpad":
            _refresh_scratchpad(main_window)
        elif aid == "ppt_studio":
            _refresh_ppt_studio(main_window)
        elif aid in ("code_camp", "code_camp_language", "code_camp_practice"):
            _refresh_code_camp(main_window, aid)
        elif aid == "personal":
            _refresh_personal(main_window)
        elif aid == "english_learning":
            _refresh_english(main_window)


def _refresh_english(main_window: Any) -> None:
    from app.apps.english_learning.word_link_sync import pull_into_live

    pull_into_live()
    page = getattr(main_window, "_app_pages", {}).get("english_learning")
    refresh = getattr(page, "_refresh_all", None)
    if callable(refresh):
        try:
            refresh()
        except Exception:
            pass
    after = getattr(page, "_after_word_link_page", None)
    if callable(after):
        try:
            after()
        except Exception:
            pass


def _refresh_personal(main_window: Any) -> None:
    changed = getattr(main_window, "on_personal_changed", None)
    if callable(changed):
        changed()


def _refresh_task_mgmt(main_window: Any, app_id: str = "task_mgmt") -> None:
    tb = getattr(main_window, "_task_backend", None)
    if tb is not None:
        latest = tb.load_tasks()
        if isinstance(latest, dict):
            main_window.tasks_data = latest
    w = getattr(main_window, "_app_pages", {}).get(app_id)
    if w is not None and hasattr(w, "reload_tasks_data"):
        w.reload_tasks_data(main_window.tasks_data)
    # 日报等可能同时影响两个应用
    other = "work_system" if app_id == "task_mgmt" else "task_mgmt"
    w2 = getattr(main_window, "_app_pages", {}).get(other)
    if w2 is not None and hasattr(w2, "reload_tasks_data"):
        w2.reload_tasks_data(main_window.tasks_data)
    refresh_board = getattr(main_window, "refresh_today_board", None)
    if callable(refresh_board):
        refresh_board()
    personal = getattr(main_window, "_app_pages", {}).get("personal")
    if personal is not None and hasattr(personal, "refresh_tasks"):
        personal.refresh_tasks()


def _refresh_news(main_window: Any) -> None:
    storage = getattr(main_window, "storage", None)
    if storage is not None:
        main_window.global_observatory = storage.load_global_observatory()
    w = getattr(main_window, "_app_pages", {}).get("news")
    if w is not None and hasattr(w, "agent_refresh"):
        w.agent_refresh()


def _refresh_knowledge(main_window: Any) -> None:
    w = getattr(main_window, "_app_pages", {}).get("knowledge")
    if w is not None and hasattr(w, "agent_refresh"):
        w.agent_refresh()


def _refresh_scratchpad(main_window: Any) -> None:
    w = getattr(main_window, "_app_pages", {}).get("scratchpad")
    if w is not None and hasattr(w, "agent_refresh"):
        w.agent_refresh()


def _refresh_code_camp(main_window: Any, mode: str = "code_camp") -> None:
    w = getattr(main_window, "_app_pages", {}).get("code_camp")
    if w is not None and hasattr(w, "agent_refresh"):
        w.agent_refresh(mode)


def _refresh_ppt_studio(main_window: Any) -> None:
    w = getattr(main_window, "_app_pages", {}).get("ppt_studio")
    if w is not None and hasattr(w, "agent_refresh"):
        w.agent_refresh()
