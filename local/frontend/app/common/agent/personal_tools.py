"""本地备用链路的个人系统工具：定义与执行都来自 shared/personal_store.py。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.common.agent.task_tools import TaskMcpRuntime
from app.common.personal_client import load_personal, personal_store, save_personal
from app.common.storage import JsonStorage

PERSONAL_APP_IDS = ("personal", "digital_human")


def mcp_personal_tool_definitions() -> List[Dict[str, Any]]:
    return personal_store().tool_definitions()


class PersonalMcpRuntime:
    def __init__(self, project_root: str, task_runtime: Optional[TaskMcpRuntime] = None) -> None:
        self._data_dir = JsonStorage(project_root).data_dir
        self._task_runtime = task_runtime

    def load(self) -> Dict[str, Any]:
        data, _src = load_personal(self._data_dir)
        return data

    def prompt_blocks(self, persona_id: str = "", role_name: str = "") -> List[str]:
        store = personal_store()
        data = self.load()
        persona = store.find_persona(data, persona_id) or store.active_persona(data)
        return [b for b in (store.persona_block(persona, role_name), store.brief(data)) if b]

    def execute(self, name: str, args: Dict[str, Any]) -> str:
        store = personal_store()
        data = self.load()

        def create_task(fields: Dict[str, Any]) -> Optional[str]:
            if self._task_runtime is None:
                return None
            created = self._task_runtime.create_task(fields)
            task = created.get("task") if isinstance(created, dict) else None
            return str(task.get("id")) if isinstance(task, dict) and task.get("id") else None

        result, changed = store.execute_tool(data, name, args, create_task=create_task)
        if changed:
            save_personal(self._data_dir, data)
        return store.dumps(result)


def execute_mcp_personal_tool(
    name: str, args: Dict[str, Any], runtime: Optional[PersonalMcpRuntime]
) -> Optional[str]:
    if not name.startswith("mcp_personal_"):
        return None
    if runtime is None:
        return personal_store().dumps({"ok": False, "error": "个人系统工具未启用"})
    return runtime.execute(name, args)
