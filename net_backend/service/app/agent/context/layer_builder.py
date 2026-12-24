"""六层 Agent Context 标准化（Layer 0–5）。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.agent.config.config_loader import AgentConfigLoader, SkillDef


class LayerBuilder:
    """统一 Chat / Scene 的 Layer 组装，禁止业务层手工拼 system message。"""

    def __init__(self, loader: Optional[AgentConfigLoader] = None) -> None:
        self._loader = loader or AgentConfigLoader()

    @staticmethod
    def document_context_block(document_context: Optional[Dict[str, Any]]) -> str:
        """桌面端打开的文档/文件夹摘要，供远端 Agent 与工具上下文对齐。"""
        ctx = document_context if isinstance(document_context, dict) else {}
        parts: List[str] = []
        scope_id = str(ctx.get("scope_folder_id") or "").strip()
        scope_title = str(ctx.get("scope_folder_title") or "").strip()
        scope_tree = str(ctx.get("scope_tree_json") or "").strip()
        partition = str(ctx.get("notebook_partition") or "").strip()
        if scope_id:
            zone = {
                "knowledge": "知识库",
                "wengao": "文稿",
                "memo": "备忘录",
                "english": "英语文档",
            }.get(partition, "")
            block = (
                f"【当前作用域文件夹】\n"
                f"- 标识: folder:{scope_id}\n"
                f"- 标题: {scope_title or '未命名'}\n"
            )
            if zone:
                block += f"- 分区: {zone}\n"
            if scope_tree:
                block += f"- 目录摘要:\n{scope_tree[:3000]}\n"
            parts.append(block)
        chat_key = str(ctx.get("chat_key") or "").strip()
        title = str(ctx.get("title") or "").strip()
        plain = str(ctx.get("plain_text") or "").strip()
        if chat_key.startswith("nb:") or chat_key.startswith("scratch:"):
            parts.append(
                f"【当前打开的文稿】\n"
                f"- 标识: {chat_key}\n"
                f"- 标题: {title or '未命名'}\n"
                f"- 正文摘录:\n{plain[:8000] or '(空)'}"
            )
        if chat_key.startswith("cc:"):
            track = str(ctx.get("track") or "").strip()
            track_label = {"language": "语言训练", "practice": "算法与场景"}.get(track, track or "代码训练营")
            parts.append(
                f"【代码训练营当前上下文】\n"
                f"- 轨道: {track_label}\n"
                f"- 范围: {scope_title or '未选择'}\n"
                f"- 标题: {title or '未打开'}\n"
                f"- 内容:\n{plain[:6000] or '(空)'}"
            )
        return "\n".join(p for p in parts if p.strip())

    def build(
        self,
        *,
        system_role: Dict[str, Any],
        app_id: str,
        tools_summary: str = "",
        mcp_on: bool = False,
        user_prefs: Optional[Dict[str, Any]] = None,
        episodic: Optional[List[str]] = None,
        turn_specific: Optional[List[str]] = None,
        skill_catalog: Optional[List[SkillDef]] = None,
        loaded_skills: Optional[List[SkillDef]] = None,
        model_id: str = "",
        scene_hint: str = "",
    ) -> str:
        layers: List[str] = []

        policy = self._loader.platform_policy()
        if policy:
            layers.append(f"【Layer 0 · Platform Policy】\n{policy}")

        identity = str(system_role.get("prompt_template", "") or "").strip()
        if identity:
            layers.append(f"【Layer 1 · Agent Identity】\n{identity}")
        if model_id == "builtin_butler_model":
            layers.append(
                "【Layer 1 · 系统管家】\n"
                "你是系统内置管家，熟悉任务管理、知识库、记录本、洞察天下、预算与对话模块。\n"
                "当用户目标不清晰时，先追问关键约束（时间、范围、结果格式）。\n"
                "优先给操作性结论（可执行步骤 + 风险/回滚建议）。"
            )

        cap_parts: List[str] = []
        tp = str(system_role.get("tool_prompt", "") or "").strip()
        if tp:
            cap_parts.append(tp)
        if app_id == "code_camp":
            cap_parts.append(
                "写一门语言的第一篇前，先调用平台搜索引擎 mcp_websearch_search 查官方教程和知识结构，需要再 mcp_websearch_fetch 读一页，然后决定知识块。不要把网页原文贴进对话。"
                "语言课文必须调用 code_camp_write_chapter 写入，禁止在对话里写大纲、课文、示例或练习。"
                "一次只写一篇。每个知识块的 explanation 要写成短文：会别的语言的人它相当于什么、写在文件哪一行、写错时怎样、为什么需要。"
                "每个知识块的 code 必须不同，并且用学生要学的那门语言自己的词和标准库。"
                "write 的 code_snippet 必须是这门语言里能运行的空骨架，不能只写「代码骨架」。"
                "工具没成功就按报错改参数再调，不要改成口头讲课。"
            )
        mcp_doc = str(system_role.get("mcp_doc", "") or "").strip()
        if mcp_doc:
            cap_parts.append(f"MCP 文档：\n{mcp_doc}")
        if mcp_on:
            if app_id == "scratchpad":
                cap_parts.append(
                    "已启用记录本工具（mcp_notebook_*）。"
                    "创建/完善文件夹内文档时必须调用工具写盘，禁止只回复计划或粘贴 Markdown。"
                )
            elif app_id == "english_learning":
                cap_parts.append(
                    "已启用单词联系组工具 english_word_groups_*。"
                    "用户问几个词怎么区分、某个用法有什么区别、或问同义词时，先查组，只把缺少的词补进已有组，再回答。"
                    "批改、润色、续写不要建组。"
                )
            else:
                cap_parts.append(
                    "已启用任务/知识库工具（mcp_tasks_* / mcp_kb_*）。"
                    "涉及任务、进度、日报、知识库检索与编辑时，必须先调用工具取得 JSON 后再作答。"
                )
        if tools_summary.strip():
            cap_parts.append(f"当前可用工具：{tools_summary}")
        if skill_catalog:
            lines = [f"- {s.id}: {s.description or s.name}" for s in skill_catalog[:24]]
            cap_parts.append("可加载 Skill（需要时调用 load_skill）：\n" + "\n".join(lines))
        if cap_parts:
            layers.append("【Layer 2 · Capability Hints】\n" + "\n\n".join(cap_parts))

        prefs = user_prefs or {}
        pref_lines: List[str] = []
        if prefs.get("output_token_limit"):
            pref_lines.append(f"输出 token 软上限：{prefs['output_token_limit']}")
        if prefs.get("temperature") is not None:
            pref_lines.append(f"temperature：{prefs['temperature']}")
        if prefs.get("style_hint"):
            pref_lines.append(str(prefs["style_hint"]))
        if pref_lines:
            layers.append("【Layer 3 · Session / User Prefs】\n" + "\n".join(pref_lines))

        epi_parts = list(episodic or [])
        for sk in loaded_skills or []:
            epi_parts.append(f"=== Skill: {sk.name} ({sk.id}) ===\n{sk.body}")
        if epi_parts:
            layers.append("【Layer 4 · Episodic Injection】\n" + "\n\n".join(epi_parts))

        turn_parts = list(turn_specific or [])
        if scene_hint.strip():
            turn_parts.append(scene_hint.strip())
        cond = system_role.get("conditional_prompts")
        if isinstance(cond, list):
            for item in cond:
                if not isinstance(item, dict):
                    continue
                c = str(item.get("condition", "") or "").strip()
                p = str(item.get("prompt", "") or "").strip()
                if c and p:
                    turn_parts.append(f"[条件 {c}]\n{p}")
        if turn_parts:
            layers.append("【Layer 5 · Turn-specific】\n" + "\n\n".join(turn_parts))

        return "\n\n".join(x for x in layers if x.strip())
