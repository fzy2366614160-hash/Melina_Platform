"""网页 Agent — 主窗口 UI。"""

from __future__ import annotations

from html import escape
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from PySide2.QtCore import QThread, Qt, Slot
from PySide2.QtGui import QFont, QTextCursor
from PySide2.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app.apps.web_agent.api_client import WebAgentApiClient
from app.apps.web_agent.assistant_dialog import AssistantDialog
from app.apps.web_agent.html_render import format_html_for_display
from app.apps.web_agent.theme import (
    ACCENT,
    ACCENT_GREEN,
    PHASE_COLORS,
    SIDEBAR_ASSISTANT_W,
    SIDEBAR_CONV_W,
    wa_global_qss,
)
from app.apps.web_agent.workers import (
    HEADLESS_LOGIN_REQUIRED_MSG,
    ChatThread,
    CursorLoadThread,
    CursorSaveKeyThread,
    CursorSendThread,
    CursorStreamThread,
    LoadDataThread,
    SessionStartThread,
    SessionStopThread,
    StatusPollThread,
)
from app.common.widgets.chat_scroll_follow import ChatScrollFollow
from app.common.widgets.left_panel_guard import configure_protected_side_splitter

BROWSER_CLOSED_MSG = "浏览器已关闭，请重新连接"


