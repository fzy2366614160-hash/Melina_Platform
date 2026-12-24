"""代码训练营每日出题：到点、学习日、以及按日期错开抽题。"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(_ROOT, "shared"))

import code_camp_daily as daily  # noqa: E402


def _bank():
    path = os.path.join(_ROOT, "shared", "service", "app", "code_camp", "practice_bank.py")
    spec = importlib.util.spec_from_file_location("practice_bank_daily_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DailyScheduleTests(unittest.TestCase):
    def test_before_pick_time_does_nothing(self) -> None:
        state = daily.default_state()
        now = datetime(2026, 11, 19, 8, 59)
        self.assertEqual(daily.pending_actions(state, now), [])

    def test_after_pick_time_asks_to_pick(self) -> None:
        state = daily.default_state()
        now = datetime(2026, 11, 19, 9, 0)
        self.assertEqual(daily.pending_actions(state, now), ["pick"])

    def test_after_both_times_picks_before_grade(self) -> None:
        state = daily.default_state()
        now = datetime(2026, 11, 19, 22, 0)
        self.assertEqual(daily.pending_actions(state, now), ["pick"])
        picked = daily.apply_pick(state, "2026-11-19", {"algorithm": [{"path": "a.py", "title": "甲"}]})
        self.assertEqual(daily.pending_actions(picked, now), ["grade"])

    def test_weekday_off_and_already_done(self) -> None:
        state = daily.default_state()
        state["schedule"]["weekdays"] = [1]
        thursday = datetime(2026, 11, 19, 10, 0)
        self.assertEqual(thursday.isoweekday(), 4)
        self.assertEqual(daily.pending_actions(state, thursday), [])
        done = daily.apply_pick(daily.default_state(), "2026-11-19", {"scenario": [{"path": "b.py", "title": "乙"}]})
        done = daily.apply_grades(done, [{"path": "b.py", "ok": True, "passed": 2, "total": 2}])
        self.assertEqual(daily.pending_actions(done, datetime(2026, 11, 19, 22, 0)), [])
        self.assertEqual(done["today"]["tasks"][0]["status"], "passed")

    def test_note_and_chat_stay_in_the_plan(self) -> None:
        state = daily.apply_pick(
            daily.default_state(),
            "2026-11-19",
            {"algorithm": [{"path": "a.py", "title": "甲"}]},
        )
        state = daily.set_note(state, "先看边界。")
        state = daily.append_message(state, "user", "这道题看什么？")
        state = daily.append_message(state, "coach", "先看空数组。")
        again = daily.normalize(state)
        self.assertEqual(again["today"]["note"], "先看边界。")
        self.assertEqual(len(again["messages"]), 2)
        fresh = daily.apply_pick(again, "2026-11-20", {"scenario": [{"path": "b.py", "title": "乙"}]})
        self.assertEqual(fresh["today"]["note"], "")
        self.assertEqual(len(fresh["messages"]), 2)

    def test_waiting_does_not_count_as_picked(self) -> None:
        state = daily.mark_waiting(daily.default_state(), ["pick"], datetime(2026, 11, 19, 9, 5))
        self.assertFalse(state["today"]["picked"])
        self.assertEqual(state["queue"][0]["status"], "waiting_backend")
        self.assertEqual(daily.pending_actions(state, datetime(2026, 11, 19, 9, 6)), ["pick"])

    def test_pick_rotates_by_date(self) -> None:
        bank = _bank()
        root = Path(tempfile.mkdtemp())
        items = []
        for name in ("00_算法", "12_场景"):
            for no in ("01", "02", "03"):
                items.append(
                    {
                        "module": name,
                        "no": no,
                        "path": f"{name}/{no}.py",
                        "title": no,
                        "kind": "code",
                        "status": "todo",
                    }
                )
        (root / "_题库索引.json").write_text(json.dumps({"items": items}), encoding="utf-8")
        first = bank.PracticeBank(root).pick_daily(1, 1)
        self.assertEqual(len(first["algorithm"]), 1)
        self.assertTrue(first["algorithm"][0]["module"].startswith("00_"))
        self.assertFalse(first["scenario"][0]["module"].startswith("00_"))
        ordinal = datetime.now().date().toordinal()
        self.assertEqual(first["algorithm"][0]["no"], ("01", "02", "03")[ordinal % 3])


if __name__ == "__main__":
    unittest.main()
