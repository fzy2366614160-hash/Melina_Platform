"""backend/data 目录布局：按前端 app 分目录，Agent/模型数据集中在 agent/。"""

from __future__ import annotations

import json
import os
import shutil
from typing import Any, List, Optional, Tuple


def default_data_root() -> str:
    here = os.path.abspath(os.path.dirname(__file__))
    project_root = os.path.abspath(os.path.join(here, "..", "..", ".."))
    if str(os.getenv("MELINA_BACKEND_ROLE", "") or "").strip().lower() == "cloud":
        return os.path.join(project_root, "net_backend", "data")
    return os.path.join(project_root, "local", "data")


_LEGACY_FLAT_FILES: Tuple[Tuple[str, str, str], ...] = (
    ("tasks.json", "task_mgmt", "tasks.json"),
    ("knowledge_tree.json", "knowledge", "tree.json"),
    ("budget_data.json", "stock", "budget.json"),
    ("scratchpad.json", "scratchpad", "scratchpad.json"),
    ("notebook_workspace.json", "notebook", "workspace.json"),
    ("english_learning_workspace.json", "english_learning", "workspace.json"),
    ("memo_tags.json", "memo", "tags.json"),
    ("global_observatory.json", "news", "observatory.json"),
    ("subscriptions.json", "news", "subscriptions.json"),
    ("apps.json", "_meta", "apps.json"),
    ("config.json", "_meta", "config.json"),
    ("roles.json", "agent", "roles.json"),
    ("home_chat.json", "agent", "home/chat.json"),
    ("home_chat_config.json", "agent", "home/config.json"),
    ("mcp_servers.json", "agent", "mcp_servers.json"),
)

_LLM_DATA_SPLIT: Tuple[Tuple[str, str], ...] = (
    ("config", "config.json"),
    ("models", "models.json"),
    ("system_roles", "system_roles.json"),
    ("conversations", "conversations.json"),
    ("stats", "stats.json"),
    ("logs", "logs.json"),
    ("system_role_chats", "system_role_chats.json"),
    ("roles", "roles.json"),
)


class DataLayout:
    """统一数据路径；所有 Repository 经此解析文件位置。"""

    def __init__(self, root: Optional[str] = None) -> None:
        self.root = os.path.abspath(root or os.getenv("LLM_BACKEND_DATA_DIR", "") or default_data_root())
        os.makedirs(self.root, exist_ok=True)
        self.migrate_legacy_if_needed()

    def path(self, *parts: str) -> str:
        p = os.path.join(self.root, *parts)
        parent = os.path.dirname(p)
        if parent:
            os.makedirs(parent, exist_ok=True)
        return p

    def agent_path(self, filename: str) -> str:
        return self.path("agent", filename)

    def agent_home_path(self, filename: str) -> str:
        return self.path("agent", "home", filename)

    def app_path(self, app_id: str, filename: str) -> str:
        return self.path(app_id, filename)

    def meta_path(self, filename: str) -> str:
        return self.path("_meta", filename)

    def task_mgmt_tasks(self) -> str:
        return self.app_path("task_mgmt", "tasks.json")

    def task_mgmt_backups_dir(self) -> str:
        d = self.path("task_mgmt", "backups")
        os.makedirs(d, exist_ok=True)
        return d

    def migrate_legacy_if_needed(self) -> None:
        """从扁平 backend/data/*.json 迁移到新布局（幂等）。"""
        marker = self.path("_meta", "layout_version.json")
        if os.path.isfile(marker):
            try:
                with open(marker, "r", encoding="utf-8") as f:
                    if int(json.load(f).get("version", 0) or 0) >= 1:
                        return
            except Exception:
                pass

        migrated: List[str] = []

        llm_legacy = os.path.join(self.root, "llm_data.json")
        if os.path.isfile(llm_legacy):
            try:
                with open(llm_legacy, "r", encoding="utf-8") as f:
                    blob = json.load(f)
                if isinstance(blob, dict):
                    for key, fname in _LLM_DATA_SPLIT:
                        if key not in blob:
                            continue
                        dst = self.agent_path(fname)
                        if os.path.isfile(dst):
                            continue
                        _write_json(dst, blob[key])
                        migrated.append(f"llm_data.{key} -> agent/{fname}")
            except Exception:
                pass

        for old_name, subdir, new_name in _LEGACY_FLAT_FILES:
            src = os.path.join(self.root, old_name)
            if subdir == "agent" and "/" in new_name:
                dst = self.path("agent", *new_name.split("/"))
            else:
                dst = self.path(subdir, new_name)
            if not os.path.isfile(src) or os.path.isfile(dst):
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            migrated.append(f"{old_name} -> {subdir}/{new_name}")

        legacy_backups = os.path.join(self.root, "backups")
        new_backups = self.task_mgmt_backups_dir()
        if os.path.isdir(legacy_backups):
            for name in os.listdir(legacy_backups):
                if not name.endswith(".json"):
                    continue
                src = os.path.join(legacy_backups, name)
                dst = os.path.join(new_backups, name)
                if os.path.isfile(src) and not os.path.isfile(dst):
                    shutil.copy2(src, dst)
                    migrated.append(f"backups/{name} -> task_mgmt/backups/{name}")

        _write_json(
            marker,
            {
                "version": 1,
                "layout": "app-scoped",
                "migrated": migrated,
            },
        )


def _write_json(path: str, data: Any) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
