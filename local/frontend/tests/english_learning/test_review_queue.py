"""单词复习队列：最多 10 个，不会放回候选池再等概率补到队尾。"""

from __future__ import annotations

import random
import unittest

from app.apps.english_learning.widgets.app_word_study import (
    REVIEW_QUEUE_LIMIT,
    _blocked_review,
    _split_sentences,
    drop_head_and_fill,
    rotate_unknown,
    top_up_review_queue,
)


def _words(*names: str, status: str = "todo") -> list:
    return [{"lemma": name, "study": {"status": status}} for name in names]


class ReviewQueueTests(unittest.TestCase):
    def test_queue_caps_at_ten_and_skips_passed_or_submitted(self) -> None:
        selected = _words(*(f"w{i}" for i in range(15)))
        selected[0]["study"]["status"] = "pending"
        selected[1]["study"]["status"] = "queued"
        queue = top_up_review_queue(selected, [], {"w2"}, rng=random.Random(2))
        self.assertEqual(len(queue), REVIEW_QUEUE_LIMIT)
        self.assertEqual(len(set(queue)), REVIEW_QUEUE_LIMIT)
        self.assertTrue({"w0", "w1", "w2"}.isdisjoint(queue))

    def test_existing_order_stays_when_the_queue_is_already_full(self) -> None:
        selected = _words("b", "a", "c", "d")
        again = top_up_review_queue(selected, ["b", "a", "c"], set(), rng=random.Random(1))
        self.assertEqual(again[:3], ["b", "a", "c"])
        self.assertEqual(again[3:], ["d"])

    def test_unknown_pops_the_head_and_appends_one_pool_word(self) -> None:
        selected = _words("a", "b", "c", "d", "e")
        queue = ["a", "b", "c"]
        nxt = rotate_unknown(selected, queue, set(), rng=random.Random(0))
        self.assertEqual(nxt[0], "b")
        self.assertEqual(len(nxt), 3)
        self.assertIn(nxt[-1], {"a", "d", "e"})
        self.assertNotIn(nxt[-1], {"b", "c"})

    def test_returned_word_can_be_drawn_again(self) -> None:
        selected = _words("a", "b", "c", "d", "e")
        tails = set()
        for seed in range(40):
            nxt = rotate_unknown(selected, ["a", "b", "c"], set(), rng=random.Random(seed))
            self.assertEqual(nxt[:2], ["b", "c"])
            tails.add(nxt[-1])
        self.assertIn("a", tails)
        self.assertGreater(len(tails), 1)

    def test_only_remaining_word_comes_back_to_the_tail(self) -> None:
        selected = _words("only", "other")
        nxt = rotate_unknown(selected, ["only", "other"], set(), rng=random.Random(0))
        self.assertEqual(nxt, ["other", "only"])

    def test_passed_word_leaves_and_the_queue_refills(self) -> None:
        selected = _words(*(f"w{i}" for i in range(12)))
        queue = [f"w{i}" for i in range(10)]
        nxt = drop_head_and_fill(selected[1:], queue, {"w0"}, rng=random.Random(0))
        self.assertNotIn("w0", nxt)
        self.assertEqual(nxt[0], "w1")
        self.assertEqual(len(nxt), REVIEW_QUEUE_LIMIT)
        self.assertTrue(set(nxt[9:]).issubset({"w10", "w11"}))

    def test_blocked_and_blank_lines(self) -> None:
        self.assertTrue(_blocked_review({"lemma": "ab", "study": {"status": "pending"}}, set()))
        self.assertTrue(_blocked_review({"lemma": "ab", "study": {"status": "todo"}}, {"ab"}))
        self.assertFalse(_blocked_review({"lemma": "ab", "study": {"status": "rejected"}}, set()))
        self.assertEqual(_split_sentences("  One.\n\nTwo.\none."), ["One.", "Two."])


if __name__ == "__main__":
    unittest.main()
