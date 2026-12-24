"""个人系统工具与删除保护。"""

from __future__ import annotations

import json

from app.agent.config.config_loader import AgentConfigLoader
from app.agent.skills.skill_registry import SkillRegistry
from app.agent.tools.tool_executor import ToolExecutor
from app.agent.tools.tool_registry import ToolRegistry
from app.repositories.json_repo import JsonRepository


class _MemRepo:
    def __init__(self, data):
        self.data = data

    def load(self):
        return self.data

    def save(self, d):
        self.data = d
        return d


def _setup(tmp_path):
    reg = ToolRegistry(AgentConfigLoader())
    personal = JsonRepository(str(tmp_path / "personal.json"), default_data={})
    tasks = _MemRepo({"version": 1, "tasks": []})

    def ex(msg):
        return ToolExecutor(tasks, personal, personal_repo=personal, registry=reg, user_message=msg)

    return reg, personal, tasks, ex


def test_digital_human_has_personal_tools():
    loader = AgentConfigLoader()
    reg = ToolRegistry(loader)
    names = {t["function"]["name"] for t in reg.build_tools_for_groups(loader.app_layer("digital_human")["tool_groups"])}
    assert {"mcp_personal_plan_create", "mcp_tasks_list_today", "mcp_kb_search"} <= names
    assert reg.risk_of("mcp_personal_plan_delete") == "delete"
    assert reg.risk_of("mcp_tasks_ingest_day_list") == "write"


def test_trigger_autoloads_planning_skill():
    loader = AgentConfigLoader()
    names = {"mcp_personal_plan_create", "mcp_personal_get"}
    assert "personal_planning" in SkillRegistry(loader).match_triggers("digital_human", "帮我规划一下今年的目标", names)


def test_step_to_task_links_task(tmp_path):
    _reg, personal, tasks, ex = _setup(tmp_path)
    r, _ = ex("建计划").execute("mcp_personal_plan_create", {"title": "英语口语", "steps": [{"title": "每天跟读"}]})
    plan_id = json.loads(r)["plan_id"]
    step_id = personal.load()["plans"][0]["steps"][0]["id"]
    r, apps = ex("建成任务").execute("mcp_personal_step_to_task", {"plan_id": plan_id, "step_id": step_id})
    task_id = json.loads(r)["task_id"]
    assert tasks.data["tasks"][0]["id"] == task_id
    assert personal.load()["plans"][0]["steps"][0]["task_id"] == task_id
    assert "task_mgmt" in apps


def test_delete_requires_user_intent_and_confirm(tmp_path):
    _reg, personal, _tasks, ex = _setup(tmp_path)
    r, _ = ex("建计划").execute("mcp_personal_plan_create", {"title": "健身"})
    plan_id = json.loads(r)["plan_id"]
    r, _ = ex("这个计划不错").execute("mcp_personal_plan_delete", {"plan_id": plan_id, "confirm": True})
    assert json.loads(r)["blocked"] == "delete_not_requested"
    r, _ = ex("删掉健身计划").execute("mcp_personal_plan_delete", {"plan_id": plan_id})
    assert json.loads(r)["blocked"] == "confirm_required"
    assert len(personal.load()["plans"]) == 1
    r, _ = ex("删掉健身计划").execute("mcp_personal_plan_delete", {"plan_id": plan_id, "confirm": True})
    assert json.loads(r)["ok"] is True
    assert personal.load()["plans"] == []


def test_add_note_dedupes(tmp_path):
    _reg, personal, _tasks, ex = _setup(tmp_path)
    ex("记住").execute("mcp_personal_add_note", {"facet": "tasks", "text": "上午写代码效率高"})
    r, _ = ex("记住").execute("mcp_personal_add_note", {"facet": "tasks", "text": "上午写代码 效率高"})
    assert json.loads(r)["duplicate"] is True
    assert len(personal.load()["profile"]["facets"]["tasks"]) == 1
