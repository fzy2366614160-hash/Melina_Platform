"""本地后端的数据目录。记在用户目录里，不放进数据包，也不放进安装包。"""

from __future__ import annotations

import json
import os
import uuid
from typing import Optional

# 认的是数据包，不是某一版的表。命中任意一个就收下：少了新表、文件改了名，都不因此拒绝。
# 名字取得比较专，避免把随便一个含 news、config.json 的文件夹认成数据包。
_APP_DIRS = frozenset({
    "_meta",
    "_sync",
    "code_camp",
    "english_learning",
    "notebook",
    "ppt_studio",
    "scratchpad",
    "task_mgmt",
})
_LEGACY_FILES = frozenset({
    "budget_data.json",
    "english_learning_workspace.json",
    "global_observatory.json",
    "home_chat.json",
    "home_chat_config.json",
    "knowledge_tree.json",
    "llm_data.json",
    "mcp_servers.json",
    "memo_tags.json",
    "notebook_workspace.json",
})
_IGNORED = frozenset({"desktop.ini", "thumbs.db", ".ds_store"})


def preference_file() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Melina", "data_dir.json")


def current_account() -> str:
    """当前桌面登录名。数据包按这个名字认主人，不按管理员角色合并。"""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, "Melina", "session.json")
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return ""
    if not isinstance(data, dict):
        return ""
    return str(data.get("username") or "").strip()


def load_preferred_dir() -> str:
    try:
        with open(preference_file(), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return ""
    if not isinstance(data, dict):
        return ""
    return str(data.get("path") or "").strip()


def _entries(folder: str) -> list:
    names = []
    for name in os.listdir(folder):
        if name.lower() in _IGNORED or name.startswith("."):
            continue
        names.append(name)
    return names


def _package_path(folder: str) -> str:
    return os.path.join(folder, "_meta", "package.json")


def read_package(path: str) -> dict:
    folder = os.path.abspath(os.path.expanduser(str(path or "").strip()))
    try:
        with open(_package_path(folder), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def package_account(path: str) -> str:
    return str(read_package(path).get("account") or "").strip()


def foreign_names(path: str, limit: int = 4) -> list:
    folder = os.path.abspath(os.path.expanduser(str(path or "").strip()))
    if not os.path.isdir(folder):
        return []
    names = _entries(folder)
    return names[:limit]


def claim_package(path: str, account: str = "") -> dict:
    """记下数据包 id。知道登录名时把账号写上；已经属于别人就拒绝，不清文件。"""
    folder = os.path.abspath(os.path.expanduser(str(path or "").strip()))
    account = str(account or current_account() or "").strip()
    current = read_package(folder)
    owner = str(current.get("account") or "").strip()
    if owner and account and owner != account:
        raise ValueError(f"这个数据包属于账号 {owner}，当前登录的是 {account}，不能使用。")
    ident = str(current.get("id") or "").strip() or uuid.uuid4().hex
    payload = {"id": ident}
    if owner or account:
        payload["account"] = owner or account
    os.makedirs(os.path.dirname(_package_path(folder)), exist_ok=True)
    with open(_package_path(folder), "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return payload


def classify_data_dir(path: str) -> str:
    """missing / empty / ours / foreign。ours 不要求表齐全，新表或改名都不会把它判成外来目录。"""
    folder = os.path.abspath(os.path.expanduser(str(path or "").strip()))
    if not folder or not os.path.exists(folder):
        return "missing"
    if not os.path.isdir(folder):
        return "foreign"
    names = _entries(folder)
    if not names:
        return "empty"
    for name in names:
        if name in _APP_DIRS or name in _LEGACY_FILES:
            return "ours"
    return "foreign"


def create_empty_data_dir(path: str) -> str:
    """在指定位置放一份空数据包。已经是数据包就原样留下。外来目录拒绝，不清里面的文件。"""
    folder = os.path.abspath(os.path.expanduser(str(path or "").strip()))
    if not folder:
        raise ValueError("先选择一个文件夹")
    kind = classify_data_dir(folder)
    if kind == "foreign":
        raise ValueError("这个文件夹不是本程序的数据包，不能在这里创建")
    if kind == "ours":
        return folder
    os.makedirs(folder, exist_ok=True)
    marker = os.path.join(folder, "_meta", "layout_version.json")
    os.makedirs(os.path.dirname(marker), exist_ok=True)
    with open(marker, "w", encoding="utf-8") as handle:
        json.dump({"version": 1, "layout": "app-scoped", "created": "empty"}, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    claim_package(folder)
    return folder


def save_preferred_dir(path: str) -> str:
    folder = os.path.abspath(os.path.expanduser(str(path or "").strip()))
    if not folder:
        raise ValueError("先选择一个文件夹")
    kind = classify_data_dir(folder)
    if kind == "foreign":
        raise ValueError("这个文件夹不是本程序的数据包")
    if kind != "ours":
        raise ValueError("这还不是数据包。空文件夹要先创建一份空数据")
    claim_package(folder)
    os.makedirs(folder, exist_ok=True)
    dest = preference_file()
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    temp = dest + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump({"path": folder}, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temp, dest)
    return folder


def _find_repo(start: str) -> str:
    cur = os.path.abspath(start or os.getcwd())
    for _ in range(8):
        if os.path.isdir(os.path.join(cur, "local", "frontend")) and os.path.isdir(os.path.join(cur, "local", "service", "app")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return ""


def resolve_user_data_dir(origin: Optional[str] = None) -> str:
    """环境变量优先，其次是用户选的位置，再是仓库里的 local/data，最后是用户目录。"""
    explicit = os.getenv("LLM_BACKEND_DATA_DIR", "").strip()
    if explicit:
        return os.path.abspath(explicit)
    chosen = load_preferred_dir()
    if chosen and classify_data_dir(chosen) == "ours":
        folder = os.path.abspath(os.path.expanduser(chosen))
        me = current_account()
        owner = package_account(folder)
        if owner and me and owner != me:
            folder = ""
        elif me and not owner:
            try:
                claim_package(folder, me)
            except ValueError:
                folder = ""
        if folder:
            return folder
    repo = _find_repo(origin or os.getcwd())
    if repo:
        return os.path.join(repo, "local", "data")
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Melina", "data")
