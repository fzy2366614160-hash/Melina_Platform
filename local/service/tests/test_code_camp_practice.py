"""场景分支：创建、读题、写回函数、自测。不碰真实题库。"""

from __future__ import annotations

import ast
import json

from app.agent.config.config_loader import AgentConfigLoader
from app.agent.tools.tool_executor import ToolExecutor
from app.agent.tools.tool_registry import ToolRegistry
from app.code_camp.practice_bank import PracticeBank, algorithm_category
from app.repositories.json_repo import JsonRepository


def _problems():
    return [
        {
            "title": "配送费",
            "grade": "简单",
            "topic": "整数加法",
            "fn_name": "delivery_fee",
            "params": ["cents"],
            "statement": "订单金额是整数分。配送费在金额上加 200 分。请返回合计分。",
            "cases": [{"args": [100], "want": 300}, {"args": [0], "want": 200}],
        },
        {
            "title": "是否还在送",
            "grade": "简单",
            "topic": "状态判断",
            "fn_name": "still_delivering",
            "params": ["status"],
            "statement": "状态是字符串。只有 delivering 表示还在送，其他状态都不是。返回布尔值。",
            "cases": [{"args": ["delivering"], "want": True}, {"args": ["done"], "want": False}],
        },
    ]


def test_algorithm_categories_stay_specific():
    assert algorithm_category("二分查找") == "二分"
    assert algorithm_category("数组、哈希表") == "哈希"
    assert algorithm_category("链表、双指针") == "链表"
    assert algorithm_category("回溯、剪枝、Catalan 数") == "回溯"
    assert algorithm_category("网格、深度优先搜索、广度优先搜索") == "图"
    assert algorithm_category("二叉树、递归") == "树"


def test_create_scenario_grade_and_reject_duplicate(tmp_path, monkeypatch):
    monkeypatch.setenv("CODE_CAMP_BANK_ROOT", str(tmp_path))
    bank = PracticeBank()
    created = bank.create_scenario(
        title="外卖配送",
        overview="从配送费到状态判断。",
        problems=_problems(),
        plan=[{"day": 1, "title": "费用", "problem_nos": ["01"], "note": "先做加法"}],
    )
    assert created["module"].endswith("_外卖配送")
    guide = tmp_path / created["module"] / "_学习计划.md"
    assert "配送费" in guide.read_text(encoding="utf-8")
    first = created["problems"][0]["path"]
    problem = bank.read_problem(first)
    assert "配送费" in problem["statement"]
    ast.parse((tmp_path / first).read_text(encoding="utf-8"))
    blank = bank.grade(first)
    assert blank["ok"] is False
    bank.save_code(first, "def delivery_fee(cents):\n    return cents + 200\n")
    passed = bank.grade(first)
    assert passed["ok"] is True
    assert passed["passed"] == 2
    assert passed["status"] == "passed"
    again = bank.read_problem(first)
    assert again["status"] == "passed"
    sample = tmp_path / created["module"] / "sample_checks.py"
    sample.write_text(
        "def binary_search(nums, target):\n    return -1\n\n"
        "def _run():\n"
        "    f = binary_search\n"
        "    _chk(f, ([5], 5), [0])\n"
        "# ==== 自测\n",
        encoding="utf-8",
    )
    rel = f"{created['module']}/sample_checks.py"
    assert bank.case_count(rel) == 1
    added = bank.append_cases(rel, [{"args": [[], 1], "want": -1}, {"args": [[1], 1], "want": 0}])
    assert added == 2
    assert bank.case_count(rel) == 3
    assert "_chk(f, ([], 1), [-1])" in sample.read_text(encoding="utf-8")
    added = bank.add_problem(
        created["module"],
        {
            "title": "超时费",
            "grade": "中等",
            "topic": "整数加法",
            "fn_name": "late_fee",
            "params": ["cents", "minutes"],
            "statement": "超时每分钟加 10 分，再加基础配送费 200 分。返回合计分。",
            "cases": [{"args": [100, 2], "want": 320}, {"args": [0, 0], "want": 200}],
        },
    )
    assert added["path"].endswith("超时费.py")
    ast.parse((tmp_path / added["path"]).read_text(encoding="utf-8"))
    titles = [item["title"] for item in bank.list_problems(created["module"])]
    assert "超时费" in titles
    modules = bank.list_modules()["modules"]
    assert modules[0]["kind"] == "scenario"
    try:
        bank.create_scenario(title="外卖配送", problems=_problems())
    except ValueError as e:
        assert "已经有场景" in str(e)
    else:
        raise AssertionError("同名场景不应覆盖")
    try:
        bank.read_problem("../outside.py")
    except ValueError as e:
        assert "无效" in str(e) or "越出" in str(e)
    else:
        raise AssertionError("应拒绝越出题库的路径")


def test_manager_tool_creates_branch(tmp_path, monkeypatch):
    monkeypatch.setenv("CODE_CAMP_BANK_ROOT", str(tmp_path))
    reg = ToolRegistry(AgentConfigLoader())
    names = {t["function"]["name"] for t in reg.build_tools_for_groups(["code_camp"], include_load_skill=False)}
    assert "code_camp_create_scenario" in names
    assert "code_camp_add_problem" in names
    knowledge = JsonRepository(str(tmp_path / "kb.json"), default_data={})
    executor = ToolExecutor(knowledge, knowledge, registry=reg, user_message="加一个外卖配送场景")
    raw = executor.execute(
        "code_camp_create_scenario",
        {"title": "外卖配送", "overview": "配送场景练习", "problems": _problems()},
    )[0]
    payload = json.loads(raw)
    assert payload["ok"] is True
    assert payload["problems"]
