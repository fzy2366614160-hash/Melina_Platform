"""今日任务板：清单归并、延续未完成、工作记录与日报素材。

纯数据逻辑，不依赖 Qt。桌面端与后端工具共用这一份。
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

# 括号里的性质 → (todo_category, kind)
_CATEGORY_TAGS = {
    "工作": ("work", "company"),
    "进步": ("growth", "normal"),
    "规律": ("routine", "daily"),
    "杂事": ("misc", "normal"),
}
_NON_WORK = {"growth", "routine", "misc"}
_PAREN_TAG_RE = re.compile(r"[（(]\s*(工作|工|进步|规律|杂事)\s*[）)]")
_BARE_WORK_RE = re.compile(r"(?:^|[\s,，:：])工作\s*$")
_NUM_RE = re.compile(r"^\d+\s*[\.、．\)]\s*")
_CN_COUNT = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
# 「以上都是工作任务」这类句子是在给前面的事项定性，本身不是一条任务。
_QUALIFIER_RE = re.compile(
    r"^(?:"
    r"前(?:面)?\s*(?P<first>\d+|[一二两三四五六七八九十])\s*[条项个]"
    r"|上面\s*(?P<last>\d+|[一二两三四五六七八九十])\s*[条项个]"
    r"|(?P<all>以上|上面|前面|这些|全部|下述|如下)"
    r")"
)
_PUNCT_RE = re.compile(r"[\s,，。；;、：:！!？?\-—_（）()【】\[\]\"'“”]+")
# 这些词太泛，单独重合不能把两条任务并成父子。
_MATCH_STOP = ("提测", "一下", "模块", "优化", "开发", "完成", "修改", "测试", "提交", "修复", "管理")
_COMPLETE_RE = re.compile(r"完成任务|标记完成|关闭任务|任务完成")
_LOG_RE = re.compile(r"今天做了|记录一下|随手记|工作记录")

MATCH_LCS = 4


def today_key(day: Optional[str] = None) -> str:
    raw = str(day or "").strip()[:10]
    if raw:
        try:
            return date.fromisoformat(raw).isoformat()
        except ValueError:
            pass
    return date.today().isoformat()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"


def _norm(text: str) -> str:
    return _PUNCT_RE.sub("", str(text or "")).lower()


def _match_key(text: str) -> str:
    key = _norm(text)
    for word in _MATCH_STOP:
        key = key.replace(word, "")
    return key


def longest_common_substring(a: str, b: str) -> str:
    if not a or not b:
        return ""
    if len(a) > 80:
        a = a[:80]
    if len(b) > 80:
        b = b[:80]
    best = ""
    prev = [0] * (len(b) + 1)
    for i, ca in enumerate(a):
        cur = [0] * (len(b) + 1)
        for j, cb in enumerate(b):
            if ca == cb:
                cur[j + 1] = prev[j] + 1
                if cur[j + 1] > len(best):
                    best = a[i + 1 - cur[j + 1] : i + 1]
        prev = cur
    return best


def _canonical_tag(tag: str) -> str:
    if tag == "工":
        return "工作"
    return tag


def _strip_marker(line: str) -> Tuple[str, str]:
    """(工)、（工作）或句尾单独的「工作」是工作标记，从标题里拿掉。"""
    matches = list(_PAREN_TAG_RE.finditer(line))
    if matches:
        mark = matches[-1]
        tag = _canonical_tag(mark.group(1))
        body = (line[: mark.start()] + line[mark.end() :]).strip(" ,，:：")
        return body, tag
    bare = _BARE_WORK_RE.search(line)
    if bare is not None and bare.start() > 0:
        return line[: bare.start()].strip(" ,，:："), "工作"
    return line.strip(), ""


def _item_from_body(body: str, tag: str) -> Optional[Dict[str, Any]]:
    title = str(body or "").strip()
    if not title:
        return None
    cat, kind = _CATEGORY_TAGS.get(tag, ("misc", "normal"))
    return {
        "title": title,
        "tag": tag,
        "todo_category": cat,
        "kind": kind,
        "work": cat == "work",
    }


def parse_day_lines(text: str) -> List[Dict[str, Any]]:
    """编号清单，或带 (工)/工作/进步/规律/杂事 标记的句子。没标记的普通句子不在这里收。"""
    items: List[Dict[str, Any]] = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        numbered = bool(_NUM_RE.match(line))
        body, tag = _strip_marker(_NUM_RE.sub("", line).strip() if numbered else line)
        if not numbered and not tag:
            continue
        item = _item_from_body(body, tag)
        if item is not None:
            items.append(item)
    return items


def _small_count(token: str) -> Optional[int]:
    text = str(token or "").strip()
    if text.isdigit():
        count = int(text)
        return count if 1 <= count <= 20 else None
    return _CN_COUNT.get(text)


def _qualifier_tag(line: str) -> str:
    if "工作" in line:
        return "工作"
    if "规律" in line:
        return "规律"
    if "进步" in line:
        return "进步"
    if "杂事" in line or "个人" in line:
        return "杂事"
    return ""


def _capture_qualifier(line: str) -> Optional[Dict[str, Any]]:
    """说明句：给前面已经写下的事项定性，不单独成为任务。"""
    text = str(line or "").strip()
    if not text or not re.search(r"(是|算|属于|为|算作)", text):
        return None
    matched = _QUALIFIER_RE.match(text)
    if matched is None:
        return None
    tag = _qualifier_tag(text)
    if not tag:
        return None
    if matched.group("first"):
        count = _small_count(matched.group("first"))
        if not count:
            return {"tag": tag, "span": "all"}
        return {"tag": tag, "span": "first", "count": count}
    if matched.group("last"):
        count = _small_count(matched.group("last"))
        if not count:
            return {"tag": tag, "span": "all"}
        return {"tag": tag, "span": "last", "count": count}
    return {"tag": tag, "span": "all"}


def _apply_qualifier(items: List[Dict[str, Any]], qual: Dict[str, Any]) -> None:
    cat, kind = _CATEGORY_TAGS.get(str(qual.get("tag") or ""), ("misc", "normal"))
    span = str(qual.get("span") or "all")
    count = int(qual.get("count") or 0)
    if span == "first" and count > 0:
        chosen = items[:count]
    elif span == "last" and count > 0:
        chosen = items[-count:]
    else:
        chosen = items
    for item in chosen:
        item["tag"] = qual.get("tag") or ""
        item["todo_category"] = cat
        item["kind"] = kind
        item["work"] = cat == "work"


def normalize_capture_items(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """丢掉说明句，并按它指定的性质改前面的事项。标题可以是模型补全后的句子。"""
    kept: List[Dict[str, Any]] = []
    for raw in items or []:
        if not isinstance(raw, dict):
            continue
        title = str(raw.get("title") or "").strip()
        source = str(raw.get("raw") or title).strip()
        qual = _capture_qualifier(source) or _capture_qualifier(title)
        if qual:
            _apply_qualifier(kept, qual)
            continue
        plain = _NUM_RE.sub("", title).strip()
        body, tag = _strip_marker(plain)
        if raw.get("work") is True and not tag:
            tag = "工作"
        item = _item_from_body(body, tag)
        if item is None:
            continue
        if "work" in raw and raw.get("work") is False and not tag:
            item["todo_category"] = "misc"
            item["kind"] = "normal"
            item["work"] = False
        origin = str(raw.get("raw") or "").strip()
        if origin and origin != item["title"]:
            item["content"] = origin
        kept.append(item)
    return kept


def parse_capture_lines(text: str) -> List[Dict[str, Any]]:
    """随手添加：一行一件事。没写标记就是个人事务。说明句不单独成条。"""
    rows: List[Dict[str, Any]] = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        plain = _NUM_RE.sub("", line).strip()
        if plain:
            rows.append({"title": plain, "raw": plain})
    return normalize_capture_items(rows)


def classify_utterance(text: str) -> str:
    """list | complete | log | none。聊天里只自动吃这三类，避免把闲聊写进日报。"""
    raw = str(text or "").strip()
    if not raw:
        return "none"
    if len(parse_day_lines(raw)) >= 1 and (
        len([ln for ln in raw.splitlines() if _NUM_RE.match(ln.strip())]) >= 2
        or any(_PAREN_TAG_RE.search(ln) or _BARE_WORK_RE.search(ln) for ln in raw.splitlines())
    ):
        return "list"
    if _COMPLETE_RE.search(raw):
        return "complete"
    if _LOG_RE.search(raw):
        return "log"
    return "none"


def _task_done(task: Dict[str, Any]) -> bool:
    if bool(task.get("is_completed")):
        return True
    if str(task.get("kind")) == "daily":
        tgt = max(1, int(task.get("weekly_target") or 1))
        return int(task.get("weekly_done") or 0) >= tgt
    return int(task.get("progress") or 0) >= 100


def _sub_done(sub: Dict[str, Any]) -> bool:
    return str(sub.get("status") or "") == "completed"


def _open_tasks(tasks: List[Any]) -> List[Dict[str, Any]]:
    return [t for t in tasks if isinstance(t, dict) and not _task_done(t)]


def best_task_match(
    title: str, tasks: List[Any]
) -> Tuple[Optional[Dict[str, Any]], str]:
    """返回最相近的未完成任务。并列时不归并，交给调用方新建。"""
    query = _match_key(title)
    if len(query) < 2:
        return None, ""
    ranked: List[Tuple[int, float, Dict[str, Any], str]] = []
    for task in _open_tasks(tasks):
        name = _match_key(str(task.get("title") or ""))
        if not name:
            continue
        common = longest_common_substring(query, name)
        if len(common) < MATCH_LCS:
            continue
        cover = len(common) / max(len(query), 1)
        ranked.append((len(common), cover, task, common))
    if not ranked:
        return None, ""
    ranked.sort(key=lambda x: (x[0], x[1]), reverse=True)
    top_len = ranked[0][0]
    tied = [row for row in ranked if row[0] == top_len]
    if len(tied) > 1:
        return None, ""
    return ranked[0][2], ranked[0][3]


def best_subtask_match(
    title: str, tasks: List[Any]
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], str]:
    query = _match_key(title)
    ranked: List[Tuple[int, Dict[str, Any], Dict[str, Any], str]] = []
    for task in tasks:
        if not isinstance(task, dict):
            continue
        for sub in task.get("subtasks") or []:
            if not isinstance(sub, dict) or _sub_done(sub):
                continue
            name = _match_key(str(sub.get("title") or ""))
            common = longest_common_substring(query, name)
            if len(common) >= MATCH_LCS:
                ranked.append((len(common), task, sub, common))
    if not ranked:
        return None, None, ""
    ranked.sort(key=lambda x: x[0], reverse=True)
    if len(ranked) > 1 and ranked[0][0] == ranked[1][0]:
        return None, None, ""
    _n, task, sub, common = ranked[0]
    return task, sub, common


def _pin(node: Dict[str, Any], day: str) -> None:
    node["board_active"] = True
    node.setdefault("board_since", day)
    node["board_touched"] = day


def _redistribute(subs: List[Dict[str, Any]]) -> None:
    if not subs:
        return
    n = len(subs)
    base = 100 // n
    rem = 100 - base * n
    for i, sub in enumerate(subs):
        sub["weight"] = base + (1 if i < rem else 0)


def _same_title(a: str, b: str) -> bool:
    return _norm(a) == _norm(b) and bool(_norm(a))


def _find_subtask_title(task: Dict[str, Any], title: str) -> Optional[Dict[str, Any]]:
    for sub in task.get("subtasks") or []:
        if isinstance(sub, dict) and _same_title(str(sub.get("title") or ""), title):
            return sub
    return None


def _add_subtask(task: Dict[str, Any], title: str, category: str, day: str) -> Dict[str, Any]:
    subs = task.get("subtasks")
    if not isinstance(subs, list):
        subs = []
        task["subtasks"] = subs
    existing = _find_subtask_title(task, title)
    if existing is not None:
        existing["todo_category"] = category or existing.get("todo_category") or "misc"
        if not _sub_done(existing):
            _pin(existing, day)
        return existing
    idx = len(subs) + 1
    sub = {
        "id": _new_id("st"),
        "index": idx,
        "seq": idx,
        "title": title,
        "status": "not_started",
        "weight": 0,
        "hours": 0.0,
        "content": "",
        "todo_category": category,
        "board_active": True,
        "board_since": day,
        "x": 48.0,
        "y": 48.0 + (idx - 1) * 24.0,
    }
    subs.append(sub)
    _redistribute(subs)
    return sub


def _new_task(item: Dict[str, Any], day: str) -> Dict[str, Any]:
    now = _now()
    kind = str(item.get("kind") or "normal")
    task: Dict[str, Any] = {
        "id": _new_id("task"),
        "kind": kind,
        "title": item["title"],
        "content": "",
        "project_name": "",
        "category": "",
        "todo_category": item.get("todo_category") or "misc",
        "urgency": "一般",
        "start_date": "" if kind == "daily" else day,
        "end_date": "" if kind == "daily" else day,
        "progress": 0,
        "is_completed": False,
        "created_at": now,
        "updated_at": now,
        "completed_at": None,
        "progress_history": [],
        "subtasks": [],
        "board_active": True,
        "board_since": day,
    }
    if kind == "daily":
        task["weekly_target"] = 1
        task["weekly_done"] = 0
        task["week_key"] = ""
    return task


def _find_open_exact(tasks: List[Any], title: str) -> Optional[Dict[str, Any]]:
    for task in _open_tasks(tasks):
        if _same_title(str(task.get("title") or ""), title):
            return task
    return None


def task_written_on(task: Dict[str, Any], day: str) -> bool:
    """今天写下来的才算今日任务。改一句旧标题不会把它算成今天新写的。"""
    return str(task.get("created_at") or "")[:10] == str(day or "")[:10]


def task_is_long(task: Dict[str, Any]) -> bool:
    if str(task.get("kind") or "") == "daily":
        return True
    return str(task.get("todo_span") or task.get("span") or "") == "long"


def task_is_deferred(task: Dict[str, Any], day: str) -> bool:
    """日期已经过去、还没做完，并且不是长期任务。"""
    if _task_done(task) or task_written_on(task, day) or task_is_long(task):
        return False
    end = str(task.get("end_date") or task.get("due_date") or "")[:10]
    return bool(end) and end < str(day or "")[:10]


def list_bucket(task: Dict[str, Any], day: Optional[str] = None) -> str:
    """today / deferred / long / done。"""
    day_key = today_key(day)
    if _task_done(task):
        return "done"
    if task_written_on(task, day_key):
        return "today"
    if task_is_deferred(task, day_key):
        return "deferred"
    return "long"


def _absorb_deferred(today_task: Dict[str, Any], old: Dict[str, Any]) -> None:
    """延期那条的进度、正文和子任务收进今天这条，调用方再删掉旧条。"""
    if not str(today_task.get("content") or "").strip():
        today_task["content"] = str(old.get("content") or "")
    if not str(today_task.get("notes") or "").strip():
        today_task["notes"] = str(old.get("notes") or "")
    old_hist = old.get("progress_history") if isinstance(old.get("progress_history"), list) else []
    hist = today_task.setdefault("progress_history", [])
    if not isinstance(hist, list):
        hist = list(old_hist)
        today_task["progress_history"] = hist
    else:
        hist.extend(item for item in old_hist if isinstance(item, dict))
    previous = int(old.get("progress") or 0)
    if int(today_task.get("progress") or 0) == 0 and previous:
        today_task["progress"] = previous
    hist.append(
        {
            "from": previous,
            "to": int(today_task.get("progress") or 0),
            "note": f"延期任务并入：{old.get('title') or ''}",
            "at": _now(),
            "completed": False,
        }
    )
    old_subs = [row for row in (old.get("subtasks") or []) if isinstance(row, dict)]
    subs = today_task.get("subtasks") if isinstance(today_task.get("subtasks"), list) else []
    today_task["subtasks"] = subs + old_subs
    today_task["merged_from_id"] = str(old.get("id") or "")
    today_task["updated_at"] = _now()


def fold_same_title(data: Dict[str, Any], edited: Dict[str, Any], day: Optional[str] = None) -> str:
    """今日和延期标题对上时，进度并进今日那条，延期那条删掉。"""
    day_key = today_key(day)
    title = str(edited.get("title") or "")
    tasks = data.get("tasks") if isinstance(data.get("tasks"), list) else []
    bucket = list_bucket(edited, day_key)
    if bucket == "today":
        old = next(
            (
                row
                for row in tasks
                if isinstance(row, dict)
                and row is not edited
                and task_is_deferred(row, day_key)
                and _same_title(str(row.get("title") or ""), title)
            ),
            None,
        )
        if old is None:
            return ""
        _absorb_deferred(edited, old)
        old_id = str(old.get("id") or "")
        data["tasks"] = [row for row in tasks if row is not old]
        _drop_questions(data, task_id=old_id)
        return old_id
    if bucket != "deferred":
        return ""
    current = next(
        (
            row
            for row in tasks
            if isinstance(row, dict)
            and row is not edited
            and task_written_on(row, day_key)
            and _same_title(str(row.get("title") or ""), title)
        ),
        None,
    )
    if current is None:
        return ""
    _absorb_deferred(current, edited)
    old_id = str(edited.get("id") or "")
    data["tasks"] = [row for row in tasks if row is not edited]
    _drop_questions(data, task_id=old_id)
    return old_id


def _match_plan_title(title: str, plan_titles: List[str]) -> str:
    """只和长期计划标题相近、对不上具体任务时，返回计划名。"""
    fake = [{"id": name, "title": name, "is_completed": False, "progress": 0} for name in plan_titles if name]
    found, _common = best_task_match(title, fake)
    return str(found.get("title") or "") if found is not None else ""


def _questions(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    found = data.get("inbox_questions")
    if not isinstance(found, list):
        data["inbox_questions"] = []
        return data["inbox_questions"]
    return found


def _open_question_for(data: Dict[str, Any], task_id: str = "", note_id: str = "") -> Optional[Dict[str, Any]]:
    for item in _questions(data):
        if not isinstance(item, dict):
            continue
        if task_id and str(item.get("task_id") or "") == task_id:
            return item
        if note_id and str(item.get("note_id") or "") == note_id:
            return item
    return None


def queue_question(
    data: Dict[str, Any],
    *,
    kind: str,
    question: str,
    options: List[Dict[str, str]],
    task_id: str = "",
    note_id: str = "",
    note: str = "",
    title: str = "",
) -> Dict[str, Any]:
    """同一条任务或同一条进度只留一个问题，避免重复追问。"""
    existing = _open_question_for(data, task_id=task_id, note_id=note_id)
    payload = {
        "id": existing.get("id") if isinstance(existing, dict) else _new_id("q"),
        "kind": kind,
        "question": question,
        "options": options,
        "task_id": task_id,
        "note_id": note_id,
        "note": note,
        "title": title,
    }
    questions = _questions(data)
    if isinstance(existing, dict):
        existing.clear()
        existing.update(payload)
        return existing
    questions.append(payload)
    return payload


def _candidate_parents(title: str, tasks: List[Any], *, skip_id: str = "", limit: int = 4) -> List[Dict[str, str]]:
    query = _match_key(title)
    if len(query) < 2:
        return []
    ranked: List[Tuple[int, Dict[str, Any], str]] = []
    for task in _open_tasks(tasks):
        if str(task.get("id") or "") == skip_id:
            continue
        name = _match_key(str(task.get("title") or ""))
        if not name:
            continue
        common = longest_common_substring(query, name)
        if len(common) < MATCH_LCS and not (len(name) >= MATCH_LCS and name in query):
            continue
        ranked.append((max(len(common), MATCH_LCS if name in query else 0), task, common))
    ranked.sort(key=lambda row: row[0], reverse=True)
    out: List[Dict[str, str]] = []
    seen = set()
    for _score, task, _common in ranked:
        tid = str(task.get("id") or "")
        if not tid or tid in seen:
            continue
        seen.add(tid)
        out.append({"task_id": tid, "title": str(task.get("title") or "")})
        if len(out) >= limit:
            break
    return out


def certain_parent(title: str, tasks: List[Any], *, skip_id: str = "") -> Optional[Dict[str, Any]]:
    """新句子完整包含某一条任务名，才算确定。只重合几个字不算。多个就不确定。"""
    query = _norm(title)
    if len(query) < MATCH_LCS:
        return None
    hits: List[Dict[str, Any]] = []
    for task in _open_tasks(tasks):
        if str(task.get("id") or "") == skip_id:
            continue
        if task.get("inbox"):
            continue
        name = _norm(str(task.get("title") or ""))
        if len(name) < MATCH_LCS:
            continue
        if name in query:
            hits.append(task)
    if len(hits) == 1:
        return hits[0]
    return None


def filing_hint(title: str, tasks: List[Any], *, skip_id: str = "") -> Dict[str, Any]:
    """确定就归入；只要说不准属于哪一条，就列出候选让用户选。"""
    parent = certain_parent(title, tasks, skip_id=skip_id)
    if parent is not None:
        return {
            "action": "attach",
            "parent_id": str(parent.get("id") or ""),
            "parent_title": str(parent.get("title") or ""),
            "options": [],
        }
    options = _candidate_parents(title, tasks, skip_id=skip_id)
    if options:
        return {"action": "ask", "parent_id": "", "parent_title": "", "options": options}
    return {"action": "keep", "parent_id": "", "parent_title": "", "options": []}


def _as_inbox(item: Dict[str, Any], day_key: str, project_name: str = "") -> Dict[str, Any]:
    """随手条不进入工作台账。工作只记性质，不升成公司任务。"""
    casual = dict(item)
    casual["kind"] = "normal"
    created = _new_task(casual, day_key)
    created["inbox"] = True
    created["needs_filing"] = True
    project = str(project_name or "").strip()
    if project:
        created["project_name"] = project
    return created


def _attach_title(parent: Dict[str, Any], title: str, category: str, day_key: str) -> Dict[str, Any]:
    sub = _add_subtask(parent, title, category, day_key)
    _pin(parent, day_key)
    if str(parent.get("kind")) != "daily":
        if not str(parent.get("start_date") or ""):
            parent["start_date"] = day_key
        if str(parent.get("end_date") or "") < day_key:
            parent["end_date"] = day_key
    parent["updated_at"] = _now()
    return sub


def ingest_day_list(
    data: Dict[str, Any],
    text: str,
    day: Optional[str] = None,
    *,
    project_name: str = "",
    plan_titles: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """编号或带标记的句子：标题能对死一条已有任务才归进去，否则先记成随手条。

    说不准属于哪一条时写入 inbox_questions，不猜测，也不因为像某个长期计划就丢掉。
    """
    day_key = today_key(day)
    tasks = data.setdefault("tasks", [])
    if not isinstance(tasks, list):
        tasks = []
        data["tasks"] = tasks
    actions: List[Dict[str, Any]] = []
    for item in parse_day_lines(text):
        exact = _find_open_exact(tasks, item["title"])
        if exact is not None:
            _pin(exact, day_key)
            exact["todo_category"] = item["todo_category"]
            if str(exact.get("end_date") or "") < day_key:
                exact["end_date"] = day_key
            actions.append(
                {
                    "action": "pin",
                    "task_id": exact.get("id"),
                    "title": item["title"],
                    "parent_title": "",
                    "todo_category": item["todo_category"],
                    "work": item["work"],
                }
            )
            continue
        parent = certain_parent(item["title"], tasks)
        if parent is not None:
            sub = _attach_title(parent, item["title"], item["todo_category"], day_key)
            actions.append(
                {
                    "action": "subtask" if not _sub_done(sub) else "pin",
                    "task_id": parent.get("id"),
                    "subtask_id": sub.get("id"),
                    "title": item["title"],
                    "parent_title": parent.get("title") or "",
                    "todo_category": item["todo_category"],
                    "work": item["work"],
                }
            )
            continue
        created = _as_inbox(item, day_key, project_name)
        tasks.append(created)
        hint = filing_hint(item["title"], tasks, skip_id=str(created.get("id") or ""))
        plan_hit = _match_plan_title(item["title"], plan_titles or []) if plan_titles else ""
        options = list(hint.get("options") or [])
        if hint.get("action") == "ask" or (plan_hit and not options):
            created["needs_filing"] = False
            question = f"「{item['title']}」归到哪一条？"
            if plan_hit and not options:
                question = f"「{item['title']}」接近长期计划「{plan_hit}」，先单独放着。要归进已有任务吗？"
            queue_question(
                data,
                kind="file",
                question=question,
                options=options,
                task_id=str(created.get("id") or ""),
                title=item["title"],
            )
            actions.append(
                {
                    "action": "ask",
                    "task_id": created["id"],
                    "title": item["title"],
                    "parent_title": plan_hit,
                    "todo_category": item["todo_category"],
                    "work": item["work"],
                }
            )
            continue
        created["needs_filing"] = False
        actions.append(
            {
                "action": "create",
                "task_id": created["id"],
                "title": item["title"],
                "parent_title": "",
                "todo_category": item["todo_category"],
                "work": item["work"],
            }
        )
    return {"ok": True, "changed": bool(actions), "date": day_key, "count": len(actions), "actions": actions}


def capture_inbox(
    data: Dict[str, Any],
    text: str,
    day: Optional[str] = None,
) -> Dict[str, Any]:
    """小窗口随手添加。说明句只改性质，不单独留下。"""
    rows: List[Dict[str, Any]] = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        plain = _NUM_RE.sub("", line).strip()
        if plain:
            rows.append({"title": plain, "raw": plain})
    return capture_items(data, rows, day)


def capture_items(
    data: Dict[str, Any],
    items: List[Dict[str, Any]],
    day: Optional[str] = None,
) -> Dict[str, Any]:
    """收下已经分好的事项。归到哪条大任务交给后面的维护，不在这里猜测。"""
    day_key = today_key(day)
    tasks = data.setdefault("tasks", [])
    if not isinstance(tasks, list):
        tasks = []
        data["tasks"] = tasks
    actions: List[Dict[str, Any]] = []
    for item in normalize_capture_items(items):
        exact = _find_open_exact(tasks, item["title"])
        if exact is not None and task_is_deferred(exact, day_key):
            created = _as_inbox(item, day_key)
            if item.get("content"):
                created["content"] = str(item.get("content") or "")
            _absorb_deferred(created, exact)
            old_id = str(exact.get("id") or "")
            data["tasks"] = [
                row for row in tasks if not (isinstance(row, dict) and str(row.get("id") or "") == old_id)
            ]
            tasks = data["tasks"]
            tasks.append(created)
            _drop_questions(data, task_id=old_id)
            actions.append(
                {
                    "action": "merge",
                    "task_id": created.get("id"),
                    "dropped_id": old_id,
                    "title": item["title"],
                    "work": item.get("work"),
                }
            )
            continue
        if exact is not None:
            _pin(exact, day_key)
            if item.get("work"):
                exact["todo_category"] = "work"
            actions.append({"action": "pin", "task_id": exact.get("id"), "title": item["title"], "work": item["work"]})
            continue
        created = _as_inbox(item, day_key)
        if item.get("content"):
            created["content"] = str(item.get("content") or "")
        tasks.append(created)
        actions.append(
            {
                "action": "create",
                "task_id": created["id"],
                "title": item["title"],
                "work": item["work"],
                "todo_category": item["todo_category"],
            }
        )
    return {"ok": True, "changed": bool(actions), "date": day_key, "count": len(actions), "actions": actions}


def attach_inbox(data: Dict[str, Any], inbox_id: str, parent_id: str, day: Optional[str] = None) -> Dict[str, Any]:
    """把一条随手任务收成某条已有任务的子任务，随手条本身删掉。"""
    day_key = today_key(day)
    tasks = data.get("tasks") if isinstance(data.get("tasks"), list) else []
    inbox = next((t for t in tasks if isinstance(t, dict) and str(t.get("id") or "") == inbox_id), None)
    parent = next((t for t in tasks if isinstance(t, dict) and str(t.get("id") or "") == parent_id), None)
    if inbox is None or parent is None or inbox is parent:
        return {"ok": False, "error": "找不到要归入的任务"}
    title = str(inbox.get("title") or "")
    sub = _attach_title(parent, title, str(inbox.get("todo_category") or "misc"), day_key)
    data["tasks"] = [t for t in tasks if t is not inbox]
    _drop_questions(data, task_id=inbox_id)
    return {"ok": True, "parent_id": parent_id, "parent_title": parent.get("title") or "", "subtask_id": sub.get("id"), "title": title}


def append_task_note(data: Dict[str, Any], task_id: str, note: str, day: Optional[str] = None) -> Dict[str, Any]:
    """记一笔进度，不把任务标成完成。"""
    text = str(note or "").strip()
    if not text:
        return {"ok": False, "error": "没有内容"}
    tasks = data.get("tasks") if isinstance(data.get("tasks"), list) else []
    task = next((t for t in tasks if isinstance(t, dict) and str(t.get("id") or "") == task_id), None)
    if task is None:
        return {"ok": False, "error": "找不到这条任务"}
    day_key = today_key(day)
    hist = task.setdefault("progress_history", [])
    if not isinstance(hist, list):
        hist = []
        task["progress_history"] = hist
    current = int(task.get("progress") or 0)
    hist.append({"from": current, "to": current, "note": text, "at": _now(), "completed": False})
    task["updated_at"] = _now()
    _pin(task, day_key)
    # 随手条不进工作日报。只有已经收进工作台账的公司任务才写进度素材。
    if _is_work_node(task) and not task.get("inbox") and str(task.get("kind") or "") == "company":
        _append_log(data, task, day=day_key, note=text, progress_from=current, progress_to=current, work=True)
    _append_journal(data, day=day_key, text=text, work=_is_work_node(task), partial=True, completed=False, task_id=task_id)
    return {"ok": True, "task_id": task_id, "title": task.get("title") or ""}


def rewrite_task(
    data: Dict[str, Any],
    task_id: str,
    title: str,
    reason: str = "",
    day: Optional[str] = None,
) -> Dict[str, Any]:
    """同一件事换了做法：改这一条的标题，不新建，也不标完成。"""
    new_title = str(title or "").strip()
    if not new_title:
        return {"ok": False, "error": "没有新的做法"}
    tasks = data.get("tasks") if isinstance(data.get("tasks"), list) else []
    task = next((item for item in tasks if isinstance(item, dict) and str(item.get("id") or "") == task_id), None)
    if task is None:
        return {"ok": False, "error": "找不到要改的任务"}
    old = str(task.get("title") or "").strip()
    if _same_title(old, new_title):
        return {"ok": True, "action": "same", "task_id": task_id, "title": old}
    why = str(reason or "").strip()
    history = task.setdefault("title_history", [])
    if not isinstance(history, list):
        history = []
        task["title_history"] = history
    history.append({"from": old, "to": new_title, "reason": why, "at": _now()})
    task["title"] = new_title
    task["updated_at"] = _now()
    note = f"做法改了：原「{old}」。" + (why if why else "")
    hist = task.setdefault("progress_history", [])
    if not isinstance(hist, list):
        hist = []
        task["progress_history"] = hist
    current = int(task.get("progress") or 0)
    hist.append({"from": current, "to": current, "note": note, "at": _now(), "completed": False})
    _pin(task, today_key(day))
    return {"ok": True, "action": "rewrite", "task_id": task_id, "title": new_title, "previous": old}


def delete_task(data: Dict[str, Any], task_id: str) -> Dict[str, Any]:
    tasks = data.get("tasks") if isinstance(data.get("tasks"), list) else []
    kept = [t for t in tasks if not (isinstance(t, dict) and str(t.get("id") or "") == task_id)]
    if len(kept) == len(tasks):
        return {"ok": False, "error": "没有这条任务"}
    data["tasks"] = kept
    _drop_questions(data, task_id=task_id)
    return {"ok": True, "task_id": task_id}


def _drop_questions(data: Dict[str, Any], *, task_id: str = "", question_id: str = "", note_id: str = "") -> None:
    kept = []
    for item in _questions(data):
        if not isinstance(item, dict):
            continue
        if question_id and str(item.get("id") or "") == question_id:
            continue
        if task_id and str(item.get("task_id") or "") == task_id:
            continue
        if note_id and str(item.get("note_id") or "") == note_id:
            continue
        kept.append(item)
    data["inbox_questions"] = kept


def answer_question(data: Dict[str, Any], question_id: str, choice: str, day: Optional[str] = None) -> Dict[str, Any]:
    """choice 为空表示单独放着或先不记。否则是要归入或记到的任务 id。"""
    found = next((q for q in _questions(data) if isinstance(q, dict) and str(q.get("id") or "") == question_id), None)
    if not isinstance(found, dict):
        return {"ok": False, "error": "这个问题已经不在了"}
    kind = str(found.get("kind") or "")
    picked = str(choice or "").strip()
    if kind == "rewrite":
        new_title = str(found.get("title") or "").strip()
        reason = str(found.get("note") or "")
        work = bool(found.get("work"))
        _drop_questions(data, question_id=question_id, note_id=str(found.get("note_id") or ""))
        if not picked:
            created = capture_items(data, [{"title": new_title, "raw": reason or new_title, "work": work}], day)
            created["action"] = "create"
            return created
        return rewrite_task(data, picked, new_title, reason, day)
    if kind == "note":
        note = str(found.get("note") or "")
        note_id = str(found.get("note_id") or "")
        _drop_questions(data, question_id=question_id, note_id=note_id)
        if not picked:
            return {"ok": True, "action": "dismiss"}
        return append_task_note(data, picked, note, day)
    task_id = str(found.get("task_id") or "")
    if not picked:
        tasks = data.get("tasks") if isinstance(data.get("tasks"), list) else []
        task = next((t for t in tasks if isinstance(t, dict) and str(t.get("id") or "") == task_id), None)
        if isinstance(task, dict):
            task["needs_filing"] = False
        _drop_questions(data, question_id=question_id)
        return {"ok": True, "action": "keep", "task_id": task_id}
    result = attach_inbox(data, task_id, picked, day)
    if result.get("ok"):
        _drop_questions(data, question_id=question_id)
    return result


def stage_note(data: Dict[str, Any], text: str) -> Dict[str, Any]:
    note = str(text or "").strip()
    if not note:
        return {"ok": False, "error": "先写做了什么"}
    notes = data.setdefault("pending_notes", [])
    if not isinstance(notes, list):
        notes = []
        data["pending_notes"] = notes
    item = {"id": _new_id("note"), "text": note}
    notes.append(item)
    return {"ok": True, "note_id": item["id"], "changed": True}


def queue_note(data: Dict[str, Any], text: str) -> Dict[str, Any]:
    """进度句子先挂起。确定属于一条就直接记下，否则提问。"""
    note = str(text or "").strip()
    if not note:
        return {"ok": False, "error": "先写做了什么"}
    tasks = data.get("tasks") if isinstance(data.get("tasks"), list) else []
    hint = filing_hint(note, tasks)
    if hint.get("action") == "attach" and hint.get("parent_id"):
        logged = append_task_note(data, str(hint["parent_id"]), note)
        logged["action"] = "logged"
        return logged
    options = list(hint.get("options") or [])
    if not options:
        options = [
            {"task_id": str(t.get("id") or ""), "title": str(t.get("title") or "")}
            for t in _open_tasks(tasks)[:6]
            if str(t.get("id") or "")
        ]
    if not options:
        return {"ok": False, "error": "还没有可以记进度的任务"}
    note_id = _new_id("note")
    question = queue_question(
        data,
        kind="note",
        question="这笔记在哪一条上？",
        options=options,
        note_id=note_id,
        note=note,
        title=note,
    )
    return {"ok": True, "action": "ask", "question_id": question.get("id"), "changed": True}


def _parent_progress(task: Dict[str, Any]) -> int:
    subs = [s for s in (task.get("subtasks") or []) if isinstance(s, dict)]
    if not subs:
        return int(task.get("progress") or 0)
    total = sum(int(s.get("weight") or 0) for s in subs) or len(subs)
    done = 0
    for sub in subs:
        w = int(sub.get("weight") or 0) or 1
        if _sub_done(sub):
            done += w
    if total <= 0:
        return 0
    return max(0, min(100, int(round(100 * done / total))))


def _is_work_node(task: Dict[str, Any], sub: Optional[Dict[str, Any]] = None) -> bool:
    if sub is not None and str(sub.get("todo_category") or "") == "work":
        return True
    if str(task.get("todo_category") or "") == "work":
        return True
    if str(task.get("kind") or "") == "company" and str(task.get("todo_category") or "") not in _NON_WORK:
        return True
    return False


def _append_log(
    data: Dict[str, Any],
    task: Optional[Dict[str, Any]],
    *,
    day: str,
    note: str,
    progress_from: int,
    progress_to: int,
    work: bool,
    subtask_id: str = "",
    task_title: str = "",
) -> None:
    if not work:
        return
    logs = data.setdefault("progress_logs", [])
    if not isinstance(logs, list):
        logs = []
        data["progress_logs"] = logs
    title = task_title or (str(task.get("title") or "") if task else "随手工作")
    kind = "company"
    project = "随手工作"
    tid = "work_note"
    if task is not None:
        tid = str(task.get("id") or "work_note")
        project = str(task.get("project_name") or task.get("category") or "").strip() or "未归档项目"
        if str(task.get("kind") or "") == "company":
            kind = "company"
    logs.append(
        {
            "id": _new_id("pl"),
            "task_id": tid,
            "subtask_id": subtask_id,
            "kind": kind,
            "task_title": title,
            "project_name": project,
            "from": int(progress_from),
            "to": int(progress_to),
            "note": note,
            "at": _now(),
            "date": day,
            "work": True,
        }
    )


def _append_journal(
    data: Dict[str, Any],
    *,
    day: str,
    text: str,
    work: bool,
    partial: bool,
    completed: bool,
    task_id: str = "",
    subtask_id: str = "",
    progress_from: int = 0,
    progress_to: int = 0,
) -> Dict[str, Any]:
    journal = data.setdefault("work_journal", [])
    if not isinstance(journal, list):
        journal = []
        data["work_journal"] = journal
    entry = {
        "id": _new_id("wj"),
        "date": day,
        "text": text,
        "work": bool(work),
        "partial": bool(partial),
        "completed": bool(completed),
        "task_id": task_id,
        "subtask_id": subtask_id,
        "progress_from": int(progress_from),
        "progress_to": int(progress_to),
        "at": _now(),
    }
    journal.append(entry)
    return entry


def _close_task(task: Dict[str, Any], day: str, note: str) -> Tuple[int, int]:
    old = int(task.get("progress") or 0)
    task["progress"] = 100
    task["is_completed"] = True
    task["completed_at"] = _now()
    task["updated_at"] = task["completed_at"]
    task["board_active"] = False
    task["board_closed_on"] = day
    hist = task.setdefault("progress_history", [])
    if isinstance(hist, list):
        hist.append({"from": old, "to": 100, "note": note, "at": _now(), "completed": True})
    return old, 100


def _close_subtask(task: Dict[str, Any], sub: Dict[str, Any], day: str) -> Tuple[int, int]:
    sub["status"] = "completed"
    sub["board_closed_on"] = day
    sub["board_active"] = False
    old = int(task.get("progress") or 0)
    new_p = _parent_progress(task)
    task["progress"] = new_p
    task["updated_at"] = _now()
    subs = [s for s in (task.get("subtasks") or []) if isinstance(s, dict)]
    if subs and all(_sub_done(s) for s in subs):
        task["progress"] = 100
        task["is_completed"] = True
        task["completed_at"] = _now()
        task["board_active"] = False
        task["board_closed_on"] = day
        new_p = 100
    else:
        task["is_completed"] = False
        task["completed_at"] = None
        _pin(task, str(task.get("board_since") or day))
    return old, new_p


def complete_match(data: Dict[str, Any], text: str, day: Optional[str] = None) -> Dict[str, Any]:
    """按用户原话关掉最接近的子任务或任务。对不上就不关。"""
    day_key = today_key(day)
    raw = str(text or "").strip()
    hint = _COMPLETE_RE.sub("", raw)
    hint = re.sub(r"编写完成|已经完成|已完成|做完了", "", hint).strip(" ，,。")
    tasks = data.get("tasks") if isinstance(data.get("tasks"), list) else []
    parent, sub, common = best_subtask_match(hint or raw, tasks)
    task_hit, task_common = best_task_match(hint or raw, tasks)
    sub_len = len(common)
    task_len = len(task_common)
    if sub is not None and parent is not None and sub_len >= task_len:
        old, new_p = _close_subtask(parent, sub, day_key)
        work = _is_work_node(parent, sub)
        note = raw
        _append_journal(
            data,
            day=day_key,
            text=note,
            work=work,
            partial=False,
            completed=True,
            task_id=str(parent.get("id") or ""),
            subtask_id=str(sub.get("id") or ""),
            progress_from=old,
            progress_to=new_p,
        )
        _append_log(
            data,
            parent,
            day=day_key,
            note=note,
            progress_from=old,
            progress_to=new_p,
            work=work,
            subtask_id=str(sub.get("id") or ""),
        )
        return {
            "ok": True,
            "changed": True,
            "action": "complete_subtask",
            "task_id": parent.get("id"),
            "subtask_id": sub.get("id"),
            "title": sub.get("title"),
            "parent_title": parent.get("title"),
            "work": work,
            "closed_parent": bool(parent.get("is_completed")),
        }
    if parent is None and task_hit is None:
        hint_key = _match_key(hint or raw)
        for task in tasks:
            if not isinstance(task, dict):
                continue
            closed = str(task.get("board_closed_on") or task.get("completed_at") or "")[:10]
            if closed != day_key:
                continue
            common = longest_common_substring(hint_key, _match_key(str(task.get("title") or "")))
            if len(common) >= MATCH_LCS:
                return {
                    "ok": True,
                    "changed": False,
                    "action": "already",
                    "task_id": task.get("id"),
                    "title": task.get("title"),
                }
    if task_hit is not None:
        old, new_p = _close_task(task_hit, day_key, raw)
        work = _is_work_node(task_hit)
        _append_journal(
            data,
            day=day_key,
            text=raw,
            work=work,
            partial=False,
            completed=True,
            task_id=str(task_hit.get("id") or ""),
            progress_from=old,
            progress_to=new_p,
        )
        _append_log(
            data,
            task_hit,
            day=day_key,
            note=raw,
            progress_from=old,
            progress_to=new_p,
            work=work,
        )
        return {
            "ok": True,
            "changed": True,
            "action": "complete_task",
            "task_id": task_hit.get("id"),
            "title": task_hit.get("title"),
            "work": work,
        }
    return {"ok": False, "changed": False, "error": "没有对上未完成任务", "text": raw}


def complete_by_id(
    data: Dict[str, Any],
    task_id: str,
    day: Optional[str] = None,
    subtask_id: str = "",
    note: str = "",
) -> Dict[str, Any]:
    day_key = today_key(day)
    tid = str(task_id or "").strip()
    sid = str(subtask_id or "").strip()
    tasks = data.get("tasks") if isinstance(data.get("tasks"), list) else []
    task = next((t for t in tasks if isinstance(t, dict) and str(t.get("id")) == tid), None)
    if task is None:
        return {"ok": False, "changed": False, "error": "task not found"}
    text = note.strip() or f"完成：{task.get('title')}"
    if sid:
        sub = next(
            (s for s in (task.get("subtasks") or []) if isinstance(s, dict) and str(s.get("id")) == sid),
            None,
        )
        if sub is None:
            return {"ok": False, "changed": False, "error": "subtask not found"}
        if _sub_done(sub):
            return {"ok": True, "changed": False, "action": "already", "title": sub.get("title")}
        old, new_p = _close_subtask(task, sub, day_key)
        work = _is_work_node(task, sub)
        text = note.strip() or f"完成：{sub.get('title')}"
        _append_journal(
            data,
            day=day_key,
            text=text,
            work=work,
            partial=False,
            completed=True,
            task_id=tid,
            subtask_id=sid,
            progress_from=old,
            progress_to=new_p,
        )
        _append_log(
            data,
            task,
            day=day_key,
            note=text,
            progress_from=old,
            progress_to=new_p,
            work=work,
            subtask_id=sid,
        )
        return {"ok": True, "changed": True, "action": "complete_subtask", "title": sub.get("title"), "work": work}
    if _task_done(task):
        return {"ok": True, "changed": False, "action": "already", "title": task.get("title")}
    old, new_p = _close_task(task, day_key, text)
    work = _is_work_node(task)
    _append_journal(
        data,
        day=day_key,
        text=text,
        work=work,
        partial=False,
        completed=True,
        task_id=tid,
        progress_from=old,
        progress_to=new_p,
    )
    _append_log(
        data,
        task,
        day=day_key,
        note=text,
        progress_from=old,
        progress_to=new_p,
        work=work,
    )
    return {"ok": True, "changed": True, "action": "complete_task", "title": task.get("title"), "work": work}


def log_work(
    data: Dict[str, Any],
    text: str,
    day: Optional[str] = None,
    *,
    work: Optional[bool] = None,
    task_id: str = "",
    completed: bool = False,
) -> Dict[str, Any]:
    """随手记录。对得上任务就挂上去。completed 为真时，这条今日任务记成已完成。"""
    day_key = today_key(day)
    raw = str(text or "").strip()
    if not raw:
        return {"ok": False, "changed": False, "error": "empty"}
    tasks = data.get("tasks") if isinstance(data.get("tasks"), list) else []
    task: Optional[Dict[str, Any]] = None
    sub: Optional[Dict[str, Any]] = None
    if task_id:
        task = next((t for t in tasks if isinstance(t, dict) and str(t.get("id")) == str(task_id)), None)
    if task is None:
        parent, found, _common = best_subtask_match(raw, tasks)
        if found is not None:
            task, sub = parent, found
        else:
            task, _c = best_task_match(raw, tasks)
    linked_work = _is_work_node(task, sub) if task is not None else False
    is_work = linked_work if work is None else bool(work)
    progress = int(task.get("progress") or 0) if task is not None else 0
    if task is not None and not _task_done(task):
        _pin(task, str(task.get("board_since") or day_key))
        task["updated_at"] = _now()
        hist = task.setdefault("progress_history", [])
        if isinstance(hist, list):
            hist.append({"from": progress, "to": progress, "note": raw, "at": _now(), "completed": False})
    entry = _append_journal(
        data,
        day=day_key,
        text=raw,
        work=is_work,
        partial=True,
        completed=False,
        task_id=str(task.get("id") or "") if task else "",
        subtask_id=str(sub.get("id") or "") if sub else "",
        progress_from=progress,
        progress_to=progress,
    )
    _append_log(
        data,
        task,
        day=day_key,
        note=raw,
        progress_from=progress,
        progress_to=progress,
        work=is_work,
        subtask_id=str(sub.get("id") or "") if sub else "",
        task_title="" if task else raw[:40],
    )
    if completed and task is not None and not _task_done(task):
        done = complete_by_id(
            data,
            str(task.get("id") or ""),
            day_key,
            subtask_id=str(sub.get("id") or "") if sub else "",
            note=raw,
        )
        if done.get("ok"):
            done["logged"] = True
            return done
    return {
        "ok": True,
        "changed": True,
        "action": "log",
        "work": is_work,
        "task_id": entry["task_id"],
        "task_title": str(task.get("title") or "") if task else "",
        "subtask_title": str(sub.get("title") or "") if sub else "",
        "journal_id": entry["id"],
    }


def _visible_done_today(node: Dict[str, Any], day: str) -> bool:
    closed = str(node.get("board_closed_on") or node.get("completed_at") or "")[:10]
    return closed == day


def list_today(data: Dict[str, Any], day: Optional[str] = None) -> Dict[str, Any]:
    """未完成的板上任务跨日继续出现；当天关掉的还留在当天列表里。"""
    day_key = today_key(day)
    rows: List[Dict[str, Any]] = []
    tasks = data.get("tasks") if isinstance(data.get("tasks"), list) else []
    for task in tasks:
        if not isinstance(task, dict):
            continue
        sub_rows: List[Dict[str, Any]] = []
        for sub in task.get("subtasks") or []:
            if not isinstance(sub, dict):
                continue
            done = _sub_done(sub)
            if done and not _visible_done_today(sub, day_key):
                continue
            if not done and not sub.get("board_active"):
                continue
            if done or sub.get("board_active"):
                since = str(sub.get("board_since") or task.get("board_since") or "")[:10]
                sub_rows.append(
                    {
                        "id": sub.get("id"),
                        "title": sub.get("title") or "",
                        "done": done,
                        "carried": bool(since and since < day_key and not done),
                        "todo_category": sub.get("todo_category") or task.get("todo_category") or "",
                        "work": _is_work_node(task, sub),
                    }
                )
        done_parent = _task_done(task)
        show_parent = False
        if done_parent and _visible_done_today(task, day_key):
            show_parent = True
        elif not done_parent and task.get("board_active"):
            show_parent = True
        elif sub_rows:
            show_parent = True
        if not show_parent:
            continue
        since = str(task.get("board_since") or "")[:10]
        rows.append(
            {
                "task_id": task.get("id"),
                "title": task.get("title") or "",
                "done": done_parent,
                "carried": bool(since and since < day_key and not done_parent),
                "progress": int(task.get("progress") or 0),
                "todo_category": task.get("todo_category") or "",
                "kind": task.get("kind") or "",
                "work": _is_work_node(task),
                "content": str(task.get("content") or ""),
                "subtasks": sub_rows,
            }
        )
    notes = []
    for item in data.get("work_journal") or []:
        if isinstance(item, dict) and str(item.get("date") or "")[:10] == day_key:
            notes.append(dict(item))
    return {"date": day_key, "rows": rows, "notes": notes}


def apply_user_text(data: Dict[str, Any], text: str, day: Optional[str] = None) -> Dict[str, Any]:
    kind = classify_utterance(text)
    if kind == "list":
        result = ingest_day_list(data, text, day)
        result["utterance"] = "list"
        return result
    if kind == "complete":
        result = complete_match(data, text, day)
        result["utterance"] = "complete"
        return result
    if kind == "log":
        result = log_work(data, text, day)
        result["utterance"] = "log"
        return result
    return {"ok": True, "changed": False, "utterance": "none"}


def is_report_work_log(item: Dict[str, Any], task: Optional[Dict[str, Any]]) -> bool:
    """工作日报只收工作性质。有 todo_category 且不是工作的，排除。"""
    if str(item.get("kind") or "") != "company" and not item.get("work"):
        return False
    if task is not None:
        cat = str(task.get("todo_category") or "")
        if cat in _NON_WORK:
            return False
        if cat == "work":
            return True
    if item.get("work") or str(item.get("kind") or "") == "company":
        return True
    return False
