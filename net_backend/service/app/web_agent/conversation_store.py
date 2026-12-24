"""网页 Agent 多对话本地存储。"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Optional

DEFAULT_TITLE = "新对话"


@dataclass
class ChatMessage:
    role: str
    text: str
    html: str = ""


@dataclass
class Conversation:
    id: str
    title: str = DEFAULT_TITLE
    conversation_url: str = ""
    created_at: str = ""
    updated_at: str = ""
    messages: list[ChatMessage] = field(default_factory=list)

    @staticmethod
    def new(title: str = DEFAULT_TITLE) -> Conversation:
        now = datetime.now().isoformat(timespec="seconds")
        return Conversation(
            id=str(uuid.uuid4()),
            title=title or DEFAULT_TITLE,
            created_at=now,
            updated_at=now,
        )


@dataclass
class ConversationStore:
    active_id: str = ""
    conversations: list[Conversation] = field(default_factory=list)
    _path: str = ""

    @staticmethod
    def load(path: str) -> ConversationStore:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                conversations = []
                for item in raw.get("conversations", []):
                    messages = [
                        ChatMessage(**m)
                        for m in item.get("messages", [])
                        if m.get("role")
                    ]
                    conversations.append(
                        Conversation(
                            id=item.get("id") or str(uuid.uuid4()),
                            title=item.get("title") or DEFAULT_TITLE,
                            conversation_url=item.get("conversation_url", ""),
                            created_at=item.get("created_at", ""),
                            updated_at=item.get("updated_at", ""),
                            messages=messages,
                        )
                    )
                active_id = raw.get("active_id", "")
                if active_id and not any(c.id == active_id for c in conversations):
                    active_id = conversations[0].id if conversations else ""
                store = ConversationStore(active_id=active_id, conversations=conversations)
                store._path = path
                return store
            except Exception:
                pass
        store = ConversationStore()
        store._path = path
        return store

    def save(self) -> None:
        if not self._path:
            return
        os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "active_id": self.active_id,
                    "conversations": [
                        {
                            "id": c.id,
                            "title": c.title,
                            "conversation_url": c.conversation_url,
                            "created_at": c.created_at,
                            "updated_at": c.updated_at,
                            "messages": [asdict(m) for m in c.messages],
                        }
                        for c in self.conversations
                    ],
                },
                f,
                ensure_ascii=False,
                indent=2,
            )

    def get_active(self) -> Optional[Conversation]:
        if not self.active_id:
            return None
        return self.get_by_id(self.active_id)

    def get_by_id(self, conv_id: str) -> Optional[Conversation]:
        for conv in self.conversations:
            if conv.id == conv_id:
                return conv
        return None

    def set_active(self, conv_id: str) -> Optional[Conversation]:
        conv = self.get_by_id(conv_id)
        if conv:
            self.active_id = conv_id
            self.save()
        return conv

    def create(self, title: str = DEFAULT_TITLE) -> Conversation:
        conv = Conversation.new(title=title)
        self.conversations.insert(0, conv)
        self.active_id = conv.id
        self.save()
        return conv

    def update_conversation(
        self,
        conv_id: str,
        *,
        title: Optional[str] = None,
        conversation_url: Optional[str] = None,
        messages: Optional[list[ChatMessage]] = None,
    ) -> Optional[Conversation]:
        conv = self.get_by_id(conv_id)
        if not conv:
            return None
        if title is not None and title.strip():
            conv.title = title.strip()
        if conversation_url is not None:
            conv.conversation_url = conversation_url
        if messages is not None:
            conv.messages = messages
        conv.updated_at = datetime.now().isoformat(timespec="seconds")
        self.save()
        return conv

    def rename_if_changed(self, conv_id: str, new_title: str) -> bool:
        title = (new_title or "").strip()
        if not title or title == DEFAULT_TITLE:
            return False
        conv = self.get_by_id(conv_id)
        if not conv or conv.title == title:
            return False
        conv.title = title
        conv.updated_at = datetime.now().isoformat(timespec="seconds")
        self.save()
        return True

    def sorted_conversations(self) -> list[Conversation]:
        return sorted(
            self.conversations,
            key=lambda c: c.updated_at or c.created_at,
            reverse=True,
        )


@dataclass
class SessionState:
    conversation_url: str = ""
    updated_at: str = ""
    messages: list[ChatMessage] = field(default_factory=list)


class SessionStore:
    def __init__(self, conv_path: str) -> None:
        self._path = conv_path

    def load(self) -> SessionState:
        store = ConversationStore.load(self._path)
        conv = store.get_active()
        if conv:
            return SessionState(
                conversation_url=conv.conversation_url,
                updated_at=conv.updated_at,
                messages=conv.messages,
            )
        return SessionState()

    def save(
        self,
        conversation_url: str = "",
        messages: Optional[list[ChatMessage]] = None,
    ) -> None:
        store = ConversationStore.load(self._path)
        if not store.active_id:
            conv = store.create()
            store = ConversationStore.load(self._path)
            conv_id = conv.id
        else:
            conv_id = store.active_id
        store.update_conversation(
            conv_id,
            conversation_url=conversation_url or None,
            messages=messages,
        )
