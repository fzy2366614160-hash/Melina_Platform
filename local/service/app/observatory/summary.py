"""用观察库里已存的条目生成近几天新闻总结。不触发刷新。"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from app.data_layout import default_data_root

SECTION_ORDER = (
    "政治",
    "经济金融",
    "科技",
    "其他（环境、冲突、战争）",
    "小科技（订阅、开源项目、测评）",
)
EMPTY_SECTION = "这一节暂无近几天的新闻。"
RECENT_DAYS = 7

_SMALL_TECH_KINDS = {"review", "practice", "github"}
_SMALL_TECH_CATEGORIES = {"opensource", "product_update"}
_POLITICS_MARKERS = ("政治", "政策", "选举", "政府", "外交", "议会", "制裁")
_ECONOMY_MARKERS = ("经济", "金融", "财经", "市场", "股市", "央行", "利率", "通胀", "融资", "财报")
_TECH_MARKERS = ("科技", "人工智能", "芯片", "软件", "互联网")
_OTHER_MARKERS = ("环境", "气候", "冲突", "战争", "停火", "地震", "洪水")


def observatory_store_path() -> str:
    env = str(os.getenv("LLM_BACKEND_DATA_DIR", "") or "").strip()
    root = env or default_data_root()
    return os.path.join(root, "news", "observatory.json")


def load_stored_items(path: Optional[str] = None) -> List[Dict[str, Any]]:
    store = path or observatory_store_path()
    if not os.path.isfile(store):
        return []
    try:
        with open(store, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return []
    items = raw.get("items") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def _parse_time(raw: str) -> Optional[datetime]:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _blob(item: Dict[str, Any]) -> str:
    parts = [
        str(item.get("title") or ""),
        str(item.get("summary") or ""),
        str(item.get("category_id") or ""),
        str(item.get("source_kind") or ""),
        str(item.get("source_type") or ""),
        " ".join(str(x) for x in (item.get("tags") or []) if x),
        " ".join(str(x) for x in (item.get("keywords") or []) if x),
    ]
    return " ".join(parts).casefold()


def classify_item(item: Dict[str, Any]) -> str:
    kind = str(item.get("source_kind") or "").strip().lower()
    category = str(item.get("category_id") or "").strip()
    blob = _blob(item)
    if kind in _SMALL_TECH_KINDS or category in _SMALL_TECH_CATEGORIES:
        return "小科技（订阅、开源项目、测评）"
    if any(marker in blob for marker in ("开源", "测评", "评测", "github")):
        return "小科技（订阅、开源项目、测评）"
    if category == "g_politics" or any(marker in blob for marker in _POLITICS_MARKERS):
        return "政治"
    if category in {"biz_market", "biz_corp", "g_economy"} or any(marker in blob for marker in _ECONOMY_MARKERS):
        return "经济金融"
    if category == "ai_frontier" or any(marker in blob for marker in _TECH_MARKERS):
        return "科技"
    if any(marker in blob for marker in _OTHER_MARKERS):
        return "其他（环境、冲突、战争）"
    return "其他（环境、冲突、战争）"


def _recent(item: Dict[str, Any], *, now: datetime, days: int) -> bool:
    published = _parse_time(str(item.get("published_at") or ""))
    if published is None:
        return False
    return published >= now - timedelta(days=days)


def build_recent_summary(
    items: Optional[List[Dict[str, Any]]] = None,
    *,
    days: int = RECENT_DAYS,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    moment = now or datetime.now()
    rows = items if items is not None else load_stored_items()
    grouped = {name: [] for name in SECTION_ORDER}
    for item in rows:
        if not _recent(item, now=moment, days=days):
            continue
        grouped[classify_item(item)].append(item)

    sections = []
    lines = [f"近{days}天新闻总结", ""]
    for name in SECTION_ORDER:
        picked = grouped[name][:8]
        entries = []
        for item in picked:
            title = str(item.get("title") or "").strip() or "无标题"
            source = str(item.get("source") or "").strip() or "未知来源"
            summary = str(item.get("summary") or "").strip()
            entries.append({"title": title, "source": source, "summary": summary[:180]})
        if entries:
            text = "\n".join(
                f"- {row['title']}（{row['source']}）" + (f"：{row['summary']}" if row["summary"] else "")
                for row in entries
            )
        else:
            text = EMPTY_SECTION
        sections.append({"name": name, "empty": not entries, "items": entries, "text": text})
        lines.append(name)
        lines.append(text)
        lines.append("")
    return {
        "days": days,
        "generated_at": moment.isoformat(timespec="seconds"),
        "sections": sections,
        "text": "\n".join(lines).strip(),
    }
