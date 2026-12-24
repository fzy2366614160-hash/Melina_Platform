"""空的学习数据不能盖掉已经有的单词、例句和作文。"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "shared")))

from english_workspace import prefer_remote_over_local, weight, would_wipe


def test_empty_copy_does_not_replace_a_real_workspace():
    current = {
        "words": [{"lemma": "apple"}] * 20,
        "sentences_v2": [{"en": "hello"}] * 10,
        "writing": {"collections": [{"children": [{"blocks": [{"essay": "a" * 200}]}]}]},
    }
    assert would_wipe(current, {"words": [], "writing": {}})
    assert not would_wipe(current, current)


def test_a_new_empty_file_can_still_be_created():
    assert weight({}) == 0
    assert not would_wipe({}, {"words": []})


def test_another_account_does_not_keep_a_copied_local_cache():
    copied = {"owner_id": "owner", "words": [{"lemma": "apple"}]}
    remote = {"owner_id": "li", "words": []}
    assert prefer_remote_over_local(copied, remote, role="tester", username="li")
    assert not prefer_remote_over_local(copied, remote, role="admin", username="admin")
    own = {"owner_id": "li", "words": [{"lemma": "apple"}] * 20}
    assert not prefer_remote_over_local(own, remote, role="tester", username="li")
