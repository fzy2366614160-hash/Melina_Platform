# -*- coding: utf-8 -*-
"""产品版本，以及壳层页面 / 标签的固定目录。

这是页面权限的唯一名单。改一个页面的 id 时，这里、壳层导航、英语标签要一起改。
词书数据不在这里，词书仍是客户端里的 word_books.json。

角色只有三个：admin 管理员、tester 测试、user 用户。
管理员不看 pages/tabs 字段，始终使用全部页面。
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

APP_VERSION = "0.1.1"
MIN_CLIENT_VERSION = "0.1.1"

ROLES: Tuple[str, ...] = ("admin", "tester", "user")
ROLE_LABELS = {"admin": "管理员", "tester": "测试", "user": "用户"}

# tabs 为空表示这个页面没有可开关的内部标签。
# locked 的页面不能从账号上拿掉，避免登进去之后没有落点。
PAGES: Tuple[Dict[str, Any], ...] = (
    {"id": "home", "title": "主页", "locked": True, "tabs": ()},
    {"id": "personal", "title": "个人", "tabs": ()},
    {"id": "work_system", "title": "工作系统", "tabs": ()},
    {"id": "task_mgmt", "title": "任务管理", "tabs": ()},
    {"id": "stock", "title": "开支预算", "tabs": ()},
    {"id": "llm_chat", "title": "对话", "tabs": ()},
    {"id": "web_agent", "title": "网页 Agent", "tabs": ()},
    {"id": "scratchpad", "title": "文档", "tabs": ()},
    {
        "id": "english_learning",
        "title": "英语学习",
        "tabs": (
            ("home", "首页"),
            ("today_plan", "今日计划"),
            ("words", "单词表"),
            ("phrases", "短语表"),
            ("sentences", "例句表"),
            ("wordbooks", "单词书"),
            ("reading", "阅读/听力"),
            ("writing", "写作"),
            ("spoken", "口语"),
            ("cards", "汇总"),
            ("settings", "设置"),
        ),
    },
    {
        "id": "english_mini",
        "title": "英语小窗",
        "tabs": (
            ("today", "今日计划"),
            ("wordbook", "单词书"),
            ("reading", "阅读"),
            ("intake", "知识收录"),
            ("lookup", "查词"),
        ),
    },
    {"id": "code_camp", "title": "代码训练营", "tabs": ()},
    {"id": "ppt_studio", "title": "PPT Studio", "tabs": ()},
    {"id": "news", "title": "洞察天下", "tabs": ()},
    {"id": "dog_watch", "title": "看家", "tabs": ()},
)

_PAGE_INDEX = {str(p["id"]): p for p in PAGES}

# 测试账号默认只进英语。用户默认是日常页面。管理员不使用这份名单。
DEFAULT_PAGES = {
    "tester": ("home", "english_learning", "english_mini"),
    "user": (
        "home",
        "personal",
        "work_system",
        "task_mgmt",
        "stock",
        "scratchpad",
        "english_learning",
        "news",
    ),
}


def parse_version(text: str) -> Tuple[int, ...]:
    parts: List[int] = []
    for piece in str(text or "").strip().split("."):
        digits = ""
        for ch in piece:
            if ch.isdigit():
                digits += ch
            else:
                break
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) or (0,)


def version_ok(client: str, minimum: str = MIN_CLIENT_VERSION) -> bool:
    return parse_version(client) >= parse_version(minimum)


def page_ids() -> List[str]:
    return [str(p["id"]) for p in PAGES]


def tab_catalog(page_id: str) -> List[str]:
    page = _PAGE_INDEX.get(page_id) or {}
    return [str(tab[0]) for tab in (page.get("tabs") or ())]


def normalize_role(roles: Optional[Iterable[Any]]) -> str:
    found = {str(role) for role in (roles or [])}
    if "admin" in found:
        return "admin"
    if "tester" in found:
        return "tester"
    return "user"


def default_page_ids(role: str) -> List[str]:
    if role == "admin":
        return page_ids()
    return sanitize_pages(DEFAULT_PAGES.get(role) or DEFAULT_PAGES["user"])


def sanitize_pages(pages: Optional[Iterable[Any]]) -> List[str]:
    known = set(page_ids())
    chosen = [str(p) for p in (pages or []) if str(p) in known]
    if "home" not in chosen:
        chosen.insert(0, "home")
    # 保持目录顺序，方便界面稳定。
    order = {pid: i for i, pid in enumerate(page_ids())}
    return sorted(set(chosen), key=lambda pid: order[pid])


def sanitize_tabs(tabs: Optional[Mapping[str, Any]], pages: Sequence[str]) -> Dict[str, List[str]]:
    raw = tabs if isinstance(tabs, Mapping) else {}
    out: Dict[str, List[str]] = {}
    for pid in pages:
        known = tab_catalog(pid)
        if not known:
            continue
        chosen = raw.get(pid)
        if not isinstance(chosen, (list, tuple)):
            out[pid] = list(known)
            continue
        kept = [str(tab) for tab in chosen if str(tab) in set(known)]
        out[pid] = kept or list(known)
    return out


def resolve_access(user: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """把账号上的角色和授权收成客户端可以直接用的页面、标签。"""
    record = user or {}
    role = normalize_role(record.get("roles"))
    if role == "admin":
        pages = page_ids()
        tabs = sanitize_tabs({}, pages)
    else:
        raw_pages = record.get("pages")
        pages = sanitize_pages(raw_pages if isinstance(raw_pages, list) else default_page_ids(role))
        tabs = sanitize_tabs(record.get("tabs") if isinstance(record.get("tabs"), dict) else {}, pages)
    return {"role": role, "role_label": ROLE_LABELS[role], "pages": pages, "tabs": tabs}


def catalog_payload() -> Dict[str, Any]:
    pages = []
    for page in PAGES:
        pages.append({
            "id": page["id"],
            "title": page["title"],
            "locked": bool(page.get("locked")),
            "tabs": [{"id": tab[0], "title": tab[1]} for tab in (page.get("tabs") or ())],
        })
    return {
        "version": APP_VERSION,
        "min_client": MIN_CLIENT_VERSION,
        "roles": [{"id": role, "label": ROLE_LABELS[role]} for role in ROLES],
        "pages": pages,
        "defaults": {
            role: {"pages": default_page_ids(role), "tabs": sanitize_tabs({}, default_page_ids(role))}
            for role in ("tester", "user")
        },
    }
