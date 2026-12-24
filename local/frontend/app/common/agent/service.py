"""Agent 服务：优先后端 API，失败时回退本地推理。"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

ProgressCallback = Callable[[Dict[str, Any]], None]
CancelCheck = Callable[[], bool]

from app.common.agent.client import AgentClient
from app.common.agent.knowledge_tools import KnowledgeMcpRuntime
from app.common.agent.tool_message_utils import normalize_tool_arguments, serialize_tool_calls_for_api
from app.common.agent.notebook_agent_hints import (
    kb_execution_hint,
    notebook_batch_execution_hint,
    notebook_scope_param_hint,
)
from app.common.agent.notebook_tool_prompt import NOTEBOOK_TOOL_RETRY_ON_ERROR
from app.common.agent.role_runtime import resolve_role_limits
from app.common.agent.notebook_tools import (
    apply_notebook_action_to_roots,
    parse_notebook_action_from_tool_result,
)
from app.common import shared_modules
from app.common.agent.personal_tools import PERSONAL_APP_IDS, PersonalMcpRuntime
from app.common.agent.task_tools import TaskMcpRuntime
from app.common.agent.tools import build_agent_tools, execute_tool_call, summarize_tools_for_prompt
from app.common.agent.web_search_tool import WebSearchMcpRuntime
from app.common.llm_client import LlmClient
from app.common.token_counter import accumulate_stats, normalize_usage

LOCAL_DELETE_POLICY_HINT = (
    "【删除规则】删除类工具只在主任这一轮明确要求删除时使用，调用时 confirm=true。"
    "工具返回 blocked 时不要换别的方式删除，向主任说明并请他确认。"
)


class AgentService:
    """桌面端 Agent 门面：``chat`` 走后端 ChatRuntime（可用时），否则本地多轮 tool loop。"""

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
        model_info: Dict[str, Any],
        role_info: Dict[str, Any],
        config: Dict[str, Any],
        stats: Dict[str, Dict[str, int]],
        project_root: str = "",
        *,
        app_id: str = "llm_chat",
        role_id: str = "",
    ) -> None:
        self.config = config
        self._project_root = project_root or ""
        self.model_info = model_info
        self.role_info = role_info
        self.stats = stats
        self.app_id = str(app_id or "llm_chat")
        self.role_id = str(role_id or role_info.get("id", "") or "")
        self._client = AgentClient()
        self.llm = LlmClient(
            api_key=model_info.get("api_key", ""),
            base_url=model_info.get("base_url", ""),
            model=model_info.get("model_name", ""),
            temperature=float(config.get("temperature", 0.7)),
        )

    def _emit_progress(
        self,
        cb: Optional[ProgressCallback],
        *,
        phase: str,
        line: str,
        trace_lines: Optional[List[str]] = None,
    ) -> None:
        if cb is None:
            return
        cb(
            {
                "phase": str(phase or ""),
                "line": str(line or ""),
                "trace_lines": list(trace_lines or []),
            }
        )

    @staticmethod
    def _cancelled_meta(mode: str = "cancelled") -> Dict[str, Any]:
        return {"cancelled": True, "mode": mode, "trace_steps": [], "execution_trace": ""}

    def _consume_remote_chat(
        self,
        history: List[Dict[str, Any]],
        user_input: str,
        *,
        progress_callback: Optional[ProgressCallback],
        cancel_check: Optional[CancelCheck],
    ):
        content = ""
        last_steps: List[str] = []
        try:
            stream = self._client.iter_chat(
                app_id=self.app_id,
                role_id=self.role_id,
                message=user_input,
                history=history,
                config=self.config,
            )
            for event in stream:
                if cancel_check and cancel_check():
                    from app.common.agent.client import AgentChatResult

                    return AgentChatResult(
                        content=content,
                        meta={"cancelled": True, "trace_steps": list(last_steps)},
                    )
                phase = str(event.get("phase") or "")
                if phase == "error":
                    raise RuntimeError(str(event.get("line") or "后端流式对话失败"))
                if phase == "done":
                    meta = event.get("meta") if isinstance(event.get("meta"), dict) else {}
                    meta["trace_steps"] = list(last_steps or meta.get("trace_steps") or [])
                    from app.common.agent.client import AgentChatResult

                    return AgentChatResult(
                        content=str(event.get("content") or content),
                        stats=event.get("stats") if isinstance(event.get("stats"), dict) else {},
                        meta=meta,
                        refresh_apps=[str(x) for x in (meta.get("refresh_apps") or []) if str(x).strip()],
                    )
                steps = event.get("trace_lines")
                if isinstance(steps, list):
                    last_steps = [str(step) for step in steps if str(step).strip()]
                if phase == "answer":
                    content = str(event.get("line") or "")
                self._emit_progress(
                    progress_callback,
                    phase=phase or "thinking",
                    line=str(event.get("line") or ""),
                    trace_lines=last_steps,
                )
            raise RuntimeError("流式对话没有返回结果")
        except RuntimeError as exc:
            if "HTTP Error 404" not in str(exc):
                raise
        result = self._client.chat(
            app_id=self.app_id,
            role_id=self.role_id,
            message=user_input,
            history=history,
            config=self.config,
        )
        return result

    def chat(
        self,
        history: List[Dict[str, Any]],
        user_input: str,
        *,
        progress_callback: Optional[ProgressCallback] = None,
        cancel_check: Optional[CancelCheck] = None,
    ) -> Tuple[str, Dict[str, Dict[str, int]], Dict[str, Any]]:
        if cancel_check and cancel_check():
            return "", self.stats, self._cancelled_meta()
        if self._client.is_enabled():
            try:
                self._emit_progress(
                    progress_callback,
                    phase="thinking",
                    line="正在通过后端 Agent 分析并调用工具…",
                )
                if cancel_check and cancel_check():
                    return "", self.stats, self._cancelled_meta("remote_chat")
                result = self._consume_remote_chat(
                    history,
                    user_input,
                    progress_callback=progress_callback,
                    cancel_check=cancel_check,
                )
                if isinstance(result.stats, dict):
                    self.stats = result.stats  # type: ignore[assignment]
                meta = dict(result.meta)
                meta.setdefault("refresh_apps", result.refresh_apps)
                meta.setdefault("mode", "remote_chat")
                trace_text = str(meta.get("execution_trace", "") or "").strip()
                trace_lines = [ln.strip() for ln in trace_text.splitlines() if ln.strip()]
                if not meta.get("trace_steps"):
                    meta["trace_steps"] = trace_lines
                self._emit_progress(
                    progress_callback,
                    phase="done",
                    line="执行完成，正在整理回复…",
                    trace_lines=list(meta.get("trace_steps") or trace_lines),
                )
                if cancel_check and cancel_check():
                    return "", self.stats, self._cancelled_meta("remote_chat")
                return result.content, self.stats, meta
            except Exception as e:
                if cancel_check and cancel_check():
                    return "", self.stats, self._cancelled_meta("local_fallback")
                self._emit_progress(
                    progress_callback,
                    phase="thinking",
                    line="后端不可用，切换本地 Agent…",
                )
                content, stats, local_meta = self._local_chat(
                    history,
                    user_input,
                    progress_callback=progress_callback,
                    cancel_check=cancel_check,
                )
                local_meta["remote_error"] = str(e)
                local_meta["mode"] = "local_fallback_after_remote_fail"
                return content, stats, local_meta
        return self._local_chat(
            history,
            user_input,
            progress_callback=progress_callback,
            cancel_check=cancel_check,
        )

    def run_scene(self, scene_id: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if self._client.is_enabled():
            r = self._client.run_scene(scene_id, params, app_id=self.app_id)
            return {
                "ok": r.ok,
                "scene_id": r.scene_id,
                "content": r.content,
                "error": r.error,
                "refresh_apps": r.refresh_apps,
                **r.extra,
            }
        raise RuntimeError("Scene 仅支持后端 Agent API，请启动 backend 并配置 LLM_BACKEND_BASE_URL")

    def _build_system_prompt(
        self, *, tools_text: str, mcp_on: bool, notebook_on: bool = False, code_camp_on: bool = False
    ) -> str:
        role_desc = self.role_info.get("description", "").strip()
        model_id = str(self.model_info.get("id", "") or "").strip()
        is_butler = model_id == "builtin_butler_model"
        base = role_desc if role_desc else "你是一个专业、可靠、结构化表达的高级 AI Agent。"
        policy = (
            "\n\n【统一执行约束】"
            "\n1) 与系统内数据相关的问题，先用工具检索再回答；禁止凭空编造。"
            "\n2) 工具返回冲突时，先说明冲突点，再给可执行的下一步。"
            "\n3) 不泄露密钥、隐私、内部实现细节。"
            "\n4) 执行型任务（创建/修改/删除）完成后仅汇报结果与关键影响，禁止大段复述你刚写入的正文内容。"
            "\n5) 回答优先精简，除非用户明确要求详细展开。"
        )
        if is_butler:
            policy += (
                "\n\n【系统管家职责】"
                "\n- 你是系统内置管家，熟悉任务管理、知识库、记录本、洞察天下、预算与对话模块。"
                "\n- 当用户目标不清晰时，先追问关键约束（时间、范围、结果格式）。"
                "\n- 优先给操作性结论（可执行步骤 + 风险/回滚建议）。"
            )
        mcp_hint = ""
        if notebook_on:
            mcp_hint = (
                "\n\n【记录本工具】已启用（mcp_notebook_*）："
                "创建/完善文件夹内文档时必须调用工具写盘，禁止只回复计划或让用户复制 Markdown。"
            )
        elif self.app_id == "english_learning":
            mcp_hint = (
                "\n\n【单词联系组】用户问几个词怎么区分、某种用法有什么区别、或问同义词时，"
                "先 english_word_groups_list，再 english_word_groups_add。"
                "已有组只补缺少的词。批改、润色、续写不要建组。"
            )
        elif code_camp_on:
            mcp_hint = (
                "\n\n【代码训练营】只能调用 code_camp_*。"
                "语言课一次 code_camp_write_chapter 只写一篇，写完再写下篇。"
                "禁止把课文、代码或工具参数写进回复。工具失败就按返回的 error 改参数重试。"
            )
        elif mcp_on:
            mcp_hint = (
                "\n\n【任务与知识库工具】已启用（工具名以 mcp_tasks_* / mcp_kb_* 开头）："
                "涉及任务、进度、日报、知识库检索与编辑时，必须调用工具后再作答。"
            )
        tools_hint = f"\n\n【当前可用工具清单】\n{tools_text}"
        return base + policy + mcp_hint + tools_hint

    def _message_dict(self, role: str, content: str) -> Dict[str, str]:
        return {"role": role, "content": content}

    def _local_chat(
        self,
        history: List[Dict[str, Any]],
        user_input: str,
        *,
        progress_callback: Optional[ProgressCallback] = None,
        cancel_check: Optional[CancelCheck] = None,
    ) -> Tuple[str, Dict[str, Dict[str, int]], Dict[str, Any]]:
        if cancel_check and cancel_check():
            return "", self.stats, self._cancelled_meta("local_fallback")
        root_ok = bool(str(self._project_root or "").strip())
        personal_on = self.app_id in PERSONAL_APP_IDS and root_ok
        code_camp_on = self.app_id == "code_camp"
        word_links_on = self.app_id == "english_learning"
        mcp_on = (bool(self.config.get("enable_mcp")) or personal_on) and root_ok and not code_camp_on
        doc_ctx = self.config.get("document_context") if isinstance(self.config.get("document_context"), dict) else {}
        enable_notebook = self.app_id in ("scratchpad", "home") and bool(
            doc_ctx.get("scope_folder_id") or doc_ctx.get("chat_key")
        )
        task_runtime = TaskMcpRuntime(self._project_root) if mcp_on and not enable_notebook else None
        knowledge_runtime = KnowledgeMcpRuntime(self._project_root) if mcp_on and not enable_notebook else None
        web_search_on = bool(self.config.get("enable_web_search", True)) and (
            code_camp_on or bool(self.config.get("enable_function_call", True))
        )
        websearch_runtime = WebSearchMcpRuntime(self.model_info) if web_search_on else None
        personal_runtime = PersonalMcpRuntime(self._project_root, task_runtime) if personal_on else None
        tools = build_agent_tools(
            enable_function_call=bool(self.config.get("enable_function_call", True)),
            enable_mcp_tasks=mcp_on and not enable_notebook,
            enable_mcp_notebook=enable_notebook,
            enable_web_search=web_search_on,
            enable_personal=personal_on,
            enable_code_camp=code_camp_on,
            enable_word_links=word_links_on,
        )
        tool_policy = shared_modules.load("tool_policy")
        tools_text = summarize_tools_for_prompt(tools)
        batch_hint = ""
        if enable_notebook:
            partition = str(doc_ctx.get("notebook_partition") or "")
            if partition == "knowledge":
                batch_hint = kb_execution_hint(user_input, doc_ctx)
            else:
                batch_hint = notebook_batch_execution_hint(user_input, partition=partition)
        limits = resolve_role_limits(self.role_info)
        cap = limits["output_token_limit"]
        max_rounds = (
            limits["max_tool_rounds"]
            if enable_notebook or personal_on or code_camp_on or word_links_on
            else min(limits["max_tool_rounds"], 2)
        )
        messages: List[Dict[str, Any]] = [
            self._message_dict(
                "system",
                self._build_system_prompt(
                    tools_text=tools_text,
                    mcp_on=mcp_on and not code_camp_on,
                    notebook_on=enable_notebook,
                    code_camp_on=code_camp_on,
                ),
            )
        ]
        if batch_hint:
            messages.append(self._message_dict("system", batch_hint))
        elif enable_notebook:
            messages.append(self._message_dict("system", notebook_scope_param_hint()))
        if personal_runtime is not None:
            for block in personal_runtime.prompt_blocks(
                str(doc_ctx.get("persona_id") or ""), str(self.role_info.get("name") or "")
            ):
                messages.append(self._message_dict("system", block))
        if any(tool_policy.risk_of(str(t.get("function", {}).get("name", ""))) == "delete" for t in tools or []):
            messages.append(self._message_dict("system", LOCAL_DELETE_POLICY_HINT))
        for m in history:
            messages.append({"role": m["role"], "content": m["content"]})
        messages.append(self._message_dict("user", user_input))
        self._emit_progress(progress_callback, phase="thinking", line="正在分析问题…")
        trace_lines: List[str] = []
        refresh_apps: List[str] = []
        document_actions: List[Dict[str, Any]] = []
        workspace_actions: List[Dict[str, Any]] = []
        usage_report = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        content = ""
        notebook_retry_used = False

        for round_i in range(max_rounds):
            if cancel_check and cancel_check():
                meta = self._cancelled_meta("local_fallback")
                meta["execution_trace"] = "\n".join(trace_lines) if trace_lines else ""
                meta["trace_steps"] = list(trace_lines)
                return content, self.stats, meta
            def _on_delta(kind: str, text: str) -> None:
                if kind == "tool":
                    line = f"调用 {text}"
                    if line not in trace_lines:
                        trace_lines.append(line)
                    self._emit_progress(
                        progress_callback,
                        phase="tool",
                        line=line,
                        trace_lines=trace_lines,
                    )
                    return
                self._emit_progress(
                    progress_callback,
                    phase="think_delta",
                    line=text,
                    trace_lines=trace_lines,
                )

            self._emit_progress(
                progress_callback,
                phase="thinking",
                line="正在思考…",
                trace_lines=trace_lines,
            )
            resp = self.llm.complete(
                messages=messages,
                tools=tools,
                max_tokens=cap,
                on_delta=_on_delta,
            )
            msg = resp.choices[0].message
            tool_calls = getattr(msg, "tool_calls", None)
            u = normalize_usage(resp.usage)
            self.stats = accumulate_stats(self.stats, u)
            for k in usage_report:
                usage_report[k] += u[k]

            if not tool_calls:
                content = str(msg.content or "")
                if cancel_check and cancel_check():
                    meta = self._cancelled_meta("local_fallback")
                    meta["execution_trace"] = "\n".join(trace_lines) if trace_lines else ""
                    meta["trace_steps"] = list(trace_lines)
                    return content, self.stats, meta
                if content.strip():
                    self._emit_progress(
                        progress_callback,
                        phase="answer",
                        line=content,
                        trace_lines=trace_lines,
                    )
                trace_lines.append(f"轮次 {round_i + 1}：模型直接回复。")
                if enable_notebook and batch_hint and not notebook_retry_used and round_i + 1 < max_rounds:
                    notebook_retry_used = True
                    messages.append({"role": "assistant", "content": content})
                    messages.append(self._message_dict("system", self.NOTEBOOK_RETRY_HINT))
                    trace_lines.append("记录本写盘任务未调用工具，触发重试提示。")
                    self._emit_progress(
                        progress_callback,
                        phase="thinking",
                        line="未检测到写盘工具调用，要求模型重试…",
                        trace_lines=trace_lines,
                    )
                    continue
                break

            trace_lines.append(f"轮次 {round_i + 1} — 模型决定调用 {len(tool_calls)} 个工具")
            self._emit_progress(
                progress_callback,
                phase="tool",
                line=f"准备调用 {len(tool_calls)} 个工具…",
                trace_lines=trace_lines,
            )
            messages.append(
                {
                    "role": "assistant",
                    "content": msg.content if msg.content is not None else None,
                    "tool_calls": serialize_tool_calls_for_api(tool_calls),
                }
            )
            notebook_tool_failed = False
            for tool in tool_calls:
                if cancel_check and cancel_check():
                    meta = self._cancelled_meta("local_fallback")
                    meta["execution_trace"] = "\n".join(trace_lines) if trace_lines else ""
                    meta["trace_steps"] = list(trace_lines)
                    return content, self.stats, meta
                name = tool.function.name
                try:
                    args = json.loads(normalize_tool_arguments(tool.function.arguments))
                except Exception:
                    args = {}
                focus = shared_modules.load("trace_focus")
                call_line = focus.tool_step_lines(name, args if isinstance(args, dict) else {}, "")[0]
                trace_lines.append(call_line)
                self._emit_progress(
                    progress_callback,
                    phase="tool",
                    line=call_line,
                    trace_lines=trace_lines,
                )
                blocked = tool_policy.guard(name, args if isinstance(args, dict) else {}, user_input)
                if blocked is not None:
                    tool_result = json.dumps(blocked, ensure_ascii=False)
                else:
                    tool_result = execute_tool_call(
                        name, args, task_runtime, knowledge_runtime, doc_ctx, websearch_runtime, personal_runtime
                    )
                if name.startswith("mcp_personal_") and blocked is None:
                    refresh_apps.append("personal")
                if name.startswith("mcp_tasks"):
                    refresh_apps.append("task_mgmt")
                if name.startswith("mcp_tasks_routine"):
                    refresh_apps.append("scratchpad")
                if name.startswith("mcp_kb"):
                    refresh_apps.append("knowledge")
                if name.startswith("mcp_notebook"):
                    refresh_apps.append("scratchpad")
                if name.startswith("english_word_groups_"):
                    refresh_apps.append("english_learning")
                if name == "code_camp_write_chapter":
                    refresh_apps.append("code_camp_language")
                elif name in ("code_camp_add_problem", "code_camp_create_scenario"):
                    refresh_apps.append("code_camp_practice")
                action = parse_notebook_action_from_tool_result(name, tool_result)
                if action:
                    if action.get("action") == "propose_edit":
                        document_actions.append(action)
                    else:
                        workspace_actions.append(action)
                        if enable_notebook:
                            wr = doc_ctx.get("workspace_roots")
                            if isinstance(wr, list):
                                apply_notebook_action_to_roots(wr, action)
                if name.startswith("mcp_notebook"):
                    try:
                        payload = json.loads(tool_result)
                        if isinstance(payload, dict) and payload.get("ok") is False:
                            notebook_tool_failed = True
                    except Exception:
                        pass
                outcome = shared_modules.load("trace_focus").tool_step_lines(
                    name, args if isinstance(args, dict) else {}, str(tool_result or "")
                )[1]
                trace_lines.append(outcome)
                self._emit_progress(
                    progress_callback,
                    phase="tool",
                    line=outcome,
                    trace_lines=trace_lines,
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool.id,
                        "name": name,
                        "content": tool_result,
                    }
                )
            if round_i + 1 < max_rounds:
                if enable_notebook and notebook_tool_failed:
                    messages.append(self._message_dict("system", NOTEBOOK_TOOL_RETRY_ON_ERROR))
                messages.append(self._message_dict("system", self.REFLECTION_HINT))
            self._emit_progress(
                progress_callback,
                phase="thinking",
                line="工具执行完毕，继续推理…",
                trace_lines=trace_lines,
            )

        if not content.strip():
            self._emit_progress(
                progress_callback,
                phase="thinking",
                line="正在生成最终回复…",
                trace_lines=trace_lines,
            )
            streamed_final: List[str] = []
            for piece in self.llm.chat_stream(messages=messages, tools=None, max_tokens=cap):
                if cancel_check and cancel_check():
                    meta = self._cancelled_meta("local_fallback")
                    meta["execution_trace"] = "\n".join(trace_lines) if trace_lines else ""
                    meta["trace_steps"] = list(trace_lines)
                    return "".join(streamed_final), self.stats, meta
                streamed_final.append(piece)
                self._emit_progress(
                    progress_callback,
                    phase="token",
                    line=piece,
                    trace_lines=trace_lines,
                )
            content = "".join(streamed_final)
            trace_lines.append("收尾轮：生成最终回复。")
        self._emit_progress(
            progress_callback,
            phase="done",
            line="执行完成",
            trace_lines=trace_lines,
        )
        meta = {
            "model": self.model_info.get("model_name"),
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "usage": usage_report,
            "execution_trace": "\n".join(trace_lines) if trace_lines else "",
            "trace_steps": list(trace_lines),
            "refresh_apps": sorted(set(refresh_apps)),
            "document_actions": document_actions,
            "workspace_actions": workspace_actions,
            "mode": "local_fallback",
        }
        return content, self.stats, meta
