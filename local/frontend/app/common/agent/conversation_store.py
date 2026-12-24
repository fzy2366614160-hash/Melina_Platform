"""Agent 多对话存储：每个 agent 作用域下维护多个会话线程。"""

from __future__ import annotations

import datetime
import uuid
from typing import Any, Dict, List, Optional, Tuple

from app.common.time_utils import now_iso

Message = Dict[str, Any]
Conversation = Dict[str, Any]
AgentBucket = Dict[str, Any]
ChatsRoot = Dict[str, AgentBucket]


def _new_id(prefix: str) -> str:
    return f"{prefix}_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"


def _normalize_message(raw: Any) -> Message:
    m = dict(raw) if isinstance(raw, dict) else {}
    if not str(m.get("id", "") or "").strip():
        m["id"] = _new_id("msg")
    m.setdefault("exclude_from_memory", False)
    return m


def conversation_title_from_messages(messages: List[Message], *, fallback: str = "新对话") -> str:
    for m in messages:
        if str(m.get("role", "")) != "user":
            continue
        text = str(m.get("content", "") or "").strip().replace("\n", " ")
        if text:
            return text[:32] + ("…" if len(text) > 32 else "")
    return fallback


def normalize_conversation(raw: Any, conv_id: str) -> Conversation:
    c = dict(raw) if isinstance(raw, dict) else {}
    cid = str(c.get("id") or conv_id or _new_id("conv")).strip()
    msgs_raw = c.get("messages")
    messages = [_normalize_message(m) for m in msgs_raw if isinstance(m, dict)] if isinstance(msgs_raw, list) else []
    title = str(c.get("title", "") or "").strip() or conversation_title_from_messages(messages)
    return {
        "id": cid,
        "title": title,
        "created_at": str(c.get("created_at", "") or now_iso()),
        "updated_at": str(c.get("updated_at", "") or now_iso()),
        "messages": messages,
    }


def normalize_agent_bucket(raw: Any) -> AgentBucket:
    if isinstance(raw, dict) and isinstance(raw.get("conversations"), dict):
        bucket = dict(raw)
        convs_in = raw.get("conversations") or {}
        conversations: Dict[str, Conversation] = {}
        for cid, conv in convs_in.items():
            if isinstance(conv, dict):
                norm = normalize_conversation(conv, str(cid))
                conversations[norm["id"]] = norm
        active_id = str(bucket.get("active_id", "") or "").strip()
        if active_id not in conversations:
            active_id = ""
        if not active_id and conversations:
            active_id = sorted(
                conversations.values(),
                key=lambda c: str(c.get("updated_at", "") or ""),
            )[-1]["id"]
        return {"active_id": active_id, "conversations": conversations}

    if isinstance(raw, list):
        messages = [_normalize_message(m) for m in raw if isinstance(m, dict)]
        cid = _new_id("conv")
        conv = normalize_conversation(
            {
                "id": cid,
                "title": conversation_title_from_messages(messages),
                "created_at": now_iso(),
                "updated_at": now_iso(),
                "messages": messages,
            },
            cid,
        )
        return {"active_id": cid, "conversations": {cid: conv}}

    return {"active_id": "", "conversations": {}}


def normalize_all_chats(raw: Any) -> ChatsRoot:
    if not isinstance(raw, dict):
        return {}
    out: ChatsRoot = {}
    for key, value in raw.items():
        k = str(key or "").strip()
        if k:
            out[k] = normalize_agent_bucket(value)
    return out


def get_bucket(chats: ChatsRoot, agent_key: str) -> AgentBucket:
    key = str(agent_key or "").strip()
    if not key:
        return {"active_id": "", "conversations": {}}
    return normalize_agent_bucket(chats.get(key))


def set_bucket(chats: ChatsRoot, agent_key: str, bucket: AgentBucket) -> ChatsRoot:
    key = str(agent_key or "").strip()
    if not key:
        return chats
    out = dict(chats or {})
    out[key] = normalize_agent_bucket(bucket)
    return out


def get_active_conversation(bucket: AgentBucket) -> Optional[Conversation]:
    b = normalize_agent_bucket(bucket)
    cid = str(b.get("active_id", "") or "").strip()
    convs = b.get("conversations") or {}
    if cid and isinstance(convs.get(cid), dict):
        return normalize_conversation(convs[cid], cid)
    return None


def get_active_messages(bucket: AgentBucket) -> List[Message]:
    conv = get_active_conversation(bucket)
    return list(conv.get("messages", [])) if conv else []


def list_conversations(bucket: AgentBucket) -> List[Conversation]:
    b = normalize_agent_bucket(bucket)
    convs = list((b.get("conversations") or {}).values())
    convs.sort(key=lambda c: str(c.get("updated_at", "") or ""), reverse=True)
    return [normalize_conversation(c, str(c.get("id", ""))) for c in convs]


