"""轻量整理场景只准备材料，不改任务。"""

from app.agent.tools.scene_tools import build_work_task_brief


def test_tidy_lists_company_and_inbox_without_completed() -> None:
    data = {
        "tasks": [
            {"id": "big", "kind": "company", "title": "信息公开模块开发", "project_name": "实时联网", "progress": 20},
            {"id": "done", "kind": "company", "title": "已完成的周报", "progress": 100, "is_completed": True},
            {"id": "note", "kind": "normal", "inbox": True, "title": "回客户邮件", "todo_category": "work", "progress": 0},
        ]
    }
    text = build_work_task_brief(data, "tidy")
    assert "信息公开模块开发" in text
    assert "回客户邮件" in text
    assert "已完成的周报" not in text


def test_overdue_only_past_company_tasks() -> None:
    data = {
        "tasks": [
            {"id": "late", "kind": "company", "title": "过期对接", "end_date": "2020-01-01", "progress": 10},
            {"id": "soon", "kind": "company", "title": "还没到期", "end_date": "2999-01-01", "progress": 10},
            {"id": "inbox", "inbox": True, "title": "随手过期", "end_date": "2020-01-01", "progress": 0},
        ]
    }
    text = build_work_task_brief(data, "overdue")
    assert "过期对接" in text
    assert "还没到期" not in text
    assert "随手过期" not in text
