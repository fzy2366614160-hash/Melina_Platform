"""作息原文要能分成时间段，再铺到连续几天。"""

from __future__ import annotations

import os
import sys
import unittest
from datetime import date

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(_ROOT, "shared"))

import day_routine as rt  # noqa: E402


CURRENT_HOME = (
    "7:00-7:20起床，7:20-8:30通勤+听力，8:30-9:00制定今日计划、吃饭、休整，"
    "9:00-10:00工作，10:00-11:00边工作边过滤模式，11:00-11:30工作，"
    "11:30-12:30阅读测试或听力测试。12:30-12:50吃饭。12:50-1:30睡觉。"
    "1:30-3:00工作。3:00-4:00过滤模式+背单词。4:00-5:00写作。5:00-5:20口语练习。"
    "5:20-5:40吃饭。5:40-6:00写作。6:00-7:00背诵单词，think in English。"
    "7:00-7:30整理工作。7:30-8:30通勤+TED精听、听写、背诵。8:30-9:30休息。"
    "9:30-11:00，背诵剩余单词，TED背诵，精听。"
)

NEW_HOME = (
    "8:00-8:10起床，8:10-8:30通勤，8:30-9:00制定今日计划、吃饭、休整，"
    "9:00-10:00工作，10:00-11:00边工作边过滤模式，11:00-11:30工作，"
    "11:30-11:45回家，11:45-12:15吃饭，12:15-12:45口语真题，12:45-1:15睡觉，"
    "1:15-1:30通勤，1:30-3:00工作。3:00-4:00过滤模式+背单词。4:00-5:00写作，"
    "5:00-5:20吃饭，5:20-6:00TED背诵，6:00-7:00背诵单词+think in English，练习写作。"
    "7:00-7:30工作，7:30-8:00总结工作+单词复习。8:00-8:15通勤，8:15-9:00休息，"
    "9:00-10:20阅读试题训练，10:20-11:00休息，11:00-12:00TED听力与背诵。"
)


class DayRoutineTests(unittest.TestCase):
    def test_current_home_rolls_afternoon_hours(self) -> None:
        blocks = rt.parse_routine_text(CURRENT_HOME)
        self.assertGreaterEqual(len(blocks), 18)
        self.assertEqual(blocks[0]["start"], "07:00")
        self.assertEqual(blocks[0]["title"], "起床")
        nap = next(block for block in blocks if block["title"] == "睡觉")
        self.assertEqual((nap["start"], nap["end"]), ("12:50", "13:30"))
        self.assertEqual(blocks[-1]["start"], "21:30")
        self.assertEqual(blocks[-1]["end"], "23:00")
        self.assertIn("TED", blocks[-1]["title"])

    def test_new_home_ends_at_midnight(self) -> None:
        blocks = rt.parse_routine_text(NEW_HOME)
        self.assertEqual(blocks[0]["start"], "08:00")
        self.assertEqual(blocks[-1]["start"], "23:00")
        self.assertEqual(blocks[-1]["end"], "24:00")
        self.assertIn("TED", blocks[-1]["title"])

    def test_saved_scheme_can_fill_the_rest_of_the_week(self) -> None:
        data = {"tasks": []}
        saved = rt.save_scheme(data, CURRENT_HOME, "现在的住处")
        self.assertTrue(saved["ok"])
        friday = date(2026, 11, 27)
        applied = rt.apply_scheme(data, name="现在的住处", start="2026-11-27", days="week", today=friday)
        self.assertEqual(applied["days"], ["2026-11-27", "2026-11-28", "2026-11-29"])
        day = rt.day_plan(data, "2026-11-28")
        self.assertEqual(day["blocks"][0]["title"], "起床")
        self.assertEqual(day["scheme_name"], "现在的住处")
        again = rt.apply_scheme(data, scheme_id=saved["scheme_id"], start="2026-11-30", days=7, today=friday)
        self.assertEqual(len(again["days"]), 7)
        self.assertEqual(rt.day_plan(data, "2026-12-06")["blocks"][-1]["end"], "23:00")


if __name__ == "__main__":
    unittest.main()
