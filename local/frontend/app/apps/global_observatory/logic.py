"""全球信息观察系统：分类过滤、排序与面包屑（纯逻辑，无 UI 依赖）。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple


def _parse_iso(ts: str) -> Optional[datetime]:
    if not ts or not str(ts).strip():
        return None
    s = str(ts).strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def recency_weight(published_at: str, *, now: Optional[datetime] = None) -> float:
    """0~1，越新越高；超过约 7 天趋近于 0。"""
    dt = _parse_iso(published_at)
    if dt is None:
        return 0.35
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    base = now or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    hours = max(0.0, (base - dt).total_seconds() / 3600.0)
    return max(0.0, 1.0 - min(hours, 168.0) / 168.0)


def sort_score(item: Dict[str, Any], *, now: Optional[datetime] = None) -> float:
    """综合排序：score * 0.6 + 时间权重 * 0.4（score 按 5 分制归一），并乘来源权重。"""
    sc = float(item.get("score", 0) or 0)
    sc_n = max(0.0, min(1.0, sc / 5.0))
    rw = recency_weight(str(item.get("published_at", "") or ""), now=now)
    w = float(item.get("source_weight", 1.0) or 1.0)
    return (0.6 * sc_n + 0.4 * rw) * max(0.3, min(1.5, w))


def filter_by_level(items: List[Dict[str, Any]], level: str) -> List[Dict[str, Any]]:
    lv = (level or "normal").strip().lower()
    out: List[Dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        cur = str(it.get("level", "normal") or "normal").strip().lower()
        if cur not in ("important", "normal", "low"):
            cur = "normal"
        if cur == lv:
            out.append(it)
    return out


def descendant_category_ids_for_node(node: Dict[str, Any]) -> Set[str]:
    """节点自身 id + 所有后代分类 id。"""
    ids: Set[str] = {str(node.get("id", "") or "")}
    for ch in node.get("children") or []:
        if isinstance(ch, dict):
            ids |= descendant_category_ids_for_node(ch)
    return {x for x in ids if x}


def item_count_for_tree_node(node: Dict[str, Any], item_by_cat: Dict[str, int]) -> int:
    """父节点计数 = 子树内所有 category_id 的条目数之和。"""
    ids = descendant_category_ids_for_node(node)
    return sum(int(item_by_cat.get(i, 0) or 0) for i in ids)


def _walk_categories(nodes: List[Dict[str, Any]], acc: List[str]) -> List[Tuple[str, List[str]]]:
    out: List[Tuple[str, List[str]]] = []
    for n in nodes:
        if not isinstance(n, dict):
            continue
        nid = str(n.get("id", ""))
        name = str(n.get("name", "") or "未命名")
        path = acc + [name]
        out.append((nid, path))
        ch = n.get("children")
        if isinstance(ch, list) and ch:
            out.extend(_walk_categories(ch, path))
    return out


def category_paths(roots: List[Dict[str, Any]]) -> Dict[str, List[str]]:
    """id -> 从根到该节点的名称路径。"""
    return {cid: path for cid, path in _walk_categories(roots, [])}


def descendant_category_ids(roots: List[Dict[str, Any]], selected_id: str) -> Set[str]:

    def find(nlist: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        for n in nlist:
            if not isinstance(n, dict):
                continue
            if str(n.get("id", "")) == selected_id:
                return n
            ch = n.get("children")
            if isinstance(ch, list):
                got = find(ch)
                if got is not None:
                    return got
        return None

    def collect(n: Dict[str, Any]) -> Set[str]:
        s = {str(n.get("id", ""))}
        for ch in n.get("children") or []:
            if isinstance(ch, dict):
                s |= collect(ch)
        return s

    node = find(roots)
    if node is None:
        return set()
    return collect(node)


def filter_items_within_hours(
    items: List[Dict[str, Any]],
    *,
    hours: float = 24.0,
    now: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """仅保留 published_at 落在最近 hours 小时内的条目（无时区则按 UTC 解释）。"""
    if hours <= 0:
        return []
    base = now or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    out: List[Dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        dt = _parse_iso(str(it.get("published_at", "") or ""))
        if dt is None:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta_h = (base - dt).total_seconds() / 3600.0
        if delta_h <= hours:
            out.append(it)
    return out


def filter_items(
    items: List[Dict[str, Any]],
    *,
    category_ids: Optional[Set[str]] = None,
    search: str = "",
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    q = (search or "").strip().lower()
    for it in items:
        if not isinstance(it, dict):
            continue
        if category_ids is not None and str(it.get("category_id", "")) not in category_ids:
            continue
        if q:
            blob = " ".join(
                [
                    str(it.get("title", "")),
                    str(it.get("source", "")),
                    str(it.get("summary", "")),
                    " ".join(str(t) for t in (it.get("tags") or []) if t),
                ]
            ).lower()
            if q not in blob:
                continue
        out.append(it)
    return out


def sort_items(items: List[Dict[str, Any]], mode: str) -> List[Dict[str, Any]]:
    mode = (mode or "composite").strip().lower()
    items = list(items)

    def _key_time(x: Dict[str, Any]) -> float:
        dt = _parse_iso(str(x.get("published_at", "") or ""))
        if dt is None:
            return 0.0
        return dt.timestamp()

    if mode == "score":
        items.sort(
            key=lambda x: float(x.get("score", 0) or 0) * float(x.get("source_weight", 1.0) or 1.0),
            reverse=True,
        )
    elif mode == "time":
        items.sort(key=_key_time, reverse=True)
    else:
        items.sort(key=lambda x: sort_score(x), reverse=True)
    return items
