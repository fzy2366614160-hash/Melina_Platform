# -*- coding: utf-8 -*-
"""口语 / 写作题库的重叠合并。

词书是固定词表，随客户端发布。题库不是：每次从公开来源抓取后，按下面的规则并进本地树。

- 同一主题下题目不同：取并集。
- 另一来源没有主题名，只有若干小题，且这些小题已经在某个主题里：视为重复，不新建主题。
- 没有主题名，但有的小题是新的：新题并进重叠最多的那个主题。
- 题目文本全局只保留一份。比较时忽略大小写、空白和默认题库后缀。
"""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional

_DEFAULT_MARK = " (Default)"


def normalize_bank_text(text: str, *, mark: str = _DEFAULT_MARK) -> str:
    s = str(text or "").replace("\u00a0", " ")
    s = re.sub(r"\s+", " ", s).strip()
    if mark and s.endswith(mark):
        s = s[: -len(mark)].strip()
    s = re.sub(r"\s*\(default\)\s*$", "", s, flags=re.IGNORECASE).strip()
    s = s.lower()
    return s.strip(" ?.!！？。,\"'“”")


def merge_topic_questions(
    topics: List[Dict[str, Any]],
    incoming: List[Dict[str, Any]],
    *,
    mark: str = _DEFAULT_MARK,
) -> Dict[str, int]:
    """把 incoming 并进 topics。

    topic / incoming 的 ``questions`` 是题目文本列表。
    incoming 可带 ``fallback_title``：没有主题名、也跟任何现有题对不上时，用它新建主题。
    不带 fallback 的孤儿题会计入 ``unplaced``，不落库。

    会改 topics 本身，并可能追加新主题（``id`` 为 ``new-N``）。
    被命中的主题带上 ``confirmed``、``added``、``origins``。
    """
    title_index: Dict[str, Dict[str, Any]] = {}
    question_owner: Dict[str, Dict[str, Any]] = {}

    def _reindex_topic(topic: Dict[str, Any]) -> None:
        key = normalize_bank_text(topic.get("title"), mark=mark)
        topic["_key"] = key
        if key and key not in title_index:
            title_index[key] = topic
        seen = set()
        kept: List[str] = []
        for raw in topic.get("questions") or []:
            text = str(raw or "").strip()
            qk = normalize_bank_text(text, mark=mark)
            if not text or not qk or qk in seen:
                continue
            seen.add(qk)
            kept.append(text)
            question_owner.setdefault(qk, topic)
        topic["questions"] = kept
        topic["_qkeys"] = seen

    for topic in topics:
        if isinstance(topic, dict):
            topic.setdefault("added", [])
            topic.setdefault("origins", [])
            _reindex_topic(topic)

    stats = {
        "added_topics": 0,
        "added_questions": 0,
        "duplicate_questions": 0,
        "unplaced": 0,
    }
    new_seq = 0

    def _add_question(topic: Dict[str, Any], text: str) -> bool:
        qk = normalize_bank_text(text, mark=mark)
        if not qk:
            return False
        if qk in question_owner:
            stats["duplicate_questions"] += 1
            return False
        topic.setdefault("questions", []).append(text)
        topic.setdefault("_qkeys", set()).add(qk)
        question_owner[qk] = topic
        topic.setdefault("added", []).append(text)
        stats["added_questions"] += 1
        return True

    def _touch(topic: Dict[str, Any], inc: Dict[str, Any]) -> None:
        topic["confirmed"] = True
        origins = topic.setdefault("origins", [])
        origins.append(inc)

    for inc in incoming:
        if not isinstance(inc, dict):
            continue
        texts = [str(q or "").strip() for q in (inc.get("questions") or [])]
        texts = [t for t in texts if normalize_bank_text(t, mark=mark)]
        title_key = normalize_bank_text(inc.get("title"), mark=mark)
        known_counts: Dict[int, int] = {}
        for text in texts:
            owner = question_owner.get(normalize_bank_text(text, mark=mark))
            if owner is None:
                continue
            known_counts[id(owner)] = known_counts.get(id(owner), 0) + 1

        named = title_index.get(title_key) if title_key else None
        owner = named
        if owner is None and known_counts:
            owner_id = max(known_counts, key=lambda k: known_counts[k])
            owner = next(t for t in topics if id(t) == owner_id)
            overlap = known_counts[owner_id] / max(1, len(texts))
            distinct_title = bool(title_key) and title_key != owner.get("_key")
            if distinct_title and overlap < 0.5:
                owner = None

        if owner is not None:
            _touch(owner, inc)
            for text in texts:
                _add_question(owner, text)
            continue

        novel = [
            text for text in texts
            if normalize_bank_text(text, mark=mark) not in question_owner
        ]
        stats["duplicate_questions"] += len(texts) - len(novel)
        if not novel:
            if known_counts:
                owner_id = max(known_counts, key=lambda k: known_counts[k])
                _touch(next(t for t in topics if id(t) == owner_id), inc)
            continue

        create_title = str(inc.get("title") or "").strip()
        if not normalize_bank_text(create_title, mark=mark):
            create_title = str(inc.get("fallback_title") or "").strip()
        if not create_title:
            stats["unplaced"] += len(novel)
            continue

        new_seq += 1
        topic = {
            "id": f"new-{new_seq}",
            "title": create_title,
            "questions": [],
            "added": [],
            "origins": [],
            "confirmed": True,
            "origin": inc,
        }
        topics.append(topic)
        _reindex_topic(topic)
        _touch(topic, inc)
        for text in novel:
            _add_question(topic, text)
        stats["added_topics"] += 1

    return stats


