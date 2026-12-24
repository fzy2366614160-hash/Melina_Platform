"""桌面本地对话里的代码训练营工具。只转发到后端，不写知识库。"""

from __future__ import annotations

import json
from typing import Any, Dict, List


def code_camp_tool_definitions() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "code_camp_list_language",
                "description": "列出已有语言和知识篇章。写课文前先看，避免同名覆盖。",
                "parameters": {
                    "type": "object",
                    "properties": {"language": {"type": "string", "description": "如 python、java。空则列出全部。"}},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "code_camp_write_chapter",
                "description": "给一门语言写一篇知识篇章，并显示在语言训练里。一次只写一篇。不要把课文写进回复。explanation 至少 180 字，各知识块 code 不能相同。至少 1 道 write，code_snippet 必须是能运行的空骨架。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "language": {"type": "string"},
                        "title": {"type": "string"},
                        "sections": {"type": "array", "items": {"type": "object"}},
                        "quizzes": {"type": "array", "items": {"type": "object"}},
                    },
                    "required": ["language", "title", "sections", "quizzes"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "code_camp_list_modules",
                "description": "列出算法模块和场景分支。",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "code_camp_list_problems",
                "description": "列出某个模块下的题目。",
                "parameters": {
                    "type": "object",
                    "properties": {"module": {"type": "string"}},
                    "required": ["module"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "code_camp_read_problem",
                "description": "读取一道题的题面和学生代码。默认不带解析。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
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
                "description": "运行这道题的自测。",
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
                "description": "在当前模块新加一道带自测的题。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "module": {"type": "string"},
                        "title": {"type": "string"},
                        "grade": {"type": "string"},
                        "topic": {"type": "string"},
                        "fn_name": {"type": "string"},
                        "params": {"type": "array", "items": {"type": "string"}},
                        "statement": {"type": "string"},
                        "cases": {"type": "array", "items": {"type": "object"}},
                    },
                    "required": ["module", "title", "grade", "fn_name", "params", "statement", "cases"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "code_camp_create_scenario",
                "description": "新建一个应用场景分支。语言课文不要写到这里。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "overview": {"type": "string"},
                        "problems": {"type": "array", "items": {"type": "object"}},
                        "plan": {"type": "array", "items": {"type": "object"}},
                    },
                    "required": ["title", "problems"],
                },
            },
        },
    ]


def execute_code_camp_tool(name: str, arguments: Dict[str, Any]) -> str:
    from app.apps.code_camp.api_client import CodeCampApiClient

    try:
        data = CodeCampApiClient().agent_tool(name, arguments if isinstance(arguments, dict) else {})
    except Exception as exc:
        return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)
    if not isinstance(data, dict):
        return json.dumps({"ok": False, "error": "训练营没有返回结果"}, ensure_ascii=False)
    return json.dumps(data, ensure_ascii=False)
