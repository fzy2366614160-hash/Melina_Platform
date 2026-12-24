"""英语单词书进度。手机和电脑把过滤进度报到云端，不另做手动同步。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def empty_progress() -> Dict[str, Any]:
    return {
        "version": 1,
        "updated_at": "",
        "books": {},
        "wordbook_cursor": {},
        "wordbook_ignore": {},
        "wordbook_filter_today": {"date": "", "books": {}},
        "favorites": [],
    }


def _book_words_ignore(raw: Any) -> List[str]:
    if isinstance(raw, dict):
        items = raw.keys()
    elif isinstance(raw, (list, tuple, set)):
        items = raw
    else:
        items = []
    out: List[str] = []
    seen = set()
    for item in items:
        lem = str(item or "").strip().lower()
        if lem and lem not in seen:
            seen.add(lem)
            out.append(lem)
    return out


def normalize_progress(raw: Any) -> Dict[str, Any]:
    data = empty_progress()
    if not isinstance(raw, dict):
        return data
    data["updated_at"] = str(raw.get("updated_at") or "")
    books = raw.get("books") if isinstance(raw.get("books"), dict) else {}
    data["books"] = {str(k): dict(v) for k, v in books.items() if isinstance(v, dict)}
    cursor = raw.get("wordbook_cursor") if isinstance(raw.get("wordbook_cursor"), dict) else {}
    data["wordbook_cursor"] = {
        str(bid): dict(modes) for bid, modes in cursor.items() if isinstance(modes, dict)
    }
    ignore = raw.get("wordbook_ignore") if isinstance(raw.get("wordbook_ignore"), dict) else {}
    data["wordbook_ignore"] = {str(bid): _book_words_ignore(val) for bid, val in ignore.items()}
    today = raw.get("wordbook_filter_today") if isinstance(raw.get("wordbook_filter_today"), dict) else {}
    books_today = today.get("books") if isinstance(today.get("books"), dict) else {}
    data["wordbook_filter_today"] = {
        "date": str(today.get("date") or ""),
        "books": {str(k): int(v or 0) for k, v in books_today.items()},
    }
    favs = []
    for item in raw.get("favorites") or []:
        if not isinstance(item, dict):
            continue
        lem = str(item.get("lemma") or "").strip().lower()
        if not lem:
            continue
        favs.append(
            {
                "lemma": lem,
                "fav_type": str(item.get("fav_type") or "yellow"),
                "fav_source": str(item.get("fav_source") or "wordbook"),
                "book_id": str(item.get("book_id") or ""),
            }
        )
    data["favorites"] = favs
    return data


def apply_report(current: Any, report: Any) -> Dict[str, Any]:
    progress = normalize_progress(current)
    payload = report if isinstance(report, dict) else {}
    book_id = str(payload.get("book_id") or "").strip()
    mode = str(payload.get("mode") or "filter").strip() or "filter"
    cursor = str(payload.get("cursor") or "").strip().lower()
    lemma = str(payload.get("lemma") or "").strip().lower()
    action = str(payload.get("action") or "").strip()
    if book_id:
        book = dict(progress["books"].get(book_id) or {})
        if cursor:
            book["cursor"] = cursor
            progress["wordbook_cursor"].setdefault(book_id, {})[mode] = cursor
        book["mode"] = mode
        book["left_filter"] = bool(payload.get("left_filter"))
        book["updated_at"] = _now()
        if lemma:
            book["last_lemma"] = lemma
            book["last_action"] = action
        progress["books"][book_id] = book
    if isinstance(payload.get("wordbook_ignore"), dict):
        for bid, val in payload["wordbook_ignore"].items():
            progress["wordbook_ignore"][str(bid)] = _book_words_ignore(val)
    elif book_id and action == "ignore" and lemma:
        ignored = _book_words_ignore(progress["wordbook_ignore"].get(book_id))
        if lemma not in ignored:
            ignored.append(lemma)
        progress["wordbook_ignore"][book_id] = ignored
    if isinstance(payload.get("wordbook_filter_today"), dict):
        today = payload["wordbook_filter_today"]
        books_today = today.get("books") if isinstance(today.get("books"), dict) else {}
        progress["wordbook_filter_today"] = {
            "date": str(today.get("date") or ""),
            "books": {str(k): int(v or 0) for k, v in books_today.items()},
        }
    if action in ("yellow", "red") and lemma:
        favs = [item for item in progress["favorites"] if item.get("lemma") != lemma]
        favs.append(
            {
                "lemma": lemma,
                "fav_type": "red" if action == "red" else "yellow",
                "fav_source": "filter",
                "book_id": book_id,
            }
        )
        progress["favorites"] = favs
    progress["updated_at"] = _now()
    return progress


def apply_progress_to_workspace(workspace: Dict[str, Any], progress: Any) -> Dict[str, Any]:
    ws = workspace if isinstance(workspace, dict) else {}
    data = normalize_progress(progress)
    cursor = ws.setdefault("wordbook_cursor", {})
    if not isinstance(cursor, dict):
        cursor = {}
        ws["wordbook_cursor"] = cursor
    for bid, modes in data["wordbook_cursor"].items():
        slot = cursor.setdefault(bid, {})
        if isinstance(slot, dict) and isinstance(modes, dict):
            slot.update(modes)
    ignore = ws.setdefault("wordbook_ignore", {})
    if not isinstance(ignore, dict):
        ignore = {}
        ws["wordbook_ignore"] = ignore
    for bid, lemmas in data["wordbook_ignore"].items():
        ignore[bid] = list(lemmas)
    if data["wordbook_filter_today"].get("date"):
        ws["wordbook_filter_today"] = data["wordbook_filter_today"]
    words = ws.setdefault("words", [])
    if not isinstance(words, list):
        words = []
        ws["words"] = words
    by_lemma = {}
    for word in words:
        if isinstance(word, dict):
            key = str(word.get("lemma") or "").strip().lower()
            if key:
                by_lemma[key] = word
    for fav in data["favorites"]:
        lem = fav["lemma"]
        word = by_lemma.get(lem)
        if word is None:
            word = {"lemma": lem, "favorited": True}
            words.append(word)
            by_lemma[lem] = word
        word["favorited"] = True
        word["fav_type"] = fav.get("fav_type") or "yellow"
        word["fav_source"] = fav.get("fav_source") or "filter"
    return ws
