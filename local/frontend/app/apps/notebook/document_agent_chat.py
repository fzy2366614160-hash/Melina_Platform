"""文档写作 Agent 对话面板：按文稿 chat_key 隔离会话。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set

from PySide2.QtCore import QThread, Qt, QUrl, Signal
from PySide2.QtGui import QColor, QPalette
from PySide2.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from html import escape

from app.common.markdown_html import markdown_to_chat_html

from app.apps.notebook.agent_trace_html import (
    format_live_trace_html,
    format_trace_block_html,
    trace_steps_from_message,
)
from app.common.agent.conversation_store import (
    append_message,
    build_memory_for_llm,
    delete_message_at,
    get_active_messages,
    get_bucket,
    set_bucket,
    toggle_message_exclude_from_memory,
)
from app.common.agent.role_runtime import resolve_role_limits
from app.common.agent.service import AgentService
from app.common.storage import JsonStorage
from app.common.typography import FONT_BODY, FONT_SM, FONT_XS, label_css
from app.common.widgets.agent_conversation_ui import AgentConversationToolbar, attach_message_context_menu

# 与小窗/文稿区一致的深色聊天样式
_CHAT_BG = "#1E2633"
_CHAT_TEXT = "#E2E8F0"
_CHAT_MUTED = "#94A3B8"
_CHAT_USER_LABEL = "#93c5fd"
_CHAT_ASSIST_LABEL = "#86efac"
_CHAT_BORDER = "#2A3446"
_CHAT_BTN_BG = "#3B82F6"


class _DocumentAgentChatThread(QThread):
    success = Signal(str, object, object)
    error = Signal(str)
    progress = Signal(object)

    def __init__(
        self,
        *,
        model_cfg: Dict[str, str],
        role_cfg: Dict[str, Any],
        memory: List[Dict[str, str]],
        user_text: str,
        project_root: str,
        stats: Dict[str, Any],
        app_id: str,
        document_context: Dict[str, str],
    ) -> None:
        super().__init__()
        self._model_cfg = model_cfg
        self._role_cfg = dict(role_cfg or {})
        self._memory = list(memory)
        self._user_text = user_text
        self._project_root = project_root
        self._stats = dict(stats or {})
        self._app_id = app_id
        self._document_context = dict(document_context or {})

    def run(self) -> None:
        try:
            conditional = self._role_cfg.get("conditional_prompts", [])
            condition_lines: List[str] = []
            if isinstance(conditional, list):
                for x in conditional:
                    if not isinstance(x, dict):
                        continue
                    c = str(x.get("condition", "")).strip()
                    p = str(x.get("prompt", "")).strip()
                    if c and p:
                        condition_lines.append(f"[条件] {c}\n[附加提示词] {p}")
            title = str(self._document_context.get("title") or "").strip()
            plain = str(self._document_context.get("plain_text") or "").strip()
            chat_key = str(self._document_context.get("chat_key") or "").strip()
            scope_id = str(self._document_context.get("scope_folder_id") or "").strip()
            scope_title = str(self._document_context.get("scope_folder_title") or "").strip()
            scope_tree = str(self._document_context.get("scope_tree_json") or "").strip()
            ctx_block = ""
            if scope_id:
                ctx_block = (
                    f"\n\n【当前作用域文件夹】\n"
                    f"- 标识: folder:{scope_id}\n"
                    f"- 标题: {scope_title or '未命名'}\n"
                )
                if scope_tree:
                    ctx_block += f"- 目录摘要:\n{scope_tree[:3000]}\n"
            if chat_key.startswith("routine:"):
                ctx_block += f"\n【作息页】\n{plain or '用户在安排一天的作息。'}\n"
            elif chat_key.startswith("nb:") or chat_key.startswith("scratch:"):
                ctx_block += (
                    f"\n【当前打开的文稿】\n"
                    f"- 标识: {chat_key}\n"
                    f"- 标题: {title or '未命名'}\n"
                    f"- 正文摘录:\n{plain or '(空)'}"
                )
            role_info = {
                "id": str(self._role_cfg.get("id", "") or "system_role"),
                "name": str(self._role_cfg.get("name", "") or "系统角色"),
                "description": (
                    f"{str(self._role_cfg.get('prompt_template', '') or '')}\n\n"
                    f"{str(self._role_cfg.get('tool_prompt', '') or '')}\n\n"
                    f"MCP 文档：{str(self._role_cfg.get('mcp_doc', '') or '未配置')}\n"
                    + ("\n\n条件提示词：\n" + "\n\n".join(condition_lines) if condition_lines else "")
                    + ctx_block
                ),
            }
            config = {
                "temperature": float(self._model_cfg.get("temperature", 0.7) or 0.7),
                "enable_function_call": True,
                "enable_mcp": True,
                "llm_output_token_limit": resolve_role_limits(self._role_cfg)["output_token_limit"],
                "document_context": self._document_context,
            }
            model_info = {
                "id": str(self._model_cfg.get("id", "") or ""),
                "display_name": str(self._model_cfg.get("display_name", "") or ""),
                "model_name": str(self._model_cfg.get("model_name", "qwen-plus") or "qwen-plus"),
                "base_url": str(self._model_cfg.get("base_url", "") or ""),
                "api_key": str(self._model_cfg.get("api_key", "") or ""),
            }
            agent = AgentService(
                model_info=model_info,
                role_info=role_info,
                config=config,
                stats=self._stats,
                project_root=self._project_root,
                app_id=self._app_id,
                role_id=str(self._role_cfg.get("id", "") or "sys_notebook_master"),
            )
            def _on_progress(payload: Dict[str, Any]) -> None:
                self.progress.emit(dict(payload or {}))

            ans, new_stats, meta = agent.chat(
                history=self._memory,
                user_input=self._user_text,
                progress_callback=_on_progress,
            )
            meta = dict(meta or {})
            meta["scene"] = "文档写作助手"
            self.success.emit(ans, meta, new_stats)
        except Exception as e:
            self.error.emit(str(e))


def compose_document_chat_storage_key(role_id: str, document_chat_key: str) -> str:
    rid = str(role_id or "").strip()
    dk = str(document_chat_key or "").strip()
    if not rid:
        return dk
    if not dk:
        return rid
    return f"{rid}::{dk}"


class DocumentAgentChatPanel(QWidget):
    """嵌入主页右侧栏或小窗底栏的文档 Agent 对话。"""

    statsChanged = Signal(object)
    replyReady = Signal()
    documentEditProposed = Signal(object)
    workspaceActionsProposed = Signal(object)

    def __init__(
        self,
        storage: JsonStorage,
        parent: Optional[QWidget] = None,
        *,
        layout_mode: str = "vertical",
    ) -> None:
        super().__init__(parent)
        self._storage = storage
        self._role_cfg: Dict[str, Any] = {}
        self._model_cfg: Dict[str, str] = {}
        self._stats: Dict[str, Any] = dict(storage.load_stats() or {})
        self._storage_key = ""
        self._document_context: Dict[str, str] = {}
        self._app_id = "scratchpad"
        self._chat_thread: Optional[_DocumentAgentChatThread] = None
        self._pending_text = ""
        self._trace_expanded_keys: Set[str] = set()
        self._live_running = False
        self._agent_bucket: Dict[str, Any] = {"active_id": "", "conversations": {}}

        self._lbl_title = QLabel("写作助手")
        self._lbl_title.setStyleSheet(label_css(FONT_SM, "#93c5fd", weight=700))
        self._conv_toolbar = AgentConversationToolbar(self)
        self._conv_toolbar.conversationChanged.connect(self._on_conversation_changed)
        self._live_trace = QTextBrowser()
        self._live_trace.setReadOnly(True)
        self._live_trace.setOpenExternalLinks(False)
        self._live_trace.setMaximumHeight(72)
        self._live_trace.setVisible(False)
        self._live_trace.setStyleSheet(
            f"QTextBrowser {{ background:{_CHAT_BG}; border:1px solid {_CHAT_BORDER}; border-radius:8px; padding:4px; }}"
        )
        self._chat_view = QTextBrowser()
        self._chat_view.setReadOnly(True)
        self._chat_view.setOpenExternalLinks(False)
        self._chat_view.anchorClicked.connect(self._on_anchor_clicked)
        attach_message_context_menu(
            self._chat_view,
            get_messages=lambda: get_active_messages(self._agent_bucket),
            on_delete_message=self._on_delete_message,
            on_toggle_exclude=self._on_toggle_message_exclude,
        )
        self._user_input = QPlainTextEdit()
        self._user_input.setPlaceholderText("向写作助手提问…")
        self._btn_send = QPushButton("发送")
        self._btn_send.clicked.connect(self.send_message)
        self._apply_dark_chat_chrome()

        mode = str(layout_mode or "vertical").strip().lower()
        if mode == "horizontal":
            root = QHBoxLayout(self)
            root.setContentsMargins(8, 8, 8, 8)
            root.setSpacing(10)
            left = QVBoxLayout()
            left.setSpacing(6)
            left.addWidget(self._lbl_title, 0)
            left.addWidget(self._conv_toolbar, 0)
            left.addWidget(self._live_trace, 0)
            left.addWidget(self._chat_view, 1)
            root.addLayout(left, 3)
            right = QVBoxLayout()
            right.setSpacing(8)
            self._user_input.setPlaceholderText("输入问题…")
            right.addWidget(self._user_input, 1)
            right.addWidget(self._btn_send, 0, Qt.AlignRight)
            root.addLayout(right, 2)
        else:
            root = QVBoxLayout(self)
            root.setContentsMargins(8, 8, 8, 8)
            root.setSpacing(8)
            root.addWidget(self._lbl_title, 0)
            root.addWidget(self._conv_toolbar, 0)
            root.addWidget(self._live_trace, 0)
            root.addWidget(self._chat_view, 1)
            self._user_input.setMaximumHeight(96)
            row = QHBoxLayout()
            row.addWidget(self._user_input, 1)
            row.addWidget(self._btn_send, 0)
            root.addLayout(row, 0)

    def _apply_dark_chat_chrome(self) -> None:
        field = (
            f"QTextEdit, QPlainTextEdit {{ background:{_CHAT_BG}; color:{_CHAT_TEXT}; "
            f"border:1px solid {_CHAT_BORDER}; border-radius:8px; padding:8px; font-size:{FONT_BODY}px; }}"
            f"QTextEdit {{ selection-background-color:#334155; selection-color:{_CHAT_TEXT}; }}"
        )
        self._chat_view.setStyleSheet(field)
        self._user_input.setStyleSheet(field)
        for w in (self._chat_view, self._live_trace, self._user_input):
            pal = w.palette()
            pal.setColor(QPalette.Base, QColor(_CHAT_BG))
            pal.setColor(QPalette.Text, QColor(_CHAT_TEXT))
            w.setPalette(pal)
        self._btn_send.setStyleSheet(
            f"QPushButton {{ background:{_CHAT_BTN_BG}; color:#ffffff; border:none; "
            f"border-radius:8px; padding:6px 14px; font-size:{FONT_BODY}px; font-weight:700; min-height:36px; }}"
            f"QPushButton:hover {{ background:#2563eb; }}"
            f"QPushButton:disabled {{ background:#475569; color:#cbd5e1; }}"
        )

    def _trace_toggle_key(self, msg_index: int) -> str:
        return f"{self._storage_key}:{int(msg_index)}"

    def _format_chat_html(self, messages: List[Dict[str, Any]], *, start_index: int = 0) -> str:
        parts: List[str] = [
            f"<div style='color:{_CHAT_TEXT}; font-size:{FONT_BODY}px; line-height:1.65;'>"
        ]
        for local_idx, m in enumerate(messages):
            idx = start_index + local_idx
            if not isinstance(m, dict):
                continue
            role = str(m.get("role", ""))
            raw_content = str(m.get("content", ""))
            if role == "assistant":
                content = markdown_to_chat_html(raw_content)
            else:
                content = escape(raw_content).replace("\n", "<br>")
            excluded = bool(m.get("exclude_from_memory"))
            dim = " opacity:0.6;" if excluded else ""
            badge = (
                f"<span style='font-size:{FONT_XS}px;color:{_CHAT_MUTED};'> · 不计入记忆</span>"
                if excluded
                else ""
            )
            if role == "user":
                parts.append(
                    f"<p style='margin:8px 0;{dim}'><b style='color:{_CHAT_USER_LABEL};'>你：</b>{content}{badge}</p>"
                )
            elif role == "assistant":
                parts.append(
                    f"<div style='margin:8px 0;{dim}'><b style='color:{_CHAT_ASSIST_LABEL};'>助手：</b>"
                    f"<div style='margin-top:4px;'>{content}</div>{badge}</div>"
                )
                steps = trace_steps_from_message(m)
                if steps:
                    expanded = self._trace_toggle_key(idx) in self._trace_expanded_keys
                    parts.append(format_trace_block_html(idx, steps, expanded=expanded))
        parts.append("</div>")
        return "".join(parts)

    def _on_anchor_clicked(self, url: QUrl) -> None:
        raw = url.toString() if url is not None else ""
        if not raw.startswith("trace:"):
            return
        parts = raw.split(":")
        if len(parts) < 3:
            return
        action, msg_idx_raw = parts[1], parts[2]
        try:
            msg_idx = int(msg_idx_raw)
        except ValueError:
            return
        key = self._trace_toggle_key(msg_idx)
        if action == "expand":
            self._trace_expanded_keys.add(key)
        elif action == "collapse":
            self._trace_expanded_keys.discard(key)
        self.reload_messages()

    def _show_live_trace(self, line: str) -> None:
        self._live_trace.setHtml(format_live_trace_html(line))
        self._live_trace.setVisible(True)

    def _hide_live_trace(self) -> None:
        self._live_running = False
        self._live_trace.clear()
        self._live_trace.setVisible(False)

    def _scroll_chat_to_bottom(self) -> None:
        sb = self._chat_view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def configure(
        self,
        *,
        role_cfg: Dict[str, Any],
        model_cfg: Dict[str, str],
        document_chat_key: str,
        document_context: Dict[str, str],
        app_id: str = "scratchpad",
    ) -> None:
        self._role_cfg = dict(role_cfg or {})
        self._model_cfg = dict(model_cfg or {})
        self._document_context = dict(document_context or {})
        self._app_id = str(app_id or "scratchpad")
        role_id = str(self._role_cfg.get("id", "") or "")
        self._storage_key = compose_document_chat_storage_key(role_id, document_chat_key)
        title = str(document_context.get("title") or "未命名文稿")
        self._lbl_title.setText(f"写作助手 · {title[:18]}")
        self._reload_agent_bucket()
        self.reload_messages()

    def _reload_agent_bucket(self) -> None:
        chats = self._storage.load_system_role_chats()
        if self._storage_key:
            self._agent_bucket = get_bucket(chats, self._storage_key)
        else:
            self._agent_bucket = {"active_id": "", "conversations": {}}
        self._conv_toolbar.set_bucket(self._agent_bucket)

    def _persist_agent_bucket(self) -> None:
        if not self._storage_key:
            return
        chats = self._storage.load_system_role_chats()
        chats = set_bucket(chats, self._storage_key, self._agent_bucket)
        self._storage.save_system_role_chats(chats)

    def _on_conversation_changed(self) -> None:
        self._agent_bucket = self._conv_toolbar.bucket()
        self._persist_agent_bucket()
        self.reload_messages()

    def _on_delete_message(self, msg_index: int) -> None:
        self._agent_bucket = delete_message_at(self._agent_bucket, msg_index)
        self._conv_toolbar.set_bucket(self._agent_bucket)
        self._persist_agent_bucket()
        self.reload_messages()

    def _on_toggle_message_exclude(self, msg_index: int) -> None:
        self._agent_bucket = toggle_message_exclude_from_memory(self._agent_bucket, msg_index)
        self._persist_agent_bucket()
        self.reload_messages()

    def reload_messages(self) -> None:
        msgs = get_active_messages(self._agent_bucket) if self._storage_key else []
        recent = [m for m in msgs[-20:] if isinstance(m, dict)]
        start_index = max(0, len(msgs) - len(recent))
        if recent:
            self._chat_view.setHtml(self._format_chat_html(recent, start_index=start_index))
        else:
            self._chat_view.setHtml(f"<p style='color:{_CHAT_MUTED};'>暂无对话，开始提问吧。</p>")
        self._scroll_chat_to_bottom()

    def send_message(self) -> None:
        text = self._user_input.toPlainText().strip()
        if not text:
            return
        if not self._storage_key:
            self._chat_view.setHtml(f"<p style='color:#fca5a5;'>请先选中文件夹或打开一篇文稿。</p>")
            return
        if self._chat_thread is not None and self._chat_thread.isRunning():
            return
        if not self._model_cfg or not str(self._model_cfg.get("api_key", "")).strip():
            self._chat_view.setHtml(f"<p style='color:#fca5a5;'>未配置可用模型 API Key。</p>")
            return
        self._agent_bucket = append_message(self._agent_bucket, {"role": "user", "content": text})
        self._conv_toolbar.set_bucket(self._agent_bucket)
        self._persist_agent_bucket()
        self._user_input.clear()
        self.reload_messages()
        memory_turns = max(0, int(self._role_cfg.get("memory_turns", 10) or 10))
        msgs = get_active_messages(self._agent_bucket)
        memory = build_memory_for_llm(msgs, memory_turns)
        self._pending_text = text
        self._btn_send.setEnabled(False)
        self._live_running = True
        self._show_live_trace("正在准备…")
        self._chat_thread = _DocumentAgentChatThread(
            model_cfg=self._model_cfg,
            role_cfg=self._role_cfg,
            memory=memory,
            user_text=text,
            project_root=self._storage.base_dir,
            stats=self._stats,
            app_id=self._app_id,
            document_context=self._document_context,
        )
        self._chat_thread.success.connect(self._on_success)
        self._chat_thread.error.connect(self._on_error)
        self._chat_thread.progress.connect(self._on_progress)
        self._chat_thread.finished.connect(self._on_thread_finished)
        self._chat_thread.start()

    def _on_progress(self, payload: object) -> None:
        if not self._live_running or not isinstance(payload, dict):
            return
        line = str(payload.get("line", "") or "").strip()
        if line:
            self._show_live_trace(line)

    def _on_thread_finished(self) -> None:
        self._hide_live_trace()
        self._btn_send.setEnabled(True)

    def _on_success(self, answer: str, meta: object, new_stats: object) -> None:
        assistant_msg: Dict[str, Any] = {"role": "assistant", "content": str(answer or "")}
        if isinstance(meta, dict):
            trace_steps = meta.get("trace_steps")
            if isinstance(trace_steps, list) and trace_steps:
                assistant_msg["trace_steps"] = [str(x) for x in trace_steps if str(x).strip()]
            trace_text = str(meta.get("execution_trace", "") or "").strip()
            if trace_text:
                assistant_msg["execution_trace"] = trace_text
        self._agent_bucket = append_message(self._agent_bucket, assistant_msg)
        self._conv_toolbar.set_bucket(self._agent_bucket)
        self._persist_agent_bucket()
        if isinstance(new_stats, dict):
            self._stats = dict(new_stats)
            self._storage.save_stats(self._stats)
            self.statsChanged.emit(self._stats)
        if isinstance(meta, dict):
            for act in meta.get("document_actions") or []:
                if isinstance(act, dict) and act.get("action") == "propose_edit":
                    self.documentEditProposed.emit(act)
            ws_acts = meta.get("workspace_actions") or []
            if ws_acts:
                self.workspaceActionsProposed.emit([a for a in ws_acts if isinstance(a, dict)])
        self.reload_messages()
        self.replyReady.emit()

    def _on_error(self, msg: str) -> None:
        self._hide_live_trace()
        self.reload_messages()
        self._chat_view.append(
            f"<p style='color:#fca5a5; margin:8px 0;'><b>错误：</b>{escape(str(msg or ''))}</p>"
        )
        self._scroll_chat_to_bottom()
