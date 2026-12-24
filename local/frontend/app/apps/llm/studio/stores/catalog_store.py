"""Agent Catalog 客户端 + 本地 fallback。"""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Any, Dict, List, Optional

from PySide2.QtCore import QObject, Signal

from app.apps.llm.studio.stores.skill_store import _load_local_skills
from app.common.backend_http_base import backend_http_base
from app.common.project_paths import repo_root


_FALLBACK_TOOLS: List[Dict[str, Any]] = [
    {"id": "get_time_info", "group": "demo", "description": "返回当前时间信息", "permissions": ["chat"], "scene_only": False},
    {"id": "load_skill", "group": "runtime", "description": "动态加载 Skill", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_tasks_query_day", "group": "tasks", "description": "按日期查询任务", "permissions": ["chat", "scene"], "scene_only": False},
    {"id": "mcp_tasks_query_progress_logs", "group": "tasks", "description": "查询进度提交记录", "permissions": ["chat", "scene"], "scene_only": False},
    {"id": "mcp_tasks_create", "group": "tasks", "description": "创建任务", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_tasks_set_progress", "group": "tasks", "description": "更新任务进度", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_tasks_ingest_day_list", "group": "tasks", "description": "归并今日清单", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_tasks_list_today", "group": "tasks", "description": "列出今日任务板", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_tasks_log_work", "group": "tasks", "description": "记录随手进展", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_tasks_complete_match", "group": "tasks", "description": "按原话完成任务", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_tasks_get_daily_report", "group": "tasks", "description": "读取已保存日报", "permissions": ["chat", "scene"], "scene_only": False},
    {"id": "mcp_personal_get", "group": "personal", "description": "读取主任档案、计划、形象", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_personal_add_note", "group": "personal", "description": "记一条主任档案", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_personal_set_impression", "group": "personal", "description": "更新总体印象", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_personal_plan_create", "group": "personal", "description": "新建长期计划", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_personal_plan_add_steps", "group": "personal", "description": "追加分步计划", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_personal_step_update", "group": "personal", "description": "更新步骤状态", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_personal_step_to_task", "group": "personal", "description": "步骤建成任务", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_personal_persona_update", "group": "personal", "description": "调整数字人形象", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_personal_plan_delete", "group": "personal", "description": "删除长期计划", "permissions": ["chat"], "scene_only": False, "risk": "delete"},
    {"id": "mcp_kb_search", "group": "knowledge", "description": "知识库搜索", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_notebook_list", "group": "notebook", "description": "列出作用域文件夹目录树", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_notebook_create_folder", "group": "notebook", "description": "新建子文件夹", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_notebook_create_document", "group": "notebook", "description": "新建文档并写初始正文", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_notebook_read", "group": "notebook", "description": "读取文档正文", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_notebook_write_document", "group": "notebook", "description": "写入/覆盖文档正文", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_notebook_rename_node", "group": "notebook", "description": "重命名节点", "permissions": ["chat"], "scene_only": False},
    {"id": "mcp_notebook_delete_node", "group": "notebook", "description": "删除节点", "permissions": ["chat"], "scene_only": False, "risk": "delete"},
    {"id": "mcp_notebook_propose_edit", "group": "notebook", "description": "提议文稿修改（diff 预览）", "permissions": ["chat"], "scene_only": False},
    {"id": "scene_daily_report_collect", "group": "scene", "description": "Scene：收集日报数据源", "permissions": ["scene"], "scene_only": True},
    {"id": "scene_daily_report_save", "group": "scene", "description": "Scene：保存日报", "permissions": ["scene"], "scene_only": True},
    {"id": "scene_observatory_refresh", "group": "scene", "description": "Scene：洞察刷新", "permissions": ["scene"], "scene_only": True},
    {"id": "english_word_groups_list", "group": "english", "description": "查看单词联系组", "permissions": ["chat"], "scene_only": False},
    {"id": "english_word_groups_add", "group": "english", "description": "把比较中的词或同义词补进联系组", "permissions": ["chat"], "scene_only": False},
    {"id": "english_word_groups_edit", "group": "english", "description": "编辑联系组综述和词句", "permissions": ["chat"], "scene_only": False},
]

_GROUP_MEMBERS: Dict[str, List[str]] = {
    "demo": ["get_time_info"],
    "runtime": ["load_skill"],
    "tasks": [
        "mcp_tasks_query_day",
        "mcp_tasks_query_progress_logs",
        "mcp_tasks_create",
        "mcp_tasks_set_progress",
        "mcp_tasks_get_daily_report",
        "mcp_tasks_ingest_day_list",
        "mcp_tasks_list_today",
        "mcp_tasks_log_work",
        "mcp_tasks_complete_match",
    ],
    "knowledge": ["mcp_kb_search"],
    "personal": [
        "mcp_personal_get",
        "mcp_personal_add_note",
        "mcp_personal_set_impression",
        "mcp_personal_plan_create",
        "mcp_personal_plan_add_steps",
        "mcp_personal_step_update",
        "mcp_personal_step_to_task",
        "mcp_personal_persona_update",
        "mcp_personal_plan_delete",
    ],
    "notebook": [
        "mcp_notebook_list",
        "mcp_notebook_create_folder",
        "mcp_notebook_create_document",
        "mcp_notebook_read",
        "mcp_notebook_write_document",
        "mcp_notebook_rename_node",
        "mcp_notebook_delete_node",
        "mcp_notebook_propose_edit",
    ],
    "scene": ["scene_daily_report_collect", "scene_daily_report_save", "scene_observatory_refresh"],
    "english": [
        "english_word_groups_list",
        "english_word_groups_add",
        "english_word_groups_edit",
    ],
}


class CatalogStore(QObject):
    loaded = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._data: Dict[str, Any] = {
            "tools": list(_FALLBACK_TOOLS),
            "tool_groups": list(_GROUP_MEMBERS.keys()),
            "skills": [],
            "scenes": [],
            "app_templates": {},
        }

    @property
    def tools(self) -> List[Dict[str, Any]]:
        return list(self._data.get("tools") or [])

    @property
    def skills(self) -> List[Dict[str, Any]]:
        return list(self._data.get("skills") or [])

    @property
    def scenes(self) -> List[Dict[str, Any]]:
        return list(self._data.get("scenes") or [])

    @property
    def app_templates(self) -> Dict[str, Any]:
        raw = self._data.get("app_templates")
        return dict(raw) if isinstance(raw, dict) else {}

    def chat_tools(self) -> List[Dict[str, Any]]:
        return [t for t in self.tools if not t.get("scene_only")]

    def tool_by_id(self, tool_id: str) -> Optional[Dict[str, Any]]:
        tid = str(tool_id or "")
        for t in self.tools:
            if str(t.get("id", "")) == tid:
                return dict(t)
        return None

    def expand_groups(self, groups: List[str]) -> List[str]:
        out: List[str] = []
        for g in groups or []:
            for tid in _GROUP_MEMBERS.get(str(g), []):
                if tid not in out:
                    out.append(tid)
        return out

    def default_tool_ids_for_role(self, role: Dict[str, Any]) -> List[str]:
        explicit = [str(x) for x in (role.get("tool_ids") or []) if str(x).strip()]
        if explicit:
            return explicit
        app_id = str(role.get("app_id", "") or "")
        tpl = self.app_templates.get(app_id) if isinstance(self.app_templates, dict) else {}
        groups = role.get("tool_groups")
        if not groups and isinstance(tpl, dict):
            groups = tpl.get("tool_groups")
        return self.expand_groups([str(x) for x in (groups or []) if str(x).strip()])

    def reload(self) -> None:
        base = backend_http_base().rstrip("/")
        if base:
            try:
                url = f"{base}/api/agent/catalog"
                with urllib.request.urlopen(url, timeout=8) as resp:
                    raw = resp.read().decode("utf-8")
                    data = json.loads(raw) if raw else {}
                if isinstance(data, dict):
                    self._data = data
                    self.loaded.emit()
                    return
            except Exception:
                pass
        self._load_local_fallback()
        self.loaded.emit()

    def _load_local_fallback(self) -> None:
        path = os.path.join(repo_root(), "shared", "service", "agent_config", "tools", "registry.json")
        tools = list(_FALLBACK_TOOLS)
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    reg = json.load(f)
                if isinstance(reg, dict) and isinstance(reg.get("tools"), list):
                    tools = []
                    for item in reg["tools"]:
                        if not isinstance(item, dict):
                            continue
                        perms = [str(x) for x in (item.get("permissions") or [])]
                        tools.append(
                            {
                                "id": str(item.get("id", "")),
                                "group": str(item.get("group", "")),
                                "description": str(item.get("description", "")),
                                "permissions": perms,
                                "refresh_apps": item.get("refresh_apps") or [],
                                "scene_only": bool(perms) and "chat" not in perms,
                                "risk": str(item.get("risk", "") or ""),
                                "handler_status": "ok",
                            }
                        )
            except Exception:
                pass
        layers_path = os.path.join(repo_root(), "shared", "service", "agent_config", "app_layers.json")
        app_templates: Dict[str, Any] = {}
        scenes: List[Any] = []
        if os.path.isfile(layers_path):
            try:
                with open(layers_path, "r", encoding="utf-8") as f:
                    layers = json.load(f)
                if isinstance(layers, dict):
                    app_templates = dict(layers.get("apps") or {})
            except Exception:
                pass
        scenes_dir = os.path.join(repo_root(), "shared", "service", "agent_config", "scenes")
        if os.path.isdir(scenes_dir):
            for name in sorted(os.listdir(scenes_dir)):
                if not name.endswith(".json"):
                    continue
                try:
                    with open(os.path.join(scenes_dir, name), "r", encoding="utf-8") as f:
                        sc = json.load(f)
                    if isinstance(sc, dict):
                        scenes.append(sc)
                except Exception:
                    pass
        self._data = {
            "tools": tools,
            "tool_groups": sorted({str(t.get("group", "")) for t in tools if t.get("group")}),
            "skills": _load_local_skills(),
            "scenes": scenes,
            "app_templates": app_templates,
        }
