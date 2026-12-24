from typing import Any, Dict, List, Optional

from app.common.agent.code_camp_tools import code_camp_tool_definitions, execute_code_camp_tool
from app.common.agent.knowledge_tools import KnowledgeMcpRuntime, execute_mcp_kb_tool, mcp_kb_tool_definitions
from app.common.agent.notebook_tools import (
    execute_mcp_notebook_tool,
    mcp_notebook_tool_definitions,
    parse_notebook_action_from_tool_result,
)
from app.common.agent.personal_tools import (
    PersonalMcpRuntime,
    execute_mcp_personal_tool,
    mcp_personal_tool_definitions,
)
from app.common.agent.task_tools import TaskMcpRuntime, execute_mcp_task_tool, mcp_task_tool_definitions
from app.common.agent.web_search_tool import (
    WebSearchMcpRuntime,
    execute_mcp_websearch_tool,
    mcp_websearch_tool_definitions,
)


def demo_tools() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "get_time_info",
                "description": "返回当前时间信息，用于演示 function call。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "timezone": {
                            "type": "string",
                            "description": "时区名称，例如 Asia/Shanghai",
                        }
                    },
                    "required": [],
                },
            },
        }
    ]


def build_agent_tools(
    *,
    enable_function_call: bool,
    enable_mcp_tasks: bool,
    enable_mcp_notebook: bool = False,
    enable_web_search: bool = False,
    enable_personal: bool = False,
    enable_code_camp: bool = False,
    enable_word_links: bool = False,
) -> Optional[List[Dict[str, Any]]]:
    tools: List[Dict[str, Any]] = []
    if enable_word_links:
        from app.common.shared_modules import load as load_shared

        tools.extend(load_shared("word_links").TOOL_DEFINITIONS)
        return tools or None
    if enable_code_camp:
        tools.extend(code_camp_tool_definitions())
        if enable_web_search:
            tools.extend(mcp_websearch_tool_definitions())
        return tools
    if enable_function_call:
        tools.extend(demo_tools())
    if enable_mcp_tasks:
        tools.extend(mcp_task_tool_definitions())
        tools.extend(mcp_kb_tool_definitions())
    if enable_personal:
        tools.extend(mcp_personal_tool_definitions())
    if enable_mcp_notebook:
        tools.extend(mcp_notebook_tool_definitions())
    if enable_web_search:
        tools.extend(mcp_websearch_tool_definitions())
    return tools or None


def summarize_tools_for_prompt(tools: Optional[List[Dict[str, Any]]]) -> str:
    if not tools:
        return "当前无可用工具。"
    names: List[str] = []
    for t in tools:
        if not isinstance(t, dict):
            continue
        fn = t.get("function")
        if not isinstance(fn, dict):
            continue
        name = str(fn.get("name", "") or "").strip()
        if not name:
            continue
        names.append(name)
    if not names:
        return "当前无可用工具。"
    if len(names) > 20:
        shown = "、".join(names[:20])
        return f"可用工具（按需调用）：{shown} 等 {len(names)} 个。"
    return f"可用工具（按需调用）：{'、'.join(names)}。"


def execute_tool_call(
    name: str,
    arguments: Dict[str, Any],
    task_runtime: Optional[TaskMcpRuntime] = None,
    knowledge_runtime: Optional[KnowledgeMcpRuntime] = None,
    document_context: Optional[Dict[str, Any]] = None,
    websearch_runtime: Optional[WebSearchMcpRuntime] = None,
    personal_runtime: Optional[PersonalMcpRuntime] = None,
) -> str:
    if name.startswith("english_word_groups_"):
        from app.apps.english_learning.word_link_sync import apply_live

        return apply_live(name, arguments if isinstance(arguments, dict) else {})
    if name.startswith("code_camp_"):
        return execute_code_camp_tool(name, arguments)
    if name == "get_time_info":
        timezone = arguments.get("timezone", "Asia/Shanghai")
        return f"工具返回：当前请求时区为 {timezone}。"
    personal_out = execute_mcp_personal_tool(name, arguments, personal_runtime)
    if personal_out is not None:
        return personal_out
    nb_out = execute_mcp_notebook_tool(name, arguments, document_context)
    if nb_out is not None:
        return nb_out
    mcp_out = execute_mcp_task_tool(name, arguments, task_runtime)
    if mcp_out is not None:
        return mcp_out
    kb_out = execute_mcp_kb_tool(name, arguments, knowledge_runtime)
    if kb_out is not None:
        return kb_out
    ws_out = execute_mcp_websearch_tool(name, arguments, websearch_runtime)
    if ws_out is not None:
        return ws_out
    return "工具返回：未知工具。"