def new_conversation(bucket: AgentBucket, *, title: str = "新对话") -> AgentBucket:
    b = normalize_agent_bucket(bucket)
    cid = _new_id("conv")
    now = now_iso()
    conv = normalize_conversation(
        {"id": cid, "title": title, "created_at": now, "updated_at": now, "messages": []},
        cid,
    )
    convs = dict(b.get("conversations") or {})
    convs[cid] = conv
    return {"active_id": cid, "conversations": convs}


def switch_conversation(bucket: AgentBucket, conv_id: str) -> AgentBucket:
    b = normalize_agent_bucket(bucket)
    cid = str(conv_id or "").strip()
    convs = b.get("conversations") or {}
    if cid not in convs:
        return b
    return {"active_id": cid, "conversations": convs}


def delete_conversation(bucket: AgentBucket, conv_id: str) -> AgentBucket:
    b = normalize_agent_bucket(bucket)
    cid = str(conv_id or "").strip()
    convs = dict(b.get("conversations") or {})
    if cid not in convs:
        return b
    convs.pop(cid, None)
    active = str(b.get("active_id", "") or "")
    if active == cid:
        if convs:
            active = sorted(convs.values(), key=lambda c: str(c.get("updated_at", "") or ""))[-1]["id"]
        else:
            active = ""
    return {"active_id": active, "conversations": convs}


def delete_active_conversation(bucket: AgentBucket) -> AgentBucket:
    conv = get_active_conversation(bucket)
    if not conv:
        return normalize_agent_bucket(bucket)
    return delete_conversation(bucket, str(conv.get("id", "")))


def append_message(bucket: AgentBucket, message: Message) -> AgentBucket:
    b = normalize_agent_bucket(bucket)
    cid = str(b.get("active_id", "") or "").strip()
    convs = dict(b.get("conversations") or {})
    if not cid or cid not in convs:
        b = new_conversation(b)
        cid = str(b.get("active_id", "") or "")
        convs = dict(b.get("conversations") or {})
    conv = normalize_conversation(convs.get(cid), cid)
    msgs = list(conv.get("messages", []))
    msgs.append(_normalize_message(message))
    conv["messages"] = msgs
    conv["updated_at"] = now_iso()
    if str(conv.get("title", "") or "") in ("", "新对话"):
        conv["title"] = conversation_title_from_messages(msgs)
    convs[cid] = conv
    return {"active_id": cid, "conversations": convs}


def delete_message_at(bucket: AgentBucket, msg_index: int) -> AgentBucket:
    b = normalize_agent_bucket(bucket)
    cid = str(b.get("active_id", "") or "").strip()
    convs = dict(b.get("conversations") or {})
    if not cid or cid not in convs:
        return b
    conv = normalize_conversation(convs[cid], cid)
    msgs = list(conv.get("messages", []))
    idx = int(msg_index)
    if idx < 0 or idx >= len(msgs):
        return b
    msgs.pop(idx)
    conv["messages"] = msgs
    conv["updated_at"] = now_iso()
    convs[cid] = conv
    return {"active_id": cid, "conversations": convs}


def set_message_exclude_from_memory(bucket: AgentBucket, msg_index: int, excluded: bool) -> AgentBucket:
    b = normalize_agent_bucket(bucket)
    cid = str(b.get("active_id", "") or "").strip()
    convs = dict(b.get("conversations") or {})
    if not cid or cid not in convs:
        return b
    conv = normalize_conversation(convs[cid], cid)
    msgs = list(conv.get("messages", []))
    idx = int(msg_index)
    if idx < 0 or idx >= len(msgs):
        return b
    m = dict(msgs[idx])
    m["exclude_from_memory"] = bool(excluded)
    msgs[idx] = _normalize_message(m)
    conv["messages"] = msgs
    conv["updated_at"] = now_iso()
    convs[cid] = conv
    return {"active_id": cid, "conversations": convs}


def toggle_message_exclude_from_memory(bucket: AgentBucket, msg_index: int) -> AgentBucket:
    msgs = get_active_messages(bucket)
    idx = int(msg_index)
    if idx < 0 or idx >= len(msgs):
        return normalize_agent_bucket(bucket)
    cur = bool(msgs[idx].get("exclude_from_memory"))
    return set_message_exclude_from_memory(bucket, idx, not cur)


def build_memory_for_llm(messages: List[Message], memory_turns: int) -> List[Dict[str, str]]:
    turns = max(0, int(memory_turns or 0))
    if turns <= 0:
        return []
    eligible = [
        m
        for m in messages
        if isinstance(m, dict) and not bool(m.get("exclude_from_memory")) and str(m.get("role", "")) in ("user", "assistant")
    ]
    recent = eligible[-(turns * 2) :]
    return [{"role": str(m.get("role", "")), "content": str(m.get("content", "") or "")} for m in recent]


def message_preview(m: Message, *, max_len: int = 40) -> str:
    role = str(m.get("role", ""))
    label = "你" if role == "user" else "助手"
    text = str(m.get("content", "") or "").strip().replace("\n", " ")
    if len(text) > max_len:
        text = text[: max_len - 1] + "…"
    flag = " [不计入记忆]" if m.get("exclude_from_memory") else ""
    return f"{label}: {text}{flag}"
