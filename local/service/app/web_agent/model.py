"""网页 Agent 数据模型与默认数据。"""

from __future__ import annotations

from typing import Any, Dict, List


def sample_assistants() -> Dict[str, Any]:
    return {
        "version": 1,
        "assistants": [
            {
                "id": "doubao",
                "name": "豆包",
                "url": "https://www.doubao.com/chat",
                "created_at": "2026-07-07T09:00:00",
                "updated_at": "2026-07-07T09:00:00",
            },
            {
                "id": "grok-cursor",
                "name": "grok-cursor",
                "url": "https://api.cursor.com",
                "kind": "cursor",
                "created_at": "2026-12-23T15:00:00",
                "updated_at": "2026-12-23T15:00:00",
            },
        ],
    }
