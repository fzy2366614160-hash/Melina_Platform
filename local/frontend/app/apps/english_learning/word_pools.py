# -*- coding: utf-8 -*-
"""今日计划的单词池。

计划阶段只定数量。生单词按来源（某本单词书，或检索库）在今天再抽；
应用单词不看来源，从全部红星里抽。

同一词出现在两本单词书里：每本书各算一个可学词，合计只算一个。
从书 A 加入今日计划后，书 B 和检索库都要避开它。
单词书来源还必须是「词书/过滤收藏」且已经过滤；检索收藏不算进单词书。
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Set

from app.apps.english_learning import model as elm


def book_order(book: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for raw in book.get("words") or []:
        if isinstance(raw, dict):
            lem = str(raw.get("lemma") or raw.get("word") or "").strip().lower()
        else:
            lem = str(raw).strip().lower()
        if lem and lem not in seen:
            seen.add(lem)
            out.append(lem)
    return out


def filtered_lemmas(ws: Dict[str, Any], book: Dict[str, Any]) -> List[str]:
    """已过滤 = cursor 之前的词。cursor 指向的是还没处理完的当前词。"""
    orig = book_order(book)
    bid = str(book.get("id") or "")
    store = (ws.get("wordbook_cursor") or {}).get(bid)
    if not isinstance(store, dict):
        return []
    raw = store.get("filter")
    if isinstance(raw, int):
        return orig[: max(0, min(raw, len(orig)))]
    lem = str(raw or "").strip().lower()
    if lem in orig:
        return orig[: orig.index(lem)]
    return []


def reserved_lemmas(ws: Dict[str, Any]) -> Set[str]:
    """今天已经占用的词。昨天选了但没复习完的，不占今天的名额。"""
    taken: Set[str] = set()
    plan = ws.get("daily_plan")
    if isinstance(plan, dict) and str(plan.get("date") or "") == date.today().isoformat():
        for task in plan.get("tasks") or []:
            if not isinstance(task, dict):
                continue
            if task.get("kind") not in ("new_words", "app_words"):
                continue
            for item in task.get("selected") or []:
                if isinstance(item, dict):
                    lem = str(item.get("lemma") or "").strip().lower()
                else:
                    lem = str(item or "").strip().lower()
                if lem:
                    taken.add(lem)
            for lem in task.get("passed_today") or []:
                text = str(lem or "").strip().lower()
                if text:
                    taken.add(text)
    legacy = elm.today_word_plan(ws)
    if isinstance(legacy, dict):
        for lem in legacy.get("lemmas") or []:
            text = str(lem).strip().lower()
            if text:
                taken.add(text)
    return taken


def _learnable(word: Dict[str, Any], reserved: Set[str]) -> bool:
    lem = str(word.get("lemma") or "").strip().lower()
    if not lem or lem in reserved:
        return False
    if not word.get("favorited"):
        return False
    if word.get("consider", True) is False:
        return False
    if elm.is_ebbinghaus_blocked(word):
        return False
    return True


def book_new_pool(ws: Dict[str, Any], book: Dict[str, Any], reserved: Set[str] | None = None) -> List[str]:
    """一本单词书里可以加入「生单词」的词。

    黄星、收藏来自单词书或过滤、已经过滤、没被遗忘曲线挡住、还没进今天的计划。
    检索收藏即使也出现在这本书里，也不算这本书的可学词。
    """
    taken = reserved if reserved is not None else reserved_lemmas(ws)
    allowed = set(filtered_lemmas(ws, book))
    out: List[str] = []
    words = ws.get("words") or []
    for lem in book_order(book):
        if lem not in allowed:
            continue
        word = elm.find_word_by_lemma(words, lem)
        if word is None or not _learnable(word, taken):
            continue
        if elm.fav_type_of(word) != "yellow":
            continue
        if elm.fav_source_of(word) not in ("wordbook", "filter"):
            continue
        out.append(lem)
    return out


def search_new_pool(ws: Dict[str, Any], reserved: Set[str] | None = None) -> List[str]:
    """检索库里的生单词：黄星且收藏来源是检索。不要求过滤，也不挂在某一本书上。"""
    taken = reserved if reserved is not None else reserved_lemmas(ws)
    out: List[str] = []
    for word in ws.get("words") or []:
        if not isinstance(word, dict) or not _learnable(word, taken):
            continue
        if elm.fav_type_of(word) != "yellow":
            continue
        if elm.fav_source_of(word) != "search":
            continue
        lem = str(word.get("lemma") or "").strip().lower()
        if lem:
            out.append(lem)
    return out


def app_word_pool(ws: Dict[str, Any], reserved: Set[str] | None = None) -> List[str]:
    """应用单词：全部红星，不看来自哪本书。到期的排在前面。"""
    taken = reserved if reserved is not None else reserved_lemmas(ws)
    rows = []
    for word in ws.get("words") or []:
        if not isinstance(word, dict) or not _learnable(word, taken):
            continue
        if elm.fav_type_of(word) != "red":
            continue
        lem = str(word.get("lemma") or "").strip().lower()
        if not lem:
            continue
        due = 0 if elm.is_review_due(word) else 1
        nxt = str((word.get("review") or {}).get("next_review") or "")
        rows.append((due, nxt, lem))
    rows.sort()
    return [lem for _due, _nxt, lem in rows]


def book_yellow_filtered(ws: Dict[str, Any], book: Dict[str, Any]) -> List[str]:
    """已过滤且列表上显示为黄星的词（含暂不可学的），用来解释「少了一个」。"""
    allowed = set(filtered_lemmas(ws, book))
    out: List[str] = []
    words = ws.get("words") or []
    for lem in book_order(book):
        if lem not in allowed:
            continue
        word = elm.find_word_by_lemma(words, lem)
        if word is None or not word.get("favorited"):
            continue
        if elm.fav_source_of(word) == "search":
            continue
        if elm.fav_type_of(word) != "yellow":
            continue
        out.append(lem)
    return out


def new_word_summary(ws: Dict[str, Any]) -> Dict[str, Any]:
    """生单词统计。各书可重叠；合计按词去重。"""
    reserved = reserved_lemmas(ws)
    per_book: List[Dict[str, Any]] = []
    unique: Set[str] = set()
    try:
        from app.apps.english_learning.widgets.wordbook_panel import load_word_books

        books = [b for b in (load_word_books() or []) if isinstance(b, dict)]
    except Exception:
        books = []
    for book in books:
        pool = book_new_pool(ws, book, reserved)
        unique.update(pool)
        per_book.append({
            "id": str(book.get("id") or ""),
            "name": str(book.get("name") or book.get("id") or ""),
            "learnable": len(pool),
        })
    search = search_new_pool(ws, reserved)
    unique.update(search)
    yellow_total = 0
    for word in ws.get("words") or []:
        if isinstance(word, dict) and word.get("favorited") and elm.fav_type_of(word) == "yellow":
            yellow_total += 1
    return {
        "yellow_total": yellow_total,
        "learnable": len(unique),
        "search": len(search),
        "books": per_book,
    }


def app_word_summary(ws: Dict[str, Any]) -> Dict[str, int]:
    reserved = reserved_lemmas(ws)
    red_total = 0
    for word in ws.get("words") or []:
        if isinstance(word, dict) and word.get("favorited") and elm.fav_type_of(word) == "red":
            red_total += 1
    return {"red_total": red_total, "learnable": len(app_word_pool(ws, reserved))}
