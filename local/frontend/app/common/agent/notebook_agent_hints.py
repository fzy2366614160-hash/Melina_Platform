"""记录本 Agent 执行提示（不含运行时参数覆盖）。"""

from __future__ import annotations

from typing import Any, Dict, Optional

from app.common.agent.notebook_tool_prompt import NOTEBOOK_TOOL_PARAM_RULES

_KB_FULL_SET_KEYS = ("完整体系", "全套", "成套", "整体介绍", "完整知识", "梳理", "从零", "体系化")
_KB_SINGLE_DOC_KEYS = ("生成一篇", "写一份", "单独生成", "单篇", "一个文档", "一篇文档")
_KB_COMPLEMENT_KEYS = ("补全", "完善", "补齐", "补充缺失", "缺失内容", "不完整")
_KB_REFINE_KEYS = ("细化", "不清楚", "不明确", "更易懂", "重新优化", "讲得不清楚", "例子不具体")
_KB_CONCEPT_KEYS = ("详细讲解", "解释", "是什么", "术语", "精讲", "说说", "什么意思")
_KB_WRITE_KEYS = ("创建", "完善", "生成", "写", "建库", "分标题", "多篇", "文件夹", "讲解", "介绍")


def _detect_kb_scenario(user_input: str) -> str:
    text = str(user_input or "")
    if not text.strip():
        return "unknown"
    if any(k in text for k in _KB_SINGLE_DOC_KEYS):
        return "single_doc"
    if any(k in text for k in _KB_COMPLEMENT_KEYS):
        return "complement"
    if any(k in text for k in _KB_REFINE_KEYS):
        return "refine"
    if any(k in text for k in _KB_CONCEPT_KEYS):
        return "concept_qa"
    if any(k in text for k in _KB_FULL_SET_KEYS):
        return "full_set"
    if any(k in text for k in _KB_WRITE_KEYS):
        return "full_set"
    return "unknown"


def is_knowledge_partition(document_context: Optional[Dict[str, Any]]) -> bool:
    ctx = document_context if isinstance(document_context, dict) else {}
    return str(ctx.get("notebook_partition") or "") == "knowledge"


def kb_execution_hint(user_input: str, document_context: Optional[Dict[str, Any]] = None) -> str:
    text = str(user_input or "")
    if not text.strip():
        return ""
    if not any(k in text for k in _KB_WRITE_KEYS + _KB_COMPLEMENT_KEYS + _KB_REFINE_KEYS + _KB_CONCEPT_KEYS):
        return ""
    scenario = _detect_kb_scenario(text)
    ctx = document_context if isinstance(document_context, dict) else {}
    scope_tree = str(ctx.get("scope_tree_json") or "").strip()
    tree_hint = f"\n- 当前目录摘要：\n{scope_tree[:1500]}\n" if scope_tree else ""

    scenario_lines = {
        "full_set": (
            "【场景① 成套出书】自主规划分层文档，自适应篇数；每篇 1500–3000 字；禁止口头简答。"
        ),
        "single_doc": (
            "【场景② 单篇生成】仅生成 1 篇，匹配模版，禁止主动增篇。"
        ),
        "complement": (
            "【场景③ 存量补全】先 read 全文，仅补缺失，不全盘重写。"
        ),
        "refine": (
            "【场景④ 局部细化】定位问题段落局部优化，保留正确内容。"
        ),
        "concept_qa": (
            "【场景⑤ 单点精讲】聚焦单概念深度讲解，不冗余扩展。"
        ),
        "unknown": (
            "【知识库模式】灵活适配成套/单篇/补全/细化/精讲，遵循 kb_structured_writing Skill。"
        ),
    }

    return (
        "【本轮执行模式 · 知识库结构化创作】\n"
        f"{scenario_lines.get(scenario, scenario_lines['unknown'])}\n"
        "硬性要求：\n"
        "1) 必须先 mcp_notebook_list；存量必须 read 全文；\n"
        "2) 正文通过 create_document / write_document 写盘；\n"
        "3) 单篇 1500–3000 字；最小改动原则；\n"
        "4) 工具 ok:false 时修正重试；\n"
        "5) 完成后列出新建/更新文档标题。\n"
        f"{tree_hint}\n"
        + NOTEBOOK_TOOL_PARAM_RULES
    )


def notebook_batch_execution_hint(user_input: str, *, partition: str = "") -> str:
    if partition == "knowledge":
        return ""
    text = str(user_input or "")
    if not text.strip():
        return ""
    keys = ("创建", "完善", "多个", "建库", "分标题", "多篇", "文件夹")
    if not any(k in text for k in keys):
        return ""
    return (
        "【本轮执行模式 · 记录本写盘】\n"
        "用户要求创建或完善记录本内的文档结构。\n"
        "硬性要求：\n"
        "1) 必须先调用 mcp_notebook_list 了解当前作用域目录；\n"
        "2) 再用 mcp_notebook_create_document(title, content) 写入真实文件（可连续多篇）；\n"
        "3) 禁止只输出计划、提纲或「请复制粘贴」的 Markdown；\n"
        "4) 工具 ok:false 时按 error 修正参数重试，禁止宣称工具不可用；\n"
        "5) 全部写盘完成后再用简短列表汇报已创建的文件标题。\n\n"
        + NOTEBOOK_TOOL_PARAM_RULES
    )


def notebook_scope_param_hint() -> str:
    return NOTEBOOK_TOOL_PARAM_RULES
