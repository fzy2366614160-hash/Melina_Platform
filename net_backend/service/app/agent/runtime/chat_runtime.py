"""Chat Agent Loop Runtime：多轮 FC + Skill + Reflection。"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from app.agent import shared_modules
from app.agent.tool_message_utils import normalize_tool_arguments, serialize_tool_calls_for_api
from app.agent.notebook_agent_hints import (
    kb_execution_hint,
    notebook_batch_execution_hint,
    notebook_scope_param_hint,
)
from app.agent.notebook_tool_prompt import NOTEBOOK_TOOL_RETRY_ON_ERROR
from app.agent.role_runtime import resolve_role_limits, resolve_role_skill_ids
from app.agent.config.config_loader import AgentConfigLoader
from app.agent.context.layer_builder import LayerBuilder
from app.agent.context.memory_manager import MemoryManager
from app.agent.context.token_manager import TokenManager
from app.agent.models.llm_gateway import LlmGateway
from app.agent.skills.skill_registry import SkillRegistry
from app.agent.tools.notebook_ops import parse_notebook_action
from app.agent.tools.tool_executor import ToolExecutor
from app.agent.tools.tool_registry import ToolRegistry


DELETE_POLICY_HINT = (
    "【删除规则】删除类工具只在主任这一轮明确要求删除时使用，调用时 confirm=true。"
    "工具返回 blocked 时不要换别的方式删除，向主任说明并请他确认。"
)


class ChatRuntime:
    REFLECTION_HINT = (
        "【回头检测】请根据已执行的工具结果判断：若尚未完整回答用户问题，继续调用必要工具；"
        "若数据已足够，给出最终精简答复，勿重复调用相同工具。"
    )
    NOTEBOOK_RETRY_HINT = (
        "你尚未调用任何 mcp_notebook_* 工具，或上一步工具返回 ok:false。"
        "请立即按参数规范重试：list → create_document(title+content，勿用 name)；"
        "不要重复输出计划或粘贴 Markdown。"
    )

    def __init__(
        self,
        *,
        llm_repo,
        tasks_repo,
        knowledge_repo,
        loader: Optional[AgentConfigLoader] = None,
        notebook_repo=None,
        personal_repo=None,
    ) -> None:
        self._llm_repo = llm_repo
        self._tasks_repo = tasks_repo
        self._personal_repo = personal_repo
        self._knowledge_repo = knowledge_repo
        self._notebook_repo = notebook_repo
        self._loader = loader or AgentConfigLoader()
        self._layers = LayerBuilder(self._loader)
        self._skills = SkillRegistry(self._loader)
        self._memory = MemoryManager()
        self._tokens = TokenManager()
        self._tool_registry = ToolRegistry(self._loader)

    def _load_personal(self) -> Optional[Dict[str, Any]]:
        if self._personal_repo is None:
            return None
        try:
            return shared_modules.load("personal_store").normalize(self._personal_repo.load())
        except Exception:
            return None

    def _resolve_system_role(self, app_id: str, role_id: str) -> Dict[str, Any]:
        data = self._llm_repo.load()
        roles = data.get("system_roles") if isinstance(data, dict) else []
        if not isinstance(roles, list):
            roles = []
        rid = str(role_id or "").strip()
        for r in roles:
            if isinstance(r, dict) and str(r.get("id", "")) == rid:
                return dict(r)
        app_cfg = self._loader.app_layer(app_id)
        default_rid = str(app_cfg.get("system_role_id", "") or "")
        for r in roles:
            if isinstance(r, dict) and str(r.get("id", "")) == default_rid:
                return dict(r)
        return {
            "id": rid or default_rid,
            "prompt_template": "你是专业、可靠、结构化表达的高级 AI Agent。",
            "tool_prompt": "",
            "mcp_doc": "",
            "conditional_prompts": [],
        }

    def _resolve_model(self, config: Dict[str, Any], system_role: Dict[str, Any]) -> Dict[str, Any]:
        from app.agent.model_resolve import resolve_model_for_role

        data = self._llm_repo.load()
        models = data.get("models") if isinstance(data, dict) else []
        if not isinstance(models, list):
            models = []
        cfg = config if isinstance(config, dict) else {}
        role = system_role if isinstance(system_role, dict) else {}
        found = resolve_model_for_role(role, models, cfg, require_api_key=True)
        return found or {}

    def _take_round(
        self,
        llm: Any,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]],
        cap: int,
        trace: List[str],
        on_event: Optional[Callable[[Dict[str, Any]], None]],
        *,
        answer: bool = False,
    ) -> Tuple[str, Any, Dict[str, int]]:
        if on_event is None or not hasattr(llm, "complete"):
            resp = llm.chat(messages=messages, tools=tools, max_tokens=cap)
            msg = resp.choices[0].message
            return str(msg.content or ""), getattr(msg, "tool_calls", None), self._tokens.normalize_usage(resp.usage)

        def on_delta(kind: str, text: str) -> None:
            if not text:
                return
            if kind == "tool":
                line = f"调用 {text}"
                if line not in trace:
                    trace.append(line)
                on_event({"phase": "tool", "line": line, "trace_lines": list(trace)})
                return
            on_event(
                {
                    "phase": "token" if answer else "think_delta",
                    "line": text,
                    "trace_lines": list(trace),
                }
            )

        if not answer:
            on_event({"phase": "thinking", "line": "正在思考…", "trace_lines": list(trace)})
        result = llm.complete(messages=messages, tools=tools, max_tokens=cap, on_delta=on_delta)
        return str(result.content or ""), result.tool_calls, self._tokens.normalize_usage(result.usage)

    def chat(
        self,
        *,
        app_id: str,
        role_id: str,
        message: str,
        history: Optional[List[Dict[str, Any]]] = None,
        triggers: Optional[List[str]] = None,
        skill_ids: Optional[List[str]] = None,
        config: Optional[Dict[str, Any]] = None,
        stats: Optional[Dict[str, Any]] = None,
        on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Tuple[str, Dict[str, Any], Dict[str, Any]]:
        app_cfg = self._loader.app_layer(app_id)
        cfg = dict(config or {})
        doc_ctx = cfg.get("document_context") if isinstance(cfg.get("document_context"), dict) else {}
        personal_data = self._load_personal() if app_cfg.get("inject_personal") else None
        persona = None
        if personal_data is not None and app_id == "digital_human":
            store = shared_modules.load("personal_store")
            persona = store.find_persona(personal_data, str(doc_ctx.get("persona_id") or "")) or store.active_persona(
                personal_data
            )
            if persona and not str(role_id or "").strip():
                role_id = str(persona.get("role_id") or "")
        system_role = self._resolve_system_role(app_id, role_id)
        if app_id == "scratchpad" and doc_ctx:
            partition = str(doc_ctx.get("notebook_partition") or "").strip()
            expected_rid = "sys_notebook_kb_master" if partition == "knowledge" else "sys_notebook_master"
            if str(system_role.get("id", "")) != expected_rid:
                system_role = self._resolve_system_role(app_id, expected_rid)
        llm_data = self._llm_repo.load()
        if not cfg and isinstance(llm_data, dict):
            cfg = dict(llm_data.get("config") or {})
        model = self._resolve_model(cfg, system_role)
        api_key = str(model.get("api_key", "") or "").strip()
        if not api_key:
            raise RuntimeError("未配置可用模型 API Key")

        tool_groups = list(app_cfg.get("tool_groups") or [])
        enable_fc = bool(cfg.get("enable_function_call", True))
        enable_mcp = bool(cfg.get("enable_mcp", False))
        if (
            enable_mcp
            and str(app_id) != "code_camp"
            and "tasks" not in tool_groups
            and "knowledge" not in tool_groups
            and "notebook" not in tool_groups
        ):
            tool_groups = list(tool_groups) + ["tasks", "knowledge"]

        tools = (
            self._tool_registry.build_tools_for_groups(tool_groups, include_load_skill=bool(app_cfg.get("enable_skills", True)))
            if enable_fc
            else []
        )
        allowed_ids = {
            str(x).strip()
            for x in (system_role.get("tool_ids") or [])
            if str(x).strip()
        }
        if allowed_ids and tools and not app_cfg.get("ignore_role_tool_filter"):
            filtered = []
            for t in tools:
                fn = t.get("function") if isinstance(t, dict) else None
                name = str(fn.get("name", "") or "").strip() if isinstance(fn, dict) else ""
                if name == "load_skill" or name in allowed_ids:
                    filtered.append(t)
            tools = filtered
        tools_payload = tools if tools else None
        tools_summary = self._tool_registry.summarize_tools(tools)

        loaded_skill_ids: Set[str] = set(resolve_role_skill_ids(system_role, skill_ids))
        if tools and app_cfg.get("enable_skills", True):
            tool_names = {str(t.get("function", {}).get("name", "")) for t in tools if isinstance(t, dict)}
            loaded_skill_ids.update(self._skills.match_triggers(app_id, message, tool_names))

        turn_specific: List[str] = []
        for tr in triggers or []:
            key = str(tr or "").strip()
            if not key:
                continue
            for item in system_role.get("conditional_prompts") or []:
                if isinstance(item, dict) and str(item.get("condition", "")).strip() == key:
                    p = str(item.get("prompt", "") or "").strip()
                    if p:
                        turn_specific.append(p)

        limits = resolve_role_limits(system_role)
        cap = self._tokens.clamp_output_limit(limits["output_token_limit"])
        max_rounds = limits["max_tool_rounds"]
        memory_turns = limits["memory_turns"]

        llm = LlmGateway(
            api_key=api_key,
            base_url=str(model.get("base_url", "") or "https://dashscope.aliyuncs.com/compatible-mode/v1"),
            model=str(model.get("model_name", "") or "qwen-plus"),
            temperature=float(cfg.get("temperature", 0.7)),
        )

        skill_catalog = self._skills.list_for_app(app_id) if app_cfg.get("enable_skills", True) else []
        executor = ToolExecutor(
            self._tasks_repo,
            self._knowledge_repo,
            loaded_skills=loaded_skill_ids,
            skill_loader=self._skills,
            registry=self._tool_registry,
            document_context=doc_ctx,
            notebook_repo=self._notebook_repo,
            personal_repo=self._personal_repo,
            user_message=str(message or ""),
        )
        refresh_apps: Set[str] = set()
        document_actions: List[Dict[str, Any]] = []
        workspace_actions: List[Dict[str, Any]] = []
        trace: List[str] = []
        usage_total = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

        episodic = self._memory.episodic_injection(app_id=app_id, role_id=role_id, user_input=message)
        partition = str(doc_ctx.get("notebook_partition") or "") if isinstance(doc_ctx, dict) else ""
        if app_id == "scratchpad":
            turn_specific = list(turn_specific) + [notebook_scope_param_hint()]
            if partition == "knowledge":
                kb_hint = kb_execution_hint(message, doc_ctx)
                if kb_hint:
                    turn_specific = list(turn_specific) + [kb_hint]
                nb_hint = kb_hint
            else:
                nb_hint = notebook_batch_execution_hint(message, partition=partition)
                if nb_hint:
                    turn_specific = list(turn_specific) + [nb_hint]
        else:
            nb_hint = ""
        doc_block = self._layers.document_context_block(doc_ctx)
        if doc_block:
            turn_specific = list(turn_specific) + [doc_block]
        if personal_data is not None:
            store = shared_modules.load("personal_store")
            persona_text = store.persona_block(persona, str(system_role.get("name") or ""))
            if persona_text:
                turn_specific = list(turn_specific) + [persona_text]
            brief = store.brief(personal_data)
            if brief:
                turn_specific = list(turn_specific) + [brief]
        if any(
            self._tool_registry.risk_of(str(t.get("function", {}).get("name", ""))) == "delete"
            for t in tools
            if isinstance(t, dict)
        ):
            turn_specific = list(turn_specific) + [DELETE_POLICY_HINT]
        system_prompt = self._layers.build(
            system_role=system_role,
            app_id=app_id,
            tools_summary=tools_summary,
            mcp_on=bool(tools_payload),
            user_prefs={
                "output_token_limit": cap,
                "temperature": cfg.get("temperature"),
            },
            turn_specific=turn_specific,
            episodic=episodic,
            skill_catalog=skill_catalog,
            loaded_skills=[s for sid in loaded_skill_ids if (s := self._skills.get(sid))],
            model_id=str(model.get("id", "") or ""),
        )

        hist = self._memory.trim_history(list(history or []), memory_turns=memory_turns)
        messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for m in hist:
            messages.append({"role": m["role"], "content": str(m.get("content", "") or "")})
        messages.append({"role": "user", "content": str(message or "")})

        content = ""
        notebook_retry_used = False
        for round_i in range(max_rounds):
            if self._tokens.should_stop(usage_total, cap * max_rounds * 4):
                trace.append("token budget 接近上限，提前收尾。")
                break
            text, tool_calls, u = self._take_round(
                llm, messages, tools_payload, cap, trace, on_event
            )
            for k in usage_total:
                usage_total[k] += u[k]
            if not tool_calls:
                content = text
                trace.append(f"轮次 {round_i + 1}：模型直接回复。")
                if on_event is not None and content:
                    on_event({"phase": "answer", "line": content, "trace_lines": list(trace)})
                if app_id == "scratchpad" and nb_hint and not notebook_retry_used and round_i + 1 < max_rounds:
                    notebook_retry_used = True
                    messages.append({"role": "assistant", "content": content})
                    messages.append({"role": "system", "content": self.NOTEBOOK_RETRY_HINT})
                    trace.append("记录本写盘任务未调用工具，触发重试提示。")
                    continue
                break

            trace.append(f"轮次 {round_i + 1}：调用 {len(tool_calls)} 个工具。")
            if text.strip():
                note = "思考：" + " ".join(text.split())[:80]
                if note not in trace:
                    trace.append(note)
            messages.append(
                {
                    "role": "assistant",
                    "content": text or None,
                    "tool_calls": serialize_tool_calls_for_api(tool_calls),
                }
            )
            notebook_tool_failed = False
            for tool in tool_calls:
                tname = tool.function.name
                try:
                    args = json.loads(normalize_tool_arguments(tool.function.arguments))
                except Exception:
                    args = {}
                if on_event is not None:
                    on_event(
                        {
                            "phase": "tool",
                            "line": f"正在执行 {tname}",
                            "trace_lines": list(trace),
                        }
                    )
                result, r_apps = executor.execute(tname, args if isinstance(args, dict) else {})
                refresh_apps.update(r_apps)
                if tname.startswith("mcp_notebook"):
                    refresh_apps.add("scratchpad")
                act = parse_notebook_action(result)
                if act:
                    if act.get("action") == "propose_edit":
                        document_actions.append(act)
                    else:
                        workspace_actions.append(act)
                if tname == "load_skill":
                    sid = str(args.get("skill_id", "") or "").strip()
                    if self._skills.get(sid):
                        loaded_skill_ids.add(sid)
                try:
                    rp = json.loads(result)
                    if isinstance(rp, dict) and rp.get("ok") is False:
                        notebook_tool_failed = True
                except Exception:
                    pass
                step_lines = shared_modules.load("trace_focus").tool_step_lines(
                    tname, args if isinstance(args, dict) else {}, str(result or "")
                )
                trace.extend(line for line in step_lines if line not in trace)
                if on_event is not None:
                    on_event({"phase": "tool", "line": trace[-1] if trace else tname, "trace_lines": list(trace)})
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool.id,
                        "name": tname,
                        "content": result,
                    }
                )
            if round_i + 1 < max_rounds:
                if app_id == "scratchpad" and notebook_tool_failed:
                    messages.append({"role": "system", "content": NOTEBOOK_TOOL_RETRY_ON_ERROR})
                messages.append({"role": "system", "content": self.REFLECTION_HINT})

        if not content and messages:
            text, _ignored, u = self._take_round(
                llm, messages, None, cap, trace, on_event, answer=True
            )
            for k in usage_total:
                usage_total[k] += u[k]
            content = text
            trace.append("收尾轮：生成最终回复。")

        executor.flush_notebook()

        st = self._tokens.accumulate_stats(dict(stats or {}), usage_total)
        meta = {
            "model": model.get("model_name"),
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "usage": usage_total,
            "execution_trace": "\n".join(trace),
            "refresh_apps": sorted(refresh_apps),
            "loaded_skills": sorted(loaded_skill_ids),
            "document_actions": document_actions,
            "workspace_actions": workspace_actions,
            "available_tools": [
                str(t.get("function", {}).get("name", ""))
                for t in (tools_payload or [])
                if isinstance(t, dict) and isinstance(t.get("function"), dict)
            ],
            "mode": "chat_runtime",
        }
        return content, st, meta
