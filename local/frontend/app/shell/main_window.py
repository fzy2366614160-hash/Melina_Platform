import os
import re
from html import escape
from typing import Any, Dict, List, Optional

from PySide2.QtCore import QEasingCurve, QPoint, QSize, Qt, QThread, Signal, QVariantAnimation, QTimer
from PySide2.QtGui import QColor, QFont, QIcon, QTextCharFormat, QTextCursor
from PySide2.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.common.agent import AgentService
from app.common.shell_palette import install_dark_surface
from app.common.typography import FONT_BODY, FONT_XS, font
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
from app.common.agent.refresh_dispatch import dispatch_desktop_refresh, normalize_refresh_apps
from app.common.storage import JsonStorage
from app.common.task_backend_client import TaskBackendClient
from app.common.widgets.agent_conversation_ui import AgentConversationToolbar, attach_message_context_menu
from app.common.widgets.chat_scroll_follow import ChatScrollFollow
from app.common.widgets.insight_style_loading import (
    InsightStyleLoadingCenter,
    InsightStyleLoadingRow,
    NavLoadingFadeController,
)
from app.shell.right_panel_web_mode import RightPanelWebModeController, web_panel_storage_key
from app.shell.shell_layout_prefs import (
    LEFT_MIN as SHELL_LEFT_MIN,
    load_shell_layout,
    save_collapsed,
    save_right_size,
    split_open_sizes,
)


_NAV_LOAD_TITLES: Dict[str, str] = {
    "personal": "加载个人系统",
    "task_mgmt": "加载任务管理",
    "work_system": "加载工作系统",
    "stock": "加载预算开支",
    "llm_chat": "加载模型对话",
    "scratchpad": "加载文档",
    "knowledge": "加载知识库",
    "news": "加载洞察天下",
    "english_learning": "加载英语学习",
    "english_mini": "加载英语小窗",
    "memo": "加载备忘录",
    "ppt_studio": "加载 PPT Studio",
    "code_camp": "加载代码训练营",
    "dog_watch": "加载狗子监控",
}


def _chat_bubble_html(inner: str, *, user: bool, bg: str) -> str:
    """Qt 富文本不认 span 的圆角和 max-width，用表格单元格才是独立气泡。"""
    if user:
        row = (
            f'<td width="28%"></td>'
            f'<td bgcolor="{bg}" style="padding:12px 14px; color:#e2e8f0;">{inner}</td>'
        )
    else:
        row = (
            f'<td bgcolor="{bg}" style="padding:12px 14px; color:#e2e8f0;">{inner}</td>'
            f'<td width="28%"></td>'
        )
    return f'<table width="100%" cellspacing="0" cellpadding="4"><tr>{row}</tr></table>'


class _AppPrepareThread(QThread):
    """后台准备应用数据，避免阻塞 UI。"""

    finished_payload = Signal(str, object)
    failed = Signal(str, str)

    def __init__(
        self,
        app_id: str,
        storage: JsonStorage,
        task_backend: TaskBackendClient,
    ) -> None:
        super().__init__()
        self._app_id = app_id
        self._storage = storage
        self._task_backend = task_backend

    def run(self) -> None:
        try:
            payload: Dict[str, Any] = {}
            aid = self._app_id
            if aid in ("task_mgmt", "work_system"):
                latest = self._task_backend.load_tasks()
                if latest is not None:
                    payload["tasks_data"] = latest
            elif aid == "stock":
                payload["budget_data"] = self._storage.load_budget_data()
            elif aid == "scratchpad":
                payload["notebook_workspace"] = self._storage.load_notebook_workspace()
            elif aid == "english_learning":
                payload["english_learning_workspace"] = self._storage.load_english_learning_workspace()
            elif aid == "knowledge":
                payload["knowledge_data"] = self._storage.load_knowledge_tree()
            elif aid == "memo":
                payload["memo_tags"] = self._storage.load_memo_tags()
            elif aid == "ppt_studio":
                payload["ppt_studio_workspace"] = self._storage.load_ppt_studio_workspace()
            self.finished_payload.emit(aid, payload)
        except Exception as e:
            self.failed.emit(self._app_id, str(e))


class _HomeChatThread(QThread):
    success = Signal(str, object, object)
    error = Signal(str)
    progress = Signal(object)
    cancelled = Signal()

    def __init__(self, model_cfg: Dict[str, str], role_cfg: Dict[str, Any], memory: List[Dict[str, str]], text: str, project_root: str, stats: Dict[str, Any], app_id: str = "home", document_context: Optional[Dict[str, str]] = None) -> None:
        super().__init__()
        self._model_cfg = model_cfg
        self._role_cfg = dict(role_cfg or {})
        self._memory = list(memory)
        self._text = text
        self._project_root = project_root
        self._stats = dict(stats or {})
        self._app_id = str(app_id or "home")
        self._document_context = dict(document_context or {})
        self._cancel_requested = False

    def request_cancel(self) -> None:
        self._cancel_requested = True

    def _is_cancelled(self) -> bool:
        return bool(self._cancel_requested)

    def run(self) -> None:
        try:
            if self._is_cancelled():
                self.cancelled.emit()
                return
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
            ctx_block = ""
            title = str(self._document_context.get("title") or "").strip()
            plain = str(self._document_context.get("plain_text") or "").strip()
            chat_key = str(self._document_context.get("chat_key") or "").strip()
            scope_id = str(self._document_context.get("scope_folder_id") or "").strip()
            scope_title = str(self._document_context.get("scope_folder_title") or "").strip()
            scope_tree = str(self._document_context.get("scope_tree_json") or "").strip()
            partition = str(self._document_context.get("notebook_partition") or "").strip()
            if scope_id:
                zone = {"knowledge": "知识库", "wengao": "文稿", "memo": "备忘录"}.get(partition, "")
                ctx_block = (
                    f"\n\n【当前作用域文件夹】\n"
                    f"- 标识: folder:{scope_id}\n"
                    f"- 标题: {scope_title or '未命名'}\n"
                )
                if zone:
                    ctx_block += f"- 分区: {zone}\n"
                if scope_tree:
                    ctx_block += f"- 目录摘要:\n{scope_tree[:3000]}\n"
            if chat_key.startswith("nb:") or chat_key.startswith("scratch:"):
                ctx_block += (
                    f"\n【当前打开的文稿】\n"
                    f"- 标识: {chat_key}\n"
                    f"- 标题: {title or '未命名'}\n"
                    f"- 正文摘录:\n{plain or '(空)'}"
                )
            if chat_key.startswith("cc:"):
                track = str(self._document_context.get("track") or "")
                track_label = {
                    "home": "首页",
                    "language": "语言训练",
                    "practice": "算法与场景",
                    "algorithm": "算法",
                    "scenario": "场景",
                }.get(track, "代码训练营")
                ctx_block += (
                    f"\n【代码训练营当前上下文】\n"
                    f"- 轨道: {track_label}\n"
                    f"- 范围: {scope_title or '未选择'}\n"
                    f"- 标题: {title or '未打开'}\n"
                    f"- 内容:\n{plain[:6000] or '(空)'}"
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
                role_id=str(self._role_cfg.get("id", "") or "sys_home_butler"),
            )

            def _progress(payload: Any) -> None:
                self.progress.emit(payload)

            ans, new_stats, meta = agent.chat(
                history=self._memory,
                user_input=self._text,
                progress_callback=_progress,
                cancel_check=self._is_cancelled,
            )
            meta = dict(meta or {})
            if meta.get("cancelled"):
                self.cancelled.emit()
                return
            meta["scene"] = "主页助手"
            self.success.emit(ans, meta, new_stats)
        except Exception as e:
            self.error.emit(str(e))


class _NavButton(QPushButton):
    doubleClicked = Signal()

    def mouseDoubleClickEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self.doubleClicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


# 上一实现：侧栏总宽约 280、按钮宽约 264。现：侧栏再缩 20%、按钮宽再缩 25%；
# 左右边距各为侧栏宽度 2.5%（通过 side_outer 水平 margin 实现）
_SIDEBAR_REF_W = 280
_NAV_BTN_REF_W = 264
SIDEBAR_WIDTH_EXPANDED = int(round(_SIDEBAR_REF_W * 0.8))  # 224
NAV_BTN_WIDTH_EXPANDED = int(round(_NAV_BTN_REF_W * 0.75))  # 198
SIDEBAR_PAD_H_EXPANDED = max(1, round(SIDEBAR_WIDTH_EXPANDED * 0.025))  # 2.5% × 侧栏宽

NAV_BTN_HEIGHT_EXPANDED = 48
NAV_FONT_PX_EXPANDED = FONT_BODY
NAV_ICON_PX_EXPANDED = max(32, int(round(36 * 1.1)))  # 40

# 进入应用：仅保留图标，无按钮底/边框；侧栏宽度紧贴图标
NAV_ICON_PX_COLLAPSED = int(round(36 * 1.3))
NAV_SQUARE_SIDE = NAV_ICON_PX_COLLAPSED + 8
# 收起态直接加宽栏位（而非靠 margin），保证图标列可见宽度更大
SIDEBAR_WIDTH_COLLAPSED = max(40, NAV_SQUARE_SIDE + 24)

# 导航按钮间距（固定）
NAV_BUTTON_SPACING_PX = 15

# 无自定义图标时的占位字符（与 apps.json 顺序对应）
_APP_ID_ICONS: Dict[str, str] = {
    "home": "⌂",
    "personal": "◐",
    "llm_chat": "◆",
    "task_mgmt": "▣",
    "work_system": "◫",
    "memo": "✎",
    "stock": "◈",
    "news": "◎",
    "scratchpad": "▤",
    "english_learning": "A",
    "ppt_studio": "▥",
    "code_camp": "{ }",
    "web_agent": "🌐",
    "english_mini": "✦",
    "dog_watch": "◉",
}
_NAV_APP_ORDER = [
    "personal",
    "work_system",
    "task_mgmt",
    "stock",
    "llm_chat",
    "web_agent",
    "scratchpad",
    "english_learning",
    "english_mini",
    "code_camp",
    "ppt_studio",
    "news",
    "dog_watch",
]
_NAV_TITLE_OVERRIDE: Dict[str, str] = {
    "work_system": "工作系统",
    "stock": "开支预算管理",
    "scratchpad": "文档",
    "news": "洞察天下",
    "ppt_studio": "PPT Studio",
    "code_camp": "代码训练营",
    "web_agent": "网页 Agent",
    "english_mini": "英语小窗",
}


class _ShellRightHost(QWidget):
    """右侧对话栏。sizeHint 跟着拖出来的宽度走，避免一松手就被弹回。"""

    def __init__(self, pref_w: int, parent=None) -> None:
        super().__init__(parent)
        self._pref_w = max(280, int(pref_w))

    def note_width(self, width: int) -> None:
        self._pref_w = max(280, int(width))

    def sizeHint(self):  # type: ignore[override]
        base = QWidget.sizeHint(self)
        return QSize(self._pref_w, max(200, base.height()))

    def minimumSizeHint(self):  # type: ignore[override]
        return QSize(280, 160)


