"""单词联系。逻辑在 shared/word_links.py，英语助手工具用同一份。"""

from __future__ import annotations

from app.common.shared_modules import load as _load_shared

_links = _load_shared("word_links")

lemma_key = _links.lemma_key
ensure_word_links = _links.ensure_word_links
all_groups = _links.all_groups
groups_matching_query = _links.groups_matching_query
groups_for_lemma = _links.groups_for_lemma
upsert_group = _links.upsert_group
delete_group = _links.delete_group
add_lemmas = _links.add_lemmas
edit_group = _links.edit_group
apply_tool = _links.apply_tool
list_for_agent = _links.list_for_agent
