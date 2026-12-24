"""单词联系组。桌面和英语助手工具共用，不依赖 Qt。

两张表都在英语 workspace 里，不写入单词库，也不改黄星 / 红星收藏。

- word_link_groups：组。id、综述 summary、created_at
- word_link_members：组里的词。id、group_id、lemma、note
  同一个词可以出现在多个组里。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{uuid.uuid4().hex[:8]}"


def lemma_key(lemma: str) -> str:
    return " ".join(str(lemma or "").strip().lower().split())


def ensure_word_links(ws: Dict[str, Any]) -> None:
    if not isinstance(ws, dict):
        return
    if not isinstance(ws.get("word_link_groups"), list):
        ws["word_link_groups"] = []
    if not isinstance(ws.get("word_link_members"), list):
        ws["word_link_members"] = []


def all_groups(ws: Dict[str, Any]) -> List[Dict[str, Any]]:
    """全部联系组，带上每个词。不挂在某一篇文章上。"""
    if not isinstance(ws, dict):
        return []
    ensure_word_links(ws)
    found: List[Dict[str, Any]] = []
    for group in ws["word_link_groups"]:
        if not isinstance(group, dict):
            continue
        gid = str(group.get("id") or "")
        if not gid:
            continue
        members = [
            item for item in ws["word_link_members"]
            if isinstance(item, dict) and str(item.get("group_id") or "") == gid
        ]
        found.append({
            "id": gid,
            "summary": str(group.get("summary") or ""),
            "created_at": str(group.get("created_at") or ""),
            "updated_at": str(group.get("updated_at") or group.get("created_at") or ""),
            "members": members,
        })
    return found


def groups_matching_query(ws: Dict[str, Any], query: str) -> List[Dict[str, Any]]:
    """组里有这个词（或输入是它的一部分）才算命中。空查询返回全部。"""
    groups = all_groups(ws)
    key = lemma_key(query)
    if not key:
        return groups
    matched = []
    for group in groups:
        for member in group.get("members") or []:
            if key in lemma_key(member.get("lemma")):
                matched.append(group)
                break
    return matched


def groups_for_lemma(ws: Dict[str, Any], lemma: str) -> List[Dict[str, Any]]:
    """这个词参加过的组，带上组综述和组里每一个词。"""
    if not isinstance(ws, dict):
        return []
    key = lemma_key(lemma)
    if not key:
        return []
    ensure_word_links(ws)
    group_ids: List[str] = []
    for member in ws["word_link_members"]:
        if not isinstance(member, dict):
            continue
        if lemma_key(member.get("lemma")) != key:
            continue
        gid = str(member.get("group_id") or "")
        if gid and gid not in group_ids:
            group_ids.append(gid)
    found: List[Dict[str, Any]] = []
    for gid in group_ids:
        group = next(
            (
                item for item in ws["word_link_groups"]
                if isinstance(item, dict) and str(item.get("id") or "") == gid
            ),
            None,
        )
        if group is None:
            continue
        members = [
            item for item in ws["word_link_members"]
            if isinstance(item, dict) and str(item.get("group_id") or "") == gid
        ]
        found.append({
            "id": gid,
            "summary": str(group.get("summary") or ""),
            "created_at": str(group.get("created_at") or ""),
            "updated_at": str(group.get("updated_at") or group.get("created_at") or ""),
            "members": members,
        })
    return found


def upsert_group(
    ws: Dict[str, Any],
    *,
    group_id: str = "",
    summary: str = "",
    members: List[Dict[str, Any]],
) -> str:
    """写入或覆盖一个组。至少两个不同的词。不改 ws['words']。"""
    if not isinstance(ws, dict):
        raise ValueError("没有可写入的单词数据")
    cleaned: List[Dict[str, str]] = []
    seen = set()
    for item in members or []:
        if not isinstance(item, dict):
            continue
        shown = str(item.get("lemma") or "").strip()
        key = lemma_key(shown)
        if not key or key in seen:
            continue
        seen.add(key)
        cleaned.append({"lemma": shown, "note": str(item.get("note") or "").strip()})
    if len(cleaned) < 2:
        raise ValueError("一个联系组至少要有两个单词")
    ensure_word_links(ws)
    gid = str(group_id or "").strip() or new_id("wlink")
    groups = ws["word_link_groups"]
    group = next(
        (item for item in groups if isinstance(item, dict) and str(item.get("id") or "") == gid),
        None,
    )
    if group is None:
        group = {"id": gid, "summary": "", "created_at": _now()}
        groups.append(group)
    group["summary"] = str(summary or "").strip()
    group["updated_at"] = _now()
    old = {
        lemma_key(item.get("lemma")): item
        for item in ws["word_link_members"]
        if isinstance(item, dict) and str(item.get("group_id") or "") == gid
    }
    ws["word_link_members"] = [
        item for item in ws["word_link_members"]
        if not (isinstance(item, dict) and str(item.get("group_id") or "") == gid)
    ]
    for item in cleaned:
        prev = old.get(lemma_key(item["lemma"]))
        kept = str(prev.get("id") or "") if isinstance(prev, dict) else ""
        ws["word_link_members"].append({
            "id": kept or new_id("wlm"),
            "group_id": gid,
            "lemma": item["lemma"],
            "note": item["note"],
        })
    return gid


def delete_group(ws: Dict[str, Any], group_id: str) -> None:
    if not isinstance(ws, dict):
        return
    ensure_word_links(ws)
    gid = str(group_id or "")
    ws["word_link_groups"] = [
        item for item in ws["word_link_groups"]
        if not (isinstance(item, dict) and str(item.get("id") or "") == gid)
    ]
    ws["word_link_members"] = [
        item for item in ws["word_link_members"]
        if not (isinstance(item, dict) and str(item.get("group_id") or "") == gid)
    ]


def public_group(group: Dict[str, Any]) -> Dict[str, Any]:
    members = []
    for item in group.get("members") or []:
        if not isinstance(item, dict):
            continue
        lemma = str(item.get("lemma") or "").strip()
        if not lemma:
            continue
        members.append({"lemma": lemma, "note": str(item.get("note") or "").strip()})
    return {
        "id": str(group.get("id") or ""),
        "summary": str(group.get("summary") or ""),
        "members": members,
    }


def _note_map(notes: Any) -> Dict[str, str]:
    found: Dict[str, str] = {}
    if isinstance(notes, dict):
        for key, value in notes.items():
            found[lemma_key(str(key))] = str(value or "").strip()
    elif isinstance(notes, list):
        for item in notes:
            if not isinstance(item, dict):
                continue
            found[lemma_key(item.get("lemma"))] = str(item.get("note") or "").strip()
    return {key: value for key, value in found.items() if key}


def _member_inputs(lemmas: Any, notes: Any = None) -> List[Dict[str, str]]:
    mapped = _note_map(notes)
    raw = lemmas
    if isinstance(raw, str):
        raw = [part.strip() for part in raw.replace("，", ",").replace("、", ",").split(",")]
    cleaned: List[Dict[str, str]] = []
    seen = set()
    for item in raw or []:
        if isinstance(item, dict):
            shown = str(item.get("lemma") or "").strip()
            note = str(item.get("note") or "").strip() or mapped.get(lemma_key(shown), "")
        else:
            shown = str(item or "").strip()
            note = mapped.get(lemma_key(shown), "")
        key = lemma_key(shown)
        if not key or key in seen:
            continue
        seen.add(key)
        cleaned.append({"lemma": shown, "note": note})
    return cleaned


def _find_group(ws: Dict[str, Any], group_id: str) -> Optional[Dict[str, Any]]:
    gid = str(group_id or "").strip()
    if not gid:
        return None
    for group in all_groups(ws):
        if group["id"] == gid:
            return group
    return None


def _best_overlap(ws: Dict[str, Any], incoming: List[Dict[str, str]]) -> Optional[Dict[str, Any]]:
    keys = {lemma_key(item["lemma"]) for item in incoming}
    best = None
    best_count = 0
    for group in all_groups(ws):
        have = {lemma_key(item.get("lemma")) for item in group.get("members") or []}
        count = len(keys & have)
        if count > best_count:
            best = group
            best_count = count
    return best


def _merge_into(
    ws: Dict[str, Any],
    group: Dict[str, Any],
    incoming: List[Dict[str, str]],
    summary: Optional[str],
) -> Dict[str, Any]:
    """只补缺少的词。已有词的句子，这次没写新的就保留。"""
    merged: List[Dict[str, str]] = []
    index: Dict[str, Dict[str, str]] = {}
    for item in group.get("members") or []:
        if not isinstance(item, dict):
            continue
        shown = str(item.get("lemma") or "").strip()
        key = lemma_key(shown)
        if not key or key in index:
            continue
        row = {"lemma": shown, "note": str(item.get("note") or "").strip()}
        index[key] = row
        merged.append(row)
    added: List[str] = []
    for item in incoming:
        key = lemma_key(item["lemma"])
        current = index.get(key)
        if current is None:
            merged.append({"lemma": item["lemma"], "note": item["note"]})
            index[key] = merged[-1]
            added.append(item["lemma"])
        elif item["note"]:
            current["note"] = item["note"]
    next_summary = str(group.get("summary") or "")
    if summary is not None and str(summary).strip():
        next_summary = str(summary).strip()
    before = {(lemma_key(item.get("lemma")), str(item.get("note") or "")) for item in group.get("members") or []}
    after = {(lemma_key(item["lemma"]), item["note"]) for item in merged}
    changed = before != after or next_summary != str(group.get("summary") or "")
    if not changed:
        return {"ok": True, "changed": False, "action": "already", "added": [], "group": public_group(group)}
    gid = upsert_group(ws, group_id=str(group.get("id") or ""), summary=next_summary, members=merged)
    saved = _find_group(ws, gid)
    return {
        "ok": True,
        "changed": True,
        "action": "updated" if group.get("id") else "created",
        "added": added,
        "group": public_group(saved or {"id": gid, "summary": next_summary, "members": merged}),
    }


def list_for_agent(ws: Dict[str, Any], query: str = "", lemmas: Any = None) -> Dict[str, Any]:
    incoming = _member_inputs(lemmas)
    if incoming:
        found: List[Dict[str, Any]] = []
        seen = set()
        for item in incoming:
            for group in groups_for_lemma(ws, item["lemma"]):
                if group["id"] in seen:
                    continue
                seen.add(group["id"])
                found.append(group)
    elif str(query or "").strip():
        found = groups_matching_query(ws, query)
    else:
        found = all_groups(ws)
    return {"ok": True, "changed": False, "groups": [public_group(group) for group in found]}


def add_lemmas(
    ws: Dict[str, Any],
    lemmas: Any,
    summary: str = "",
    notes: Any = None,
    group_id: str = "",
) -> Dict[str, Any]:
    """已有组只补缺少的词。没有相交的组时，至少两个词才新建。"""
    incoming = _member_inputs(lemmas, notes)
    if not incoming:
        return {"ok": False, "changed": False, "error": "没有可加入的单词"}
    target = _find_group(ws, group_id) if str(group_id or "").strip() else None
    if str(group_id or "").strip() and target is None:
        return {"ok": False, "changed": False, "error": "没有这个联系组"}
    if target is None:
        target = _best_overlap(ws, incoming)
    if target is not None:
        return _merge_into(ws, target, incoming, summary or None)
    if len(incoming) < 2:
        return {
            "ok": False,
            "changed": False,
            "error": "还没有能接上的组。新建一组至少要两个单词，把这次比较的词一起传过来。",
        }
    gid = upsert_group(ws, summary=summary, members=incoming)
    saved = _find_group(ws, gid)
    return {
        "ok": True,
        "changed": True,
        "action": "created",
        "added": [item["lemma"] for item in incoming],
        "group": public_group(saved or {"id": gid, "summary": summary, "members": incoming}),
    }


def edit_group(
    ws: Dict[str, Any],
    group_id: str,
    summary: Any = None,
    notes: Any = None,
    lemmas: Any = None,
) -> Dict[str, Any]:
    """改综述、改某个词的那一句，或往这组里补词。不删词。"""
    target = _find_group(ws, group_id)
    if target is None:
        return {"ok": False, "changed": False, "error": "没有这个联系组"}
    incoming = _member_inputs(lemmas, notes)
    text = None if summary is None else str(summary)
    return _merge_into(ws, target, incoming, text)


TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "english_word_groups_list",
            "description": (
                "查看单词联系组。用户在比较几个词、问区别、问同义词之前先调用。"
                "lemmas 传这轮提到的每一个词。返回每组的综述和每个词的一句说明。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "lemmas": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "要核对的单词。空数组则列出全部组。",
                    },
                    "query": {"type": "string", "description": "只记得一个词时，用它过滤。"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "english_word_groups_add",
            "description": (
                "把正在比较的词或同义词收进联系组。已有组只补缺少的词："
                "组里已有 A、B，这轮又出现 C，只加 C，不要新建一组把 A、B 再抄一遍。"
                "没有任何组接得上时，至少两个词才新建。summary 写这组在比什么。"
                "notes 给每个词一句差别。批改、润色、续写时不要调用。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "lemmas": {"type": "array", "items": {"type": "string"}},
                    "summary": {"type": "string"},
                    "notes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "lemma": {"type": "string"},
                                "note": {"type": "string"},
                            },
                        },
                    },
                    "group_id": {"type": "string", "description": "已经查到组 id 时传入。不传则按词自动并入最接近的组。"},
                },
                "required": ["lemmas"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "english_word_groups_edit",
            "description": "修改一个联系组的综述，或修改某个词在这组里的那一句。也可以补词。不删除已有的词。",
            "parameters": {
                "type": "object",
                "properties": {
                    "group_id": {"type": "string"},
                    "summary": {"type": "string"},
                    "lemmas": {"type": "array", "items": {"type": "string"}},
                    "notes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "lemma": {"type": "string"},
                                "note": {"type": "string"},
                            },
                        },
                    },
                },
                "required": ["group_id"],
            },
        },
    },
]


def snapshot_groups(ws: Dict[str, Any]) -> List[Dict[str, Any]]:
    copied = []
    for group in all_groups(ws):
        copied.append({
            "id": group["id"],
            "summary": group["summary"],
            "created_at": group.get("created_at") or "",
            "updated_at": group.get("updated_at") or "",
            "members": [
                {
                    "id": str(item.get("id") or ""),
                    "lemma": str(item.get("lemma") or ""),
                    "note": str(item.get("note") or ""),
                }
                for item in group.get("members") or []
                if isinstance(item, dict)
            ],
        })
    return copied


def install_groups(ws: Dict[str, Any], groups: List[Dict[str, Any]]) -> None:
    """按组快照写回两张表。不碰单词库。"""
    if not isinstance(ws, dict):
        return
    ensure_word_links(ws)
    ws["word_link_groups"] = []
    ws["word_link_members"] = []
    for group in groups:
        if not isinstance(group, dict) or not str(group.get("id") or ""):
            continue
        gid = str(group["id"])
        ws["word_link_groups"].append({
            "id": gid,
            "summary": str(group.get("summary") or ""),
            "created_at": str(group.get("created_at") or ""),
            "updated_at": str(group.get("updated_at") or ""),
        })
        for item in group.get("members") or []:
            if not isinstance(item, dict):
                continue
            lemma = str(item.get("lemma") or "").strip()
            if not lemma:
                continue
            ws["word_link_members"].append({
                "id": str(item.get("id") or "") or new_id("wlm"),
                "group_id": gid,
                "lemma": lemma,
                "note": str(item.get("note") or ""),
            })


def merge_link_state(live: Dict[str, Any], remote: Dict[str, Any]) -> bool:
    """同一组保留更新的那一份，只在一边出现的组都留下。返回是否改了 live。"""
    if not isinstance(live, dict) or not isinstance(remote, dict):
        return False
    chosen: Dict[str, Dict[str, Any]] = {}
    for source in (live, remote):
        for group in snapshot_groups(source):
            prev = chosen.get(group["id"])
            if prev is None or str(group.get("updated_at") or "") >= str(prev.get("updated_at") or ""):
                chosen[group["id"]] = group
    before = snapshot_groups(live)
    install_groups(live, list(chosen.values()))
    return snapshot_groups(live) != before


def apply_tool(ws: Dict[str, Any], name: str, arguments: Any) -> Dict[str, Any]:
    """英语助手三个工具的唯一执行入口。"""
    args = arguments if isinstance(arguments, dict) else {}
    if not isinstance(ws, dict):
        return {"ok": False, "changed": False, "error": "没有可写入的单词数据"}
    if name == "english_word_groups_list":
        return list_for_agent(ws, str(args.get("query") or ""), args.get("lemmas"))
    if name == "english_word_groups_add":
        return add_lemmas(
            ws,
            args.get("lemmas"),
            str(args.get("summary") or ""),
            args.get("notes"),
            str(args.get("group_id") or ""),
        )
    if name == "english_word_groups_edit":
        summary = args.get("summary") if "summary" in args else None
        return edit_group(ws, str(args.get("group_id") or ""), summary, args.get("notes"), args.get("lemmas"))
    return {"ok": False, "changed": False, "error": f"未知工具 {name}"}