class MainWindow(QMainWindow):
    def __init__(self, project_root: str) -> None:
        super().__init__()
        self.storage = JsonStorage(project_root)
        self.home_chat = self.storage.load_home_chat()
        self.home_chat_config = self.storage.load_home_chat_config()
        self.config = self.storage.load_config()
        self.stats = self.storage.load_stats()
        self.models = self.storage.load_models()
        self.roles = self.storage.load_roles()
        self.system_roles = self.storage.load_system_roles()
        self.system_role_chats = self.storage.load_system_role_chats()
        self.memo_tags = self.storage.load_memo_tags()
        self._task_backend = TaskBackendClient()
        # 启动时先读本地 backend/data，避免阻塞在 melina 网络请求上；打开任务管理时再拉后端。
        self.tasks_data = self.storage.load_tasks()
        print("[MainWindow] 任务数据：启动使用本地缓存，打开任务管理时同步后端。")
        self.budget_data = self.storage.load_budget_data_from_disk()
        self.apps = self.storage.load_apps()
        self.notebook_workspace = self.storage.load_notebook_workspace()
        self.english_learning_workspace = self.storage.load_english_learning_workspace()
        from app.apps.english_learning.word_link_sync import bind as bind_word_links

        bind_word_links(self.storage, self.english_learning_workspace)
        self.ppt_studio_workspace = self.storage.load_ppt_studio_workspace()
        # 占位；首次打开「洞察天下」时由子窗口在后台线程拉取已入库数据，避免阻塞 UI。
        self.global_observatory: Dict[str, Any] = {"version": 1, "roots": [], "items": []}
        self._home_chat_thread: Optional[_HomeChatThread] = None
        self._pending_home_text: str = ""
        self._home_scroll_anim: Optional[QVariantAnimation] = None
        self._chat_scroll_follow: Optional[ChatScrollFollow] = None
        self._chat_mode: str = "platform"  # platform | web
        self._web_mode: Optional[RightPanelWebModeController] = None
        self._trace_expanded: Dict[int, bool] = {}
        self._live_trace_line: str = ""
        self._live_trace_steps: List[str] = []
        self._live_think: str = ""
        self._home_live_anchor: Optional[int] = None
        self._home_live_text: str = ""
        self._home_chat_owner_key: str = ""
        self._live_dirty = False
        self._live_painting = False
        self._live_paint_timer = QTimer(self)
        self._live_paint_timer.setInterval(80)
        self._live_paint_timer.timeout.connect(self._flush_live_paint)

        self._sidebar_collapsed = False
        _layout_prefs = load_shell_layout()
        self._global_chat_sidebar_collapsed = bool(_layout_prefs.get("collapsed"))
        self._shell_right_width = int(_layout_prefs.get("right_width") or 360)
        self._shell_right_ratio = float(_layout_prefs.get("right_ratio") or 0.0)
        self._shell_splitter_user_sized = bool(self._shell_right_ratio > 0.05)
        self._shell_applying = False
        self._shell_user_dragging = False
        self._shell_save_timer = QTimer(self)
        self._shell_save_timer.setSingleShot(True)
        self._shell_save_timer.timeout.connect(self._persist_shell_splitter)
        self._shell_drag_timer = QTimer(self)
        self._shell_drag_timer.setSingleShot(True)
        self._shell_drag_timer.timeout.connect(self._end_shell_drag)
        self._active_nav_id = "home"
        self._nav_buttons: Dict[str, QPushButton] = {}
        self._app_pages: Dict[str, QWidget] = {}
        self._llm_window_holder: Optional[Any] = None
        self._sidebar_anim: Optional[QVariantAnimation] = None
        self._nav_transition_busy = False
        self._nav_prepare_thread: Optional[_AppPrepareThread] = None
        self._nav_loading_fade: Optional[NavLoadingFadeController] = None
        self._screen_changed_connected = False

        from app.common.product_access_loader import client_version

        self.setWindowTitle(f"我的个人工具主页  {client_version()}")
        self.resize(1920, 1080)
        self.setMinimumSize(1400, 800)
        self.setObjectName("MainShellWindow")

        self._build_ui()
        self._apply_styles()
        self._apply_dark_palette()
        self._render_home_chat()
        self._connect_screen_changed()
        self._refresh_memo_tab()
        self._update_nav_styles()
        self._stack.setCurrentWidget(self._page_home)
        self._layout_content_splitter_for_app(self._active_nav_id, reason="init")
        self._schedule_chat_toggle_reposition()

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("MainShellRoot")
        self.setCentralWidget(root)
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # —— 左侧应用栏 ——
        self._sidebar_frame = QFrame()
        self._sidebar_frame.setFixedWidth(SIDEBAR_WIDTH_EXPANDED)
        self._sidebar_frame.setObjectName("sidebarFrame")
        self._side_outer = QVBoxLayout(self._sidebar_frame)
        self._side_outer.setContentsMargins(SIDEBAR_PAD_H_EXPANDED, 14, SIDEBAR_PAD_H_EXPANDED, 14)
        self._side_outer.setSpacing(0)

        self._nav_title = QLabel("应用")
        self._nav_title.setObjectName("sidebarTitle")
        self._side_outer.addWidget(self._nav_title)

        # 垂直居中：上下 stretch，中间为按钮列（图标间距固定 15px）
        self._nav_center_wrap = QWidget()
        nav_center_lay = QVBoxLayout(self._nav_center_wrap)
        nav_center_lay.setContentsMargins(0, 0, 0, 0)
        nav_center_lay.setSpacing(0)
        nav_center_lay.addStretch(1)
        self._nav_buttons_column = QWidget()
        self._nav_layout = QVBoxLayout(self._nav_buttons_column)
        self._nav_layout.setContentsMargins(0, 0, 0, 0)
        self._nav_layout.setSpacing(NAV_BUTTON_SPACING_PX)
        nav_center_lay.addWidget(self._nav_buttons_column, 0, Qt.AlignHCenter)
        nav_center_lay.addStretch(1)
        self._side_outer.addWidget(self._nav_center_wrap, 1)

        # 主页
        btn_home = self._make_nav_button("home", "主页", _APP_ID_ICONS["home"])
        self._nav_layout.addWidget(btn_home)
        self._nav_buttons["home"] = btn_home

        app_map: Dict[str, Dict[str, Any]] = {}
        for app in self.apps:
            aid = str(app.get("id", ""))
            if aid:
                app_map[aid] = app
        ordered_apps: List[Dict[str, Any]] = []
        for aid in _NAV_APP_ORDER:
            if aid in app_map:
                ordered_apps.append(app_map[aid])
        for app in self.apps:
            aid = str(app.get("id", ""))
            if aid and aid not in _NAV_APP_ORDER and aid != "memo":
                ordered_apps.append(app)

        for app in ordered_apps:
            aid = str(app.get("id", ""))
            title = _NAV_TITLE_OVERRIDE.get(aid, str(app.get("title", "应用")))
            icon = _APP_ID_ICONS.get(aid, "•")
            btn = self._make_nav_button(aid, title, icon)
            self._nav_layout.addWidget(btn)
            self._nav_buttons[aid] = btn

        from app.common.typography import FONT_BODY, button_css, font

        self._account_btn = QPushButton("账号")
        self._account_btn.setFont(font(FONT_BODY))
        self._account_btn.setMinimumHeight(int(FONT_BODY * 1.6 + 12))
        self._account_btn.setStyleSheet(button_css(
            FONT_BODY, "#e2e8f0", bg="transparent", border="1px solid #334155", padding="6px 10px",
        ))
        self._account_btn.clicked.connect(self._open_account)
        self._data_btn = QPushButton("数据")
        self._data_btn.setFont(font(FONT_BODY))
        self._data_btn.setMinimumHeight(int(FONT_BODY * 1.6 + 12))
        self._data_btn.setStyleSheet(button_css(
            FONT_BODY, "#e2e8f0", bg="transparent", border="1px solid #334155", padding="6px 10px",
        ))
        self._data_btn.clicked.connect(self._open_local_data)
        self._menu_btn = QPushButton("菜单")
        self._menu_btn.setFont(font(FONT_BODY))
        self._menu_btn.setMinimumHeight(int(FONT_BODY * 1.6 + 12))
        self._menu_btn.setStyleSheet(button_css(
            FONT_BODY, "#e2e8f0", bg="transparent", border="1px solid #334155", padding="6px 10px",
        ))
        self._menu_btn.clicked.connect(self._open_menu_settings)
        self._logout_btn = QPushButton("退出")
        self._logout_btn.setFont(font(FONT_BODY))
        self._logout_btn.setMinimumHeight(int(FONT_BODY * 1.6 + 12))
        self._logout_btn.setStyleSheet(button_css(
            FONT_BODY, "#e2e8f0", bg="transparent", border="1px solid #334155", padding="6px 10px",
        ))
        self._logout_btn.clicked.connect(self._logout)
        self._side_outer.addWidget(self._data_btn)
        self._side_outer.addWidget(self._menu_btn)
        self._side_outer.addWidget(self._account_btn)
        self._side_outer.addWidget(self._logout_btn)
        self._apply_page_access()

        root_layout.addWidget(self._sidebar_frame, 0)

        # —— 中间 + 右侧 ——
        self._content_splitter = QSplitter(Qt.Horizontal)
        self._content_splitter.setObjectName("ShellContentSplit")
        self._content_splitter.setHandleWidth(6)
        self._content_splitter.setStyleSheet(
            "QSplitter#ShellContentSplit::handle { background:#1e2937; }"
            "QSplitter#ShellContentSplit::handle:hover { background:#334155; }"
        )
        self._stack = QStackedWidget()

        self._main_left_wrap = QWidget()
        _ml = QHBoxLayout(self._main_left_wrap)
        _ml.setContentsMargins(0, 0, 0, 0)
        _ml.setSpacing(0)
        _ml.addWidget(self._stack, 1)

        # 悬浮按钮挂在中央根容器上，实现“半嵌入边界且不被遮挡”
        self._btn_global_chat_toggle = QPushButton("<", root)
        self._btn_global_chat_toggle.setFixedSize(28, 28)
        self._btn_global_chat_toggle.setCursor(Qt.PointingHandCursor)
        self._btn_global_chat_toggle.setToolTip("收起 / 展开右侧对话栏（任务管理等应用）")
        self._btn_global_chat_toggle.setFont(font(FONT_BODY, bold=True))
        self._btn_global_chat_toggle.setStyleSheet(
            "QPushButton { background:#1e3a5f; color:#e2e8f0; border:1px solid #334155; border-radius:14px; "
            "padding:0; }"
            "QPushButton:hover { background:#2563eb; color:white; }"
        )
        self._btn_global_chat_toggle.clicked.connect(self._on_global_chat_toggle_clicked)
        self._btn_global_chat_toggle.raise_()

        self._content_splitter.addWidget(self._main_left_wrap)
        self._content_splitter.setStretchFactor(0, 1)

        self._page_home = QWidget()
        middle_layout = QVBoxLayout(self._page_home)
        middle_layout.setContentsMargins(14, 14, 14, 14)
        self.welcome_label = QLabel("欢迎回来，今天也高效完成你的任务。")
        self.welcome_label.setWordWrap(True)
        middle_layout.addWidget(self.welcome_label, 0)
        self.tabs = QTabWidget()
        self.memo_tab = QWidget()
        memo_layout = QVBoxLayout(self.memo_tab)
        self.memo_list = QListWidget()
        memo_layout.addWidget(self.memo_list)
        self.tabs.addTab(self.memo_tab, "备忘录")
        middle_layout.addWidget(self.tabs, 2)
        self.bottom_blank = QWidget()
        middle_layout.addWidget(self.bottom_blank, 1)

        self._stack.addWidget(self._page_home)
        self._app_pages["home"] = self._page_home

        self._page_nav_loading = QWidget()
        self._page_nav_loading.setStyleSheet("background-color:#06142a;")
        _nv = QVBoxLayout(self._page_nav_loading)
        _nv.setContentsMargins(0, 0, 0, 0)
        _nv.addStretch(2)
        self._nav_loading_center = InsightStyleLoadingCenter()
        _nv.addWidget(self._nav_loading_center, 0, Qt.AlignHCenter)
        _nh = QHBoxLayout()
        _nh.addStretch(1)
        self._nav_loading_row = InsightStyleLoadingRow()
        _nh.addWidget(self._nav_loading_row, 0)
        _nh.addStretch(1)
        _nv.addLayout(_nh)
        _nv.addStretch(3)
        self._stack.addWidget(self._page_nav_loading)
        self._nav_loading_fade = NavLoadingFadeController(self._page_nav_loading)

        self.right_panel = _ShellRightHost(self._shell_right_width)
        self.right_panel.setObjectName("ShellRightPanel")
        self.right_panel.setStyleSheet(
            "#ShellRightPanel { background:#0B1220; border:none; }"
            "#ShellRightPanel QComboBox { background:#0F172A; color:#E2E8F0; "
            "border:1px solid #334155; border-radius:8px; padding:4px 10px; min-height:36px; }"
            "#ShellRightPanel QComboBox QAbstractItemView { background:#111827; color:#E2E8F0; "
            "selection-background-color:#1D4ED8; }"
            "#ShellRightPanel QComboBox::drop-down { border:none; width:22px; }"
            "#ShellRightPanel QLabel { color:#E2E8F0; background:transparent; border:none; }"
        )
        right_layout = QVBoxLayout(self.right_panel)
        right_layout.setContentsMargins(14, 14, 14, 14)

        self._agent_chat_container = QWidget()
        self._agent_chat_layout = QVBoxLayout(self._agent_chat_container)
        self._agent_chat_layout.setContentsMargins(0, 0, 0, 0)
        self._agent_chat_layout.setSpacing(8)
        self._agent_chat_sidebar_layout = right_layout
        self._ppt_in_edit_mode = False

        self._chat_caption = QLabel("系统角色对话（非“模型对话”页）")
        self._chat_caption.setFont(font(FONT_BODY))
        self._agent_chat_layout.addWidget(self._chat_caption)
        model_row = QHBoxLayout()
        role_caption = QLabel("当前应用角色")
        role_caption.setFont(font(FONT_XS))
        model_row.addWidget(role_caption)
        self.default_model_combo = QComboBox()
        self.default_model_combo.setFont(font(FONT_BODY))
        self.default_model_combo.setMinimumHeight(40)
        self.default_model_combo.setEnabled(False)
        model_row.addWidget(self.default_model_combo, 1)
        self.fixed_role_label = QLabel("角色：未设置")
        self.fixed_role_label.setStyleSheet("color:#93c5fd;")
        model_row.addWidget(self.fixed_role_label, 0)
        self._agent_chat_layout.addLayout(model_row)

        mode_row = QHBoxLayout()
        self.btn_web_mode = QPushButton("转入网页对话模式")
        self.btn_web_mode.setCursor(Qt.PointingHandCursor)
        self.btn_web_mode.setStyleSheet(
            "QPushButton { background:#1e293b; color:#e2e8f0; border:1px solid #334155; "
            f"border-radius:8px; padding:8px 12px; font-size:{FONT_XS}px; min-height:44px; }}"
            "QPushButton:hover { background:#334155; }"
        )
        self.btn_web_mode.clicked.connect(self._toggle_web_chat_mode)
        mode_row.addWidget(self.btn_web_mode, 0)
        self.web_assistant_combo = QComboBox()
        self.web_assistant_combo.setVisible(False)
        self.web_assistant_combo.currentIndexChanged.connect(self._on_web_assistant_changed)
        mode_row.addWidget(self.web_assistant_combo, 1)
        self.web_mode_status = QLabel("")
        self.web_mode_status.setStyleSheet(f"color:#94a3b8; font-size:{FONT_XS}px;")
        self.web_mode_status.setVisible(False)
        mode_row.addWidget(self.web_mode_status, 0)
        self._agent_chat_layout.addLayout(mode_row)

        self._conv_toolbar = AgentConversationToolbar(self)
        self._conv_toolbar.conversationChanged.connect(self._on_agent_conversation_changed)
        self._agent_chat_layout.addWidget(self._conv_toolbar, 0)
        self.chat_view = QTextBrowser()
        self.chat_view.setReadOnly(True)
        self.chat_view.setOpenExternalLinks(False)
        self.chat_view.anchorClicked.connect(self._on_chat_anchor_clicked)
        attach_message_context_menu(
            self.chat_view,
            get_messages=lambda: get_active_messages(self._get_agent_bucket()),
            on_delete_message=self._on_delete_chat_message,
            on_toggle_exclude=self._on_toggle_chat_message_exclude,
        )
        self._chat_scroll_follow = ChatScrollFollow(self.chat_view, self)
        self._agent_chat_layout.addWidget(self.chat_view, 4)
        bottom = QHBoxLayout()
        self.user_input = QPlainTextEdit()
        self.user_input.setFont(font(FONT_BODY))
        self.user_input.setPlaceholderText("输入消息后点击发送")
        self.user_input.setMinimumHeight(int(FONT_BODY * 1.6) + 16)
        self.user_input.setMaximumHeight(120)
        self.btn_send = QPushButton("发送")
        self.btn_send.setFont(font(FONT_BODY))
        self.btn_send.setMinimumHeight(42)
        self.btn_send.setStyleSheet(
            "QPushButton { background:#2563eb; color:#ffffff; border:none; border-radius:8px; padding:8px 16px; }"
            "QPushButton:hover { background:#1d4ed8; }"
        )
        self.btn_send.clicked.connect(self._on_send_or_stop)
        bottom.addWidget(self.user_input, 1)
        bottom.addWidget(self.btn_send)
        self._agent_chat_layout.addLayout(bottom, 1)

        self._web_mode = RightPanelWebModeController(self)
        self._web_mode.bind_chat_view(self.chat_view, self, scroll_follow=self._chat_scroll_follow)
        self._web_mode.statusChanged.connect(self._on_web_mode_status)
        self._web_mode.sessionReadyChanged.connect(self._on_web_session_ready)
        self._web_mode.busyChanged.connect(lambda busy: self.btn_send.setEnabled(not busy))
        self._web_mode.chatFinished.connect(self._on_web_chat_finished)
        self._web_mode.chatFailed.connect(self._on_web_chat_failed)

        self._install_right_modes()
        right_layout.addWidget(self._agent_chat_container, 1)

        self._content_splitter.addWidget(self.right_panel)
        self._content_splitter.setSizes([1100, self._shell_right_width])
        self._content_splitter.setStretchFactor(0, 1)
        self._content_splitter.setStretchFactor(1, 0)
        self._content_splitter.setCollapsible(0, False)
        self._content_splitter.setCollapsible(1, True)
        self._content_splitter.splitterMoved.connect(self._on_content_splitter_moved)

        root_layout.addWidget(self._content_splitter, 1)

        self._refresh_default_model_select()
        self._refresh_global_chat_context()

    def _install_right_modes(self) -> None:
        from app.common.typography import button_css

        bar = QWidget()
        bar.setObjectName("RightChatModeBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self._right_mode = "chat"
        self._mode_buttons = {}
        self._digital_human = None
        self._today_board = None
        self._digital_human_boot = False
        for key, label in (("chat", "对话"), ("digital", "数字人"), ("today", "今日")):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFont(font(FONT_BODY))
            btn.setFixedHeight(36)
            btn.setStyleSheet(
                button_css(FONT_BODY, "#E2E8F0", bg="#1E293B", border="1px solid #334155")
                + "QPushButton:checked { background:#1D4ED8; color:#FFFFFF; }"
            )
            btn.clicked.connect(lambda _checked=False, mode=key: self._set_right_mode(mode))
            self._mode_buttons[key] = btn
            row.addWidget(btn, 1)
        self._mode_buttons["chat"].setChecked(True)
        self._agent_chat_layout.insertWidget(0, bar)

    def _make_digital_human(self):
        from app.shell.digital_human_stage import DigitalHumanStage

        stage = DigitalHumanStage(self.storage.data_dir, self._agent_chat_container)
        stage.personaChanged.connect(self._on_digital_persona_changed)
        return stage

    def _make_today_board(self):
        from app.shell.today_board_panel import TodayBoardPanel

        return TodayBoardPanel(self.storage, self._agent_chat_container, task_backend=self._task_backend)

    def _ensure_side_panels(self) -> None:
        if self._digital_human is None:
            self._digital_human = self._make_digital_human()
            self._digital_human.setVisible(self._right_mode == "digital")
            self._agent_chat_layout.insertWidget(2, self._digital_human, 2)
        if self._today_board is None:
            self._today_board = self._make_today_board()
            self._today_board.setVisible(self._right_mode == "today")
            self._agent_chat_layout.addWidget(self._today_board, 1)

    def _boot_digital_human(self) -> None:
        self._ensure_side_panels()
        if self._digital_human is not None:
            self._digital_human.start_async_load()

    def refresh_today_board(self) -> None:
        board = getattr(self, "_today_board", None)
        if board is not None:
            board.reload()

    def _apply_day_board_from_chat(self, text: str) -> None:
        from app.apps.tasks.day_board_bridge import day_board
        from app.common.tasks_store import load_tasks_data, save_tasks_data

        data, _src = load_tasks_data(self.storage, self._task_backend)
        if not isinstance(data, dict):
            return
        result = day_board().apply_user_text(data, text)
        if not result.get("changed"):
            return
        save_tasks_data(self.storage, data, self._task_backend)
        self.refresh_today_board()

    def _set_right_mode(self, mode: str) -> None:
        self._ensure_side_panels()
        self._right_mode = mode if mode in ("chat", "digital", "today") else "chat"
        for key, btn in self._mode_buttons.items():
            btn.setChecked(key == self._right_mode)
        today = self._right_mode == "today"
        digital = self._right_mode == "digital"
        self._chat_caption.setVisible(not today)
        self.chat_view.setVisible(not today)
        self.user_input.setVisible(not today)
        self.btn_send.setVisible(not today)
        self._conv_toolbar.setVisible(not today)
        self.btn_web_mode.setVisible(not today and not digital)
        if self._digital_human is not None:
            self._digital_human.setVisible(digital)
        if self._today_board is not None:
            self._today_board.setVisible(today)
            if today:
                self._today_board.reload()
        if not today:
            self._refresh_global_chat_context()

    def _is_digital_chat(self) -> bool:
        return getattr(self, "_right_mode", "chat") == "digital"

    def _chat_app_id(self) -> str:
        return "digital_human" if self._is_digital_chat() else str(self._active_nav_id or "home")

    def _digital_role_cfg(self) -> Optional[Dict[str, Any]]:
        persona = getattr(self, "_digital_persona", None) or {}
        wanted = [str(persona.get("role_id") or ""), "sys_personal_butler", "sys_home_butler"]
        for rid in wanted:
            for x in self.system_roles:
                if rid and str(x.get("id", "")) == rid:
                    return x
        return self.system_roles[0] if self.system_roles else None

    def _on_digital_persona_changed(self, persona: object) -> None:
        self._digital_persona = dict(persona) if isinstance(persona, dict) else {}
        if self._is_digital_chat():
            self._refresh_global_chat_context()

    def open_digital_human(self) -> None:
        if self._global_chat_sidebar_collapsed:
            self._on_global_chat_toggle_clicked()
        if self._chat_mode == "web":
            self._exit_web_chat_mode()
        self._set_right_mode("digital")

    def ask_agent(self, text: str) -> None:
        """不进具体应用，直接交给当前数字人管家去办。"""
        if str(self._active_nav_id or "") == "personal":
            self.ask_personal(text)
            return
        self.open_digital_human()
        if self._home_chat_thread is not None and self._home_chat_thread.isRunning():
            self.user_input.setPlainText(text)
            return
        self.user_input.setPlainText(text)
        self.send_message()

    def ask_personal(self, text: str) -> None:
        """个人系统页内交代管家，不把右侧栏展开。"""
        raw = str(text or "").strip()
        if not raw:
            return
        if self._home_chat_thread is not None and self._home_chat_thread.isRunning():
            page = self._app_pages.get("personal")
            if page is not None and hasattr(page, "show_status"):
                page.show_status("管家还在处理上一条。")
            return
        role_cfg = next(
            (x for x in self.system_roles if str(x.get("id", "")) == "sys_personal_butler"),
            None,
        ) or self._digital_role_cfg()
        if not role_cfg:
            return
        model = self._model_for_system_role(role_cfg)
        if not model or not str(model.get("api_key", "")).strip():
            self.models = self.storage.load_models()
            model = self._model_for_system_role(role_cfg)
        if not model or not str(model.get("api_key", "")).strip():
            page = self._app_pages.get("personal")
            if page is not None and hasattr(page, "show_status"):
                page.show_status("还没有可用的模型密钥。到模型管理里填写并保存。")
            return
        self._home_chat_thread = _HomeChatThread(
            {
                "id": str(model.get("id", "") or ""),
                "display_name": str(model.get("display_name", "") or ""),
                "model_name": str(model.get("model_name", "qwen-plus")),
                "base_url": str(model.get("base_url", "") or ""),
                "api_key": str(model.get("api_key", "") or ""),
                "temperature": str(float(self.home_chat_config.get("temperature", 0.7))),
            },
            role_cfg,
            [],
            raw,
            self.storage.base_dir,
            self.stats,
            app_id="personal",
            document_context={},
        )
        self._home_chat_thread.success.connect(self._on_personal_agent_done)
        self._home_chat_thread.error.connect(self._on_personal_agent_error)
        self._home_chat_thread.finished.connect(self._on_home_chat_finished)
        self._home_chat_thread.start()
        page = self._app_pages.get("personal")
        if page is not None and hasattr(page, "show_status"):
            page.show_status("已交给管家，处理完会刷新这一页。")

    def _on_personal_agent_done(self, answer: str, meta: Dict[str, Any], new_stats: Dict[str, Any]) -> None:
        self.stats = new_stats if isinstance(new_stats, dict) else self.stats
        page = self._app_pages.get("personal")
        if page is not None and hasattr(page, "reload"):
            page.reload()
        if page is not None and hasattr(page, "show_status"):
            brief = " ".join(str(answer or "").split())
            page.show_status(brief[:180] or "管家已处理。")
        del meta

    def _on_personal_agent_error(self, message: str) -> None:
        page = self._app_pages.get("personal")
        if page is not None and hasattr(page, "show_status"):
            page.show_status(str(message or "管家没有完成。"))

    def open_model_studio(self, page_id: str = "roles") -> None:
        holder = getattr(self, "_llm_window_holder", None)
        if holder is not None:
            holder._studio.open_page(page_id)
        else:
            self._pending_studio_page = page_id
        self._on_nav_clicked("llm_chat")

    def on_personal_changed(self, from_window: bool = False) -> None:
        if self._digital_human is not None:
            self._digital_human.reload_persona()
        page = self._app_pages.get("personal")
        if page is not None and not from_window and hasattr(page, "reload"):
            page.reload()

    def _on_global_chat_toggle_clicked(self) -> None:
        if str(self._active_nav_id or "") == "personal":
            return
        self._global_chat_sidebar_collapsed = not self._global_chat_sidebar_collapsed
        save_collapsed(self._global_chat_sidebar_collapsed)
        self._layout_content_splitter_for_app(self._active_nav_id, reason="toggle")
        self._notify_app_shell_right_changed()
        self._schedule_chat_toggle_reposition()

    def _on_content_splitter_moved(self, pos: int = 0, index: int = 0) -> None:
        del pos, index
        if self._shell_applying:
            return
        self._shell_user_dragging = True
        self._shell_drag_timer.start(400)
        self._capture_shell_splitter_sizes()
        self._position_global_chat_toggle()
        QTimer.singleShot(0, self._reassert_dragged_right_width)

    def _end_shell_drag(self) -> None:
        self._shell_user_dragging = False

    def _persist_shell_splitter(self) -> None:
        save_right_size(self._shell_right_width, self._content_splitter_total())

    def _reassert_dragged_right_width(self) -> None:
        if self._global_chat_sidebar_collapsed or not self.right_panel.isVisible():
            return
        sizes = self._content_splitter.sizes()
        want = int(self._shell_right_width)
        if len(sizes) < 2 or abs(int(sizes[1]) - want) <= 2:
            return
        total = sum(sizes) or self._content_splitter.width()
        right = min(want, max(0, total - SHELL_LEFT_MIN))
        left = max(0, total - right)
        self._shell_applying = True
        try:
            self._content_splitter.setSizes([left, right])
        finally:
            self._shell_applying = False

    def _capture_shell_splitter_sizes(self) -> None:
        if not self.right_panel.isVisible():
            return
        sizes = self._content_splitter.sizes()
        if len(sizes) < 2 or sizes[1] <= 0:
            return
        total = sum(sizes)
        self._shell_right_width = int(sizes[1])
        if total > 0:
            self._shell_right_ratio = float(sizes[1]) / float(total)
        self._shell_splitter_user_sized = True
        if hasattr(self.right_panel, "note_width"):
            self.right_panel.note_width(self._shell_right_width)
        self._shell_save_timer.start(200)

    def _content_splitter_total(self) -> int:
        sp = self._content_splitter
        total = sp.width()
        if total < 120:
            total = max(900, self.width() - 100)
        return int(total)

    def _layout_content_splitter_for_app(self, app_id: str, *, reason: str = "policy") -> None:
        """Apply shell right-panel policy. Does not stomp user drag on ordinary resize."""
        sp = self._content_splitter
        total = self._content_splitter_total()
        if app_id in ("llm_chat", "personal"):
            # 个人系统里今日任务、计划和档案都在页内，右侧对话栏收起且不能展开
            self.right_panel.hide()
            self._btn_global_chat_toggle.hide()
            sp.setSizes([max(SHELL_LEFT_MIN, total), 0])
            return
        if app_id == "ppt_studio" and getattr(self, "_ppt_in_edit_mode", False):
            self.right_panel.hide()
            self._btn_global_chat_toggle.hide()
            sp.setSizes([max(SHELL_LEFT_MIN, total), 0])
            return
        self._btn_global_chat_toggle.show()
        if self._global_chat_sidebar_collapsed:
            self.right_panel.hide()
            self._btn_global_chat_toggle.setText(">")
            sp.setSizes([max(SHELL_LEFT_MIN, total), 0])
            self._schedule_chat_toggle_reposition()
            return
        self.right_panel.show()
        self._btn_global_chat_toggle.setText("<")
        left_w, right_w = split_open_sizes(total, self._shell_right_width, self._shell_right_ratio)
        sizes = sp.sizes()
        # 切换 app 时若右栏宽度已接近记忆值，避免无 setSizes 搅动几何（toggle 漂移主因之一）
        if (
            reason == "nav"
            and self.right_panel.isVisible()
            and len(sizes) > 1
            and sizes[1] > 0
            and abs(int(sizes[1]) - int(right_w)) <= 12
        ):
            self._schedule_chat_toggle_reposition()
            return
        sp.setSizes([left_w, right_w])
        self._shell_right_width = right_w
        self._schedule_chat_toggle_reposition()

    def _schedule_chat_toggle_reposition(self) -> None:
        """Re-anchor after layout/sidebar/stack settle (never cache pixel X across app switches)."""
        self._position_global_chat_toggle()
        QTimer.singleShot(0, self._position_global_chat_toggle)
        QTimer.singleShot(40, self._position_global_chat_toggle)
        QTimer.singleShot(120, self._position_global_chat_toggle)
        QTimer.singleShot(260, self._position_global_chat_toggle)

    def _position_global_chat_toggle(self) -> None:
        """把按钮贴到右侧对话栏左边框中线，不占额外布局宽度。"""
        if not self._btn_global_chat_toggle.isVisible():
            return
        if self._content_splitter.width() <= 0 or self._content_splitter.height() <= 0:
            return
        btn_w = self._btn_global_chat_toggle.width()
        btn_h = self._btn_global_chat_toggle.height()
        root = self.centralWidget()
        if root is None:
            return
        split_origin = self._content_splitter.mapTo(root, QPoint(0, 0))
        split_x = split_origin.x()
        split_y = split_origin.y()
        split_h = self._content_splitter.height()

        # 贴在分割条上，不靠子控件坐标（子控件还没布局完时会漂进对话区）
        sizes = self._content_splitter.sizes()
        handle_w = self._content_splitter.handleWidth()
        if self.right_panel.isVisible() and len(sizes) > 1 and sizes[1] > 0:
            border_x = split_x + int(sizes[0]) + handle_w // 2
        else:
            border_x = split_x + self._content_splitter.width()
        x = border_x - btn_w // 2
        y = split_y + max(6, (split_h - btn_h) // 2)
        self._btn_global_chat_toggle.move(x, y)
        self._btn_global_chat_toggle.raise_()

    def _notify_app_shell_right_changed(self) -> None:
        """Ask active app to keep its left panel width (open must not crush; close must not expand)."""
        page = self._app_pages.get(self._active_nav_id)
        if page is None:
            return
        fn = getattr(page, "on_shell_right_panel_changed", None)
        if callable(fn):
            try:
                fn(collapsed=bool(self._global_chat_sidebar_collapsed))
            except Exception:
                pass

    def _connect_screen_changed(self) -> None:
        if self._screen_changed_connected:
            return
        wh = self.windowHandle()
        if wh is None:
            QTimer.singleShot(0, self._connect_screen_changed)
            return
        try:
            wh.screenChanged.connect(self._on_window_screen_changed)
            self._screen_changed_connected = True
        except Exception:
            pass

    def _on_window_screen_changed(self, *_args) -> None:
        # Keep absolute right width (stretchFactor right=0); only re-clamp if overflow.
        if self._active_nav_id in ("llm_chat",):
            self._schedule_chat_toggle_reposition()
            return
        if self._global_chat_sidebar_collapsed:
            self._schedule_chat_toggle_reposition()
            return
        if not self.right_panel.isVisible():
            self._schedule_chat_toggle_reposition()
            return
        total = self._content_splitter_total()
        sizes = self._content_splitter.sizes()
        right_w = sizes[1] if len(sizes) > 1 else self._shell_right_width
        if right_w + SHELL_LEFT_MIN > total:
            left_w, right_w = split_open_sizes(total, self._shell_right_width, self._shell_right_ratio)
            self._content_splitter.setSizes([left_w, right_w])
            self._shell_right_width = right_w
        self._schedule_chat_toggle_reposition()
        self._notify_app_shell_right_changed()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        # Only reposition chrome — never force setSizes here (wipes drag + breaks multi-monitor).
        # Right pane stretch=0 keeps absolute width; left absorbs delta.
        if self._shell_user_dragging:
            self._position_global_chat_toggle()
            return
        if self.right_panel.isVisible() and not self._global_chat_sidebar_collapsed:
            total = self._content_splitter.width()
            sizes = self._content_splitter.sizes()
            if total > 120 and len(sizes) > 1 and sizes[1] + SHELL_LEFT_MIN > total:
                left_w, right_w = split_open_sizes(total, self._shell_right_width, self._shell_right_ratio)
                self._content_splitter.setSizes([left_w, right_w])
                self._shell_right_width = right_w
        self._position_global_chat_toggle()

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        self._connect_screen_changed()
        # 首次显示时布局尚未稳定，延迟再校正按钮位置
        self._schedule_chat_toggle_reposition()
        if not getattr(self, "_digital_human_boot", False):
            self._digital_human_boot = True
            QTimer.singleShot(0, self._boot_digital_human)

    def _png_icon_path(self, app_id: str) -> str:
        from app.common.project_paths import app_icons_dir
        base = app_icons_dir()
        if app_id == "scratchpad":
            nb = os.path.join(base, "notebook.png")
            if os.path.isfile(nb):
                return nb
        if app_id == "english_learning":
            en = os.path.join(base, "English.png")
            if os.path.isfile(en):
                return en
        # 支持自定义图标文件名映射
        icon_name_map = {
            "work_system": "work_mission.png",
            "ppt_studio": "ppt.png",
            "code_camp": "code_trainning.png",
            "web_agent": "agent_chat.png",
        }
        if app_id in icon_name_map:
            custom_path = os.path.join(base, icon_name_map[app_id])
            if os.path.isfile(custom_path):
                return custom_path
        return os.path.join(base, f"{app_id}.png")

    def _make_nav_button(self, app_id: str, title: str, icon_char: str) -> QPushButton:
        btn = _NavButton()
        btn.setProperty("nav", "sidebar")
        btn.setProperty("navAppId", app_id)
        btn.setProperty("navTitle", title)
        btn.setProperty("navIcon", icon_char)
        path = self._png_icon_path(app_id)
        has_png = bool(os.path.isfile(path))
        btn.setProperty("navHasPng", has_png)
        if has_png:
            ico = QIcon(path)
            if not ico.isNull():
                btn.setIcon(ico)
        btn.setCheckable(True)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        btn.clicked.connect(lambda _=False, aid=app_id: self._on_nav_clicked(aid))
        if app_id == "scratchpad":
            btn.doubleClicked.connect(self._open_scratchpad_popup)
        self._apply_nav_button_caption(btn)
        return btn

    def _polish_nav_btn_style(self, btn: QPushButton) -> None:
        btn.style().unpolish(btn)
        btn.style().polish(btn)

    def _apply_nav_button_caption(self, btn: QPushButton) -> None:
        title = str(btn.property("navTitle") or "")
        icon_char = str(btn.property("navIcon") or "•")
        has_png = bool(btn.property("navHasPng"))

        if self._sidebar_collapsed:
            btn.setProperty("navState", "collapsed")
            btn.setFlat(True)
            btn.setToolTip(title)
            btn.setFixedSize(NAV_SQUARE_SIDE, NAV_SQUARE_SIDE)
            if has_png:
                btn.setText("")
                btn.setIconSize(QSize(NAV_ICON_PX_COLLAPSED, NAV_ICON_PX_COLLAPSED))
            else:
                btn.setIcon(QIcon())
                btn.setText(icon_char)
                fz = QFont(btn.font())
                fz.setPointSize(22)
                btn.setFont(fz)
        else:
            btn.setProperty("navState", "expanded")
            btn.setFlat(False)
            btn.setToolTip("")
            btn.setFixedSize(NAV_BTN_WIDTH_EXPANDED, NAV_BTN_HEIGHT_EXPANDED)
            fz = QFont(btn.font())
            fz.setPixelSize(NAV_FONT_PX_EXPANDED)
            btn.setFont(fz)
            btn.setIconSize(QSize(NAV_ICON_PX_EXPANDED, NAV_ICON_PX_EXPANDED))
            if has_png:
                btn.setText(f"  {title}")
            else:
                btn.setIcon(QIcon())
                btn.setText(f"{icon_char}  {title}")
        self._polish_nav_btn_style(btn)

    def _refresh_all_nav_captions(self) -> None:
        self._nav_title.setVisible(not self._sidebar_collapsed)
        if self._sidebar_collapsed:
            self._side_outer.setContentsMargins(4, 12, 4, 12)
        else:
            self._side_outer.setContentsMargins(SIDEBAR_PAD_H_EXPANDED, 14, SIDEBAR_PAD_H_EXPANDED, 14)
        for btn in self._nav_buttons.values():
            self._apply_nav_button_caption(btn)

    def _open_scratchpad_popup(self) -> None:
        from app.apps.scratchpad.scratchpad_window import show_scratchpad

        nb_page = self._app_pages.get("scratchpad")
        w = show_scratchpad(self.storage, nb_page if nb_page is not None else self,
                            shared_ws=self.english_learning_workspace)
        try:
            w.english_data_changed.connect(self._refresh_english_window, Qt.UniqueConnection)
        except Exception:  # noqa: BLE001
            pass
        try:
            w.english_open_section.connect(self._open_english_section, Qt.UniqueConnection)
        except Exception:  # noqa: BLE001
            pass

    def _open_english_section(self, section: str) -> None:
        """小窗请求打开主应用里的英语分区（口语）。"""
        section = str(section or "").strip()
        if not section:
            return
        self._pending_english_section = section
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()
        page = self._app_pages.get("english_learning")
        if page is None:
            self._on_nav_clicked("english_learning")
            return
        self._active_nav_id = "english_learning"
        self._update_nav_styles()
        self._collapse_sidebar_animated()
        self._stack.setCurrentWidget(page)
        self._layout_content_splitter_for_app("english_learning", reason="nav")
        self._apply_pending_english_section()

    def _apply_pending_english_section(self) -> None:
        section = str(getattr(self, "_pending_english_section", "") or "")
        self._pending_english_section = ""
        if not section:
            return
        page = self._app_pages.get("english_learning")
        if page is not None and hasattr(page, "navigate_to"):
            page.navigate_to(section)

    def _refresh_english_window(self) -> None:
        """英语助手数据变动后，刷新「英语大应用」界面（共享同一 ws 引用，内存已同步）。"""
        w = self._app_pages.get("english_learning")
        if w is not None and hasattr(w, "_refresh_all"):
            try:
                w._refresh_all()
            except Exception:  # noqa: BLE001
                pass

    def _granted_pages(self):
        from app.common.auth_session import load_user

        user = load_user()
        pages = user.get("pages") if user else None
        if not user.get("role") or not isinstance(pages, list):
            return None
        return set(str(p) for p in pages)

    def _tabs_for(self, page_id: str):
        from app.common.auth_session import load_user

        user = load_user() or {}
        if user.get("role") == "admin":
            return None
        tabs = user.get("tabs")
        if not user.get("role") or not isinstance(tabs, dict) or page_id not in tabs:
            return None
        return [str(tab) for tab in tabs.get(page_id) or []]

    def _closed_menus(self) -> set:
        from app.common.auth_session import load_menu, load_user

        if load_user().get("role") == "admin":
            return set()
        closed = set()
        for item in load_menu():
            if not isinstance(item, dict) or item.get("locked"):
                continue
            if item.get("enabled") is False:
                closed.add(str(item.get("id") or ""))
        closed.discard("")
        return closed

    def _apply_page_access(self) -> None:
        granted = self._granted_pages()
        closed = self._closed_menus()
        for aid, btn in self._nav_buttons.items():
            allowed = granted is None or aid in granted
            btn.setVisible(allowed and aid not in closed)
        hidden = closed if granted is None else closed | ({aid for aid in self._nav_buttons} - granted)
        if self._active_nav_id in hidden and hasattr(self, "_page_home"):
            self._active_nav_id = "home"
            self._stack.setCurrentWidget(self._page_home)
        self._refresh_account_button()

    def _refresh_account_button(self) -> None:
        from app.common.auth_session import load_user

        user = load_user()
        if not hasattr(self, "_account_btn"):
            return
        if user.get("role") == "admin":
            self._account_btn.setText("权限")
        elif user.get("username"):
            self._account_btn.setText(str(user.get("role_label") or user.get("username")))
        else:
            self._account_btn.setText("登录")
        if hasattr(self, "_menu_btn"):
            self._menu_btn.setVisible(user.get("role") == "admin")

    def _reapply_open_tabs(self) -> None:
        english = self._app_pages.get("english_learning")
        if english is not None and hasattr(english, "apply_tab_access"):
            english.apply_tab_access(self._tabs_for("english_learning"))
        mini = getattr(self, "_english_mini_window", None)
        if mini is not None and hasattr(mini, "apply_tab_access"):
            mini.apply_tab_access(self._tabs_for("english_mini"))

    def _open_account(self) -> None:
        from PySide2.QtWidgets import QMessageBox

        from app.common.account_admin import AccountAdminDialog
        from app.common.auth_gate import ensure_login
        from app.common.auth_session import load_user

        user = load_user()
        if user.get("role") != "admin":
            if not ensure_login():
                return
            user = load_user()
        self._apply_page_access()
        self._reapply_open_tabs()
        if user.get("role") != "admin":
            QMessageBox.information(
                self, "账号",
                f"当前是{user.get('role_label') or '用户'}，不能修改别人的页面权限。",
            )
            return
        AccountAdminDialog(self).exec_()

    def _open_menu_settings(self) -> None:
        from app.common.menu_settings_dialog import MenuSettingsDialog

        MenuSettingsDialog(self).exec_()

    def _logout(self) -> None:
        from app.common.auth_session import authorization_headers, clear_session
        from app.common.backend_http_base import auth_http_base
        from app.common.http_client import BackendHttpClient

        if authorization_headers():
            try:
                BackendHttpClient(auth_http_base(), timeout_sec=6).request_json_strict(
                    "POST", "/api/auth/logout", {}, timeout_sec=6,
                )
            except RuntimeError:
                pass
        clear_session()
        QApplication.quit()

    def _open_local_data(self) -> None:
        from app.common.local_data_dialog import LocalDataDialog

        LocalDataDialog(self).exec_()

    def _open_english_mini_window(self) -> None:
        """打开英语小窗口（独立悬浮窗）。"""
        from app.apps.english_mini.mini_window import EnglishMiniWindow

        existing = getattr(self, "_english_mini_window", None)
        if existing is not None:
            if existing.isVisible():
                existing.hide()
            else:
                existing.show_normal()
            return
        win = EnglishMiniWindow(self.english_learning_workspace, self.storage, self)
        win.apply_tab_access(self._tabs_for("english_mini"))
        win.word_added.connect(self._on_english_mini_word_added)
        self._english_mini_window = win
        win.show()

    def _on_english_mini_word_added(self, word: dict) -> None:
        """小窗口新增/收藏词条 → 入库主词库并刷新「英语大应用」单词表。"""
        from app.apps.english_learning.model import find_word_by_lemma

        words = self.english_learning_workspace.setdefault("words", [])
        if find_word_by_lemma(words, str(word.get("lemma", ""))):
            # 已存在（如小窗过滤模式改了收藏标记）：仅保存并刷新 UI
            self.storage.save_english_learning_workspace(self.english_learning_workspace)
            self._refresh_english_window()
            return
        words.append(word)
        self.storage.save_english_learning_workspace(self.english_learning_workspace)
        self._refresh_english_window()

    def _on_nav_clicked(self, app_id: str) -> None:
        if app_id in self._closed_menus():
            return
        if self._nav_transition_busy:
            return
        self._active_nav_id = app_id
        self._update_nav_styles()
        self._refresh_global_chat_context()

        if app_id == "home":
            self._expand_sidebar_animated()
            self._stack.setCurrentWidget(self._page_home)
            self._refresh_memo_tab()
            self._layout_content_splitter_for_app("home", reason="nav")
            self._schedule_chat_toggle_reposition()
            return

        # 英语小窗口：独立悬浮窗，不嵌入主 stack
        if app_id == "english_mini":
            self._open_english_mini_window()
            return

        self._collapse_sidebar_animated()
        title = _NAV_LOAD_TITLES.get(app_id, "加载中")
        cached = app_id in self._app_pages
        # 启动时已缓存 workspace 的应用无需重复 HTTP 预取（scratchpad / 英语等）
        _needs_prepare = app_id in (
            "task_mgmt",
            "work_system",
            "stock",
            "knowledge",
            "memo",
            "ppt_studio",
        )
        self._run_nav_transition(app_id, title, prepare=(not cached) and _needs_prepare)

    def _update_nav_styles(self) -> None:
        for aid, btn in self._nav_buttons.items():
            btn.setChecked(aid == self._active_nav_id)

    def _collapse_sidebar_animated(self) -> None:
        if self._sidebar_collapsed:
            self._refresh_all_nav_captions()
            return
        self._animate_sidebar_width(SIDEBAR_WIDTH_EXPANDED, SIDEBAR_WIDTH_COLLAPSED)
        self._sidebar_collapsed = True
        self._refresh_all_nav_captions()

    def _expand_sidebar_animated(self) -> None:
        if not self._sidebar_collapsed:
            self._refresh_all_nav_captions()
            return
        self._animate_sidebar_width(SIDEBAR_WIDTH_COLLAPSED, SIDEBAR_WIDTH_EXPANDED)
        self._sidebar_collapsed = False
        self._refresh_all_nav_captions()

    def _animate_sidebar_width(self, start: int, end: int) -> None:
        if self._sidebar_anim is not None:
            self._sidebar_anim.stop()
        anim = QVariantAnimation(self)
        anim.setDuration(220)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.setStartValue(start)
        anim.setEndValue(end)

        def _on_val(v: Any) -> None:
            w = int(v)
            self._sidebar_frame.setFixedWidth(w)
            self._position_global_chat_toggle()

        def _on_finished() -> None:
            self._sidebar_frame.setFixedWidth(end)
            self._schedule_chat_toggle_reposition()

        anim.valueChanged.connect(_on_val)
        anim.finished.connect(_on_finished)
        anim.start()
        self._sidebar_anim = anim

    def _run_nav_transition(self, app_id: str, title: str, *, prepare: bool) -> None:
        self._nav_transition_busy = True

        def _after_fade_in() -> None:
            if not prepare:
                QTimer.singleShot(0, lambda: self._complete_nav_transition(app_id, {}))
                return
            if self._nav_prepare_thread is not None and self._nav_prepare_thread.isRunning():
                return
            thread = _AppPrepareThread(app_id, self.storage, self._task_backend)
            thread.finished_payload.connect(self._on_app_prepare_done)
            thread.failed.connect(self._on_app_prepare_failed)
            self._nav_prepare_thread = thread
            thread.start()

        self._show_nav_loading(title)
        fade_ms = 180 if not prepare else 300
        if self._nav_loading_fade is not None:
            self._nav_loading_fade.fade_in(fade_ms, _after_fade_in)
        else:
            _after_fade_in()

    def _on_app_prepare_done(self, app_id: str, payload: object) -> None:
        data = payload if isinstance(payload, dict) else {}
        self._complete_nav_transition(app_id, data)

    def _on_app_prepare_failed(self, app_id: str, message: str) -> None:
        del app_id
        QMessageBox.warning(self, "加载失败", message or "应用加载失败，请稍后重试。")

        def _done() -> None:
            self._hide_nav_loading()
            self._nav_transition_busy = False

        if self._nav_loading_fade is not None:
            self._nav_loading_fade.fade_out(220, _done)
        else:
            _done()

    def _complete_nav_transition(self, app_id: str, payload: Dict[str, Any]) -> None:
        was_cached = app_id in self._app_pages
        self._pending_nav_app_id = app_id
        self._pending_nav_payload = dict(payload or {})
        self._pending_nav_was_cached = was_cached
        # 推迟到下一事件循环，让 loading 动画至少渲染一帧
        QTimer.singleShot(0, self._deferred_build_and_show_app_page)

    def _deferred_build_and_show_app_page(self) -> None:
        app_id = getattr(self, "_pending_nav_app_id", "")
        payload = getattr(self, "_pending_nav_payload", {}) or {}
        was_cached = bool(getattr(self, "_pending_nav_was_cached", False))
        page: Optional[QWidget] = None
        try:
            page = self._ensure_app_page(app_id, payload)
        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            print(f"[加载失败] {app_id}:\n{tb}")
            last_frames = [ln for ln in tb.strip().splitlines() if ln.strip().startswith('File "')]
            where = last_frames[-1].strip() if last_frames else ""
            QMessageBox.warning(
                self, "加载失败",
                f"{type(e).__name__}: {e}\n\n{where}"
            )

            def _done() -> None:
                self._hide_nav_loading()
                self._nav_transition_busy = False

            if self._nav_loading_fade is not None:
                self._nav_loading_fade.fade_out(220, _done)
            else:
                _done()
            return

        def _show_page() -> None:
            self._hide_nav_loading()
            if page is not None:
                self._stack.setCurrentWidget(page)
            self._layout_content_splitter_for_app(app_id, reason="nav")
            self._notify_app_shell_right_changed()
            self._schedule_chat_toggle_reposition()
            self._nav_transition_busy = False
            if app_id == "english_learning":
                self._apply_pending_english_section()

        fade_out_ms = 180 if was_cached else 280
        if self._nav_loading_fade is not None:
            self._nav_loading_fade.fade_out(fade_out_ms, _show_page)
        else:
            _show_page()

    def _show_nav_loading(self, title: str) -> None:
        self._nav_loading_center.set_text(title)
        self._nav_loading_row.start("加载中…", wait_cursor=True)
        self._stack.setCurrentWidget(self._page_nav_loading)

    def _hide_nav_loading(self) -> None:
        self._nav_loading_row.stop()
        if self._nav_loading_fade is not None:
            self._nav_loading_fade.set_opacity(0.0)

    def _ensure_app_page(self, app_id: str, payload: Optional[Dict[str, Any]] = None) -> Optional[QWidget]:
        if app_id in self._app_pages:
            return self._app_pages[app_id]

        prep = payload or {}
        if isinstance(prep.get("tasks_data"), dict):
            self.tasks_data = prep["tasks_data"]
            print("[MainWindow] 打开任务管理：已从后端拉取最新任务数据。")
        elif app_id in ("task_mgmt", "work_system"):
            print(f"[MainWindow] 打开{app_id}：后端不可用，使用本地任务数据。")
        if isinstance(prep.get("budget_data"), dict):
            self.budget_data = prep["budget_data"]
        if isinstance(prep.get("notebook_workspace"), dict):
            self.notebook_workspace = prep["notebook_workspace"]
        # 英语数据在启动时已经载入，并且小窗持有同一份对象。
        # 这里再换成另一次读取的结果，小窗上的过滤、收藏和作文会留在旧对象里，
        # 关闭时却把新对象写回磁盘。
        if isinstance(prep.get("knowledge_data"), dict):
            self.knowledge_data = prep["knowledge_data"]
        if isinstance(prep.get("memo_tags"), list):
            self.memo_tags = prep["memo_tags"]
        if isinstance(prep.get("ppt_studio_workspace"), dict):
            self.ppt_studio_workspace = prep["ppt_studio_workspace"]

        if app_id == "personal":
            from app.apps.personal.personal_app_window import PersonalAppWindow

            w = PersonalAppWindow(self.storage, self, task_backend=self._task_backend)
            self._app_pages[app_id] = w
            self._stack.addWidget(w)
            return w
        if app_id == "work_system":
            from app.apps.tasks.work_system_window import WorkSystemWindow

            w = WorkSystemWindow(
                self.tasks_data,
                self.storage,
                self,
                embedded=True,
                task_backend=self._task_backend,
            )
            self._app_pages[app_id] = w
            self._stack.addWidget(w)
            return w
        if app_id == "task_mgmt":
            from app.apps.tasks.task_management_window import TaskManagementWindow

            w = TaskManagementWindow(
                self.tasks_data,
                self.storage,
                self,
                embedded=True,
                task_backend=self._task_backend,
            )
            self._app_pages[app_id] = w
            self._stack.addWidget(w)
            return w
        if app_id == "memo":
            from app.apps.memo.memo_app_window import MemoAppWindow

            w = MemoAppWindow(self.memo_tags, self, embedded=True)
            self._app_pages[app_id] = w
            self._stack.addWidget(w)
            return w
        if app_id == "stock":
            from app.apps.budget.budget_app_window import BudgetAppWindow

            w = BudgetAppWindow(self.budget_data, self.storage, self, embedded=True)
            self._app_pages[app_id] = w
            self._stack.addWidget(w)
            return w
        if app_id == "llm_chat":
            from app.apps.llm.llm_app_window import LlmAppWindow

            llm = LlmAppWindow(self.storage.base_dir, embedded=True)
            llm._agent_shell = self
            llm._studio._ctx.agent_shell = self
            self._llm_window_holder = llm
            cw = llm.centralWidget()
            if cw is None:
                return None
            llm.takeCentralWidget()
            llm.activate_embedded_view()
            pg = QWidget()
            vl = QVBoxLayout(pg)
            vl.setContentsMargins(0, 0, 0, 0)
            vl.addWidget(cw)
            self._app_pages[app_id] = pg
            self._stack.addWidget(pg)
            pending = getattr(self, "_pending_studio_page", "")
            if pending:
                self._pending_studio_page = ""
                QTimer.singleShot(0, lambda p=pending: llm._studio.open_page(p))
            return pg
        if app_id == "scratchpad":
            from app.apps.notebook.notebook_app_window import NotebookAppWindow

            w = NotebookAppWindow(self.notebook_workspace, self.storage, self, embedded=True)
            w.documentFocusChanged.connect(self._refresh_global_chat_context)
            self._app_pages[app_id] = w
            self._stack.addWidget(w)
            return w
        if app_id == "english_learning":
            from app.apps.english_learning.english_learning_window import EnglishLearningWindow

            w = EnglishLearningWindow(self.english_learning_workspace, self.storage, self, embedded=True)
            w.apply_tab_access(self._tabs_for("english_learning"))
            self._app_pages[app_id] = w
            self._stack.addWidget(w)
            return w
        if app_id == "knowledge":
            from app.apps.knowledge.knowledge_app_window import KnowledgeAppWindow

            if not isinstance(getattr(self, "knowledge_data", None), dict):
                self.knowledge_data = self.storage.load_knowledge_tree()
            w = KnowledgeAppWindow(self.knowledge_data, self, embedded=True, storage=self.storage)
            self._app_pages[app_id] = w
            self._stack.addWidget(w)
            return w
        if app_id == "news":
            from app.apps.global_observatory.global_observatory_window import GlobalObservatoryWindow

            w = GlobalObservatoryWindow(self.global_observatory, self.storage, self, embedded=True)
            self._app_pages[app_id] = w
            self._stack.addWidget(w)
            return w
        if app_id == "ppt_studio":
            from app.apps.ppt_studio.ppt_studio_window import PptStudioWindow

            if not isinstance(getattr(self, "ppt_studio_workspace", None), dict):
                self.ppt_studio_workspace = self.storage.load_ppt_studio_workspace()
            w = PptStudioWindow(self.ppt_studio_workspace, self.storage, self, embedded=True)
            w.projectFocusChanged.connect(self._refresh_global_chat_context)
            w.editModeChanged.connect(self._on_ppt_studio_edit_mode_changed)
            self._app_pages[app_id] = w
            self._stack.addWidget(w)
            return w
        if app_id == "code_camp":
            from app.apps.code_camp.code_camp_window import CodeCampWindow

            w = CodeCampWindow(self, storage=self.storage, embedded=True)
            w.focusChanged.connect(self._refresh_global_chat_context)
            self._app_pages[app_id] = w
            self._stack.addWidget(w)
            return w
        if app_id == "web_agent":
            from app.apps.web_agent.web_agent_app_window import WebAgentAppWindow

            w = WebAgentAppWindow(self, embedded=True)
            self._app_pages[app_id] = w
            self._stack.addWidget(w)
            return w
        if app_id == "dog_watch":
            from app.apps.dog_watch.dog_watch_window import DogWatchWindow

            w = DogWatchWindow(self, embedded=True)
            self._app_pages[app_id] = w
            self._stack.addWidget(w)
            return w
        QMessageBox.information(self, "提示", "该应用还在开发中。")
        return None

    def _apply_dark_palette(self) -> None:
        """子页面不再靠无前缀 QWidget 染色；用调色板避免白板底。"""
        install_dark_surface(self)
        root = self.centralWidget()
        if root is not None:
            install_dark_surface(root)

    def _apply_styles(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow#MainShellWindow { background:#0b1220; color:#e2e8f0; }
            #MainShellRoot { background:#0b1220; color:#e2e8f0; }
            #MainShellRoot QStackedWidget, #MainShellRoot QSplitter,
            #MainShellRoot QScrollArea, #MainShellRoot QTabWidget {
                background-color:#0b1220; color:#e2e8f0;
            }
            QLabel#sidebarTitle { font-size:20px; font-weight:700; color:#64748b; padding:4px 6px; }
            QFrame#sidebarFrame { background:#111827; border:none; border-right:1px solid rgba(255,255,255,0.88); }
            QScrollArea { background:transparent; border:none; }
            QTabWidget::pane { border:1px solid #334155; border-radius:10px; background:#0b1220; }
            QTabBar::tab { background:#1e293b; color:#e2e8f0; padding:8px 14px; min-height:48px; font-size:20px; border-radius:8px; margin:2px; }
            QTabBar::tab:selected { background:#334155; color:#ffffff; }
            QListWidget, QTextEdit, QTextBrowser, QPlainTextEdit {
                background:#111827; border:1px solid #334155; border-radius:10px; padding:8px; color:#e2e8f0;
            }
            QPushButton[nav="sidebar"][navState="expanded"] {
                text-align: left;
                padding: 10px 12px;
                border-radius: 12px;
                border: 1px solid transparent;
                background:#1e293b;
                color:#f1f5f9;
                font-weight:700;
            }
            QPushButton[nav="sidebar"][navState="expanded"]:hover { background:#334155; border:1px solid #475569; }
            QPushButton[nav="sidebar"][navState="expanded"]:checked {
                background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #2563eb, stop:1 #1d4ed8);
                color:#ffffff;
                border:1px solid #60a5fa;
            }
            QPushButton[nav="sidebar"][navState="collapsed"] {
                text-align: center;
                padding: 4px;
                border: none;
                border-radius: 0px;
                background: transparent;
                color:#f1f5f9;
                font-weight:700;
            }
            QPushButton[nav="sidebar"][navState="collapsed"]:hover {
                background: rgba(148, 163, 184, 0.12);
                border: none;
            }
            QPushButton[nav="sidebar"][navState="collapsed"]:checked {
                background: transparent;
                color:#f1f5f9;
                border: none;
            }
            QScrollBar:vertical, QScrollBar:horizontal { background:transparent; border:none; }
            QScrollBar:vertical { width:1px; margin:0; }
            QScrollBar:horizontal { height:1px; margin:0; }
            QScrollBar::handle:vertical, QScrollBar::handle:horizontal { background:rgba(255,255,255,0.35); border-radius:1px; min-height:20px; min-width:20px; }
            QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover { background:rgba(255,255,255,0.95); }
            QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background:transparent; border:none; }
            """
        )
        self.chat_view.setFont(font(FONT_BODY))

    def _refresh_memo_tab(self) -> None:
        self.memo_list.clear()
        for memo in sorted(self.memo_tags, key=lambda x: x.get("execute_time", "")):
            title = memo.get("title", "未命名")
            execute_time = memo.get("execute_time", "")
            self.memo_list.addItem(QListWidgetItem(f"{title}    {execute_time}"))

    def _render_home_chat(self) -> None:
        self._render_messages_to(self.chat_view, self.home_chat.get("messages", []))

    def _render_messages_to(self, view: QTextEdit, messages: List[Dict[str, str]]) -> None:
        from app.apps.notebook.agent_trace_html import format_trace_block_html, trace_steps_from_message

        prev_scroll = None
        follow = self._chat_scroll_follow
        if follow is not None and view is self.chat_view and not follow.following:
            prev_scroll = follow.snapshot()

        parts: List[str] = ["<div style='padding:8px;'>"]
        for idx, m in enumerate(messages):
            is_user = m["role"] == "user"
            bubble_color = "#1e293b" if is_user else "#0f172a"
            excluded = bool(m.get("exclude_from_memory"))
            if excluded:
                bubble_color = "#334155" if is_user else "#1e293b"
            if is_user:
                text = escape(str(m.get("content", "") or "")).replace("\n", "<br>")
            else:
                from app.common.markdown_html import markdown_to_chat_html

                content = str(m.get("content", "") or "")
                html_body = str(m.get("html", "") or "").strip()
                if html_body and not is_user:
                    from app.apps.web_agent.html_render import format_html_for_display

                    text = format_html_for_display(html_body, content)
                else:
                    text = markdown_to_chat_html(content)
            badge = (
                "<br><span style='color:#94a3b8;'>不计入记忆</span>"
                if excluded
                else ""
            )
            parts.append(_chat_bubble_html(f"{text}{badge}", user=is_user, bg=bubble_color))
            if not is_user:
                steps = trace_steps_from_message(m)
                if steps:
                    expanded = bool(self._trace_expanded.get(idx, True))
                    parts.append(format_trace_block_html(idx, steps, expanded=expanded))
        parts.append("</div>")
        view.setHtml("".join(parts))
        if follow is not None and view is self.chat_view:
            follow.preserve_or_follow(prev_scroll)

    def _on_chat_anchor_clicked(self, url) -> None:
        href = url.toString() if hasattr(url, "toString") else str(url)
        if not href.startswith("trace:"):
            return
        parts = href.split(":")
        if len(parts) < 3:
            return
        action, raw_idx = parts[1], parts[2]
        try:
            idx = int(raw_idx)
        except ValueError:
            return
        if action == "expand":
            self._trace_expanded[idx] = True
        elif action == "collapse":
            self._trace_expanded[idx] = False
        msgs = get_active_messages(self._get_agent_bucket())
        self._render_messages_to(self.chat_view, msgs[-20:])
        self._scroll_home_chat_to_bottom(animated=False)

    def _render_text(self, text: str) -> str:
        s = escape(str(text or ""))
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"\*(.+?)\*", r"<i>\1</i>", s)
        s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
        s = re.sub(r"^###\s+(.+)$", r"<b>\1</b>", s, flags=re.MULTILINE)
        s = re.sub(r"^##\s+(.+)$", r"<b>\1</b>", s, flags=re.MULTILINE)
        s = re.sub(r"^#\s+(.+)$", r"<b>\1</b>", s, flags=re.MULTILINE)
        s = s.replace("\n", "<br>")
        return s

    def _scroll_home_chat_to_bottom(self, animated: bool) -> None:
        follow = self._chat_scroll_follow
        if follow is not None and not follow.following:
            return
        sb = self.chat_view.verticalScrollBar()
        end = int(sb.maximum())
        if not animated:
            if follow is not None:
                follow.scroll_to_bottom()
            else:
                sb.setValue(end)
            return
        start = int(sb.value())
        if end <= start:
            return
        anim = QVariantAnimation(self)
        anim.setDuration(260)
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.setEasingCurve(QEasingCurve.OutCubic)

        def _set_v(v: object) -> None:
            if follow is not None and not follow.following:
                return
            if follow is not None:
                follow.set_scroll_value(int(float(v)))
            else:
                sb.setValue(int(float(v)))

        anim.valueChanged.connect(_set_v)
        self._home_scroll_anim = anim
        anim.start()

    def _chat_follow_enable(self) -> None:
        if self._chat_scroll_follow is not None:
            self._chat_scroll_follow.enable()

    def _on_send_or_stop(self) -> None:
        if self._home_chat_thread is not None and self._home_chat_thread.isRunning():
            self._stop_home_chat()
            return
        self.send_message()

    def _stop_home_chat(self) -> None:
        thread = self._home_chat_thread
        if thread is None or not thread.isRunning():
            return
        thread.request_cancel()
        self._live_trace_line = "正在停止…"
        self._patch_home_live_trace()
        self.btn_send.setEnabled(False)

    def send_message(self) -> None:
        text = self.user_input.toPlainText().strip()
        if not text:
            return
        if self._chat_mode == "web":
            self._send_web_message(text)
            return
        self._apply_day_board_from_chat(text)
        if self._home_chat_thread is not None and self._home_chat_thread.isRunning():
            return
        role_cfg = self._current_system_role_cfg()
        if not role_cfg:
            QMessageBox.warning(self, "缺少角色配置", "当前应用未绑定系统角色，请先到模型对话中维护系统角色。")
            return
        model = self._model_for_system_role(role_cfg)
        if not model or not str(model.get("api_key", "")).strip():
            self.models = self.storage.load_models()
            self.system_roles = self.storage.load_system_roles()
            role_cfg = self._current_system_role_cfg() or role_cfg
            model = self._model_for_system_role(role_cfg)
        if not model or not str(model.get("api_key", "")).strip():
            QMessageBox.warning(self, "缺少API Key", "当前系统角色未绑定有效模型，请先在模型对话中填写 API 密钥并保存。")
            return

        role_id = str(role_cfg.get("id", ""))
        storage_key = self._document_chat_storage_key(role_id)
        self._home_chat_owner_key = storage_key
        bucket = get_bucket(self.system_role_chats, storage_key)
        bucket = append_message(bucket, {"role": "user", "content": text})
        self.system_role_chats = set_bucket(self.system_role_chats, storage_key, bucket)
        self.storage.save_system_role_chats(self.system_role_chats)
        self._conv_toolbar.set_bucket(bucket)
        self.user_input.clear()
        self._live_trace_line = "正在分析…"
        self._home_live_anchor = None
        self._home_live_text = ""
        self._chat_follow_enable()
        msgs = get_active_messages(bucket)
        self._render_messages_to(self.chat_view, msgs[-20:])
        self._arm_live_anchor()
        self._schedule_live_paint(True)
        self._scroll_home_chat_to_bottom(animated=True)
        memory_turns = max(0, int(role_cfg.get("memory_turns", 10) or 10))
        memory = build_memory_for_llm(msgs, memory_turns)
        self._pending_home_text = text
        self.btn_send.setText("停止")
        self.btn_send.setEnabled(True)
        doc_ctx = self._current_agent_context()
        if not doc_ctx and self._active_nav_id == "scratchpad":
            doc_ctx = {}
        self._home_chat_thread = _HomeChatThread(
            {
                "id": str(model.get("id", "") or ""),
                "display_name": str(model.get("display_name", "") or ""),
                "model_name": str(model.get("model_name", "qwen-plus")),
                "base_url": str(model.get("base_url", "https://dashscope.aliyuncs.com/compatible-mode/v1")),
                "api_key": str(model.get("api_key", "")),
                "temperature": str(float(self.home_chat_config.get("temperature", 0.7))),
            },
            role_cfg,
            memory,
            text,
            self.storage.base_dir,
            self.stats,
            app_id=self._chat_app_id(),
            document_context=doc_ctx,
        )
        self._home_chat_thread.success.connect(self._on_home_chat_success)
        self._home_chat_thread.error.connect(self._on_home_chat_error)
        self._home_chat_thread.progress.connect(self._on_home_chat_progress)
        self._home_chat_thread.cancelled.connect(self._on_home_chat_cancelled)
        self._home_chat_thread.finished.connect(self._on_home_chat_finished)
        self._home_chat_thread.start()

    def _on_home_chat_finished(self) -> None:
        self.btn_send.setText("发送")
        self.btn_send.setEnabled(True)

    def _on_home_chat_cancelled(self) -> None:
        partial = (self._home_live_text or "").strip()
        self._clear_live_paint()
        content = partial if partial else "（已停止生成）"
        self._store_home_assistant(content)

    def _home_chat_running(self) -> bool:
        thread = self._home_chat_thread
        return thread is not None and thread.isRunning()

    def _viewing_home_chat_owner(self) -> bool:
        key = str(self._home_chat_owner_key or "")
        if not key:
            return True
        role_cfg = self._current_system_role_cfg()
        if not role_cfg:
            return False
        return self._document_chat_storage_key(str(role_cfg.get("id", ""))) == key

    def _store_home_assistant(self, content: str, extra: Optional[Dict[str, Any]] = None) -> None:
        key = str(self._home_chat_owner_key or "")
        if not key:
            role_cfg = self._current_system_role_cfg()
            if not role_cfg:
                return
            key = self._document_chat_storage_key(str(role_cfg.get("id", "")))
        bucket = get_bucket(self.system_role_chats, key)
        message: Dict[str, Any] = {"role": "assistant", "content": content}
        if extra:
            message.update(extra)
        bucket = append_message(bucket, message)
        self.system_role_chats = set_bucket(self.system_role_chats, key, bucket)
        self.storage.save_system_role_chats(self.system_role_chats)
        viewing = self._viewing_home_chat_owner()
        self._home_chat_owner_key = ""
        if viewing:
            self._conv_toolbar.set_bucket(bucket)
            msgs = get_active_messages(bucket)
            self._render_messages_to(self.chat_view, msgs[-20:])
            self._scroll_home_chat_to_bottom(animated=False)

    def _on_home_chat_progress(self, payload: object) -> None:
        line = ""
        phase = ""
        if isinstance(payload, dict):
            line = str(payload.get("line") or "")
            phase = str(payload.get("phase") or "").strip()
        elif payload is not None:
            line = str(payload)
        if phase != "think_delta":
            line = line.strip()
        steps = payload.get("trace_lines") if isinstance(payload, dict) else None
        if isinstance(steps, list):
            self._live_trace_steps = [str(step) for step in steps if str(step).strip()]
        immediate = False
        if phase == "think_delta":
            if line:
                self._live_think = ((self._live_think or "") + line)[-4000:]
        elif phase == "answer":
            self._live_think = ""
            self._home_live_text = line
            immediate = True
        elif phase == "token":
            if line:
                self._home_live_text = (self._home_live_text or "") + line
        elif line or self._live_trace_steps:
            self._live_trace_line = line
            immediate = phase in ("thinking", "tool", "done")
            human = getattr(self, "_digital_human", None)
            if human is not None and self._right_mode == "digital" and line:
                human.notify_tool(line)
        else:
            return
        self._schedule_live_paint(immediate)

    def _schedule_live_paint(self, immediate: bool = False) -> None:
        self._live_dirty = True
        if immediate:
            self._flush_live_paint()
            return
        if not self._live_paint_timer.isActive():
            self._live_paint_timer.start()

    def _clear_live_paint(self) -> None:
        self._live_paint_timer.stop()
        self._live_dirty = False
        self._live_trace_line = ""
        self._live_trace_steps = []
        self._live_think = ""
        self._home_live_anchor = None
        self._home_live_text = ""

    def _live_plain(self) -> str:
        chunks: List[str] = []
        think = (self._live_think or "").strip()
        if think:
            chunks.append(think[-1600:])
        if self._live_trace_steps:
            shown = self._live_trace_steps[-8:]
            chunks.append("\n".join(f"{index}. {step}" for index, step in enumerate(shown, 1)))
        elif self._live_trace_line:
            chunks.append(self._live_trace_line)
        answer = self._home_live_text or ""
        if answer:
            chunks.append(answer)
        return "\n\n".join(chunks)

    def _live_html(self) -> str:
        from app.apps.notebook.agent_trace_html import format_live_steps_html

        parts: List[str] = []
        think = (self._live_think or "").strip()
        if think or self._live_trace_steps:
            parts.append(format_live_steps_html(self._live_trace_steps, think=think))
        elif self._live_trace_line:
            parts.append(format_live_steps_html([self._live_trace_line]))
        answer = self._home_live_text or ""
        if answer:
            from app.common.markdown_html import markdown_to_chat_html

            parts.append(_chat_bubble_html(markdown_to_chat_html(answer), user=False, bg="#0f172a"))
        return "".join(parts)

    def _arm_live_anchor(self) -> None:
        view = self.chat_view
        cursor = view.textCursor()
        cursor.movePosition(QTextCursor.End)
        fmt = QTextCharFormat()
        fmt.setFont(font(FONT_BODY))
        fmt.setForeground(QColor("#e2e8f0"))
        cursor.setCharFormat(fmt)
        cursor.insertBlock(cursor.blockFormat(), fmt)
        self._home_live_anchor = cursor.position()

    def _flush_live_paint(self) -> None:
        if self._live_painting:
            return
        self._live_painting = True
        self._live_dirty = False
        try:
            self._flush_live_paint_body()
        finally:
            self._live_painting = False

    def _flush_live_paint_body(self) -> None:
        if not self._home_chat_running() and not self._live_plain():
            self._live_paint_timer.stop()
            return
        if not self._viewing_home_chat_owner():
            self._live_paint_timer.stop()
            return
        html = self._live_html()
        view = self.chat_view
        if self._home_live_anchor is None:
            self._arm_live_anchor()
        document = view.document()
        end = max(0, document.characterCount() - 1)
        anchor = self._home_live_anchor if self._home_live_anchor is not None else end
        if anchor < 0 or anchor > end:
            self._arm_live_anchor()
            anchor = self._home_live_anchor or end
        cursor = view.textCursor()
        cursor.setPosition(anchor)
        cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        cursor.removeSelectedText()
        if html:
            cursor.insertHtml(html)
        if self._chat_scroll_follow is not None:
            self._chat_scroll_follow.preserve_or_follow(None)
        if not self._live_dirty:
            self._live_paint_timer.stop()

    def _patch_home_live_trace(self) -> None:
        self._schedule_live_paint(True)

    def _on_home_chat_success(self, answer: str, meta: Dict[str, Any], new_stats: Dict[str, Any]) -> None:
        extra: Dict[str, Any] = {}
        if isinstance(meta, dict):
            trace_steps = meta.get("trace_steps")
            if isinstance(trace_steps, list) and trace_steps:
                extra["trace_steps"] = [str(x) for x in trace_steps if str(x).strip()]
            trace_text = str(meta.get("execution_trace", "") or "").strip()
            if trace_text:
                extra["execution_trace"] = trace_text
        viewing = self._viewing_home_chat_owner()
        self._clear_live_paint()
        self._store_home_assistant(answer, extra or None)
        if isinstance(new_stats, dict):
            self.stats = dict(new_stats)
            self.storage.save_stats(self.stats)
        if isinstance(meta, dict):
            self.storage.append_log(
                {
                    "event": "llm_usage",
                    "scene": str(meta.get("scene", "主页助手")),
                    "model": str(meta.get("model", "") or ""),
                    "time": str(meta.get("time", "") or ""),
                    "usage": meta.get("usage", {}),
                }
            )
        human = getattr(self, "_digital_human", None)
        if viewing and human is not None and getattr(self, "_right_mode", "chat") == "digital":
            human.speak(answer)
        self.refresh_today_board()
        refresh = normalize_refresh_apps(meta)
        if refresh:
            dispatch_desktop_refresh(self, refresh)
        if isinstance(meta, dict):
            nb = self._notebook_page()
            if nb is not None and self._active_nav_id == "scratchpad":
                mode = str(meta.get("mode", "") or "")
                ws_acts = meta.get("workspace_actions") or []
                if mode == "remote_chat":
                    nb.reload_workspace_from_storage()
                elif ws_acts:
                    nb.apply_workspace_actions([a for a in ws_acts if isinstance(a, dict)])
                for act in meta.get("document_actions") or []:
                    if isinstance(act, dict):
                        nb.propose_document_edit(act)

    def _on_home_chat_error(self, err: str) -> None:
        viewing = self._viewing_home_chat_owner()
        self._clear_live_paint()
        self._store_home_assistant(f"（生成中断）{err}")
        if viewing:
            QMessageBox.critical(self, "请求失败", err)

    def _is_web_chat_mode(self) -> bool:
        return self._chat_mode == "web"

    def _toggle_web_chat_mode(self) -> None:
        if self._is_web_chat_mode():
            self._exit_web_chat_mode()
        else:
            self._enter_web_chat_mode()

    def _enter_web_chat_mode(self) -> None:
        if self._home_chat_thread is not None and self._home_chat_thread.isRunning():
            QMessageBox.information(self, "提示", "请等待当前平台对话完成后再切换。")
            return
        assert self._web_mode is not None
        try:
            assistants = self._web_mode.load_assistants()
        except Exception as exc:
            QMessageBox.warning(
                self,
                "无法进入网页对话",
                f"无法连接本机 web-agent 服务：\n{exc}\n\n请先启动 backend（python run.py）。",
            )
            return
        if not assistants:
            QMessageBox.information(
                self,
                "无网页助手",
                "尚未配置网页助手。请先在「网页 Agent」应用中添加助手，或保持 backend 运行后重试。",
            )
            return
        self._chat_mode = "web"
        self._live_trace_line = ""
        self._live_trace_steps = []
        self._live_think = ""
        self.btn_web_mode.setText("退出网页对话模式")
        self.web_assistant_combo.setVisible(True)
        self.web_mode_status.setVisible(True)
        self.default_model_combo.setVisible(False)
        self.user_input.setPlaceholderText("网页对话模式：消息发往网页 AI（不调用平台工具）")
        self.web_assistant_combo.blockSignals(True)
        self.web_assistant_combo.clear()
        for item in assistants:
            if not isinstance(item, dict):
                continue
            aid = str(item.get("id") or "")
            name = str(item.get("name") or aid or "助手")
            if aid:
                self.web_assistant_combo.addItem(name, aid)
        self.web_assistant_combo.blockSignals(False)
        if self.web_assistant_combo.count() <= 0:
            self._exit_web_chat_mode()
            return
        self._apply_web_assistant_selection(connect=True)

    def _exit_web_chat_mode(self) -> None:
        if self._web_mode is not None:
            self._web_mode.disconnect_session()
        self._chat_mode = "platform"
        self.btn_web_mode.setText("转入网页对话模式")
        self.web_assistant_combo.setVisible(False)
        self.web_mode_status.setVisible(False)
        self.web_mode_status.setText("")
        self.default_model_combo.setVisible(True)
        self.fixed_role_label.setStyleSheet("color:#93c5fd;")
        self._refresh_global_chat_context()

    def _on_web_assistant_changed(self, _index: int = 0) -> None:
        if not self._is_web_chat_mode():
            return
        self._apply_web_assistant_selection(connect=True)

    def _apply_web_assistant_selection(self, *, connect: bool) -> None:
        assert self._web_mode is not None
        aid = str(self.web_assistant_combo.currentData() or "")
        name = self.web_assistant_combo.currentText().strip() or "网页助手"
        if not aid:
            return
        if self._web_mode.assistant_id and self._web_mode.assistant_id != aid:
            self._web_mode.disconnect_session()
        self._web_mode.select_assistant(aid, name)
        self.fixed_role_label.setText(f"网页对话：{name}")
        self.fixed_role_label.setStyleSheet("color:#86efac;")
        bucket = get_bucket(self.system_role_chats, web_panel_storage_key(aid))
        self._conv_toolbar.set_bucket(bucket)
        msgs = get_active_messages(bucket)
        if msgs:
            self._render_messages_to(self.chat_view, msgs[-20:])
        else:
            self.chat_view.setHtml(
                "<p style='color:#94a3b8; padding:8px;'>网页对话模式：不接入平台工具。"
                "连接浏览器后即可发送消息。</p>"
            )
        if connect:
            self._web_mode.connect_session(show_browser=True)

    def _on_web_mode_status(self, text: str) -> None:
        self.web_mode_status.setText(str(text or ""))

    def _on_web_session_ready(self, ready: bool) -> None:
        if ready:
            self.web_mode_status.setStyleSheet(f"color:#86efac; font-size:{FONT_XS}px;")
        else:
            self.web_mode_status.setStyleSheet(f"color:#94a3b8; font-size:{FONT_XS}px;")

    def _send_web_message(self, text: str) -> None:
        assert self._web_mode is not None
        if self._web_mode.pending:
            QMessageBox.information(self, "提示", "上一条网页消息还在生成中，请稍候。")
            return
        if not self._web_mode.session_ready:
            QMessageBox.information(self, "提示", "浏览器尚未就绪，请等待连接或完成登录。")
            return
        aid = self._web_mode.assistant_id
        storage_key = web_panel_storage_key(aid)
        bucket = get_bucket(self.system_role_chats, storage_key)
        bucket = append_message(bucket, {"role": "user", "content": text})
        self.system_role_chats = set_bucket(self.system_role_chats, storage_key, bucket)
        self.storage.save_system_role_chats(self.system_role_chats)
        self._conv_toolbar.set_bucket(bucket)
        self.user_input.clear()
        self._chat_follow_enable()
        msgs = get_active_messages(bucket)
        self._render_messages_to(self.chat_view, msgs[-20:])
        self._scroll_home_chat_to_bottom(animated=True)
        if not self._web_mode.send_message(text):
            QMessageBox.warning(self, "发送失败", "无法发送网页对话消息。")

    def _on_web_chat_finished(self, result: dict) -> None:
        assert self._web_mode is not None
        aid = self._web_mode.assistant_id
        storage_key = web_panel_storage_key(aid)
        content = str(result.get("content") or "")
        html = str(result.get("html") or "")
        assistant_msg: Dict[str, Any] = {
            "role": "assistant",
            "content": content,
            "html": html,
            "source": "web_agent",
        }
        bucket = get_bucket(self.system_role_chats, storage_key)
        bucket = append_message(bucket, assistant_msg)
        self.system_role_chats = set_bucket(self.system_role_chats, storage_key, bucket)
        self.storage.save_system_role_chats(self.system_role_chats)
        self._conv_toolbar.set_bucket(bucket)
        # 流式锚点已画出终态；再全量渲染以写入持久化气泡（含 html）
        msgs = get_active_messages(bucket)
        self._render_messages_to(self.chat_view, msgs[-20:])
        self._scroll_home_chat_to_bottom(animated=True)

    def _on_web_chat_failed(self, err: str) -> None:
        QMessageBox.warning(self, "网页对话失败", err)

    def _flush_english_before_quit(self) -> None:
        """把还停在输入框里的作文写回内存，再同步落盘。空副本不会覆盖已有数据。"""
        try:
            from app.apps.scratchpad.scratchpad_window import flush_open_english

            flush_open_english()
        except Exception:
            pass
        page = self._app_pages.get("english_learning")
        if page is not None and hasattr(page, "flush_pending"):
            try:
                page.flush_pending()
            except Exception:
                pass
        self.storage.flush_english_learning_workspace(self.english_learning_workspace)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        # 记事本可能有未触发的防抖写盘；先同步刷内存树，再统一 save
        try:
            if self._web_mode is not None:
                self._web_mode.shutdown()
        except Exception:
            pass
        try:
            self._flush_english_before_quit()
        except Exception:
            pass
        notebook_thread = None
        try:
            nb = self._notebook_page()
            timer = getattr(nb, "_ws_save_timer", None) if nb is not None else None
            if timer is not None and timer.isActive():
                timer.stop()
            notebook_thread = getattr(nb, "_ws_save_thread", None) if nb is not None else None
        except Exception:
            notebook_thread = None
        try:
            self.storage.begin_quit_sync(
                home_chat=self.home_chat,
                memo_tags=self.memo_tags,
                budget=self.budget_data,
                notebook=self.notebook_workspace,
                observatory=self.global_observatory,
                config=self.config,
                notebook_thread=notebook_thread,
            )
        except Exception:
            pass
        super().closeEvent(event)

    def _refresh_default_model_select(self) -> None:
        self.default_model_combo.blockSignals(True)
        self.default_model_combo.clear()
        for m in self.models:
            self.default_model_combo.addItem(m.get("display_name", "未命名模型"), m.get("id", ""))
        current = self.config.get("current_model_id", "")
        idx = self.default_model_combo.findData(current)
        if idx >= 0:
            self.default_model_combo.setCurrentIndex(idx)
        elif self.default_model_combo.count() > 0:
            self.default_model_combo.setCurrentIndex(0)
            self.config["current_model_id"] = self.default_model_combo.currentData()
            self.storage.save_config(self.config)
        self.default_model_combo.blockSignals(False)

    def _on_default_model_changed(self) -> None:
        self.config["current_model_id"] = self.default_model_combo.currentData()
        self.storage.save_config(self.config)

    def _ppt_studio_page(self):
        from app.apps.ppt_studio.ppt_studio_window import PptStudioWindow

        w = self._app_pages.get("ppt_studio")
        return w if isinstance(w, PptStudioWindow) else None

    def _on_ppt_studio_edit_mode_changed(self, in_edit: bool) -> None:
        self._ppt_in_edit_mode = bool(in_edit)
        ppt = self._ppt_studio_page()
        if in_edit and ppt is not None:
            host = ppt.agent_chat_host_layout()
            spacer = ppt.agent_chat_spacer()
            if host is not None and spacer is not None:
                self._mount_agent_chat_to(host, before_widget=spacer)
                ppt.select_chat_tab()
        else:
            self._restore_agent_chat_to_sidebar()
        if self._active_nav_id == "ppt_studio":
            self._layout_content_splitter_for_app("ppt_studio", reason="policy")
            self._schedule_chat_toggle_reposition()
            self._refresh_global_chat_context()

    def _mount_agent_chat_to(self, host_layout, *, before_widget=None) -> None:
        """将平台 Agent Chat 挂载到指定布局（如 PPT 编辑器 Chat 页签）。"""
        from PySide2.QtWidgets import QVBoxLayout

        if not isinstance(host_layout, QVBoxLayout):
            return
        parent_lay = self._agent_chat_container.parentWidget()
        if parent_lay is not None:
            old = parent_lay.layout()
            if old is not None:
                old.removeWidget(self._agent_chat_container)
        self._agent_chat_container.setParent(None)
        if before_widget is not None:
            idx = host_layout.indexOf(before_widget)
            if idx >= 0:
                host_layout.insertWidget(idx, self._agent_chat_container, 1)
                return
        host_layout.addWidget(self._agent_chat_container, 1)

    def _restore_agent_chat_to_sidebar(self) -> None:
        lay = getattr(self, "_agent_chat_sidebar_layout", None)
        if lay is None:
            return
        parent_lay = self._agent_chat_container.parentWidget()
        if parent_lay is not None:
            old = parent_lay.layout()
            if old is not None:
                old.removeWidget(self._agent_chat_container)
        self._agent_chat_container.setParent(None)
        lay.addWidget(self._agent_chat_container, 1)

    def open_notebook_folder(self, folder_id: str) -> None:
        self._on_nav_clicked("scratchpad")
        page = self._notebook_page()
        if page is not None and hasattr(page, "open_folder"):
            page.open_folder(folder_id)

    def _notebook_page(self):
        from app.apps.notebook.notebook_app_window import NotebookAppWindow

        w = self._app_pages.get("scratchpad")
        return w if isinstance(w, NotebookAppWindow) else None

    def _document_chat_storage_key(self, role_id: str) -> str:
        from app.apps.notebook.document_agent_chat import compose_document_chat_storage_key

        rid = str(role_id or "").strip()
        if self._is_digital_chat():
            persona = getattr(self, "_digital_persona", None) or {}
            return f"persona::{persona.get('id') or 'default'}"
        if self._active_nav_id != "scratchpad":
            if self._active_nav_id == "ppt_studio":
                ppt = self._ppt_studio_page()
                if ppt is not None:
                    from app.apps.ppt_studio.agent.ppt_agent_context import compose_ppt_chat_storage_key

                    return compose_ppt_chat_storage_key(rid, ppt.agent_chat_key())
            return rid
        nb = self._notebook_page()
        if nb is None:
            return rid
        return compose_document_chat_storage_key(rid, nb.agent_chat_key())

    def _current_agent_context(self) -> Dict[str, Any]:
        if self._is_digital_chat():
            persona = getattr(self, "_digital_persona", None) or {}
            return {"persona_id": str(persona.get("id") or "")}
        if self._active_nav_id == "code_camp":
            w = self._app_pages.get("code_camp")
            if w is not None and hasattr(w, "agent_context_for_agent"):
                return w.agent_context_for_agent()
            return {}
        if self._active_nav_id == "ppt_studio":
            ppt = self._ppt_studio_page()
            if ppt is not None and hasattr(ppt, "agent_context_for_agent"):
                return ppt.agent_context_for_agent()
            return {}
        nb = self._notebook_page()
        if nb is None:
            return {}
        if hasattr(nb, "agent_context_for_agent"):
            return nb.agent_context_for_agent()
        return nb.document_context_for_agent()

    def _current_document_context(self) -> Dict[str, Any]:
        return self._current_agent_context()

    def _current_system_role_cfg(self) -> Optional[Dict[str, Any]]:
        if self._is_digital_chat():
            return self._digital_role_cfg()
        app_id = str(self._active_nav_id or "")
        if app_id == "scratchpad":
            from app.common.agent.role_runtime import resolve_scratchpad_role

            nb = self._notebook_page()
            doc_ctx = nb.agent_context_for_agent() if nb is not None and hasattr(nb, "agent_context_for_agent") else {}
            found = resolve_scratchpad_role(self.system_roles, doc_ctx)
            if found:
                return found
        for x in self.system_roles:
            if str(x.get("app_id", "")) == app_id:
                if app_id == "code_camp" and str(x.get("id", "")) != "sys_code_camp_coach":
                    continue
                return x
        for x in self.system_roles:
            if app_id == "code_camp" and str(x.get("id", "")) == "sys_code_camp_coach":
                return x
        return None

    def _model_for_system_role(self, cfg: Dict[str, Any]) -> Dict[str, str]:
        from app.common.model_resolve import resolve_model_for_role

        found = resolve_model_for_role(cfg, self.models, self.config, require_api_key=True)
        return dict(found) if isinstance(found, dict) else {}

    def _refresh_global_chat_context(self) -> None:
        if self._is_web_chat_mode():
            aid = str(self.web_assistant_combo.currentData() or "")
            name = self.web_assistant_combo.currentText().strip() or "网页助手"
            self.fixed_role_label.setText(f"网页对话：{name}")
            self.fixed_role_label.setStyleSheet("color:#86efac;")
            self.user_input.setPlaceholderText("网页对话模式：消息发往网页 AI（不调用平台工具）")
            if aid:
                bucket = get_bucket(self.system_role_chats, web_panel_storage_key(aid))
                self._conv_toolbar.set_bucket(bucket)
                msgs = get_active_messages(bucket)[-10:]
                self._render_messages_to(self.chat_view, msgs)
            return
        cfg = self._current_system_role_cfg()
        if not cfg:
            self.fixed_role_label.setText("角色：未配置")
            self.chat_view.clear()
            return
        role_name = str(cfg.get("name", "") or "系统角色")
        model = self._model_for_system_role(cfg)
        if not model:
            from app.common.model_resolve import resolve_model_for_role

            preview = resolve_model_for_role(cfg, self.models, self.config, require_api_key=False)
            display_name = (preview or {}).get("display_name", "未绑定模型")
            if preview and not str(preview.get("api_key", "") or "").strip():
                display_name = f"{display_name}（缺少 API Key）"
        else:
            display_name = model.get("display_name", "未绑定模型")
        role_id = str(cfg.get("id", ""))
        doc_ctx = self._current_agent_context()
        doc_title = str(doc_ctx.get("title") or "").strip()
        scope_title = str(doc_ctx.get("scope_folder_title") or "").strip()
        if self._active_nav_id == "scratchpad":
            partition = str(doc_ctx.get("notebook_partition") or "")
            partition_label = {"knowledge": "📚知识库", "wengao": "📝文稿", "memo": "📌备忘录"}.get(partition, "")
            if doc_title:
                suffix = f" · {doc_title[:16]}"
            elif scope_title:
                suffix = f" · 📁{scope_title[:14]}"
            else:
                suffix = ""
            zone = f" · {partition_label}" if partition_label else ""
            self.fixed_role_label.setText(f"角色：{role_name}{zone}{suffix}")
        elif self._active_nav_id == "ppt_studio":
            if doc_title:
                self.fixed_role_label.setText(f"角色：{role_name} · {doc_title[:16]}")
            else:
                self.fixed_role_label.setText(f"角色：{role_name}")
        elif self._active_nav_id == "code_camp":
            if doc_title:
                scope = str(doc_ctx.get("scope_folder_title") or "")
                suffix = f" · {scope}/{doc_title[:14]}" if scope else f" · {doc_title[:16]}"
                self.fixed_role_label.setText(f"角色：{role_name}{suffix}")
            else:
                self.fixed_role_label.setText(f"角色：{role_name}")
        else:
            self.fixed_role_label.setText(f"角色：{role_name}")
        if self._is_digital_chat():
            persona = getattr(self, "_digital_persona", None) or {}
            self.fixed_role_label.setText(f"数字人：{persona.get('name') or '管家'} · {role_name}")
            self.user_input.setPlaceholderText("直接说要办的事：查任务、记进展、建计划都可以")
        elif self._active_nav_id == "ppt_studio" and getattr(self, "_ppt_in_edit_mode", False):
            self.user_input.setPlaceholderText("输入您的需求…（0/2000）")
        elif self._active_nav_id == "code_camp":
            self.user_input.setPlaceholderText("对管理者说：加一个外卖配送场景，并列出学习计划和题目。也可以对着当前题提问或批改。")
        else:
            self.user_input.setPlaceholderText("输入消息后点击发送")
        self.default_model_combo.blockSignals(True)
        self.default_model_combo.clear()
        self.default_model_combo.addItem(display_name)
        self.default_model_combo.blockSignals(False)
        storage_key = self._document_chat_storage_key(role_id)
        bucket = get_bucket(self.system_role_chats, storage_key)
        self._conv_toolbar.set_bucket(bucket)
        msgs = get_active_messages(bucket)[-20:]
        self._render_messages_to(self.chat_view, msgs)
        if self._home_chat_running() and storage_key == self._home_chat_owner_key:
            self._arm_live_anchor()
            self._flush_live_paint()
        elif self._home_chat_running():
            self._home_live_anchor = None
        self._scroll_home_chat_to_bottom(animated=False)

    def _agent_storage_key(self) -> str:
        if self._is_web_chat_mode() and self._web_mode is not None and self._web_mode.assistant_id:
            return web_panel_storage_key(self._web_mode.assistant_id)
        role_cfg = self._current_system_role_cfg()
        if not role_cfg:
            return ""
        return self._document_chat_storage_key(str(role_cfg.get("id", "")))

    def _get_agent_bucket(self):
        key = self._agent_storage_key()
        if not key:
            return {"active_id": "", "conversations": {}}
        return get_bucket(self.system_role_chats, key)

    def _set_agent_bucket(self, bucket) -> None:
        key = self._agent_storage_key()
        if not key:
            return
        self.system_role_chats = set_bucket(self.system_role_chats, key, bucket)
        self.storage.save_system_role_chats(self.system_role_chats)

    def _on_agent_conversation_changed(self) -> None:
        self._set_agent_bucket(self._conv_toolbar.bucket())
        msgs = get_active_messages(self._get_agent_bucket())
        if msgs:
            self._render_messages_to(self.chat_view, msgs[-20:])
        else:
            self.chat_view.setHtml("<p style='color:#94a3b8; padding:8px;'>暂无对话，点击「新对话」开始。</p>")
        self._scroll_home_chat_to_bottom(animated=False)

    def _on_delete_chat_message(self, msg_index: int) -> None:
        bucket = delete_message_at(self._get_agent_bucket(), msg_index)
        self._set_agent_bucket(bucket)
        self._conv_toolbar.set_bucket(bucket)
        msgs = get_active_messages(bucket)
        if msgs:
            self._render_messages_to(self.chat_view, msgs[-20:])
        else:
            self.chat_view.clear()
        self._scroll_home_chat_to_bottom(animated=False)

    def _on_toggle_chat_message_exclude(self, msg_index: int) -> None:
        bucket = toggle_message_exclude_from_memory(self._get_agent_bucket(), msg_index)
        self._set_agent_bucket(bucket)
        msgs = get_active_messages(bucket)
        self._render_messages_to(self.chat_view, msgs[-20:])
        self._scroll_home_chat_to_bottom(animated=False)

    def _default_model_info(self) -> Dict[str, str]:
        current = self.config.get("current_model_id", "")
        selected = None
        for m in self.models:
            if m.get("id") == current:
                selected = m
                break
        if selected and str(selected.get("api_key", "") or "").strip():
            return selected
        fallback = next((m for m in self.models if str(m.get("api_key", "") or "").strip()), None)
        if fallback:
            self.config["current_model_id"] = fallback.get("id", "")
            self.storage.save_config(self.config)
            self._refresh_default_model_select()
            return fallback
        return selected or (self.models[0] if self.models else {})

    def reload_agent_runtime_data(self) -> None:
        """模型/角色/配置变更后刷新各应用侧栏绑定展示。"""
        self.models = self.storage.load_models()
        self.config = self.storage.load_config()
        self.system_roles = self.storage.load_system_roles()
        self._refresh_default_model_select()
        self._refresh_global_chat_context()
        for app_id in ("scratchpad", "task_mgmt", "knowledge", "news", "english_learning", "ppt_studio"):
            w = self._app_pages.get(app_id)
            if w is None:
                continue
            if hasattr(w, "agent_refresh"):
                w.agent_refresh()
            elif hasattr(w, "_refresh_agent_chat_panel"):
                w._refresh_agent_chat_panel()
        llm_holder = getattr(self, "_llm_window_holder", None)
        if llm_holder is not None and hasattr(llm_holder, "_studio"):
            llm_holder._studio.context.roles.reload()
