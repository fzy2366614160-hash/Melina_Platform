import json
import os
import stat
import tempfile
import threading
from datetime import datetime
from typing import Any, Dict, List, Union

from app.common.data_backend_client import DataBackendClient
from app.common.data_paths import agent_path, app_data_path, meta_path, resolve_data_directory
from app.common.system_role import SystemRole, default_system_role_dicts


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def default_ppt_studio_workspace() -> Dict[str, Any]:
    """PPT Studio 工作区索引（项目数据在 ppt_studio/projects/{id}/project.json）。"""
    return {
        "version": 1,
        "current_project_id": "",
        "current_project_title": "",
        "recent_projects": [],
    }


def default_notebook_workspace() -> Dict[str, Any]:
    """记事本工作区：「文稿」「备忘录」两个顶级节点（与 notebook_model 一致）。"""
    from app.apps.notebook.model import default_notebook_roots

    return {
        "version": 1,
        "current_folder_id": "nb_wengao",
        "selected_node_id": "",
        "roots": default_notebook_roots(),
    }


def migrate_knowledge_data(raw: Union[List[Any], Dict[str, Any], None]) -> Dict[str, Any]:
    """旧版平铺列表 -> 树形 version 2。"""
    if isinstance(raw, dict) and raw.get("version") == 2 and isinstance(raw.get("roots"), list):
        return raw
    if isinstance(raw, list):
        children: List[Dict[str, Any]] = []
        for item in raw:
            children.append(
                {
                    "id": item.get("id", f"know_{datetime.now().strftime('%Y%m%d_%H%M%S')}"),
                    "type": "card",
                    "title": item.get("topic", "未命名"),
                    "content": item.get("content", ""),
                    "children": [],
                }
            )
        return {
            "version": 2,
            "roots": [
                {
                    "id": "root_default",
                    "type": "node",
                    "title": "知识库",
                    "children": children,
                }
            ],
        }
    return {
        "version": 2,
        "roots": [
            {
                "id": "root_default",
                "type": "node",
                "title": "知识库",
                "children": [],
            }
        ],
    }