class WebAgentAppWindow(QWidget):
    """嵌入主 Shell 的网页 Agent 应用。"""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        embedded: bool = True,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("WebAgentRoot")
        self.setStyleSheet(wa_global_qss())

        self._client = WebAgentApiClient()
        self._assistants: List[Dict[str, Any]] = []
        self._conversations: List[Dict[str, Any]] = []
        self._active_assistant_id = "doubao"
        self._active_conv_id = ""
        self._session_ready = False
        self._connecting = False
        self._pending = False
        self._switching = False
        self._awaiting_fresh_stream = False

        self._reply_anchor: Optional[int] = None
        self._reply_phase = "idle"
        self._reply_status = ""
        self._reply_text = ""
        self._reply_html = ""
        self._reply_done = False
        self._scroll_follow: Optional[ChatScrollFollow] = None

        self._session_thread: Optional[SessionStartThread] = None
        self._stop_thread: Optional[SessionStopThread] = None
        self._chat_thread: Optional[ChatThread] = None
        self._poll_thread: Optional[StatusPollThread] = None
        self._load_thread: Optional[LoadDataThread] = None
        self._cursor_load_thread: Optional[CursorLoadThread] = None
        self._cursor_send_thread: Optional[CursorSendThread] = None
        self._cursor_save_thread: Optional[CursorSaveKeyThread] = None
        self._cursor_stream_thread: Optional[CursorStreamThread] = None
        self._cursor_threads: List[QThread] = []
        self._cursor_reload_pending: Optional[str] = None
        self._cursor_project_id = ""
        self._cursor_agent_id = ""
        self._cursor_run_id = ""
        self._cursor_ready = False
        self._cursor_projects: List[Dict[str, Any]] = []
        self._cursor_conversations: List[Dict[str, Any]] = []
        self._cursor_conv_project = ""
        self._cursor_busy = False

        self._build_ui()
        self._reload_assistants()

    def agent_refresh(self) -> None:
        self._reload_assistants()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        splitter = QSplitter(Qt.Horizontal)
        root.addWidget(splitter, 1)

        # 左栏：助手列表
        assistant_panel = QWidget()
        assistant_panel.setObjectName("WebAgentSidebar")
        assistant_panel.setMinimumWidth(SIDEBAR_ASSISTANT_W)
        assistant_panel.setMaximumWidth(300)
        ap_lay = QVBoxLayout(assistant_panel)
        ap_lay.setContentsMargins(0, 0, 0, 0)

        title = QLabel("网页助手")
        title.setObjectName("WebAgentTitle")
        ap_lay.addWidget(title)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(8, 0, 8, 8)
        self.btn_add = QPushButton("＋ 添加")
        self.btn_add.setObjectName("WebAgentPrimaryBtn")
        self.btn_add.clicked.connect(self._on_add_assistant)
        self.btn_delete = QPushButton("删除")
        self.btn_delete.setObjectName("WebAgentGhostBtn")
        self.btn_delete.clicked.connect(self._on_delete_assistant)
        btn_row.addWidget(self.btn_add)
        btn_row.addWidget(self.btn_delete)
        ap_lay.addLayout(btn_row)

        self.assistant_list = QListWidget()
        self.assistant_list.setObjectName("WebAgentList")
        self.assistant_list.currentItemChanged.connect(self._on_assistant_selected)
        self.assistant_list.itemClicked.connect(self._on_assistant_clicked)
        ap_lay.addWidget(self.assistant_list, 1)

        splitter.addWidget(assistant_panel)

        # 中栏：对话列表
        conv_panel = QWidget()
        conv_panel.setObjectName("WebAgentConvSidebar")
        conv_panel.setMinimumWidth(SIDEBAR_CONV_W)
        conv_panel.setMaximumWidth(320)
        cp_lay = QVBoxLayout(conv_panel)
        cp_lay.setContentsMargins(0, 0, 0, 0)

        self.conv_title = QLabel("对话")
        self.conv_title.setObjectName("WebAgentSection")
        cp_lay.addWidget(self.conv_title)

        self.btn_new_conv = QPushButton("＋ 新对话")
        self.btn_new_conv.setObjectName("WebAgentGhostBtn")
        self.btn_new_conv.setEnabled(False)
        self.btn_new_conv.clicked.connect(self._on_new_conversation)
        cp_lay.addWidget(self.btn_new_conv, 0, Qt.AlignHCenter)

        self.conv_list = QListWidget()
        self.conv_list.setObjectName("WebAgentList")
        self.conv_list.currentItemChanged.connect(self._on_conversation_selected)
        cp_lay.addWidget(self.conv_list, 1)

        self.cursor_agent_title = QLabel("对话 / Agents")
        self.cursor_agent_title.setObjectName("WebAgentSection")
        self.cursor_agent_title.hide()
        cp_lay.addWidget(self.cursor_agent_title)

        self.cursor_agent_list = QListWidget()
        self.cursor_agent_list.setObjectName("WebAgentList")
        self.cursor_agent_list.currentItemChanged.connect(self._on_cursor_agent_selected)
        self.cursor_agent_list.hide()
        cp_lay.addWidget(self.cursor_agent_list, 1)

        self.chk_show_browser = QCheckBox("打开浏览器")
        self.chk_show_browser.setObjectName("WebAgentCheck")
        self.chk_show_browser.setChecked(True)
        self.chk_show_browser.setToolTip(
            "首次登录必须勾选。登录成功后，可取消勾选以最小化后台运行（与 doubao_chat 相同引擎，非无头模式）"
        )
        cp_lay.addWidget(self.chk_show_browser, 0, Qt.AlignHCenter)

        self.btn_connect = QPushButton("连接浏览器")
        self.btn_connect.setObjectName("WebAgentPrimaryBtn")
        self.btn_connect.setEnabled(False)
        self.btn_connect.clicked.connect(self._on_connect_toggle)
        cp_lay.addWidget(self.btn_connect)

        splitter.addWidget(conv_panel)

        # 右栏：聊天区
        chat_panel = QWidget()
        chat_panel.setObjectName("WebAgentChatPanel")
        chat_lay = QVBoxLayout(chat_panel)
        chat_lay.setContentsMargins(12, 8, 12, 8)

        status_bar = QFrame()
        status_bar.setObjectName("WebAgentStatusBar")
        status_lay = QHBoxLayout(status_bar)
        status_lay.setContentsMargins(8, 4, 8, 4)
        self.lbl_assistant = QLabel("未选择助手")
        self.lbl_assistant.setObjectName("WebAgentTitle")
        self.lbl_status = QLabel("请先添加并选择网页助手")
        self.lbl_status.setObjectName("WebAgentStatus")
        status_lay.addWidget(self.lbl_assistant)
        status_lay.addStretch(1)
        status_lay.addWidget(self.lbl_status)
        chat_lay.addWidget(status_bar)

        self.chat_view = QTextBrowser()
        self.chat_view.setObjectName("WebAgentChatView")
        self.chat_view.setOpenExternalLinks(True)
        self.chat_view.setFont(QFont("Microsoft YaHei UI", 10))
        self._scroll_follow = ChatScrollFollow(self.chat_view, self)
        self.lbl_cursor_loading = QLabel("正在加载…")
        self.lbl_cursor_loading.setObjectName("WebAgentStatus")
        self.lbl_cursor_loading.hide()
        chat_lay.addWidget(self.lbl_cursor_loading)
        chat_lay.addWidget(self.chat_view, 1)

        self.cursor_key_row = QWidget()
        self.cursor_key_row.setObjectName("WebAgentCursorKeyRow")
        key_lay = QHBoxLayout(self.cursor_key_row)
        key_lay.setContentsMargins(0, 0, 0, 0)
        self.cursor_key_edit = QLineEdit()
        self.cursor_key_edit.setEchoMode(QLineEdit.Password)
        self.cursor_key_edit.setPlaceholderText("粘贴 Cursor API 密钥，保存后只留在本机")
        self.cursor_key_edit.returnPressed.connect(self._on_save_cursor_key)
        key_lay.addWidget(self.cursor_key_edit, 1)
        self.btn_cursor_save_key = QPushButton("保存密钥")
        self.btn_cursor_save_key.setObjectName("WebAgentPrimaryBtn")
        self.btn_cursor_save_key.clicked.connect(self._on_save_cursor_key)
        key_lay.addWidget(self.btn_cursor_save_key)
        self.cursor_key_row.hide()
        chat_lay.addWidget(self.cursor_key_row)

        input_row = QHBoxLayout()
        self.input_edit = QLineEdit()
        self.input_edit.setPlaceholderText("输入消息，按 Enter 发送")
        self.input_edit.setEnabled(False)
        self.input_edit.returnPressed.connect(self._on_send)
        input_row.addWidget(self.input_edit, 1)

        self.send_btn = QPushButton("发送")
        self.send_btn.setObjectName("WebAgentPrimaryBtn")
        self.send_btn.setEnabled(False)
        self.send_btn.clicked.connect(self._on_send)
        input_row.addWidget(self.send_btn)
        self.btn_cursor_cancel = QPushButton("停止")
        self.btn_cursor_cancel.setObjectName("WebAgentGhostBtn")
        self.btn_cursor_cancel.hide()
        self.btn_cursor_cancel.clicked.connect(self._on_cursor_cancel)
        input_row.addWidget(self.btn_cursor_cancel)
        chat_lay.addLayout(input_row)

        splitter.addWidget(chat_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 0)
        splitter.setStretchFactor(2, 1)
        splitter.setSizes([SIDEBAR_ASSISTANT_W, SIDEBAR_CONV_W, 760])
        from app.common.widgets.left_panel_guard import configure_protected_side_splitter

        configure_protected_side_splitter(splitter, fixed_indices=(0, 1))
        self._web_agent_split = splitter
        self._locked_side_sizes = [SIDEBAR_ASSISTANT_W, SIDEBAR_CONV_W]
        splitter.splitterMoved.connect(self._on_web_agent_splitter_moved)

        self._append_system("欢迎使用网页 Agent。添加助手并连接浏览器后即可开始对话。")

    def _on_web_agent_splitter_moved(self, *_args) -> None:
        sizes = self._web_agent_split.sizes()
        if len(sizes) >= 2 and sizes[0] >= 120 and sizes[1] >= 120:
            self._locked_side_sizes = [int(sizes[0]), int(sizes[1])]

    def on_shell_right_panel_changed(self, collapsed: bool = False) -> None:
        del collapsed
        sizes = list(self._web_agent_split.sizes())
        if len(sizes) < 3 or not self._locked_side_sizes:
            return
        locked = self._locked_side_sizes
        total = sum(sizes) if sum(sizes) > 0 else self._web_agent_split.width()
        left0, left1 = int(locked[0]), int(locked[1])
        rest = max(200, total - left0 - left1)
        self._web_agent_split.setSizes([left0, left1, rest])
    # ── 数据加载 ──

    def _reload_assistants(self) -> None:
        self._load_thread = LoadDataThread(self._client, load_assistants=True)
        self._load_thread.assistants_loaded.connect(self._on_assistants_loaded)
        self._load_thread.failed.connect(self._on_load_failed)
        self._load_thread.start()

    def _is_cursor(self) -> bool:
        if self._active_assistant_id == "grok-cursor":
            return True
        for item in self._assistants:
            if item.get("id") == self._active_assistant_id:
                return item.get("kind") == "cursor"
        return False

    def _reload_conversations(self) -> None:
        if not self._active_assistant_id:
            return
        if self._is_cursor():
            self._reload_cursor()
            return
        self._load_thread = LoadDataThread(
            self._client,
            assistant_id=self._active_assistant_id,
            load_conversations=True,
        )
        self._load_thread.conversations_loaded.connect(self._on_conversations_loaded)
        self._load_thread.failed.connect(self._on_load_failed)
        self._load_thread.start()

    def _load_conversation_messages(self, conv_id: str) -> None:
        if not self._active_assistant_id:
            return
        self._load_thread = LoadDataThread(
            self._client,
            assistant_id=self._active_assistant_id,
            conv_id=conv_id,
        )
        self._load_thread.conversation_loaded.connect(self._on_conversation_loaded)
        self._load_thread.failed.connect(self._on_load_failed)
        self._load_thread.start()

    @Slot(list)
    def _on_assistants_loaded(self, items: list) -> None:
        self._assistants = list(items)
        self.assistant_list.blockSignals(True)
        self.assistant_list.clear()
        select_row = 0
        for row, item in enumerate(self._assistants):
            name = str(item.get("name") or "未命名")
            url = str(item.get("url") or "")
            host = "Cursor Cloud API" if item.get("kind") == "cursor" or item.get("id") == "grok-cursor" else (urlparse(url).netloc or url)
            lw_item = QListWidgetItem(f"{name}\n{host}")
            lw_item.setData(Qt.UserRole, item.get("id"))
            lw_item.setToolTip(url)
            self.assistant_list.addItem(lw_item)
            if item.get("id") == self._active_assistant_id:
                select_row = row
        if self.assistant_list.count() > 0:
            self.assistant_list.setCurrentRow(select_row if self._active_assistant_id else 0)
            current = self.assistant_list.currentItem()
            if current:
                self._active_assistant_id = str(current.data(Qt.UserRole) or self._active_assistant_id)
        self.assistant_list.blockSignals(False)
        self._sync_assistant_ui()
        if self._active_assistant_id:
            self._reload_conversations()

    def _sync_assistant_ui(self) -> None:
        """根据 _active_assistant_id 刷新右侧状态（不切换会话）。"""
        if not self._active_assistant_id:
            self._apply_cursor_chrome(False)
            self.lbl_assistant.setText("未选择助手")
            self.lbl_status.setText("请先添加并选择网页助手")
            self.btn_connect.setEnabled(False)
            self.chk_show_browser.setEnabled(False)
            self.btn_new_conv.setEnabled(False)
            self._set_input_enabled(False)
            return
        self.lbl_assistant.setText(self._current_assistant_name())
        self._apply_cursor_chrome(self._is_cursor())
        if self._is_cursor():
            if self._cursor_ready:
                self.lbl_status.setText("Cursor 已连接")
            else:
                self.lbl_status.setText("正在读取 Cursor 状态")
            self.btn_connect.setText("刷新")
            self.btn_connect.setEnabled(True)
            self.chk_show_browser.setEnabled(False)
            self.btn_new_conv.setEnabled(False)
            self._set_input_enabled(self._cursor_ready)
            return
        if self._session_ready:
            self.lbl_status.setText("就绪")
        elif self._connecting:
            self.lbl_status.setText("正在连接...")
        else:
            self.lbl_status.setText("未连接，点击「连接浏览器」开始")
        self._update_connect_button()
        self.btn_new_conv.setEnabled(self._session_ready and not self._pending and not self._switching)
        self._set_input_enabled(self._session_ready)

    @Slot(list)
    def _on_conversations_loaded(self, items: list) -> None:
        self._conversations = list(items)
        self.conv_list.blockSignals(True)
        self.conv_list.clear()
        select_row = 0
        for row, item in enumerate(self._conversations):
            title = str(item.get("title") or "新对话")
            lw_item = QListWidgetItem(title)
            lw_item.setData(Qt.UserRole, item.get("id"))
            self.conv_list.addItem(lw_item)
            if item.get("id") == self._active_conv_id:
                select_row = row
        if self.conv_list.count() > 0:
            self.conv_list.setCurrentRow(select_row if self._active_conv_id else 0)
        self.conv_list.blockSignals(False)

    @Slot(dict)
    def _on_conversation_loaded(self, data: dict) -> None:
        self._switching = False
        self._set_input_enabled(True)
        messages = data.get("messages") or []
        self._display_messages(messages)
        self.lbl_status.setText("就绪")

    @Slot(str)
    def _on_load_failed(self, err: str) -> None:
        self.lbl_status.setText(f"加载失败: {err}")
        self._append_system(err)

    # ── 助手操作 ──

    def _on_add_assistant(self) -> None:
        dlg = AssistantDialog(self)
        if dlg.exec_() != AssistantDialog.Accepted:
            return
        name, url = dlg.values()
        if not name or not url:
            QMessageBox.warning(self, "提示", "请填写助手名称和网页地址。")
            return
        try:
            item = self._client.create_assistant(name, url)
            self._active_assistant_id = str(item.get("id") or "")
            self._reload_assistants()
        except Exception as exc:
            QMessageBox.warning(self, "添加失败", str(exc))

    def _on_delete_assistant(self) -> None:
        if not self._active_assistant_id:
            return
        if self._is_cursor():
            QMessageBox.information(self, "提示", "grok-cursor 是内置助手，不能删除。")
            return
        name = self._current_assistant_name()
        ok = QMessageBox.question(
            self,
            "删除助手",
            f"确定删除「{name}」？\n浏览器会话数据也将清除。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ok != QMessageBox.Yes:
            return
        try:
            self._stop_poll()
            self._client.stop_session(self._active_assistant_id)
            self._client.delete_assistant(self._active_assistant_id)
            self._active_assistant_id = ""
            self._active_conv_id = ""
            self._session_ready = False
            self._connecting = False
            self._reload_assistants()
            self.conv_list.clear()
            self.chat_view.clear()
            self._append_system("助手已删除。")
        except Exception as exc:
            QMessageBox.warning(self, "删除失败", str(exc))

    def _on_assistant_clicked(self, item: QListWidgetItem) -> None:
        """再次点击已选中项时也刷新 UI。"""
        if not item:
            return
        aid = str(item.data(Qt.UserRole) or "")
        if aid == self._active_assistant_id:
            self._sync_assistant_ui()
            return
        self._activate_assistant(aid)

    def _on_assistant_selected(self, current: Optional[QListWidgetItem], _prev) -> None:
        if not current:
            return
        aid = str(current.data(Qt.UserRole) or "")
        if aid == self._active_assistant_id:
            self._sync_assistant_ui()
            return
        self._activate_assistant(aid)

    def _activate_assistant(self, aid: str) -> None:
        self._stop_poll()
        if self._active_assistant_id and self._active_assistant_id != aid:
            try:
                self._client.stop_session(self._active_assistant_id)
            except Exception:
                pass
        self._stop_cursor_stream()
        self._cursor_ready = False
        self._cursor_project_id = ""
        self._cursor_agent_id = ""
        self._cursor_run_id = ""
        self._active_assistant_id = aid
        self._active_conv_id = ""
        self._session_ready = False
        self._connecting = False
        self._pending = False
        self._awaiting_fresh_stream = False
        self._switching = False
        self.chat_view.clear()
        self._sync_assistant_ui()
        self._reload_conversations()
        if self._is_cursor():
            self._append_system("已选择 grok-cursor。正在读取项目、对话和状态。")
            return
        self._append_system(f"已选择「{self._current_assistant_name()}」，点击「连接浏览器」开始。")

    def _current_assistant_name(self) -> str:
        for item in self._assistants:
            if item.get("id") == self._active_assistant_id:
                return str(item.get("name") or "助手")
        return "助手"

    def _current_assistant_url(self) -> str:
        for item in self._assistants:
            if item.get("id") == self._active_assistant_id:
                return str(item.get("url") or "")
        return ""

    # ── 会话连接 ──

    def _update_connect_button(self) -> None:
        if not self._active_assistant_id:
            self.btn_connect.setText("连接浏览器")
            self.btn_connect.setEnabled(False)
            self.chk_show_browser.setEnabled(False)
            return
        self.chk_show_browser.setEnabled(not self._connecting and not self._session_ready)
        if self._connecting or self._session_ready:
            self.btn_connect.setText("终止连接")
            self.btn_connect.setEnabled(not self._pending)
        else:
            self.btn_connect.setText("连接浏览器")
            self.btn_connect.setEnabled(not self._pending)

    def _reset_connection_ui(self, message: str = "未连接，点击「连接浏览器」开始") -> None:
        self._connecting = False
        self._session_ready = False
        self._stop_poll()
        self.lbl_status.setText(message)
        self._update_connect_button()
        self._set_input_enabled(False)

    def _on_connect_toggle(self) -> None:
        if not self._active_assistant_id:
            return
        if self._is_cursor():
            self._reload_cursor()
            return
        if self._connecting or self._session_ready:
            self._disconnect_session()
            return
        self._start_connect()

    def _start_connect(self) -> None:
        if not self._active_assistant_id:
            return
        self._connecting = True
        self._session_ready = False
        self._update_connect_button()
        self.lbl_status.setText("正在启动浏览器...")
        mode = "可见" if self.chk_show_browser.isChecked() else "无头"
        self._append_system(f"正在以{mode}模式启动 Playwright 浏览器，请稍候...")
        self._session_thread = SessionStartThread(
            self._client,
            self._active_assistant_id,
            show_browser=self.chk_show_browser.isChecked(),
        )
        self._session_thread.finished_ok.connect(self._on_session_ready)
        self._session_thread.failed.connect(self._on_session_failed)
        self._session_thread.headless_login_required.connect(self._on_headless_login_required)
        self._session_thread.start()

    def _disconnect_session(self) -> None:
        if self._session_thread and self._session_thread.isRunning():
            self._session_thread.cancel()
            self._session_thread.wait(1500)
            self._session_thread = None
        self._stop_poll()
        self._connecting = False
        self._session_ready = False
        self._update_connect_button()
        self.lbl_status.setText("正在终止连接...")
        self._stop_thread = SessionStopThread(self._client, self._active_assistant_id)
        self._stop_thread.finished_ok.connect(self._on_disconnect_done)
        self._stop_thread.failed.connect(self._on_disconnect_failed)
        self._stop_thread.start()

    @Slot()
    def _on_disconnect_done(self) -> None:
        self._reset_connection_ui()
        self._append_system("浏览器连接已终止。")

    @Slot(str)
    def _on_disconnect_failed(self, err: str) -> None:
        self._reset_connection_ui(f"终止失败: {err}")
        self._append_system(f"终止连接失败: {err}")

    @Slot()
    def _on_headless_login_required(self) -> None:
        QMessageBox.warning(self, "需要登录", HEADLESS_LOGIN_REQUIRED_MSG)
        self._reset_connection_ui("未登录")
        self._append_system(HEADLESS_LOGIN_REQUIRED_MSG)

    @Slot(dict)
    def _on_session_ready(self, status: dict) -> None:
        state = status.get("state", "")
        self._connecting = state == "login_required"
        if state == "login_required":
            self.lbl_status.setText("等待登录")
            self._append_system("请在弹出的浏览器窗口中完成登录，登录后自动继续。")
            self._update_connect_button()
            QMessageBox.information(
                self,
                "需要登录",
                f"请在 Playwright 打开的浏览器中登录「{self._current_assistant_name()}」。\n"
                "登录成功后即可开始对话。",
            )
            self._start_poll_until_ready()
            return
        self._connecting = False
        self._session_ready = True
        self.lbl_status.setText(str(status.get("message") or "已连接"))
        self._update_connect_button()
        self._set_input_enabled(True)
        self._start_poll()
        self._append_system("浏览器已连接，可以开始对话。")
        self._reload_conversations()

    @Slot(str)
    def _on_session_failed(self, err: str) -> None:
        if err == HEADLESS_LOGIN_REQUIRED_MSG:
            self._on_headless_login_required()
            return
        self._reset_connection_ui(f"连接失败: {err}")
        self._append_system(f"连接失败: {err}")
        QMessageBox.warning(self, "连接失败", err)

    def _start_poll(self) -> None:
        self._stop_poll()
        if not self._active_assistant_id:
            return
        self._poll_thread = StatusPollThread(self._client, self._active_assistant_id)
        self._poll_thread.status_updated.connect(self._on_status_poll)
        self._poll_thread.start()

    def _start_poll_until_ready(self) -> None:
        self._start_poll()

    def _stop_poll(self) -> None:
        if self._poll_thread:
            self._poll_thread.stop()
            self._poll_thread.wait(2000)
            self._poll_thread = None

    @Slot(dict)
    def _on_status_poll(self, status: dict) -> None:
        state = status.get("state", "")
        message = str(status.get("message") or "")
        if state == "ready" and not self._session_ready:
            self._connecting = False
            self._session_ready = True
            self._update_connect_button()
            self._set_input_enabled(True)
            self.lbl_status.setText("已连接")
            self._append_system("登录成功，已连接。")
        if state in ("error", "stopped"):
            if self._session_ready or self._connecting:
                detail = message or "浏览器连接已断开"
                self._reset_connection_ui(detail)
                self._append_system(detail)
                if BROWSER_CLOSED_MSG in detail or "关闭" in detail:
                    QMessageBox.warning(self, "连接断开", detail)
        if self._pending:
            phase = str(status.get("phase") or "idle")
            label = status.get("phase_label") or ""
            text = status.get("stream_text") or ""
            html = status.get("stream_html") or ""
            # 发送瞬间仍可能读到上一轮 completed 残留，丢弃直到清流或进入 searching/generating
            if self._awaiting_fresh_stream:
                if not text and not html:
                    self._awaiting_fresh_stream = False
                elif phase in ("searching", "generating"):
                    self._awaiting_fresh_stream = False
                elif phase == "completed":
                    if label:
                        self.lbl_status.setText(str(label))
                    return
            self._reply_phase = phase
            self._reply_status = str(label or "")
            if text or html:
                self._reply_text = text
                self._reply_html = html
                self._paint_live_reply()
            elif label:
                self._paint_live_reply()
            if label:
                self.lbl_status.setText(str(label))

    # ── 对话操作 ──

    def _on_new_conversation(self) -> None:
        if not self._active_assistant_id or not self._session_ready:
            return
        try:
            result = self._client.create_conversation(self._active_assistant_id)
            self._active_conv_id = str(result.get("id") or "")
            self._reload_conversations()
            self.chat_view.clear()
            self._append_system("新对话已创建。")
        except Exception as exc:
            QMessageBox.warning(self, "创建失败", str(exc))

    def _on_conversation_selected(self, current: Optional[QListWidgetItem], _prev) -> None:
        if not current or not self._active_assistant_id:
            return
        if self._is_cursor():
            project_id = str(current.data(Qt.UserRole) or "")
            if not project_id or project_id == self._cursor_project_id:
                return
            self._cursor_project_id = project_id
            self._cursor_agent_id = ""
            self._cursor_conv_project = ""
            self._stop_cursor_stream()
            self.cursor_agent_list.clear()
            self.chat_view.clear()
            self._show_cursor_loading("正在加载项目…")
            self._reload_cursor(scope="project")
            return
        conv_id = str(current.data(Qt.UserRole) or "")
        if conv_id == self._active_conv_id:
            return
        self._active_conv_id = conv_id
        self._switching = True
        self._set_input_enabled(False)
        self.lbl_status.setText("正在切换对话...")
        try:
            if self._session_ready:
                self._client.activate_conversation(self._active_assistant_id, conv_id)
            self._load_conversation_messages(conv_id)
        except Exception as exc:
            self._switching = False
            self._set_input_enabled(True)
            QMessageBox.warning(self, "切换失败", str(exc))

    # ── 发送消息 ──

    def _on_send(self) -> None:
        text = self.input_edit.text().strip()
        if not text or not self._active_assistant_id or self._pending:
            return
        if self._is_cursor():
            self._send_cursor(text)
            return
        self.input_edit.clear()
        self._pending = True
        self._awaiting_fresh_stream = True
        self._set_input_enabled(False)
        if self._scroll_follow is not None:
            self._scroll_follow.enable()
        self._append_user(text)
        self._begin_live_reply()
        self.lbl_status.setText("发送中...")

        self._chat_thread = ChatThread(
            self._client,
            self._active_assistant_id,
            text,
            conversation_id=self._active_conv_id or None,
        )
        self._chat_thread.finished_ok.connect(self._on_chat_ok)
        self._chat_thread.failed.connect(self._on_chat_failed)
        self._chat_thread.start()

    @Slot(dict)
    def _on_chat_ok(self, result: dict) -> None:
        self._pending = False
        self._awaiting_fresh_stream = False
        self._reply_done = True
        self._reply_text = str(result.get("content") or "")
        self._reply_html = str(result.get("html") or "")
        self._reply_phase = "completed"
        self._reply_status = "已完成"
        self._paint_live_reply()
        self._finalize_live_reply()
        conv_id = result.get("conversation_id")
        if conv_id:
            self._active_conv_id = str(conv_id)
        self._set_input_enabled(True)
        self.lbl_status.setText("就绪")
        self._reload_conversations()

    @Slot(str)
    def _on_chat_failed(self, err: str) -> None:
        self._pending = False
        self._awaiting_fresh_stream = False
        self._reply_done = True
        self._reply_text = f"错误: {err}"
        self._reply_html = ""
        self._reply_phase = "idle"
        self._paint_live_reply()
        self._finalize_live_reply()
        self._set_input_enabled(True)
        self.lbl_status.setText(f"错误: {err}")

    def _set_input_enabled(self, enabled: bool) -> None:
        if self._is_cursor():
            can_use = enabled and self._cursor_ready and not self._pending and bool(self._cursor_project_id or self._cursor_agent_id)
            self.input_edit.setEnabled(can_use)
            self.send_btn.setEnabled(can_use)
            self.btn_cursor_cancel.setEnabled(bool(self._cursor_run_id) and not self._pending)
            return
        can_use = enabled and self._session_ready and not self._pending and not self._switching
        self.input_edit.setEnabled(can_use)
        self.send_btn.setEnabled(can_use)
        self.btn_new_conv.setEnabled(self._session_ready and not self._pending and not self._switching)

    # ── 聊天渲染 ──

    def _scroll_to_bottom(self) -> None:
        if self._scroll_follow is not None:
            self._scroll_follow.scroll_to_bottom()
            return
        self.chat_view.verticalScrollBar().setValue(self.chat_view.verticalScrollBar().maximum())

    def _append_system(self, text: str) -> None:
        self.chat_view.append(
            f'<p style="color:#8b949e;font-size:12px;margin:4px 0;">{escape(text)}</p>'
        )
        self._scroll_to_bottom()

    def _render_user(self, text: str) -> str:
        return (
            f'<div style="margin:14px 0;">'
            f'<div style="color:{ACCENT};font-weight:bold;margin-bottom:4px;">你</div>'
            f'<div style="background:#161b22;padding:10px 12px;border-radius:8px;'
            f'border:1px solid #30363d;white-space:pre-wrap;">{escape(text)}</div></div>'
        )

    def _render_assistant_static(self, text: str, html: str, name: str) -> str:
        body = format_html_for_display(html, text)
        return (
            f'<div style="margin:14px 0;">'
            f'<div style="color:{ACCENT_GREEN};font-weight:bold;margin-bottom:4px;">{escape(name)}</div>'
            f'<div style="color:{ACCENT_GREEN};font-size:12px;margin-bottom:6px;">● 已完成</div>'
            f'<div style="background:#161b22;padding:10px 12px;border-radius:8px;border:1px solid #30363d;">'
            f"{body}</div></div>"
        )

    def _render_live_reply(self) -> str:
        name = self._current_assistant_name()
        color = PHASE_COLORS.get(self._reply_phase, "#8b949e")
        status_text = self._reply_status or "处理中"
        if self._reply_text or self._reply_html:
            body = format_html_for_display(self._reply_html, self._reply_text)
        else:
            body = f'<span style="color:#8b949e;">等待 {escape(name)} 回复...</span>'
        done_line = ""
        if self._reply_done:
            done_line = f'<div style="color:{ACCENT_GREEN};font-size:12px;margin-top:8px;">✓ 输出完成</div>'
        return (
            f'<div style="margin:14px 0;">'
            f'<div style="color:{ACCENT_GREEN};font-weight:bold;margin-bottom:4px;">{escape(name)}</div>'
            f'<div style="color:{color};font-size:12px;margin-bottom:6px;">● {escape(status_text)}</div>'
            f'<div style="background:#161b22;padding:10px 12px;border-radius:8px;border:1px solid #30363d;">'
            f"{body}</div>{done_line}</div>"
        )

    def _begin_live_reply(self) -> None:
        cursor = self.chat_view.textCursor()
        cursor.movePosition(QTextCursor.End)
        self._reply_anchor = cursor.position()
        self._reply_phase = "idle"
        self._reply_status = "等待回复"
        self._reply_text = ""
        self._reply_html = ""
        self._reply_done = False
        self._paint_live_reply()

    def _paint_live_reply(self) -> None:
        if self._reply_anchor is None:
            return
        prev = self._scroll_follow.snapshot() if self._scroll_follow is not None else None
        block = self._render_live_reply()
        cursor = self.chat_view.textCursor()
        cursor.setPosition(self._reply_anchor)
        cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        cursor.removeSelectedText()
        cursor.insertHtml(block)
        if self._scroll_follow is not None:
            self._scroll_follow.preserve_or_follow(prev)
        else:
            self._scroll_to_bottom()

    def _finalize_live_reply(self) -> None:
        self._reply_anchor = None

    def _append_user(self, text: str) -> None:
        self.chat_view.append(self._render_user(text))
        self._scroll_to_bottom()

    def _display_messages(self, messages: list) -> None:
        self.chat_view.clear()
        if self._scroll_follow is not None:
            self._scroll_follow.enable()
        name = self._current_assistant_name()
        if not messages:
            self._append_system("这是一个新对话，开始聊天吧。")
            return
        for msg in messages:
            role = msg.get("role", "") if isinstance(msg, dict) else getattr(msg, "role", "")
            text = msg.get("text", "") if isinstance(msg, dict) else getattr(msg, "text", "")
            html = msg.get("html", "") if isinstance(msg, dict) else getattr(msg, "html", "")
            if role == "user" and text:
                self.chat_view.append(self._render_user(text))
            elif role == "assistant" and text:
                self.chat_view.append(self._render_assistant_static(text, html, name))
        self._scroll_to_bottom()

    def _apply_cursor_chrome(self, cursor_mode: bool) -> None:
        self.cursor_agent_title.setVisible(cursor_mode)
        self.cursor_agent_list.setVisible(cursor_mode)
        self.btn_cursor_cancel.setVisible(cursor_mode)
        self.cursor_key_row.setVisible(cursor_mode)
        self.chk_show_browser.setVisible(not cursor_mode)
        self.btn_new_conv.setVisible(not cursor_mode)
        self.conv_title.setText("项目" if cursor_mode else "对话")
        self.input_edit.setPlaceholderText(
            "给当前项目或对话发消息，按 Enter 发送" if cursor_mode else "输入消息，按 Enter 发送"
        )

    def _retain_cursor_thread(self, thread: QThread) -> None:
        self._cursor_threads.append(thread)
        thread.finished.connect(lambda t=thread: self._release_cursor_thread(t))

    def _release_cursor_thread(self, thread: QThread) -> None:
        if thread in self._cursor_threads:
            self._cursor_threads.remove(thread)

    def _stop_cursor_stream(self) -> None:
        thread = self._cursor_stream_thread
        self._cursor_stream_thread = None
        if thread is None:
            return
        thread.stop()

    def _show_cursor_loading(self, text: str) -> None:
        self.lbl_cursor_loading.setText(text)
        self.lbl_cursor_loading.show()
        self.lbl_status.setText(text)

    def _hide_cursor_loading(self) -> None:
        self.lbl_cursor_loading.hide()

    def _reload_cursor(self, load_messages: bool = False, scope: str = "open") -> None:
        del load_messages
        if self._cursor_load_thread is not None and self._cursor_load_thread.isRunning():
            self._cursor_reload_pending = scope
            self._show_cursor_loading("正在加载…")
            return
        self._show_cursor_loading("正在加载…")
        agent_id = self._cursor_agent_id
        thread = CursorLoadThread(
            self._client,
            project_id=self._cursor_project_id,
            agent_id=agent_id,
            scope=scope,
        )
        self._cursor_load_thread = thread
        self._retain_cursor_thread(thread)
        thread.connection_loaded.connect(self._on_cursor_connection)
        thread.projects_loaded.connect(self._on_cursor_projects)
        thread.conversations_loaded.connect(self._on_cursor_conversations)
        thread.agent_loaded.connect(self._on_cursor_agent)
        thread.messages_loaded.connect(self._on_cursor_messages)
        thread.failed.connect(self._on_cursor_failed)
        thread.finished.connect(self._on_cursor_load_finished)
        thread.start()

    @Slot()
    def _on_cursor_load_finished(self) -> None:
        pending = self._cursor_reload_pending
        self._cursor_reload_pending = None
        if pending is None or not self._is_cursor():
            return
        self._reload_cursor(scope=pending)

    @Slot(dict)
    def _on_cursor_connection(self, status: dict) -> None:
        if not self._is_cursor():
            return
        if not status.get("key_configured"):
            self._cursor_ready = False
            detail = str(status.get("detail") or "还没有配置 Cursor 密钥")
            self.lbl_status.setText(detail)
            self._append_system(detail)
            self._hide_cursor_loading()
            self._set_input_enabled(False)
            return
        self._cursor_ready = True
        self.lbl_status.setText("Cursor 已连接")
        self._set_input_enabled(True)

    @Slot(list)
    def _on_cursor_projects(self, items: list) -> None:
        if not self._is_cursor():
            return
        self._cursor_projects = list(items)
        self.conv_list.blockSignals(True)
        self.conv_list.clear()
        select_row = 0
        for row, item in enumerate(self._cursor_projects):
            name = str(item.get("name") or "未命名项目")
            status = str(item.get("status") or "")
            lw_item = QListWidgetItem(f"{name}\n{status}".strip())
            lw_item.setData(Qt.UserRole, item.get("id"))
            self.conv_list.addItem(lw_item)
            if item.get("id") == self._cursor_project_id:
                select_row = row
        if self.conv_list.count() > 0 and not self._cursor_project_id:
            self._cursor_project_id = str(self.conv_list.item(0).data(Qt.UserRole) or "")
            select_row = 0
        if self.conv_list.count() > 0:
            self.conv_list.setCurrentRow(select_row)
        self.conv_list.blockSignals(False)
        if self._cursor_project_id and self._cursor_conv_project != self._cursor_project_id:
            self._cursor_conv_project = self._cursor_project_id
            self._reload_cursor(scope="project")

    @Slot(dict)
    def _on_cursor_conversations(self, payload: dict) -> None:
        if not self._is_cursor():
            return
        items = payload.get("items") if isinstance(payload, dict) else []
        self._cursor_conversations = list(items) if isinstance(items, list) else []
        note = str(payload.get("note") or "") if isinstance(payload, dict) else ""
        if not self._cursor_agent_id and self._cursor_project_id:
            for item in self._cursor_projects:
                if item.get("id") == self._cursor_project_id and item.get("coordinator_agent_id"):
                    self._cursor_agent_id = str(item.get("coordinator_agent_id") or "")
                    break
        self.cursor_agent_list.blockSignals(True)
        self.cursor_agent_list.clear()
        select_row = -1
        for row, item in enumerate(self._cursor_conversations):
            name = str(item.get("name") or "未命名")
            status = str(item.get("status") or "")
            kind = "对话" if item.get("kind") == "chat" else "Agent"
            lw_item = QListWidgetItem(f"{kind} · {name}\n{status}".strip())
            lw_item.setData(Qt.UserRole, item.get("id"))
            self.cursor_agent_list.addItem(lw_item)
            if item.get("id") == self._cursor_agent_id:
                select_row = row
        if select_row >= 0:
            self.cursor_agent_list.setCurrentRow(select_row)
        self.cursor_agent_list.blockSignals(False)
        if note:
            self.lbl_status.setText(note)
        if self._cursor_agent_id:
            self.chat_view.clear()
            self._show_cursor_loading("正在加载对话…")
            self._start_cursor_stream(self._cursor_agent_id)
            self._reload_cursor(scope="agent")
        else:
            self._hide_cursor_loading()
        self._set_input_enabled(True)

    def _on_cursor_agent_selected(self, current: Optional[QListWidgetItem], _prev) -> None:
        if not self._is_cursor() or not current:
            return
        agent_id = str(current.data(Qt.UserRole) or "")
        if not agent_id or agent_id == self._cursor_agent_id:
            return
        self._cursor_agent_id = agent_id
        self._stop_cursor_stream()
        self.chat_view.clear()
        self._show_cursor_loading("正在加载对话…")
        self._start_cursor_stream(agent_id)
        self._reload_cursor(scope="agent")

    @Slot(dict)
    def _on_cursor_agent(self, agent: dict) -> None:
        if not self._is_cursor():
            return
        self._cursor_run_id = str(agent.get("latest_run_id") or self._cursor_run_id)
        run_status = str(agent.get("run_status") or "")
        self._cursor_busy = str(agent.get("status") or "") == "ACTIVE" or run_status in (
            "CREATING",
            "RUNNING",
            "WAITING_FOR_BACKGROUND_WORK",
        )
        project_name = ""
        project_status = ""
        for item in self._cursor_projects:
            if item.get("id") == self._cursor_project_id:
                project_name = str(item.get("name") or "")
                project_status = str(item.get("status") or "")
                break
        parts = []
        if project_name:
            parts.append(project_name + " " + project_status)
        parts.append(str(agent.get("name") or "Agent") + " " + str(agent.get("status") or ""))
        if agent.get("run_status"):
            parts.append("运行 " + str(agent.get("run_status")))
        self.lbl_status.setText(" · ".join(part.strip() for part in parts if part.strip()))
        self.btn_cursor_cancel.setEnabled(bool(self._cursor_run_id))
        self._hide_cursor_loading()

    @Slot(dict)
    def _on_cursor_messages(self, payload: dict) -> None:
        if not self._is_cursor():
            return
        messages = payload.get("messages") if isinstance(payload, dict) else []
        self.chat_view.clear()
        if not messages:
            self._append_system("这个对话还没有可显示的回复。发送一条消息开始。")
            return
        name = self._current_assistant_name()
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            text = str(msg.get("text") or "")
            if msg.get("role") == "assistant" and text:
                self.chat_view.append(self._render_assistant_static(text, "", name))
            elif text:
                self._append_system("运行状态：" + text)
        self._scroll_to_bottom()

    def _start_cursor_stream(self, agent_id: str) -> None:
        if self._cursor_stream_thread and self._cursor_stream_thread.isRunning():
            if getattr(self._cursor_stream_thread, "_agent_id", "") == agent_id:
                return
        self._stop_cursor_stream()
        self._cursor_stream_thread = CursorStreamThread(self._client, agent_id)
        self._retain_cursor_thread(self._cursor_stream_thread)
        self._cursor_stream_thread.event_received.connect(self._on_cursor_stream_event)
        self._cursor_stream_thread.failed.connect(self._on_cursor_stream_failed)
        self._cursor_stream_thread.start()

    @Slot(dict)
    def _on_cursor_stream_event(self, payload: dict) -> None:
        if not self._is_cursor():
            return
        event = str(payload.get("event") or "")
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        if event == "status":
            status = str(data.get("status") or "")
            if status:
                self.lbl_status.setText("状态 " + status)
                self._hide_cursor_loading()
            if status in ("FINISHED", "ERROR", "CANCELLED", "EXPIRED", "IDLE"):
                self._pending = False
                self._reply_done = True
                if self._reply_anchor is not None:
                    self._paint_live_reply()
                    self._finalize_live_reply()
                self._set_input_enabled(True)
            return
        if event == "assistant":
            text = str(data.get("text") or "")
            if not text:
                return
            if self._reply_anchor is None:
                self._begin_live_reply()
            self._reply_text = (self._reply_text + text) if self._reply_text else text
            self._reply_phase = "generating"
            self._reply_status = "正在回复"
            self._paint_live_reply()
            return
        if event == "thinking":
            self.lbl_status.setText("正在思考")
            return
        if event == "tool_call":
            name = str(data.get("name") or "工具")
            self.lbl_status.setText("工具 " + name)
            return
        if event == "error":
            self._on_cursor_failed(str(data.get("message") or "流式回复出错"))
            return
        if event == "done":
            self._pending = False
            self._set_input_enabled(True)

    @Slot(str)
    def _on_cursor_stream_failed(self, err: str) -> None:
        if not self._is_cursor():
            return
        self._hide_cursor_loading()
        self.lbl_status.setText("流式连接中断: " + err)

    def _on_save_cursor_key(self) -> None:
        if not self._is_cursor():
            return
        key = self.cursor_key_edit.text().strip()
        if not key:
            QMessageBox.information(self, "提示", "请先粘贴 API 密钥。")
            return
        self.btn_cursor_save_key.setEnabled(False)
        self.lbl_status.setText("正在保存密钥...")
        self._cursor_save_thread = CursorSaveKeyThread(self._client, key)
        self._retain_cursor_thread(self._cursor_save_thread)
        self._cursor_save_thread.finished_ok.connect(self._on_cursor_key_saved)
        self._cursor_save_thread.failed.connect(self._on_cursor_key_save_failed)
        self._cursor_save_thread.start()

    @Slot(dict)
    def _on_cursor_key_saved(self, status: dict) -> None:
        self.cursor_key_edit.clear()
        self.btn_cursor_save_key.setEnabled(True)
        if status.get("key_configured"):
            self._append_system("密钥已保存到本机。")
            self._reload_cursor()
            return
        self.lbl_status.setText("密钥没有保存成功")

    @Slot(str)
    def _on_cursor_key_save_failed(self, err: str) -> None:
        self.btn_cursor_save_key.setEnabled(True)
        self.lbl_status.setText("保存失败: " + err)
        QMessageBox.warning(self, "保存失败", err)

    def _send_cursor(self, text: str) -> None:
        if not self._cursor_ready:
            QMessageBox.information(self, "提示", "请先在上方粘贴并保存 Cursor API 密钥。")
            return
        if not (self._cursor_agent_id or self._cursor_project_id):
            QMessageBox.information(self, "提示", "请先选择一个项目。")
            return
        self.input_edit.clear()
        self._pending = True
        self._set_input_enabled(False)
        self._append_user(text)
        self._begin_live_reply()
        self.lbl_status.setText("发送中...")
        steer = self._cursor_busy
        self._cursor_send_thread = CursorSendThread(
            self._client,
            text,
            project_id="" if self._cursor_agent_id else self._cursor_project_id,
            agent_id=self._cursor_agent_id,
            steer=steer,
        )
        self._retain_cursor_thread(self._cursor_send_thread)
        self._cursor_send_thread.finished_ok.connect(self._on_cursor_sent)
        self._cursor_send_thread.failed.connect(self._on_cursor_failed)
        self._cursor_send_thread.start()
        if self._cursor_agent_id:
            self._start_cursor_stream(self._cursor_agent_id)

    @Slot(dict)
    def _on_cursor_sent(self, result: dict) -> None:
        self._cursor_agent_id = str(result.get("agent_id") or self._cursor_agent_id)
        self._cursor_run_id = str(result.get("run_id") or self._cursor_run_id)
        self.lbl_status.setText("已发送 · " + str(result.get("status") or result.get("delivery") or "等待回复"))
        self.btn_cursor_cancel.setEnabled(bool(self._cursor_run_id))
        if self._cursor_agent_id:
            self._start_cursor_stream(self._cursor_agent_id)

    @Slot(str)
    def _on_cursor_failed(self, err: str) -> None:
        self._hide_cursor_loading()
        self._pending = False
        if self._reply_anchor is None:
            self._begin_live_reply()
        self._reply_done = True
        self._reply_text = "错误: " + err
        self._reply_html = ""
        self._paint_live_reply()
        self._finalize_live_reply()
        self._set_input_enabled(True)
        self.lbl_status.setText("错误: " + err)

    def _on_cursor_cancel(self) -> None:
        if not self._cursor_agent_id or not self._cursor_run_id:
            return
        try:
            self._client.cursor_cancel(self._cursor_agent_id, self._cursor_run_id)
            self.lbl_status.setText("已请求停止")
        except Exception as exc:
            QMessageBox.warning(self, "停止失败", str(exc))

    def closeEvent(self, event) -> None:
        self._stop_cursor_stream()
        if self._session_thread and self._session_thread.isRunning():
            self._session_thread.cancel()
            self._session_thread.wait(1500)
        self._stop_poll()
        if self._active_assistant_id and (self._session_ready or self._connecting):
            try:
                self._client.stop_session(self._active_assistant_id)
            except Exception:
                pass
        super().closeEvent(event)