def _junk_question(text: str, hint_texts: set) -> bool:
    txt = str(text or "").strip()
    if re.fullmatch(r"【Part\s*\d+】", txt):
        return True
    if txt.lower().rstrip(":") == "you should say":
        return True
    return bool(txt) and txt in hint_texts


def merge_speaking_collections(
    collections: List[Dict[str, Any]],
    incoming: List[Dict[str, Any]],
    *,
    new_node: Callable[[str, bool], Dict[str, Any]],
    new_qid: Callable[[], str],
    mark: str = _DEFAULT_MARK,
    bank_tops: tuple = ("必考题", "Part 1", "人物类", "事物类", "事件类", "地点类"),
) -> Dict[str, int]:
    """把解析后的口语话题并进 collections。热度、过气降级和垃圾小题清扫在这里完成。"""
    tops: Dict[str, Dict[str, Any]] = {}
    for node in collections:
        if isinstance(node, dict):
            tops[str(node.get("title") or "")] = node

    shadow: List[Dict[str, Any]] = []
    node_of: Dict[str, Dict[str, Any]] = {}
    for top_title, top in tops.items():
        for child in top.get("children") or []:
            if not isinstance(child, dict):
                continue
            cid = str(child.get("id") or "")
            shadow.append({
                "id": cid,
                "title": str(child.get("title") or ""),
                "questions": [
                    str(q.get("text") or "")
                    for q in (child.get("questions") or [])
                    if isinstance(q, dict)
                ],
                "top": top_title,
            })
            node_of[cid] = child

    payloads = []
    raw_by_key: Dict[str, Dict[str, Any]] = {}
    for tp in incoming:
        if not isinstance(tp, dict):
            continue
        raw_qs = [q for q in (tp.get("questions") or []) if isinstance(q, dict)]
        for q in raw_qs:
            key = normalize_bank_text(q.get("text"), mark=mark)
            raw_by_key.setdefault(key, q)
        payloads.append({
            "title": str(tp.get("title") or ""),
            "questions": [str(q.get("text") or "") for q in raw_qs],
            "top": str(tp.get("top") or ""),
            "heat": str(tp.get("heat") or ""),
            "raw_questions": raw_qs,
        })

    stats = merge_topic_questions(shadow, payloads, mark=mark)
    heat_upd = 0
    confirmed: set = set()

    def _question_dict(text: str) -> Dict[str, Any]:
        raw = raw_by_key.get(normalize_bank_text(text, mark=mark)) or {}
        return {
            "id": new_qid(),
            "text": str(raw.get("text") or text),
            "part": raw.get("part") or "",
            "hints": list(raw.get("hints") or []),
        }

    def _apply_heat(node: Dict[str, Any], origins: List[Dict[str, Any]]) -> None:
        nonlocal heat_upd
        heats = [str(o.get("heat") or "") for o in origins if o.get("heat")]
        if not heats:
            return
        rank = {"must": 4, "hot": 3, "keep": 2, "normal": 1}
        new_heat = max(heats, key=lambda h: rank.get(h, 0))
        if node.get("source") != "bank" and not node.get("heat"):
            return
        old = str(node.get("heat") or "")
        if old == "must" or old == new_heat:
            return
        node["heat"] = new_heat
        heat_upd += 1

    for topic in shadow:
        if not topic.get("confirmed"):
            continue
        confirmed.add(str(topic.get("id") or ""))
        origins = topic.get("origins") or []
        hint_texts = {
            str(h).strip()
            for origin in origins
            for q in (origin.get("raw_questions") or [])
            if isinstance(q, dict)
            for h in (q.get("hints") or [])
            if str(h).strip()
        }
        desired = [
            text for text in (topic.get("questions") or [])
            if not _junk_question(text, hint_texts)
        ]
        existing = node_of.get(str(topic.get("id") or ""))
        if existing is None:
            top_title = str((topic.get("origin") or {}).get("top") or "")
            if top_title not in tops:
                created = new_node(top_title or "其他主题", True)
                created["source"] = "bank"
                collections.append(created)
                tops[str(created.get("title") or top_title)] = created
                top_title = str(created.get("title") or top_title)
            parent = tops[top_title]
            node = new_node(str(topic.get("title") or "未命名") + mark, False)
            rank = {"must": 4, "hot": 3, "keep": 2, "normal": 1}
            heats = [str(o.get("heat") or "") for o in origins if o.get("heat")]
            node["heat"] = max(heats, key=lambda h: rank.get(h, 0)) if heats else "keep"
            node["source"] = "bank"
            node["questions"] = [_question_dict(text) for text in desired]
            parent.setdefault("children", []).append(node)
            confirmed.add(str(node.get("id") or ""))
            node_of[str(node.get("id") or "")] = node
            continue

        old_qs = [q for q in (existing.get("questions") or []) if isinstance(q, dict)]
        by_key = {}
        for q in old_qs:
            by_key.setdefault(normalize_bank_text(q.get("text"), mark=mark), q)
        merged_qs = []
        for text in desired:
            key = normalize_bank_text(text, mark=mark)
            if key in by_key:
                hit = by_key[key]
                raw = raw_by_key.get(key) or {}
                if raw.get("part") and not hit.get("part"):
                    hit["part"] = raw["part"]
                if raw.get("hints") and not hit.get("hints"):
                    hit["hints"] = list(raw["hints"])
                merged_qs.append(hit)
            else:
                merged_qs.append(_question_dict(text))
        existing["questions"] = merged_qs
        _apply_heat(existing, origins)

    demoted = 0
    for top_title in bank_tops:
        top = tops.get(top_title)
        if not isinstance(top, dict):
            continue
        for child in top.get("children") or []:
            if not isinstance(child, dict) or child.get("source") != "bank":
                continue
            if str(child.get("heat") or "") not in ("hot", "keep"):
                continue
            if str(child.get("id") or "") in confirmed:
                continue
            child["heat"] = "normal"
            demoted += 1

    stats["heat_updates"] = heat_upd
    stats["demoted"] = demoted
    return stats


