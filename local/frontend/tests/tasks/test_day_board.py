"""今日任务板：归并、延续、完成与工作记录。"""

from __future__ import annotations

import os
import sys
import unittest

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(_ROOT, "shared"))

import day_board as db  # noqa: E402


SAMPLE = """1.信息公开业务对接（工作）
2.资料管理，测试一下，提测（工作）
3.blueprint修改，提交上去（工作）
4.狗子监控完成
5.英语模块优化
6.3D打印机修复
7.任务模块优化
8.数字人嵌入，以及人性化ai交流方案
9.自己制定一个prd，利用神农测试平台搞一个方案"""


class DayBoardTests(unittest.TestCase):
    def test_match_existing_module_as_subtask(self) -> None:
        data = {
            "tasks": [
                {
                    "id": "task_info",
                    "title": "信息公开模块开发",
                    "kind": "company",
                    "todo_category": "work",
                    "progress": 20,
                    "is_completed": False,
                    "subtasks": [],
                }
            ]
        }
        result = db.ingest_day_list(data, SAMPLE, "2026-10-19")
        actions = {a["title"]: a for a in result["actions"]}
        first = actions["信息公开业务对接"]
        self.assertEqual(first["action"], "ask")
        self.assertEqual(len(data["tasks"]), 10)
        parent = data["tasks"][0]
        self.assertEqual(parent["subtasks"], [])
        self.assertTrue(data["inbox_questions"])

    def test_untagged_is_not_work(self) -> None:
        data = {"tasks": []}
        db.ingest_day_list(data, "1.狗子监控完成", "2026-10-19")
        task = data["tasks"][0]
        self.assertEqual(task["todo_category"], "misc")
        self.assertFalse(db._is_work_node(task))

    def test_carry_unfinished_to_next_day(self) -> None:
        data = {"tasks": []}
        db.ingest_day_list(data, "1.英语模块优化", "2026-10-19")
        board = db.list_today(data, "2026-10-20")
        self.assertEqual(len(board["rows"]), 1)
        self.assertTrue(board["rows"][0]["carried"])
        self.assertFalse(board["rows"][0]["done"])

    def test_complete_utterance_closes_parent(self) -> None:
        data = {
            "tasks": [
                {
                    "id": "task_info",
                    "title": "信息公开模块开发",
                    "kind": "company",
                    "todo_category": "work",
                    "progress": 40,
                    "is_completed": False,
                    "subtasks": [],
                    "board_active": True,
                    "board_since": "2026-10-19",
                }
            ],
            "progress_logs": [],
            "work_journal": [],
        }
        result = db.complete_match(
            data,
            "编写完成信息公开模块业务依赖文档，完成任务",
            "2026-10-19",
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["action"], "complete_task")
        self.assertTrue(data["tasks"][0]["is_completed"])
        self.assertFalse(data["tasks"][0]["board_active"])
        self.assertEqual(data["progress_logs"][0]["kind"], "company")
        nxt = db.list_today(data, "2026-10-20")
        self.assertEqual(nxt["rows"], [])
        same_day = db.list_today(data, "2026-10-19")
        self.assertEqual(len(same_day["rows"]), 1)
        self.assertTrue(same_day["rows"][0]["done"])

    def test_partial_note_keeps_task_and_marks_work(self) -> None:
        data = {
            "tasks": [
                {
                    "id": "task_info",
                    "title": "信息公开模块开发",
                    "kind": "company",
                    "todo_category": "work",
                    "progress": 30,
                    "is_completed": False,
                    "board_active": True,
                    "board_since": "2026-10-18",
                    "subtasks": [],
                }
            ],
            "progress_logs": [],
            "work_journal": [],
        }
        note = "系统性调查PC端信息公开功能，调查需求原型设计，整理业务、对接问题。"
        result = db.log_work(data, note, "2026-10-19")
        self.assertTrue(result["work"])
        self.assertFalse(data["tasks"][0]["is_completed"])
        self.assertEqual(data["tasks"][0]["progress"], 30)
        self.assertEqual(data["progress_logs"][0]["note"], note)
        board = db.list_today(data, "2026-10-20")
        self.assertEqual(board["rows"][0]["task_id"], "task_info")
        self.assertTrue(board["rows"][0]["carried"])

    def test_non_work_note_skips_report_log(self) -> None:
        data = {"tasks": [], "progress_logs": [], "work_journal": []}
        db.log_work(data, "给狗子换了牵引绳", "2026-10-19", work=False)
        self.assertEqual(data["progress_logs"], [])
        self.assertEqual(len(data["work_journal"]), 1)
        self.assertFalse(data["work_journal"][0]["work"])

    def test_ambiguous_match_creates_new(self) -> None:
        data = {
            "tasks": [
                {"id": "a", "title": "信息公开模块开发", "progress": 0, "is_completed": False, "subtasks": []},
                {"id": "b", "title": "信息公开测试环境", "progress": 0, "is_completed": False, "subtasks": []},
            ]
        }
        result = db.ingest_day_list(data, "1.信息公开业务对接（工作）", "2026-10-19")
        self.assertEqual(result["actions"][0]["action"], "ask")
        self.assertEqual(len(data["tasks"]), 3)
        self.assertTrue(data["tasks"][2].get("inbox"))

    def test_plan_title_is_kept_and_asked(self) -> None:
        data = {"tasks": []}
        result = db.ingest_day_list(
            data,
            "1.英语口语到能开会",
            project_name="实时联网",
            plan_titles=["英语口语到能开会"],
        )
        self.assertEqual(result["actions"][0]["action"], "ask")
        self.assertEqual(len(data["tasks"]), 1)
        self.assertTrue(data["tasks"][0]["inbox"])
        self.assertNotEqual(data["tasks"][0]["kind"], "company")

    def test_create_stamps_project(self) -> None:
        data = {"tasks": []}
        result = db.ingest_day_list(data, "1.写周报", project_name="实时联网", plan_titles=["英语口语"])
        self.assertEqual(result["actions"][0]["action"], "create")
        self.assertEqual(data["tasks"][0]["project_name"], "实时联网")
        self.assertTrue(data["tasks"][0]["inbox"])
        self.assertEqual(data["tasks"][0]["kind"], "normal")

    def test_log_completed_closes_open_task(self) -> None:
        data = {
            "tasks": [
                {
                    "id": "t1",
                    "title": "信息公开周报整理",
                    "progress": 0,
                    "is_completed": False,
                    "subtasks": [],
                    "board_active": True,
                }
            ],
            "progress_logs": [],
            "work_journal": [],
        }
        result = db.log_work(data, "信息公开周报整理", completed=True)
        self.assertEqual(result.get("action"), "complete_task")
        self.assertTrue(data["tasks"][0]["is_completed"])

    def test_gong_marker_is_work_but_not_company_ledger(self) -> None:
        data = {"tasks": []}
        result = db.capture_inbox(data, "回客户邮件(工)\n晚上跑步\n写方案 工作")
        self.assertEqual(result["count"], 3)
        by_title = {t["title"]: t for t in data["tasks"]}
        self.assertEqual(by_title["回客户邮件"]["todo_category"], "work")
        self.assertEqual(by_title["回客户邮件"]["kind"], "normal")
        self.assertTrue(by_title["回客户邮件"]["inbox"])
        self.assertEqual(by_title["晚上跑步"]["todo_category"], "misc")
        self.assertEqual(by_title["写方案"]["todo_category"], "work")

    def test_instruction_line_marks_previous_items_and_is_not_a_task(self) -> None:
        data = {"tasks": []}
        result = db.capture_inbox(data, "回邮件\n跑步\n写方案\n以上都是工作任务")
        self.assertEqual(result["count"], 3)
        titles = [task["title"] for task in data["tasks"]]
        self.assertNotIn("以上都是工作任务", titles)
        self.assertTrue(all(task["todo_category"] == "work" for task in data["tasks"]))

    def test_first_lines_qualifier_does_not_mark_the_rest(self) -> None:
        data = {"tasks": []}
        db.capture_inbox(data, "回邮件\n写方案\n晚上跑步\n前两条是工作")
        by_title = {task["title"]: task for task in data["tasks"]}
        self.assertEqual(by_title["回邮件"]["todo_category"], "work")
        self.assertEqual(by_title["写方案"]["todo_category"], "work")
        self.assertEqual(by_title["晚上跑步"]["todo_category"], "misc")

    def test_expanded_title_is_kept_and_qualifier_still_dropped(self) -> None:
        data = {"tasks": []}
        result = db.capture_items(
            data,
            [
                {"title": "回复客户邮件", "raw": "回邮件", "work": False},
                {"title": "以上都是工作任务", "raw": "以上都是工作任务", "work": False},
            ],
        )
        self.assertEqual(result["count"], 1)
        self.assertEqual(data["tasks"][0]["title"], "回复客户邮件")
        self.assertEqual(data["tasks"][0]["content"], "回邮件")
        self.assertEqual(data["tasks"][0]["todo_category"], "work")

    def test_rewrite_replaces_the_same_task(self) -> None:
        data = {
            "tasks": [
                {
                    "id": "lic",
                    "title": "办理纸质驾照",
                    "progress": 0,
                    "is_completed": False,
                    "progress_history": [],
                    "subtasks": [],
                }
            ]
        }
        result = db.rewrite_task(data, "lic", "在12123线上办理驾照", "查过流程，线上就能办")
        self.assertEqual(result["action"], "rewrite")
        self.assertEqual(len(data["tasks"]), 1)
        self.assertEqual(data["tasks"][0]["title"], "在12123线上办理驾照")
        self.assertFalse(data["tasks"][0]["is_completed"])
        self.assertEqual(data["tasks"][0]["title_history"][-1]["from"], "办理纸质驾照")

    def test_plain_line_is_not_dropped(self) -> None:
        data = {"tasks": []}
        result = db.capture_inbox(data, "买菜")
        self.assertEqual(result["actions"][0]["action"], "create")
        self.assertEqual(data["tasks"][0]["title"], "买菜")

    def test_certain_parent_attaches_and_uncertain_asks(self) -> None:
        data = {
            "tasks": [
                {"id": "big", "title": "信息公开模块开发", "kind": "company", "progress": 10, "is_completed": False, "subtasks": []},
                {"id": "other", "title": "英语模块优化", "kind": "normal", "progress": 0, "is_completed": False, "subtasks": []},
            ]
        }
        certain = db.ingest_day_list(data, "1.信息公开模块开发收尾", "2026-10-19")
        self.assertEqual(certain["actions"][0]["action"], "subtask")
        self.assertEqual(certain["actions"][0]["parent_title"], "信息公开模块开发")
        unsure = db.capture_inbox(data, "对接信息公开")
        self.assertEqual(unsure["actions"][0]["action"], "create")
        hint = db.filing_hint("对接信息公开", data["tasks"], skip_id=unsure["actions"][0]["task_id"])
        self.assertEqual(hint["action"], "ask")
        self.assertGreaterEqual(len(hint["options"]), 1)

    def test_answer_keep_and_delete(self) -> None:
        data = {"tasks": []}
        created = db.capture_inbox(data, "买菜")
        task_id = created["actions"][0]["task_id"]
        question = db.queue_question(
            data,
            kind="file",
            question="归到哪一条？",
            options=[{"task_id": "x", "title": "别的"}],
            task_id=task_id,
            title="买菜",
        )
        kept = db.answer_question(data, question["id"], "")
        self.assertEqual(kept["action"], "keep")
        self.assertEqual(len(data["tasks"]), 1)
        self.assertEqual(data["inbox_questions"], [])
        removed = db.delete_task(data, task_id)
        self.assertTrue(removed["ok"])
        self.assertEqual(data["tasks"], [])


    def test_today_line_absorbs_a_matching_deferred_task(self) -> None:
        data = {
            "tasks": [
                {
                    "id": "old",
                    "title": "回客户邮件",
                    "created_at": "2026-11-20T09:00:00",
                    "start_date": "2026-11-20",
                    "end_date": "2026-11-20",
                    "progress": 40,
                    "is_completed": False,
                    "kind": "normal",
                    "todo_span": "today",
                    "content": "上次的正文",
                    "progress_history": [{"note": "写了一半", "from": 0, "to": 40}],
                },
                {
                    "id": "long",
                    "title": "开发英语学习模块",
                    "created_at": "2026-10-01T09:00:00",
                    "kind": "normal",
                    "todo_span": "long",
                    "is_completed": False,
                    "progress": 10,
                },
            ]
        }
        result = db.capture_items(data, [{"title": "回客户邮件", "raw": "回客户邮件"}], "2026-11-27")
        self.assertEqual(result["actions"][0]["action"], "merge")
        kept = [task for task in data["tasks"] if task["title"] == "回客户邮件"]
        self.assertEqual(len(kept), 1)
        self.assertNotEqual(kept[0]["id"], "old")
        self.assertEqual(kept[0]["progress"], 40)
        self.assertEqual(kept[0]["content"], "上次的正文")
        self.assertTrue(any("延期任务并入" in str(row.get("note") or "") for row in kept[0]["progress_history"]))
        self.assertEqual(db.list_bucket(kept[0], "2026-11-27"), "today")
        self.assertEqual(db.list_bucket(data["tasks"][0] if data["tasks"][0]["id"] == "long" else [t for t in data["tasks"] if t["id"] == "long"][0], "2026-11-27"), "long")
        again = db.capture_items(data, [{"title": "开发英语学习模块"}], "2026-11-27")
        self.assertEqual(again["actions"][0]["action"], "pin")
        self.assertEqual(sum(1 for task in data["tasks"] if task["title"] == "开发英语学习模块"), 1)
        self.assertEqual(db.list_bucket({"created_at": "2026-11-01T08:00:00", "title": "旧项目", "kind": "normal", "is_completed": False, "progress": 0}, "2026-11-27"), "long")


if __name__ == "__main__":
    unittest.main()