class JsonStorage:
    def __init__(self, base_dir: str) -> None:
        self.base_dir = base_dir
        # 与 backend DATA_DIR 一致；不再使用项目根下孤立的 data/
        self.data_dir = resolve_data_directory(base_dir)

        self.config_path = agent_path(self.data_dir, "config.json")
        self.conversations_path = agent_path(self.data_dir, "conversations.json")
        self.memories_path = agent_path(self.data_dir, "memories.json")
        self.stats_path = agent_path(self.data_dir, "stats.json")
        self.logs_path = agent_path(self.data_dir, "logs.json")
        self.mcp_config_path = agent_path(self.data_dir, "mcp_servers.json")
        self.models_path = agent_path(self.data_dir, "models.json")
        self.roles_path = agent_path(self.data_dir, "roles.json")
        self.system_roles_path = agent_path(self.data_dir, "system_roles.json")
        self.system_role_chats_path = agent_path(self.data_dir, "system_role_chats.json")
        self.home_chat_path = agent_path(self.data_dir, "home", "chat.json")
        self.home_chat_config_path = agent_path(self.data_dir, "home", "config.json")
        self.memo_tags_path = app_data_path(self.data_dir, "memo", "tags.json")
        self.knowledge_tags_path = app_data_path(self.data_dir, "knowledge", "tree.json")
        self.apps_path = meta_path(self.data_dir, "apps.json")
        self.tasks_path = app_data_path(self.data_dir, "task_mgmt", "tasks.json")
        self.budget_data_path = app_data_path(self.data_dir, "stock", "budget.json")
        self.scratchpad_path = app_data_path(self.data_dir, "scratchpad", "scratchpad.json")
        self.notebook_workspace_path = app_data_path(self.data_dir, "notebook", "workspace.json")
        self.english_learning_workspace_path = app_data_path(self.data_dir, "english_learning", "workspace.json")
        self.ppt_studio_workspace_path = app_data_path(self.data_dir, "ppt_studio", "workspace.json")
        self.code_camp_workspace_path = app_data_path(self.data_dir, "code_camp", "workspace.json")
        self.ppt_studio_projects_dir = app_data_path(self.data_dir, "ppt_studio", "projects")
        os.makedirs(self.ppt_studio_projects_dir, exist_ok=True)
        self.global_observatory_path = app_data_path(self.data_dir, "news", "observatory.json")
        self.subscriptions_path = app_data_path(self.data_dir, "news", "subscriptions.json")
        self.lenses_path = app_data_path(self.data_dir, "news", "lenses.json")
        self.english_learning_media_dir = app_data_path(self.data_dir, "english_learning", "media")
        os.makedirs(self.english_learning_media_dir, exist_ok=True)
        self._knowledge_backend = DataBackendClient()
        self._observatory_backend = DataBackendClient()
        self._budget_backend = DataBackendClient()
        self._llm_backend = DataBackendClient()
        # 记事本/草稿纸体量大，经隧道 PUT 时 5s 容易超时导致「看似保存、实则只写错目录」
        self._notebook_backend = DataBackendClient(timeout_sec=30.0)
        self._english_learning_backend = DataBackendClient()
        self._home_chat_backend = DataBackendClient()
        self._home_chat_config_backend = DataBackendClient()
        self._memo_tags_backend = DataBackendClient()
        self._scratchpad_backend = DataBackendClient(timeout_sec=20.0)

        # 词书/收藏等高频保存：后台线程串行写盘，避免大 JSON 序列化阻塞主线程 ~3s。
        self._el_save_lock = threading.Lock()
        self._el_save_pending = None
        self._el_save_running = False
        self._el_save_thread = None

        self._ensure_defaults()
        self._migrate_orphaned_pyside_notebook_if_needed()

    def _read_json(self, path: str, default: Any) -> Any:
        if not os.path.exists(path):
            return default
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default

    def _write_json(self, path: str, data: Any) -> None:
        if isinstance(data, dict):
            try:
                from app.common.auth_session import load_user
                from app.common.product_access_loader import shared_module

                user = load_user()
                owner = shared_module("data_owner").owner_for_account(
                    user.get("role"), user.get("username")
                )
                shared_module("data_owner").ensure_owner(data, owner)
            except Exception:
                pass
        parent = os.path.dirname(path) or "."
        os.makedirs(parent, exist_ok=True)
        if os.path.exists(path):
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except Exception:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise

    def _ensure_defaults(self) -> None:
        default_config = {
            "current_model_id": "",
            "temperature": 0.7,
            "enable_function_call": True,
            "enable_mcp": False,
            "searxng_base_url": "",
            "searxng_timeout_sec": 20,
        }
        default_mcp_config = {
            "servers": [
                {
                    "name": "example-mcp",
                    "enabled": False,
                    "endpoint": "http://127.0.0.1:7001",
                }
            ]
        }
        default_apps = [
            {"id": "personal", "title": "个人系统", "icon_path": ""},
            {"id": "llm_chat", "title": "大模型对话", "icon_path": ""},
            {"id": "work_system", "title": "工作系统", "icon_path": ""},
            {"id": "task_mgmt", "title": "任务管理", "icon_path": ""},
            {"id": "memo", "title": "备忘录", "icon_path": ""},
            {"id": "stock", "title": "预算开支管理", "icon_path": ""},
            {"id": "news", "title": "洞察天下", "icon_path": ""},
            {"id": "scratchpad", "title": "文档", "icon_path": ""},
            {"id": "english_learning", "title": "英语学习", "icon_path": ""},
            {"id": "ppt_studio", "title": "PPT Studio", "icon_path": ""},
            {"id": "dog_watch", "title": "狗子监控", "icon_path": ""},
        ]

        if not os.path.exists(self.config_path):
            self._write_json(self.config_path, default_config)
        if not os.path.exists(self.mcp_config_path):
            self._write_json(self.mcp_config_path, default_mcp_config)
        if not os.path.exists(self.apps_path):
            self._write_json(self.apps_path, default_apps)

        # 兼容旧版本 config.json
        old_config = self._read_json(self.config_path, default_config)
        if "model" in old_config and not old_config.get("current_model_id"):
            models = self._read_json(self.models_path, [])
            model_id = f"model_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            migrated = {
                "id": model_id,
                "display_name": old_config.get("model", "默认模型"),
                "model_name": old_config.get("model", "qwen-max"),
                "base_url": old_config.get("base_url", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
                "api_key": old_config.get("api_key", ""),
            }
            if not models:
                models.append(migrated)
                self._write_json(self.models_path, models)
            old_config["current_model_id"] = models[0]["id"]
            old_config.pop("model", None)
            old_config.pop("api_key", None)
            old_config.pop("base_url", None)
            old_config.pop("memory_mode", None)
            self._write_json(self.config_path, old_config)

    def load_config(self) -> Dict[str, Any]:
        remote = self._llm_backend.load_data("/api/llm")
        if isinstance(remote, dict) and isinstance(remote.get("config"), dict):
            return dict(remote.get("config") or {})
        return self._read_json(self.config_path, {})

    def save_config(self, config: Dict[str, Any]) -> None:
        remote = self._llm_backend.load_data("/api/llm")
        if isinstance(remote, dict):
            remote["config"] = dict(config or {})
            if self._llm_backend.save_data("/api/llm", remote):
                return
        self._write_json(self.config_path, config)

    def load_conversations(self) -> List[Dict[str, Any]]:
        remote = self._llm_backend.load_data("/api/llm")
        if isinstance(remote, dict) and isinstance(remote.get("conversations"), list):
            return list(remote.get("conversations") or [])
        return self._read_json(self.conversations_path, [])

    def save_conversations(self, conversations: List[Dict[str, Any]]) -> None:
        remote = self._llm_backend.load_data("/api/llm")
        if isinstance(remote, dict):
            remote["conversations"] = list(conversations or [])
            if self._llm_backend.save_data("/api/llm", remote):
                return
        self._write_json(self.conversations_path, conversations)

    def load_stats(self) -> Dict[str, Dict[str, int]]:
        remote = self._llm_backend.load_data("/api/llm")
        if isinstance(remote, dict) and isinstance(remote.get("stats"), dict):
            return dict(remote.get("stats") or {})
        return self._read_json(self.stats_path, {})

    def save_stats(self, stats: Dict[str, Dict[str, int]]) -> None:
        remote = self._llm_backend.load_data("/api/llm")
        if isinstance(remote, dict):
            remote["stats"] = dict(stats or {})
            if self._llm_backend.save_data("/api/llm", remote):
                return
        self._write_json(self.stats_path, stats)

    def append_log(self, event: Dict[str, Any]) -> None:
        remote = self._llm_backend.load_data("/api/llm")
        logs: List[Dict[str, Any]]
        if isinstance(remote, dict) and isinstance(remote.get("logs"), list):
            logs = [x for x in remote.get("logs") or [] if isinstance(x, dict)]
        else:
            logs = self._read_json(self.logs_path, [])
        event["timestamp"] = _now()
        logs.append(event)
        trimmed = logs[-500:]
        if isinstance(remote, dict):
            remote["logs"] = trimmed
            if self._llm_backend.save_data("/api/llm", remote):
                return
        self._write_json(self.logs_path, trimmed)

    def load_logs(self) -> List[Dict[str, Any]]:
        remote = self._llm_backend.load_data("/api/llm")
        if isinstance(remote, dict) and isinstance(remote.get("logs"), list):
            return [x for x in remote.get("logs") or [] if isinstance(x, dict)]
        return self._read_json(self.logs_path, [])

    def load_models(self) -> List[Dict[str, str]]:
        remote = self._llm_backend.load_data("/api/llm")
        models: List[Dict[str, str]]
        if isinstance(remote, dict) and isinstance(remote.get("models"), list):
            models = list(remote.get("models") or [])
        else:
            models = self._read_json(self.models_path, [])
        if models:
            return models
        cfg = self.load_config()
        current_model_id = str(cfg.get("current_model_id", "") or "").strip()
        if current_model_id:
            fallback = [
                {
                    "id": current_model_id,
                    "display_name": "通义千问（自动恢复）",
                    "model_name": "qwen-max",
                    "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                    "api_key": "",
                }
            ]
            self.save_models(fallback)
            return fallback
        return models

    def save_models(self, models: List[Dict[str, str]]) -> None:
        remote = self._llm_backend.load_data("/api/llm")
        if isinstance(remote, dict):
            remote["models"] = list(models or [])
            if self._llm_backend.save_data("/api/llm", remote):
                return
        self._write_json(self.models_path, models)

    def load_roles(self) -> List[Dict[str, str]]:
        remote = self._llm_backend.load_data("/api/llm")
        if isinstance(remote, dict) and isinstance(remote.get("roles"), list):
            return list(remote.get("roles") or [])
        return self._read_json(self.roles_path, [])

    def save_roles(self, roles: List[Dict[str, str]]) -> None:
        remote = self._llm_backend.load_data("/api/llm")
        if isinstance(remote, dict):
            remote["roles"] = list(roles or [])
            if self._llm_backend.save_data("/api/llm", remote):
                return
        self._write_json(self.roles_path, roles)

    def load_system_roles(self) -> List[Dict[str, Any]]:
        """唯一数据源：backend/data/agent/system_roles.json（经 /api/agent/system-roles）。"""
        remote = self._llm_backend.load_system_roles()
        if isinstance(remote, list):
            roles = [dict(x) for x in remote if isinstance(x, dict)]
        else:
            roles = self._read_json(self.system_roles_path, [])
            if not isinstance(roles, list):
                roles = []
            roles = [dict(x) for x in roles if isinstance(x, dict)]

        by_id = {str(r.get("id", "")): r for r in roles if str(r.get("id", ""))}
        changed = False
        for seed in default_system_role_dicts():
            rid = str(seed.get("id", "") or "")
            if rid and rid not in by_id:
                roles.append(dict(seed))
                changed = True

        normalized: List[Dict[str, Any]] = []
        norm_changed = False
        for r in roles:
            base = SystemRole.from_dict(r).to_dict()
            extras = {k: v for k, v in r.items() if k not in base}
            merged = {**base, **extras}
            if merged != r:
                norm_changed = True
            normalized.append(merged)

        if changed or norm_changed:
            self.save_system_roles(normalized)
        return normalized

    def save_system_roles(self, roles: List[Dict[str, Any]]) -> None:
        payload = [dict(x) for x in (roles or []) if isinstance(x, dict)]
        if self._llm_backend.save_system_roles(payload):
            self._write_json(self.system_roles_path, payload)
            return
        self._write_json(self.system_roles_path, payload)

    def load_system_role_chats(self) -> Dict[str, List[Dict[str, str]]]:
        from app.common.agent.conversation_store import normalize_all_chats

        remote = self._llm_backend.load_data("/api/llm")
        if isinstance(remote, dict) and isinstance(remote.get("system_role_chats"), dict):
            return normalize_all_chats(remote.get("system_role_chats") or {})
        return {}

    def save_system_role_chats(self, chats: Dict[str, List[Dict[str, str]]]) -> None:
        from app.common.agent.conversation_store import normalize_all_chats

        remote = self._llm_backend.load_data("/api/llm")
        if isinstance(remote, dict):
            remote["system_role_chats"] = normalize_all_chats(chats or {})
            self._llm_backend.save_data("/api/llm", remote)

    def load_home_chat(self) -> Dict[str, Any]:
        remote = self._home_chat_backend.load_data("/api/home-chat")
        if isinstance(remote, dict):
            remote.setdefault("messages", [])
            remote.setdefault("last_10_turn_memory", [])
            return remote
        return self._read_json(self.home_chat_path, {"messages": [], "last_10_turn_memory": []})

    def save_home_chat(self, home_chat: Dict[str, Any]) -> None:
        if self._home_chat_backend.save_data("/api/home-chat", home_chat):
            return
        self._write_json(self.home_chat_path, home_chat)

    def load_home_chat_config(self) -> Dict[str, Any]:
        remote = self._home_chat_config_backend.load_data("/api/home-chat-config")
        if isinstance(remote, dict):
            remote.setdefault("model_name", "qwen-plus")
            remote.setdefault("base_url", "https://dashscope.aliyuncs.com/compatible-mode/v1")
            remote.setdefault("api_key", "")
            remote.setdefault("temperature", 0.7)
            return remote
        return self._read_json(
            self.home_chat_config_path,
            {"model_name": "qwen-plus", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "api_key": "", "temperature": 0.7},
        )

    def save_home_chat_config(self, config: Dict[str, Any]) -> None:
        if self._home_chat_config_backend.save_data("/api/home-chat-config", config):
            return
        self._write_json(self.home_chat_config_path, config)

    def load_memo_tags(self) -> List[Dict[str, str]]:
        remote = self._memo_tags_backend.load_data("/api/memo-tags")
        if isinstance(remote, dict):
            items = remote.get("items")
            if isinstance(items, list):
                return [x for x in items if isinstance(x, dict)]
        return self._read_json(self.memo_tags_path, [])

    def save_memo_tags(self, tags: List[Dict[str, str]]) -> None:
        if self._memo_tags_backend.save_data("/api/memo-tags", {"items": tags}):
            return
        self._write_json(self.memo_tags_path, tags)

    def load_knowledge_tags(self) -> List[Dict[str, str]]:
        """兼容旧代码：从树中提取所有卡片为平铺列表（仅读）。"""
        tree = self.load_knowledge_tree()

        def walk(nodes: List[Dict[str, Any]]) -> List[Dict[str, str]]:
            out: List[Dict[str, str]] = []
            for n in nodes:
                if n.get("type") == "card":
                    out.append(
                        {
                            "id": n.get("id", ""),
                            "topic": n.get("title", ""),
                            "content": n.get("content", ""),
                        }
                    )
                out.extend(walk(n.get("children") or []))
            return out

        return walk(tree.get("roots") or [])

    def save_knowledge_tags(self, tags: List[Dict[str, str]]) -> None:
        """兼容：若仍传入平铺列表则整体写入为迁移后的树（慎用）。"""
        self.save_knowledge_tree(migrate_knowledge_data(tags))

    def load_knowledge_tree_from_disk(self) -> Dict[str, Any]:
        """仅从本地 data 读取（不请求 HTTP）；用于启动加速，首次打开知识库再拉远程。"""
        raw = self._read_json(self.knowledge_tags_path, [])
        data = migrate_knowledge_data(raw)
        if not data.get("roots"):
            data["roots"] = [
                {
                    "id": "root_default",
                    "type": "node",
                    "title": "知识库",
                    "children": [],
                }
            ]
        return data

    def load_knowledge_tree(self) -> Dict[str, Any]:
        remote = self._knowledge_backend.load_data("/api/knowledge-tree")
        raw = remote if isinstance(remote, dict) else self._read_json(self.knowledge_tags_path, [])
        data = migrate_knowledge_data(raw)
        if not data.get("roots"):
            data["roots"] = [
                {
                    "id": "root_default",
                    "type": "node",
                    "title": "知识库",
                    "children": [],
                }
            ]
        return data

    def save_knowledge_tree(self, data: Dict[str, Any]) -> None:
        if self._knowledge_backend.save_data("/api/knowledge-tree", data):
            return
        self._write_json(self.knowledge_tags_path, data)

    def load_apps(self) -> List[Dict[str, str]]:
        apps = self._read_json(self.apps_path, [])
        changed = False
        for i, a in enumerate(apps):
            if a.get("id") == "tag_create":
                apps[i] = {
                    "id": "task_mgmt",
                    "title": "任务管理",
                    "icon_path": str(a.get("icon_path") or ""),
                }
                changed = True
            if a.get("id") == "stock" and a.get("title") == "股票日报":
                apps[i]["title"] = "预算开支管理"
                changed = True
        ids = {str(a.get("id", "")) for a in apps if isinstance(a, dict)}
        if "scratchpad" not in ids:
            apps.append({"id": "scratchpad", "title": "文档", "icon_path": ""})
            changed = True
        filtered = [
            a
            for a in apps
            if isinstance(a, dict) and str(a.get("id", "")) not in ("knowledge", "engine_3d", "more")
        ]
        if len(filtered) != len(apps):
            changed = True
        apps = filtered
        for i, a in enumerate(apps):
            if isinstance(a, dict) and a.get("id") == "scratchpad" and a.get("title") in ("草稿纸", "记录本"):
                apps[i] = {**a, "title": "文档"}
                changed = True
        if "english_learning" not in ids:
            apps.append({"id": "english_learning", "title": "英语学习", "icon_path": ""})
            changed = True
        if "ppt_studio" not in ids:
            apps.append({"id": "ppt_studio", "title": "PPT Studio", "icon_path": ""})
            changed = True
        if "code_camp" not in ids:
            apps.append({"id": "code_camp", "title": "代码训练营", "icon_path": ""})
            changed = True
        if "dog_watch" not in ids:
            apps.append({"id": "dog_watch", "title": "狗子监控", "icon_path": ""})
            changed = True
        if "work_system" not in ids:
            apps.insert(0, {"id": "work_system", "title": "工作系统", "icon_path": ""})
            changed = True
        if "personal" not in ids:
            apps.insert(0, {"id": "personal", "title": "个人系统", "icon_path": ""})
            changed = True
        for i, a in enumerate(apps):
            if isinstance(a, dict) and a.get("id") == "news" and a.get("title") == "热点新闻":
                apps[i] = {**a, "title": "洞察天下"}
                changed = True
        if changed:
            self._write_json(self.apps_path, apps)
        return apps

    def save_apps(self, apps: List[Dict[str, str]]) -> None:
        self._write_json(self.apps_path, apps)

    def load_tasks(self) -> Dict[str, Any]:
        raw = self._read_json(self.tasks_path, {"version": 1, "tasks": []})
        if not isinstance(raw, dict):
            raw = {"version": 1, "tasks": []}
        raw.setdefault("version", 1)
        raw.setdefault("tasks", [])
        raw.setdefault("progress_logs", [])
        raw.setdefault("daily_reports", [])
        raw.setdefault("report_generation_logs", [])
        if not isinstance(raw["tasks"], list):
            raw["tasks"] = []
        for key in ("progress_logs", "daily_reports", "report_generation_logs"):
            if not isinstance(raw.get(key), list):
                raw[key] = []
        return raw

    def save_tasks(self, data: Dict[str, Any]) -> None:
        self._write_json(self.tasks_path, data)

    def load_budget_data_from_disk(self) -> Dict[str, Any]:
        """仅从本地读取，不请求 HTTP。"""
        raw = self._read_json(
            self.budget_data_path, {"version": 1, "daily": {}, "entries": [], "reports": [], "incomes": []}
        )
        if not isinstance(raw, dict):
            raw = {"version": 1, "daily": {}, "entries": [], "reports": [], "incomes": []}
        raw.setdefault("version", 1)
        raw.setdefault("daily", {})
        raw.setdefault("entries", [])
        raw.setdefault("reports", [])
        raw.setdefault("incomes", [])
        return raw

    def load_budget_data(self) -> Dict[str, Any]:
        remote = self._budget_backend.load_data("/api/budget")
        raw = remote if isinstance(remote, dict) else self._read_json(
            self.budget_data_path, {"version": 1, "daily": {}, "entries": [], "reports": [], "incomes": []}
        )
        if not isinstance(raw, dict):
            raw = {"version": 1, "daily": {}, "entries": [], "reports": [], "incomes": []}
        raw.setdefault("version", 1)
        raw.setdefault("daily", {})
        raw.setdefault("entries", [])
        raw.setdefault("reports", [])
        raw.setdefault("incomes", [])
        return raw

    def save_budget_data(self, data: Dict[str, Any]) -> None:
        if self._budget_backend.save_data("/api/budget", data):
            return
        self._write_json(self.budget_data_path, data)

    @staticmethod
    def _count_tree_nodes(roots: Any) -> int:
        if not isinstance(roots, list):
            return 0
        n = 0
        for node in roots:
            if not isinstance(node, dict):
                continue
            n += 1
            n += JsonStorage._count_tree_nodes(node.get("children") or [])
        return n

    @staticmethod
    def _workspace_freshness(data: Dict[str, Any], *, file_mtime: float = 0.0) -> tuple:
        """越大越新：优先 saved_at，其次本地文件 mtime，再比节点数。"""
        saved = str(data.get("saved_at") or "").strip()
        return (saved, float(file_mtime or 0.0), JsonStorage._count_tree_nodes(data.get("roots")))

    def _migrate_orphaned_pyside_notebook_if_needed(self) -> None:
        """repo_root 曾误指向 pyside 时，改动落在 pyside/backend/data；合并进真正的 backend/data。"""
        orphan = os.path.abspath(
            os.path.join(self.base_dir, "pyside", "backend", "data", "notebook", "workspace.json")
        )
        # base_dir 已是仓库根时：.../LLM/pyside/backend/...；若曾以 pyside 为根则 orphan 在 base_dir/backend/...
        candidates = [
            orphan,
            os.path.abspath(os.path.join(self.base_dir, "backend", "data", "notebook", "workspace.json")),
        ]
        # 仅当 canonical 路径之外存在「更新」的孤立文件时迁移
        canonical = os.path.abspath(self.notebook_workspace_path)
        best_path = ""
        best_score = ("", 0.0, -1)
        for path in candidates:
            if not os.path.isfile(path):
                continue
            if os.path.abspath(path) == canonical:
                continue
            raw = self._read_json(path, {})
            if not isinstance(raw, dict) or not isinstance(raw.get("roots"), list) or not raw["roots"]:
                continue
            try:
                mtime = os.path.getmtime(path)
            except OSError:
                mtime = 0.0
            score = self._workspace_freshness(raw, file_mtime=mtime)
            if score > best_score:
                best_score = score
                best_path = path
        if not best_path:
            return
        orphan_data = self._read_json(best_path, {})
        if not isinstance(orphan_data, dict):
            return
        local = self._read_json(self.notebook_workspace_path, {})
        local_mtime = 0.0
        if os.path.isfile(self.notebook_workspace_path):
            try:
                local_mtime = os.path.getmtime(self.notebook_workspace_path)
            except OSError:
                local_mtime = 0.0
        local_score = (
            self._workspace_freshness(local, file_mtime=local_mtime)
            if isinstance(local, dict) and local.get("roots")
            else ("", 0.0, -1)
        )
        if best_score <= local_score:
            return
        # 写入权威路径，并尽量推到后端
        orphan_data["saved_at"] = _now()
        self._write_json(self.notebook_workspace_path, orphan_data)
        try:
            self._notebook_backend.save_data("/api/notebook-workspace", orphan_data)
        except Exception:
            pass

    def load_scratchpad(self) -> Dict[str, Any]:
        default: Dict[str, Any] = {
            "version": 1,
            "tabs": [
                {
                    "id": "scratch_default",
                    "title": "草稿纸",
                    "content": "",
                    "task_id": "",
                    "notebook_file_id": "",
                }
            ],
            "active_tab": "scratch_default",
        }
        remote = self._scratchpad_backend.load_data("/api/scratchpad")
        local = self._read_json(self.scratchpad_path, {})
        raw: Dict[str, Any]
        if isinstance(remote, dict) and isinstance(local, dict):
            r_tabs = remote.get("tabs") if isinstance(remote.get("tabs"), list) else []
            l_tabs = local.get("tabs") if isinstance(local.get("tabs"), list) else []
            r_saved = str(remote.get("saved_at") or "")
            l_saved = str(local.get("saved_at") or "")
            l_mtime = 0.0
            if os.path.isfile(self.scratchpad_path):
                try:
                    l_mtime = os.path.getmtime(self.scratchpad_path)
                except OSError:
                    l_mtime = 0.0
            # 本地更新且更「新」时优先生效，避免隧道旧数据盖掉草稿
            if l_saved > r_saved or (not r_saved and l_mtime > 0 and len(l_tabs) >= len(r_tabs) and local.get("tabs")):
                raw = local
            else:
                raw = remote
        elif isinstance(remote, dict):
            raw = remote
        elif isinstance(local, dict) and local:
            raw = local
        else:
            raw = dict(default)
        if not isinstance(raw, dict):
            raw = dict(default)
        raw.setdefault("version", 1)
        raw.setdefault("tabs", default["tabs"])
        raw.setdefault("active_tab", "scratch_default")
        if not isinstance(raw["tabs"], list):
            raw["tabs"] = list(default["tabs"])
        for tab in raw["tabs"]:
            if isinstance(tab, dict):
                tab.setdefault("notebook_file_id", "")
        return raw

    def save_scratchpad(self, data: Dict[str, Any]) -> None:
        if isinstance(data, dict):
            data["saved_at"] = _now()
        # 先落本地，再尽力同步远程——远程超时不得吞掉本地写入
        self._write_json(self.scratchpad_path, data)
        self._scratchpad_backend.save_data("/api/scratchpad", data)

    def load_notebook_workspace(self) -> Dict[str, Any]:
        from app.apps.notebook.model import (
            ensure_knowledge_root,
            migrate_knowledge_tree_into_workspace,
            migrate_workspace_flatten,
        )

        remote = self._notebook_backend.load_data("/api/notebook-workspace")
        local = self._read_json(self.notebook_workspace_path, {})
        local_mtime = 0.0
        if os.path.isfile(self.notebook_workspace_path):
            try:
                local_mtime = os.path.getmtime(self.notebook_workspace_path)
            except OSError:
                local_mtime = 0.0

        candidates: List[Dict[str, Any]] = []
        if isinstance(remote, dict) and isinstance(remote.get("roots"), list) and remote["roots"]:
            candidates.append(remote)
        if isinstance(local, dict) and isinstance(local.get("roots"), list) and local["roots"]:
            candidates.append(local)

        if not candidates:
            d = default_notebook_workspace()
            self.save_notebook_workspace(d)
            return d

        def _pick_key(item: Dict[str, Any]) -> tuple:
            mt = local_mtime if item is local else 0.0
            return self._workspace_freshness(item, file_mtime=mt)

        d = max(candidates, key=_pick_key)
        # 选中了更新的本地副本时，回写权威路径并推远程，避免下次再被旧远程盖掉
        if d is local and (not isinstance(remote, dict) or _pick_key(local) > _pick_key(remote)):
            self.save_notebook_workspace(d)

        d.setdefault("version", 1)
        d.setdefault("current_folder_id", "nb_wengao")
        d.setdefault("selected_node_id", "")
        if not isinstance(d.get("roots"), list):
            d["roots"] = default_notebook_workspace()["roots"]
        changed = migrate_workspace_flatten(d)
        if ensure_knowledge_root(d):
            changed = True
        kb_roots = self.load_knowledge_tree_from_disk().get("roots") or []
        if migrate_knowledge_tree_into_workspace(d, kb_roots if isinstance(kb_roots, list) else []):
            changed = True
        # 不再强制排序子节点——用户拖动后的自定义顺序需要保留
        if changed:
            self.save_notebook_workspace(d)
        return d

    def save_notebook_workspace(self, data: Dict[str, Any], *, sync_remote: bool = True) -> None:
        if isinstance(data, dict):
            data["saved_at"] = _now()
        # 本地始终写入；远程失败不得导致「新建/拖拽」只留在内存或错误目录
        self._write_json(self.notebook_workspace_path, data)
        if sync_remote:
            self._notebook_backend.save_data("/api/notebook-workspace", data)

    def load_english_learning_workspace(self) -> Dict[str, Any]:
        from app.apps.english_learning.model import ensure_workspace_shape, sample_workspace
        from app.common.shared_modules import load as load_shared

        guard = load_shared("english_workspace")
        local = self._read_json(self.english_learning_workspace_path, None)
        if not isinstance(local, dict) or not isinstance(local.get("words"), list):
            local = None
        remote = self._english_learning_backend.load_data("/api/english-learning-workspace")
        if not isinstance(remote, dict) or not isinstance(remote.get("words"), list):
            remote = None
        from app.common.auth_session import session_identity

        name, role = session_identity()
        if local is not None and guard.prefer_remote_over_local(
            local, remote, role=role, username=name
        ):
            # 这份缓存是别人的题目和作文，留在本机就会一直被当成更完整的那份。
            try:
                os.remove(self.english_learning_workspace_path)
            except OSError:
                pass
            local = None
        chosen = remote
        if local is not None and (chosen is None or guard.would_wipe(local, chosen)):
            chosen = local
        path = self.english_learning_workspace_path
        if chosen is None:
            chosen = sample_workspace()
            # 文件在但暂时读不出来时，不能用空样本把它盖掉。
            if not (os.path.exists(path) and os.path.getsize(path) > 0):
                self.save_english_learning_workspace(chosen, background_remote=False)
        ensure_workspace_shape(chosen)
        return chosen

    def _el_allow_write(self, data: Dict[str, Any]) -> bool:
        from app.common.shared_modules import load as load_shared

        guard = load_shared("english_workspace")
        path = self.english_learning_workspace_path
        existing = self._read_json(path, None)
        if isinstance(existing, dict):
            return not guard.would_wipe(existing, data)
        # 文件在，但这一瞬间读不出来：拒绝用空数据去覆盖。
        if os.path.exists(path) and os.path.getsize(path) > 1000:
            return guard.weight(data) >= 40
        return True

    def _el_write_now(self, data: Dict[str, Any]) -> None:
        if not self._el_allow_write(data):
            return
        wrote = False
        client = self._english_learning_backend
        if client.is_enabled():
            previous = client.timeout_sec
            try:
                client.timeout_sec = 30
                wrote = bool(client.save_data("/api/english-learning-workspace", data))
            finally:
                client.timeout_sec = previous
        if not wrote:
            self._write_json(self.english_learning_workspace_path, data)
        self._schedule_english_upload(data)

    def _schedule_english_upload(self, data: Dict[str, Any]) -> None:
        try:
            from app.common.data_sync_client import schedule_english_cloud_upload

            schedule_english_cloud_upload(data)
        except Exception:
            return

    def save_english_learning_workspace(
        self, data: Dict[str, Any], background_remote: bool = True
    ) -> None:
        """保存英语学习 workspace。

        - 默认走合并式单后台 worker 写盘（background_remote=True）：主线程零阻塞，
          避免大 workspace 的 json.dump(indent) 同步序列化直接卡住 UI（收藏等高频交互
          曾出现 ~3s 主线程卡顿）。worker 会合并连续改动，最终落盘最新状态，不丢最后收藏。
        - 显式传 background_remote=False 时仍同步写盘（用于退出前最后一次强制 flush）。
        """
        if background_remote:
            # 远端关闭或开启，统一把写盘放进后台线程，主线程零阻塞。
            # 用单个后台 worker + 合并（coalesce）语义：高频收藏时不会每次都新开线程并发写
            # 同一文件；每次调用只刷新「待写快照」，worker 跑完当前写盘后会检查是否又有新
            # 改动，有则再写一次，保证最终落盘的是最新状态。
            with self._el_save_lock:
                self._el_save_pending = data
                if self._el_save_running:
                    return
                self._el_save_running = True
            thread = threading.Thread(target=self._el_save_worker, daemon=False)
            self._el_save_thread = thread
            thread.start()
            return
        if self._el_allow_write(data):
            self._el_write_now(data)

    def flush_english_learning_workspace(self, data: Dict[str, Any]) -> None:
        """退出前把最新一份交给后台。界面不再等这一次网络写完。"""
        self.save_english_learning_workspace(data, background_remote=True)

    def begin_quit_sync(
        self,
        *,
        home_chat: Dict[str, Any],
        memo_tags: List[Dict[str, str]],
        budget: Dict[str, Any],
        notebook: Dict[str, Any],
        observatory: Dict[str, Any],
        config: Dict[str, Any],
        notebook_thread=None,
    ) -> None:
        """先把本地文件写上，远程同步放到后台。关闭窗口不用等隧道。"""
        self._write_json(self.home_chat_path, home_chat)
        self._write_json(self.memo_tags_path, memo_tags)
        self._write_json(self.budget_data_path, budget)
        self.save_notebook_workspace(notebook, sync_remote=False)
        self._write_json(self.global_observatory_path, observatory)
        self._write_json(self.config_path, config)
        thread = threading.Thread(
            target=self._quit_sync_worker,
            kwargs={
                "home_chat": home_chat,
                "memo_tags": memo_tags,
                "budget": budget,
                "notebook": notebook,
                "observatory": observatory,
                "config": config,
                "notebook_thread": notebook_thread,
            },
            daemon=False,
            name="melina-quit-sync",
        )
        thread.start()

    def _quit_sync_worker(
        self,
        *,
        home_chat: Dict[str, Any],
        memo_tags: List[Dict[str, str]],
        budget: Dict[str, Any],
        notebook: Dict[str, Any],
        observatory: Dict[str, Any],
        config: Dict[str, Any],
        notebook_thread=None,
    ) -> None:
        if notebook_thread is not None:
            try:
                if notebook_thread.isRunning():
                    notebook_thread.wait(8000)
            except Exception:
                pass
        for action in (
            lambda: self.save_home_chat(home_chat),
            lambda: self.save_memo_tags(memo_tags),
            lambda: self.save_budget_data(budget),
            lambda: self.save_notebook_workspace(notebook, sync_remote=True),
            lambda: self.save_global_observatory(observatory),
            lambda: self.save_config(config),
        ):
            try:
                action()
            except Exception:
                pass

    def _el_save_worker(self) -> None:
        """后台串行写盘 worker：循环消费待写快照，直到没有新改动为止。"""
        import copy

        while True:
            with self._el_save_lock:
                data = self._el_save_pending
                self._el_save_pending = None
                if data is None:
                    self._el_save_running = False
                    return
            snapshot = None
            for _ in range(3):
                try:
                    snapshot = copy.deepcopy(data)
                    break
                except Exception:
                    snapshot = None
            if snapshot is None:
                with self._el_save_lock:
                    if self._el_save_pending is None:
                        self._el_save_pending = data
                continue
            try:
                if self._el_allow_write(snapshot):
                    self._el_write_now(snapshot)
            except Exception:
                pass

    def load_code_camp_workspace(self) -> Dict[str, Any]:
        from app.apps.code_camp.workspace_store import CodeCampWorkspaceStore

        return CodeCampWorkspaceStore(self.code_camp_workspace_path).load()

    def save_code_camp_workspace(self, data: Dict[str, Any]) -> None:
        from app.apps.code_camp.workspace_store import CodeCampWorkspaceStore

        CodeCampWorkspaceStore(self.code_camp_workspace_path).save(data)

    def load_ppt_studio_workspace(self) -> Dict[str, Any]:
        d = self._read_json(self.ppt_studio_workspace_path, {})
        if not isinstance(d, dict):
            d = {}
        if not d:
            d = default_ppt_studio_workspace()
            self.save_ppt_studio_workspace(d)
            return d
        d.setdefault("version", 1)
        d.setdefault("current_project_id", "")
        d.setdefault("current_project_title", "")
        if not isinstance(d.get("recent_projects"), list):
            d["recent_projects"] = []
        return d

    def save_ppt_studio_workspace(self, data: Dict[str, Any]) -> None:
        self._write_json(self.ppt_studio_workspace_path, data)

    def ppt_project_dir(self, project_id: str) -> str:
        """单个 PPT 项目目录（含 project.json，Phase 2 使用）。"""
        pid = str(project_id or "").strip()
        path = os.path.join(self.ppt_studio_projects_dir, pid)
        os.makedirs(path, exist_ok=True)
        return path

    def load_global_observatory(self) -> Dict[str, Any]:
        from app.apps.global_observatory.seed import global_observatory_sample

        seed = global_observatory_sample()
        remote = self._observatory_backend.load_data("/api/global-observatory")
        if isinstance(remote, dict) and isinstance(remote.get("items"), list):
            remote.setdefault("version", 1)
            if not isinstance(remote.get("roots"), list) or len(remote.get("roots") or []) == 0:
                remote["roots"] = list(seed["roots"])
            return remote
        raw = self._read_json(self.global_observatory_path, {})
        if not isinstance(raw, dict) or not isinstance(raw.get("items"), list) or len(raw.get("items") or []) == 0:
            self._write_json(self.global_observatory_path, seed)
            return dict(seed)
        raw.setdefault("version", 1)
        raw.setdefault("roots", seed["roots"])
        raw.setdefault("items", [])
        return raw

    def save_global_observatory(self, data: Dict[str, Any]) -> None:
        if self._observatory_backend.save_data("/api/global-observatory", data):
            return
        self._write_json(self.global_observatory_path, data)

    def load_subscriptions(self) -> Dict[str, Any]:
        from app.apps.global_observatory.subscriptions import load_subscriptions_file

        return load_subscriptions_file(self.subscriptions_path)

    def save_subscriptions(self, data: Dict[str, Any]) -> None:
        from app.apps.global_observatory.subscriptions import save_subscriptions_file

        save_subscriptions_file(self.subscriptions_path, data)

    @staticmethod
    def new_conversation(title: str, role_id: str = "", role_name: str = "") -> Dict[str, Any]:
        return {
            "id": f"conv_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
            "title": title,
            "created_at": _now(),
            "updated_at": _now(),
            "role_id": role_id,
            "role_name": role_name,
            "title_auto": True,
            "messages": [],
        }
