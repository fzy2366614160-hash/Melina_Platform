# -*- coding: utf-8 -*-
"""题库重叠：没主题名的重复小题要认出来，同一主题题目不同则取并集。"""

import sys
from pathlib import Path

_PYSIDE = str(Path(__file__).resolve().parents[2])
sys.path.insert(0, _PYSIDE)

from app.apps.english_learning.bank_merge import (
    merge_speaking_collections,
    merge_topic_questions,
    merge_writing_collections,
)


def _history():
    return {
        "id": "h",
        "title": "History",
        "questions": [
            "Do you like history?",
            "Did you study history at school?",
        ],
    }


def test_site_without_topic_name_is_duplicate():
    topics = [_history()]
    stats = merge_topic_questions(topics, [{
        "title": "",
        "questions": [
            "Do you like history?",
            "Did you study history at school?",
        ],
    }])
    assert stats["added_topics"] == 0
    assert stats["added_questions"] == 0
    assert stats["duplicate_questions"] == 2
    assert len(topics) == 1
    assert topics[0]["confirmed"] is True


def test_same_topic_takes_the_union():
    topics = [_history()]
    stats = merge_topic_questions(topics, [{
        "title": "History",
        "questions": [
            "Do you like history?",
            "Which historical period interests you?",
        ],
    }])
    assert stats["added_questions"] == 1
    assert stats["duplicate_questions"] == 1
    assert topics[0]["questions"] == [
        "Do you like history?",
        "Did you study history at school?",
        "Which historical period interests you?",
    ]


def test_loose_new_question_joins_the_overlapping_topic():
    topics = [_history()]
    merge_topic_questions(topics, [{
        "title": "",
        "questions": [
            "do you like history?",
            "Which historical period interests you?",
        ],
    }])
    assert "Which historical period interests you?" in topics[0]["questions"]
    assert len(topics) == 1


def test_two_sources_in_one_pass_do_not_fork_history():
    topics = []
    stats = merge_topic_questions(topics, [
        {
            "title": "History",
            "questions": ["Do you like history?", "Did you study history at school?"],
        },
        {
            "title": "",
            "questions": [
                "Do you like history?",
                "Did you study history at school?",
                "Which historical period interests you?",
            ],
        },
    ])
    assert stats["added_topics"] == 1
    assert len(topics) == 1
    assert len(topics[0]["questions"]) == 3
    assert stats["duplicate_questions"] == 2


def test_default_mark_still_matches_the_topic():
    topics = [{
        "id": "h",
        "title": "History (Default)",
        "questions": ["Do you like history?"],
    }]
    merge_topic_questions(topics, [{
        "title": "History",
        "questions": ["What did you learn in history class?"],
    }])
    assert len(topics) == 1
    assert len(topics[0]["questions"]) == 2


def test_unrelated_topic_is_created():
    topics = [_history()]
    stats = merge_topic_questions(topics, [{
        "title": "Travel",
        "questions": ["Do you like traveling?"],
    }])
    assert stats["added_topics"] == 1
    assert {t["title"] for t in topics} == {"History", "Travel"}


def test_writing_prompt_without_topic_does_not_duplicate():
    cols = []
    seq = {"n": 0}

    def new_id(prefix):
        seq["n"] += 1
        return f"{prefix}{seq['n']}"

    site_a = [{"topic": "History", "en": "Some people think history is useless."}]
    site_b = [{"topic": "", "en": "Some people think history is useless."}]
    first = merge_writing_collections(cols, site_a, new_id=new_id)
    second = merge_writing_collections(cols, site_b, new_id=new_id)
    assert first["added_topics"] == 1
    assert first["added_questions"] == 1
    assert second["added_questions"] == 0
    assert second["duplicate_questions"] == 1
    assert len(cols) == 1
    assert len(cols[0]["children"]) == 1


def test_writing_same_topic_unions_prompts():
    cols = []
    seq = {"n": 0}

    def new_id(prefix):
        seq["n"] += 1
        return f"{prefix}{seq['n']}"

    merge_writing_collections(cols, [
        {"topic": "Education", "en": "Universities should focus on job skills."},
        {"topic": "Education", "en": "Online classes will replace classrooms."},
        {"topic": "Education", "en": "Universities should focus on job skills."},
    ], new_id=new_id)
    assert len(cols) == 1
    titles = [c["title"] for c in cols[0]["children"]]
    assert titles == [
        "Universities should focus on job skills. (Default)",
        "Online classes will replace classrooms. (Default)",
    ]


def test_speaking_overlap_keeps_one_history_topic():
    cols = []
    seq = {"n": 0}

    def new_node(title, is_top):
        seq["n"] += 1
        node = {"id": f"n{seq['n']}", "title": title, "body": "", "blocks": []}
        if is_top:
            node["children"] = []
        return node

    def new_qid():
        seq["n"] += 1
        return f"q{seq['n']}"

    part = new_node("Part 1", True)
    cols.append(part)
    incoming = [
        {
            "top": "Part 1",
            "heat": "hot",
            "title": "History",
            "questions": [
                {"text": "Do you like history?", "part": "", "hints": []},
                {"text": "Did you study history at school?", "part": "", "hints": []},
            ],
        },
        {
            "top": "Part 1",
            "heat": "keep",
            "title": "",
            "questions": [
                {"text": "Do you like history?", "part": "", "hints": []},
                {"text": "Which historical period interests you?", "part": "", "hints": []},
            ],
        },
    ]
    stats = merge_speaking_collections(cols, incoming, new_node=new_node, new_qid=new_qid)
    children = part["children"]
    assert len(children) == 1
    assert children[0]["title"].startswith("History")
    texts = [q["text"] for q in children[0]["questions"]]
    assert texts == [
        "Do you like history?",
        "Did you study history at school?",
        "Which historical period interests you?",
    ]
    assert stats["duplicate_questions"] == 1
    assert children[0]["heat"] == "hot"