def merge_writing_collections(
    collections: List[Dict[str, Any]],
    items: List[Any],
    *,
    new_id: Callable[[str], str],
    mark: str = _DEFAULT_MARK,
) -> Dict[str, int]:
    """写作题：一级是主题，二级标题是题目原文。重复题不新建，同主题取并集。"""
    shadow: List[Dict[str, Any]] = []
    node_of: Dict[str, Dict[str, Any]] = {}
    for node in collections:
        if not isinstance(node, dict):
            continue
        cid = str(node.get("id") or "")
        shadow.append({
            "id": cid,
            "title": str(node.get("title") or ""),
            "questions": [
                str(ch.get("title") or "")
                for ch in (node.get("children") or [])
                if isinstance(ch, dict)
            ],
        })
        node_of[cid] = node

    payloads = []
    for item in items:
        if not isinstance(item, dict):
            continue
        en = " ".join(str(item.get("en") or "").split())
        if not en:
            continue
        topic = str(item.get("topic") or "").strip()
        payloads.append({
            "title": topic,
            "questions": [en],
            "fallback_title": "" if topic else "Other",
        })

    stats = merge_topic_questions(shadow, payloads, mark=mark)
    for topic in shadow:
        node = node_of.get(str(topic.get("id") or ""))
        if node is None:
            node = {
                "id": new_id("cn"),
                "title": str(topic.get("title") or "Other"),
                "category": "Default Bank",
                "body": "",
                "blocks": [],
                "children": [],
            }
            collections.append(node)
            node_of[str(node["id"])] = node
        existing_keys = {
            normalize_bank_text(str(ch.get("title") or ""), mark=mark)
            for ch in (node.get("children") or [])
            if isinstance(ch, dict)
        }
        for text in topic.get("added") or []:
            key = normalize_bank_text(text, mark=mark)
            if not key or key in existing_keys:
                continue
            node.setdefault("children", []).append({
                "id": new_id("cc"),
                "title": text + mark,
                "body": "",
                "blocks": [],
            })
            existing_keys.add(key)
    return stats
