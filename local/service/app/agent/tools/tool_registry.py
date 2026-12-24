"""Tool Registry：标准 ToolSpec + OpenAI schema。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.agent import shared_modules
from app.agent.config.config_loader import AgentConfigLoader
from app.agent.notebook_tool_prompt import (
    SCHEMA_CONTENT,
    SCHEMA_NODE_ID,
    SCHEMA_PARENT_ID,
    SCHEMA_TITLE_DOC,
    SCHEMA_TITLE_FOLDER,
)


@dataclass
class ToolSpec:
    id: str
    group: str = ""
    description: str = ""
    schema: Dict[str, Any] = field(default_factory=dict)
    refresh_apps: List[str] = field(default_factory=list)
    permissions: List[str] = field(default_factory=list)
    risk: str = ""
    retry_policy: Dict[str, Any] = field(default_factory=lambda: {"max_attempts": 1})


def demo_tool_definitions() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "get_time_info",
                "description": "返回当前时间信息，用于演示 function call。",
                "parameters": {
                    "type": "object",
                    "properties": {"timezone": {"type": "string", "description": "例如 Asia/Shanghai"}},
                    "required": [],
                },
            },
        }
    ]


def load_skill_tool_definition() -> Dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": "load_skill",
            "description": "加载指定 Skill 全文到上下文（chat 模式按需调用）。",
            "parameters": {
                "type": "object",
                "properties": {"skill_id": {"type": "string", "description": "Skill 标识"}},
                "required": ["skill_id"],
            },
        },
    }


def task_tool_definitions() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_query_day",
                "description": "按日期查询任务。date: today|tomorrow|yesterday 或 YYYY-MM-DD。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "date": {"type": "string"},
                        "kind": {"type": "string", "enum": ["daily", "company", "normal"]},
                    },
                    "required": ["date"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_query_progress_logs",
                "description": "查询进度提交记录（日报数据源）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "date": {"type": "string"},
                        "kind": {"type": "string", "enum": ["daily", "company", "normal"]},
                    },
                    "required": ["date"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_create",
                "description": "创建任务。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "content": {"type": "string"},
                        "kind": {"type": "string", "enum": ["daily", "company", "normal"]},
                        "project_name": {"type": "string"},
                    },
                    "required": ["title"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_set_progress",
                "description": "更新任务进度并写入 progress_logs。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "task_id": {"type": "string"},
                        "progress": {"type": "integer"},
                        "note": {"type": "string"},
                    },
                    "required": ["task_id", "progress"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_ingest_day_list",
                "description": "把今日编号清单核对进任务板。相近的未完成任务加为子任务，否则新建。未写（工作）的不进工作日报。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "date": {"type": "string"},
                    },
                    "required": ["text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_list_today",
                "description": "列出今日任务板，包含从之前延续的未完成任务和今天的随手记录。",
                "parameters": {
                    "type": "object",
                    "properties": {"date": {"type": "string"}},
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_log_work",
                "description": "记录用户随手完成的进展。挂到相近任务上但不关闭。work=false 时不进工作日报。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "work": {"type": "boolean"},
                        "task_id": {"type": "string"},
                        "date": {"type": "string"},
                    },
                    "required": ["text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_complete_match",
                "description": "用户明确说完成任务时，按原话关闭最接近的任务或子任务。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "date": {"type": "string"},
                    },
                    "required": ["text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_routine_list",
                "description": "列出已保存的作息方案。用户要沿用上一周的作息时，先列出方案名，再调用 mcp_tasks_routine_apply。",
                "parameters": {"type": "object", "properties": {}, "required": []},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_routine_get_day",
                "description": "读取某一天已经排好的作息时间轴。date 可以是 today、tomorrow 或 YYYY-MM-DD。",
                "parameters": {
                    "type": "object",
                    "properties": {"date": {"type": "string"}},
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_routine_save",
                "description": "把用户贴出的作息原文保存成方案。text 必须用用户原文，不要改时间。name 用住处或场景。若用户还要求排进日历，同时传 start 和 days：这周用 days=week（从 start 排到周日），再执行一个星期用 days=7。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "name": {"type": "string"},
                        "start": {"type": "string", "description": "today、tomorrow 或 YYYY-MM-DD。不排日历就留空。"},
                        "days": {"type": "string", "description": "week、7，或天数。0 表示只保存不排。"},
                    },
                    "required": ["text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_routine_apply",
                "description": "把已保存的作息方案铺到连续几天，覆盖这些日期上的旧作息。scheme_id 或 name 二选一。这周从今天排到周日：start=today，days=week。再执行一个星期：start=tomorrow，days=7。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "scheme_id": {"type": "string"},
                        "name": {"type": "string"},
                        "start": {"type": "string"},
                        "days": {"type": "string"},
                    },
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_tasks_get_daily_report",
                "description": "读取已保存日报。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "date": {"type": "string"},
                        "kind": {"type": "string", "enum": ["daily", "company", "normal"]},
                    },
                    "required": ["date"],
                },
            },
        },
    ]


def notebook_tool_definitions() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "mcp_notebook_list",
                "description": "列出当前作用域文件夹下的目录结构（含子文件夹与文档摘要）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "folder_id": {"type": "string", "description": "目标文件夹 id，默认当前作用域"},
                        "max_depth": {"type": "integer", "default": 3},
                    },
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_notebook_create_folder",
                "description": "在作用域内新建子文件夹。必填参数名为 title（不要用 name）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string", "description": SCHEMA_TITLE_FOLDER},
                        "parent_id": {"type": "string", "description": SCHEMA_PARENT_ID},
                    },
                    "required": ["title"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_notebook_create_document",
                "description": "在作用域内新建文档并写入初始正文。批量建库时连续调用，每次 title+content。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string", "description": SCHEMA_TITLE_DOC},
                        "content": {"type": "string", "description": SCHEMA_CONTENT},
                        "parent_id": {"type": "string", "description": SCHEMA_PARENT_ID},
                    },
                    "required": ["title", "content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_notebook_read",
                "description": "读取文档正文。未传 node_id 时读当前打开的文稿；传 node_id 可读作用域内任意文档。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "node_id": {"type": "string", "description": SCHEMA_NODE_ID},
                        "mode": {"type": "string", "enum": ["plain", "html"], "default": "plain"},
                    },
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_notebook_write_document",
                "description": "写入/覆盖作用域内已有文档正文。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "node_id": {"type": "string", "description": SCHEMA_NODE_ID},
                        "content": {"type": "string"},
                        "mode": {"type": "string", "enum": ["replace", "append"], "default": "replace"},
                    },
                    "required": ["node_id", "content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_notebook_rename_node",
                "description": "重命名作用域内的文件夹或文档。",
                "parameters": {
                    "type": "object",
                    "properties": {"node_id": {"type": "string", "description": SCHEMA_NODE_ID}, "title": {"type": "string", "description": SCHEMA_TITLE_DOC}},
                    "required": ["node_id", "title"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_notebook_delete_node",
                "description": "删除作用域内的文件夹或文档（须 confirm=true）。",
                "parameters": {
                    "type": "object",
                    "properties": {"node_id": {"type": "string"}, "confirm": {"type": "boolean"}},
                    "required": ["node_id", "confirm"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_notebook_propose_edit",
                "description": "提议修改当前打开的文稿（diff 预览，Accept 后生效）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "chat_key": {"type": "string"},
                        "summary": {"type": "string"},
                        "replacements": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {"old_text": {"type": "string"}, "new_text": {"type": "string"}},
                                "required": ["old_text", "new_text"],
                            },
                        },
                    },
                    "required": ["summary", "replacements"],
                },
            },
        },
    ]


def knowledge_tool_definitions() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "mcp_kb_search",
                "description": "在知识库中搜索文章标题或正文。",
                "parameters": {
                    "type": "object",
                    "properties": {"query": {"type": "string"}, "limit": {"type": "integer", "default": 8}},
                    "required": ["query"],
                },
            },
        },
    ]


def ppt_tool_definitions() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "mcp_ppt_get_project",
                "description": "读取 PPT 项目的 Slide Structure（需 project_id）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string", "description": "PPT 项目 id"},
                    },
                    "required": ["project_id"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_ppt_plan_from_text",
                "description": "从长文本生成 Slide Plan（大纲）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "description": "源文本"},
                        "title": {"type": "string", "description": "可选标题"},
                    },
                    "required": ["text"],
                },
            },
        },
    ]


def personal_tool_definitions() -> List[Dict[str, Any]]:
    return shared_modules.load("personal_store").tool_definitions()


def code_camp_tool_definitions() -> List[Dict[str, Any]]:
    problem_item = {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "grade": {"type": "string", "description": "简单、中等或困难"},
            "topic": {"type": "string"},
            "fn_name": {"type": "string"},
            "params": {"type": "array", "items": {"type": "string"}},
            "statement": {"type": "string", "description": "题面、示例和数据范围。不要写答案代码。"},
            "cases": {
                "type": "array",
                "description": "至少 2 个。每项含 args（按参数顺序的数组）和 want（期望返回值）。",
                "items": {"type": "object"},
            },
        },
        "required": ["title", "grade", "fn_name", "params", "statement", "cases"],
    }
    return [
        {
            "type": "function",
            "function": {
                "name": "code_camp_list_language",
                "description": "列出已有语言、知识篇章，以及篇章里的知识块标题。写之前先看，避免同名覆盖。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "language": {"type": "string", "description": "如 python、java。空则列出全部语言。"}
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "code_camp_write_chapter",
                "description": "给一门语言写知识篇章，并立刻显示在语言训练里。不要在对话里讲课。一次只写一篇。同名篇章不覆盖。用这门语言自己的类型和标准库。每个知识块的 explanation 要写成短文（会别的语言时相当于什么、写在哪一行、写错会怎样、为什么需要），code 各块不能相同。每篇至少 1 道 write，code_snippet 必须是这门语言里能运行的空骨架。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "language": {"type": "string", "description": "学生要学的语言标识，如 python、java、go、rust"},
                        "chapters": {
                            "type": "array",
                            "description": "一次只放 1 篇。含 title、sections、quizzes。sections 是知识块，3 到 12 个。",
                            "items": {"type": "object"},
                        },
                        "title": {"type": "string", "description": "只写一篇时的知识篇章标题，如 程序怎么跑、容器、类与对象"},
                        "sections": {
                            "type": "array",
                            "description": "知识块 3 到 12 个。每块 title、explanation、code。explanation 至少 180 字，写成短文：相当于已会语言里的什么、写在文件哪一行、写错时编译或运行怎样、为什么需要。code 是这一块自己的可运行例子，同一篇不能重复。不要写修改原对象、返回值：无、抛异常。",
                            "items": {"type": "object"},
                        },
                        "quizzes": {
                            "type": "array",
                            "description": "4 到 12 题。至少 1 道 write，再至少 1 道 fill_code 或 debug。quiz_type 只能是 theory、write、fill_code、debug、output_predict。write 的 code_snippet 必须是这门语言里能运行的空骨架，只留入口和空的函数体，不能只写「代码骨架」。fill_code、debug 的 code_snippet 里要有真正缺的或错的代码。题干不要写答案。",
                            "items": {"type": "object"},
                        },
                    },
                    "required": ["language"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "code_camp_list_modules",
                "description": "列出代码训练营题库里的算法模块和场景分支，以及今天的题单摘要。",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "code_camp_list_problems",
                "description": "列出某个算法模块或场景分支下的题目。",
                "parameters": {
                    "type": "object",
                    "properties": {"module": {"type": "string", "description": "文件夹名，例如 10_导航"}},
                    "required": ["module"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "code_camp_read_problem",
                "description": "读取一道题的题面和学生正在写的函数。默认不带解析，避免把答案念出来。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "相对题库根目录的 py 路径"},
                        "include_analysis": {"type": "boolean"},
                    },
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "code_camp_grade",
                "description": "运行这道题文件末尾的自测，返回通过数和失败输出。",
                "parameters": {
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "code_camp_add_problem",
                "description": "在当前算法模块或场景里新加一道带自测的题。出变式时用这个，不要只在对话里贴题面。module 用当前题目所在的文件夹名。topic 沿用原考点，这样分类不会跑掉。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "module": {"type": "string", "description": "文件夹名，例如 00_普通算法 或 02_后端与接口"},
                        "title": {"type": "string"},
                        "grade": {"type": "string", "description": "简单、中等或困难"},
                        "topic": {"type": "string"},
                        "fn_name": {"type": "string"},
                        "params": {"type": "array", "items": {"type": "string"}},
                        "statement": {"type": "string"},
                        "cases": problem_item["properties"]["cases"],
                    },
                    "required": ["module", "title", "grade", "fn_name", "params", "statement", "cases"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "code_camp_create_scenario",
                "description": "新建一个应用场景分支：文件夹、模块导读、学习计划和带自测的题目。语言小方法不要写到这里。同名场景不会覆盖。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string", "description": "场景名，例如外卖配送"},
                        "overview": {"type": "string"},
                        "problems": {"type": "array", "items": problem_item},
                        "plan": {
                            "type": "array",
                            "items": {"type": "object"},
                            "description": "每步含 day、title、problem_nos、note。不传则一题一步。",
                        },
                    },
                    "required": ["title", "problems"],
                },
            },
        },
    ]


def english_word_link_tool_definitions() -> List[Dict[str, Any]]:
    from app.agent import shared_modules

    return list(shared_modules.load("word_links").TOOL_DEFINITIONS)


def news_tool_definitions() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "mcp_observatory_summary",
                "description": "读取观察库已存条目，按政治、经济金融、科技、其他（环境、冲突、战争）、小科技（订阅、开源项目、测评）总结近几天新闻。不触发刷新。",
                "parameters": {"type": "object", "properties": {}},
            },
        }
    ]


def web_search_tool_definitions() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "mcp_websearch_search",
                "description": "调用平台搜索引擎。可查语言官方教程、知识结构和百科。返回标题、链接和摘要。不要把网页原文贴进对话。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "检索词，例如 Java tutorial collections"},
                        "num_results": {"type": "integer"},
                        "language": {"type": "string", "description": "auto、en 或 zh-CN"},
                        "smart": {"type": "boolean"},
                        "restrict_domains": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_websearch_fetch",
                "description": "用平台搜索引擎抓取一页正文，用来核对刚才搜到的教程。",
                "parameters": {
                    "type": "object",
                    "properties": {"url": {"type": "string"}},
                    "required": ["url"],
                },
            },
        },
    ]


_BUILTIN_GROUPS: Dict[str, Any] = {
    "demo": demo_tool_definitions,
    "tasks": task_tool_definitions,
    "knowledge": knowledge_tool_definitions,
    "notebook": notebook_tool_definitions,
    "ppt": ppt_tool_definitions,
    "personal": personal_tool_definitions,
    "code_camp": code_camp_tool_definitions,
    "web_search": web_search_tool_definitions,
    "english": english_word_link_tool_definitions,
    "news": news_tool_definitions,
}


class ToolRegistry:
    def __init__(self, loader: Optional[AgentConfigLoader] = None) -> None:
        self._loader = loader or AgentConfigLoader()
        self._specs: Dict[str, ToolSpec] = {}
        self._load_config()

    def _load_config(self) -> None:
        raw = self._loader.load_tool_registry()
        for item in raw.get("tools") or []:
            if not isinstance(item, dict):
                continue
            tid = str(item.get("id", "") or "").strip()
            if not tid:
                continue
            self._specs[tid] = ToolSpec(
                id=tid,
                group=str(item.get("group", "") or ""),
                description=str(item.get("description", "") or ""),
                refresh_apps=[str(x) for x in (item.get("refresh_apps") or []) if str(x).strip()],
                permissions=[str(x) for x in (item.get("permissions") or []) if str(x).strip()],
                risk=str(item.get("risk", "") or ""),
                retry_policy=item.get("retry_policy") if isinstance(item.get("retry_policy"), dict) else {"max_attempts": 1},
            )

    def get(self, tool_id: str) -> Optional[ToolSpec]:
        return self._specs.get(str(tool_id or "").strip())

    def refresh_apps_for(self, tool_id: str) -> List[str]:
        spec = self.get(tool_id)
        return list(spec.refresh_apps) if spec else []

    def risk_of(self, tool_id: str) -> str:
        spec = self.get(tool_id)
        return shared_modules.load("tool_policy").risk_of(tool_id, spec.risk if spec else None)

    def chat_allowed(self, tool_id: str) -> bool:
        spec = self.get(tool_id)
        return spec is None or not spec.permissions or "chat" in spec.permissions

    def max_attempts(self, tool_id: str) -> int:
        spec = self.get(tool_id)
        if spec is None:
            return 1
        try:
            return max(1, int(spec.retry_policy.get("max_attempts", 1) or 1))
        except (TypeError, ValueError):
            return 1

    def build_tools_for_groups(self, groups: List[str], *, include_load_skill: bool = True) -> List[Dict[str, Any]]:
        gset = {str(x) for x in groups}
        out: List[Dict[str, Any]] = []
        for g in gset:
            fn = _BUILTIN_GROUPS.get(g)
            if fn:
                out.extend(t for t in fn() if self.chat_allowed(t["function"]["name"]))
        if include_load_skill:
            out.append(load_skill_tool_definition())
        return out

    @staticmethod
    def summarize_tools(tools: List[Dict[str, Any]]) -> str:
        names: List[str] = []
        for t in tools:
            fn = t.get("function") if isinstance(t, dict) else None
            if isinstance(fn, dict):
                n = str(fn.get("name", "") or "").strip()
                if n:
                    names.append(n)
        if not names:
            return "当前无可用工具。"
        return "、".join(names)


# 向后兼容
build_tools_for_groups = ToolRegistry.build_tools_for_groups
summarize_tools = ToolRegistry.summarize_tools
