"""本地题库索引：目录和打开题目不走网络。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(_ROOT, "shared"))

import code_camp_index as index  # noqa: E402


class LocalIndexTests(unittest.TestCase):
    def test_categories_match_the_bank_rules(self) -> None:
        self.assertEqual(index.algorithm_category("二分查找"), "二分")
        self.assertEqual(index.algorithm_category("数组、哈希表"), "哈希")
        self.assertEqual(index.algorithm_category("链表、双指针"), "链表")
        self.assertEqual(index.algorithm_category("二叉树、递归"), "树")

    def test_modules_and_problem_come_from_the_local_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = "00_普通算法"
            folder = root / module
            folder.mkdir()
            rel = module + "/0001_two.py"
            (folder / "0001_two.py").write_text(
                '"""两数之和\n"""\n'
                "# ==== 待实现（只改这里的函数体，别动下面的自测） ====\n"
                "def two_sum(nums, target):\n"
                "    pass\n\n"
                "# ==== 自测（由训练营管理者生成，可随意修改） ====\n",
                encoding="utf-8",
            )
            (root / "_题库索引.json").write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "kind": "code",
                                "module": module,
                                "path": rel.replace("/", "\\"),
                                "no": "0001",
                                "title": "两数之和",
                                "topic": "数组、哈希表",
                                "status": "todo",
                                "grade": "简单",
                                "required_fn": "two_sum",
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            payload = index.modules_payload(root)
            self.assertIsNotNone(payload)
            self.assertEqual(payload["modules"][0]["id"], module)
            self.assertEqual(payload["modules"][0]["categories"][0]["id"], "哈希")
            rows = index.list_problems(module, root)
            self.assertEqual(rows[0]["title"], "两数之和")
            problem = index.read_problem(rel, root)
            self.assertIn("两数之和", problem["statement"])
            self.assertIn("def two_sum", problem["code"])
            self.assertTrue(problem["editable"])

    def test_today_plan_picks_the_latest_name_without_listing_every_stat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = root / "_每日计划"
            plan.mkdir()
            (plan / "2020-01-01.md").write_text("旧计划", encoding="utf-8")
            (plan / "2024-06-02.md").write_text("较新的计划", encoding="utf-8")
            (root / "_题库索引.json").write_text(json.dumps({"items": []}), encoding="utf-8")
            payload = index.modules_payload(root)
            self.assertIn("较新的计划", payload["today"]["excerpt"])

    def test_missing_index_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(index.modules_payload(Path(tmp)))
            self.assertIsNone(index.read_problem("00_普通算法/a.py", Path(tmp)))


if __name__ == "__main__":
    unittest.main()
