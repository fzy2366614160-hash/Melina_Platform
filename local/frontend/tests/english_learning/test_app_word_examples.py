"""应用单词复习：例句只来自查到的句子，不会凭空编。"""

from __future__ import annotations

import unittest

from app.apps.english_learning.ai_analyzer import normalize_sentence_review
from app.apps.english_learning.widgets.app_word_study import (
    _attach_examples,
    _example_lines,
    sentences_match,
)
from app.apps.english_learning.widgets.wordbook_panel import study_copies_ready


class AppWordExampleTests(unittest.TestCase):
    def test_copy_gate_needs_three_spellings(self) -> None:
        ok, _msg = study_copies_ready("aboard aboard", "aboard")
        self.assertFalse(ok)
        ok, msg = study_copies_ready("aboard aboard aboard aboard", "aboard")
        self.assertTrue(ok)
        self.assertIn("三遍", msg)

    def test_attach_examples_keeps_the_existing_gloss(self) -> None:
        word = {"meanings": [{"pos": "adv.", "definition": "在船上", "examples": []}]}
        lines = _attach_examples(word, [{"en": "They went aboard.", "zh": "他们上了船。"}])
        self.assertEqual(lines, ["They went aboard."])
        self.assertEqual(word["meanings"][0]["definition"], "在船上")
        self.assertEqual(_example_lines(word["meanings"][0]["examples"]), ["They went aboard."])

    def test_empty_lookup_does_not_invent_a_sentence(self) -> None:
        word = {"meanings": [{"pos": "adv.", "definition": "在船上", "examples": []}]}
        self.assertEqual(_attach_examples(word, []), [])
        self.assertEqual(word["meanings"][0]["examples"], [])

    def test_sentence_review_keeps_the_original_when_no_revision(self) -> None:
        original = "She went abroad last year."
        reviewed = normalize_sentence_review(
            {"ok": False, "grammar": "时态没问题。", "usage": "", "comment": "", "revised": ""},
            original,
        )
        self.assertFalse(reviewed["ok"])
        self.assertEqual(reviewed["revised"], original)
        self.assertEqual(reviewed["grammar"], "时态没问题。")

    def test_sentence_review_uses_the_optimized_line(self) -> None:
        reviewed = normalize_sentence_review(
            {
                "ok": True,
                "grammar": "语法正确。",
                "usage": "abroad 用对了。",
                "comment": "把 went to abroad 改成 went abroad。",
                "revised": "She went abroad last year.",
            },
            "She went to abroad last year.",
        )
        self.assertEqual(reviewed["revised"], "She went abroad last year.")
        self.assertIn("abroad", reviewed["usage"])

    def test_copied_sentence_ignores_case_and_punctuation(self) -> None:
        self.assertTrue(sentences_match("they went aboard", "They went aboard."))
        self.assertFalse(sentences_match("a made up line", "They went aboard."))


if __name__ == "__main__":
    unittest.main()
