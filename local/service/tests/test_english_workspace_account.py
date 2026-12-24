"""别人的账号读不到管理员的写作题目和作文。"""

import json

from app.data_layout import DataLayout
from app.english_workspace_store import load_for, repo_for, save_for, workspace_filename


def _layout(tmp_path):
    return DataLayout(str(tmp_path))


def test_accounts_use_different_files():
    assert workspace_filename("owner") == "workspace.json"
    assert workspace_filename("li") != workspace_filename("owner")
    assert workspace_filename("li") == workspace_filename("li")


def test_other_account_cannot_read_or_write_owner_essays(tmp_path):
    layout = _layout(tmp_path)
    essay = "owner-essay-marker"
    save_for(
        "owner",
        {
            "version": 3,
            "words": [{"lemma": "apple"}],
            "writing": {
                "home": {"free_text": "owner-home-marker", "blocks": []},
                "collections": [{
                    "id": "topic-1",
                    "title": "我的题目集",
                    "children": [{
                        "id": "question-1",
                        "title": "我做过的题",
                        "blocks": [{"id": "card-1", "type": "article", "essay": essay}],
                    }],
                }],
            },
        },
        layout,
    )
    copied = json.loads(json.dumps(save_for("owner", {
        "version": 3,
        "words": [{"lemma": "apple"}],
        "writing": {
            "home": {"free_text": "owner-home-marker", "blocks": []},
            "collections": [{
                "id": "topic-1",
                "title": "我的题目集",
                "children": [{
                    "id": "question-1",
                    "title": "我做过的题",
                    "blocks": [{"id": "card-1", "type": "article", "essay": essay}],
                }],
            }],
        },
    }, layout)))
    saved = save_for("li", copied, layout)
    assert essay not in json.dumps(saved, ensure_ascii=False)
    assert saved["writing"]["collections"] == []
    assert saved["writing"]["home"]["free_text"] == ""
    assert saved["owner_id"] == "li"

    owner = load_for("owner", layout)
    assert owner["writing"]["collections"][0]["id"] == "topic-1"
    assert essay in json.dumps(owner, ensure_ascii=False)

    own_topic = {
        "version": 3,
        "words": [],
        "owner_id": "li",
        "writing": {
            "collections": [{
                "id": "li-topic",
                "title": "Public topic",
                "children": [{"id": "li-question", "title": "A public question", "blocks": []}],
            }],
        },
    }
    kept = save_for("li", own_topic, layout)
    assert kept["writing"]["collections"][0]["id"] == "li-topic"
    assert repo_for("li", layout).path != repo_for("owner", layout).path
