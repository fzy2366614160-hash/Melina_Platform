import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "shared")))

from english_progress import apply_progress_to_workspace, apply_report, normalize_progress


def test_each_filtered_word_updates_cursor_and_ignore():
    first = apply_report({}, {"book_id": "cet4", "mode": "filter", "cursor": "able", "lemma": "abandon", "action": "ignore"})
    assert first["wordbook_cursor"]["cet4"]["filter"] == "able"
    assert "abandon" in first["wordbook_ignore"]["cet4"]
    second = apply_report(first, {"book_id": "cet4", "mode": "filter", "cursor": "about", "lemma": "able", "action": "yellow"})
    assert second["books"]["cet4"]["last_lemma"] == "able"
    assert any(item["lemma"] == "able" and item["fav_type"] == "yellow" for item in second["favorites"])


def test_leaving_filter_mode_marks_left_filter():
    progress = apply_report({}, {"book_id": "cet4", "cursor": "about", "left_filter": True, "action": "leave"})
    assert progress["books"]["cet4"]["left_filter"] is True


def test_progress_applies_onto_workspace():
    ws = apply_progress_to_workspace({"words": []}, apply_report({}, {
        "book_id": "cet4",
        "cursor": "able",
        "lemma": "abandon",
        "action": "red",
    }))
    assert ws["wordbook_cursor"]["cet4"]["filter"] == "able"
    assert ws["words"][0]["lemma"] == "abandon"
    assert ws["words"][0]["fav_type"] == "red"
    assert normalize_progress(None)["books"] == {}
