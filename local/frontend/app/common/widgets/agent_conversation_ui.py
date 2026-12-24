"""Agent 对话管理 UI：工具栏、历史选择、消息右键菜单。"""

from __future__ import annotations

from typing import Callable, List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.common.agent.conversation_store import (
    AgentBucket,
    Message,
    delete_active_conversation,
    get_active_conversation,
    list_conversations,
    message_preview,
    new_conversation,
    switch_conversation,
)


class AgentConversationToolbar(QWidget):
    """新对话 / 历史 / 删除当前对话。"""

    conversationChanged = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._bucket: AgentBucket = {"active_id": "", "conversations": {}}
        self._lbl_current = QLabel("当前：新对话")
        self._lbl_current.setStyleSheet("color:#94a3b8; font-size:12px;")
        self._btn_new = QPushButton("新对话")
        self._btn_history = QPushButton("历史对话")
        self._btn_delete = QPushButton("删除对话")
        for btn in (self._btn_new, self._btn_history, self._btn_delete):
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(
                "QPushButton { background:#1e293b; color:#e2e8f0; border:1px solid #334155; "
                "border-radius:6px; padding:4px 10px; font-size:12px; }"
                "QPushButton:hover { background:#334155; }"
            )
        self._btn_new.clicked.connect(self._on_new)
        self._btn_history.clicked.connect(self._on_history)
        self._btn_delete.clicked.connect(self._on_delete)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        row.addWidget(self._btn_new)
        row.addWidget(self._btn_history)
        row.addWidget(self._btn_delete)
        row.addWidget(self._lbl_current, 1)

    def set_bucket(self, bucket: AgentBucket) -> None:
        self._bucket = dict(bucket or {})
        conv = get_active_conversation(self._bucket)
        if conv:
            title = str(conv.get("title", "") or "对话")
            count = len(conv.get("messages") or [])
            self._lbl_current.setText(f"当前：{title}（{count} 条）")
        else:
            self._lbl_current.setText("当前：无对话")

    def bucket(self) -> AgentBucket:
        return dict(self._bucket)

    def _on_new(self) -> None:
        self._bucket = new_conversation(self._bucket)
        self.set_bucket(self._bucket)
        self.conversationChanged.emit()

    def _on_delete(self) -> None:
        conv = get_active_conversation(self._bucket)
        if not conv:
            return
        title = str(conv.get("title", "") or "当前对话")
        ok = QMessageBox.question(
            self,
            "删除对话",
            f"确定删除「{title}」？\n删除后无法恢复，但其他对话不受影响。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ok != QMessageBox.Yes:
            return
        self._bucket = delete_active_conversation(self._bucket)
        self.set_bucket(self._bucket)
        self.conversationChanged.emit()

    def _on_history(self) -> None:
        conv_id = pick_conversation_dialog(self, self._bucket)
        if not conv_id:
            return
        self._bucket = switch_conversation(self._bucket, conv_id)
        self.set_bucket(self._bucket)
        self.conversationChanged.emit()


def pick_conversation_dialog(parent: QWidget, bucket: AgentBucket) -> Optional[str]:
    convs = list_conversations(bucket)
    if not convs:
        QMessageBox.information(parent, "历史对话", "暂无历史对话，请先开始新对话。")
        return None
    dlg = QDialog(parent)
    dlg.setWindowTitle("加载历史对话")
    dlg.resize(480, 360)
    lay = QVBoxLayout(dlg)
    lay.addWidget(QLabel("双击或选中后点「加载」切换对话："))
    lst = QListWidget()
    active = str(bucket.get("active_id", "") or "")
    for conv in convs:
        cid = str(conv.get("id", ""))
        title = str(conv.get("title", "") or "未命名")
        updated = str(conv.get("updated_at", "") or "")
        count = len(conv.get("messages") or [])
        item = QListWidgetItem(f"{title}  ·  {count} 条  ·  {updated}")
        item.setData(Qt.UserRole, cid)
        lst.addItem(item)
        if cid == active:
            item.setSelected(True)
            lst.setCurrentItem(item)
    lay.addWidget(lst, 1)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.accepted.connect(dlg.accept)
    buttons.rejected.connect(dlg.reject)
    lay.addWidget(buttons)

    def _accept_item(item: QListWidgetItem) -> None:
        lst.setCurrentItem(item)
        dlg.accept()

    lst.itemDoubleClicked.connect(_accept_item)
    if dlg.exec_() != QDialog.Accepted:
        return None
    item = lst.currentItem()
    if item is None:
        return None
    return str(item.data(Qt.UserRole) or "")


def attach_message_context_menu(
    view,
    *,
    get_messages: Callable[[], List[Message]],
    on_delete_message: Callable[[int], None],
    on_toggle_exclude: Callable[[int], None],
) -> None:
    """为 QTextEdit / QTextBrowser 绑定消息右键菜单。"""

    view.setContextMenuPolicy(Qt.CustomContextMenu)

    def _open_menu(pos) -> None:
        messages = get_messages()
        if not messages:
            return
        menu = QMenu(view)
        menu.setStyleSheet(
            "QMenu { background:#1e293b; color:#e2e8f0; border:1px solid #334155; }"
            "QMenu::item:selected { background:#334155; }"
        )
        msg_menu = menu.addMenu("对此消息操作")
        for idx, m in enumerate(messages):
            action = msg_menu.addAction(message_preview(m))
            action.setData(idx)
        chosen = menu.exec_(view.mapToGlobal(pos))
        if chosen is None:
            return
        idx = chosen.data()
        if idx is None:
            return
        try:
            msg_idx = int(idx)
        except (TypeError, ValueError):
            return
        if msg_idx < 0 or msg_idx >= len(messages):
            return
        act_menu = QMenu(view)
        act_menu.setStyleSheet(menu.styleSheet())
        del_act = act_menu.addAction("删除此消息")
        excl = messages[msg_idx]
        excluded = bool(excl.get("exclude_from_memory"))
        toggle_act = act_menu.addAction("取消「不计入记忆」" if excluded else "不计入记忆")
        picked = act_menu.exec_(view.mapToGlobal(pos))
        if picked is del_act:
            on_delete_message(msg_idx)
        elif picked is toggle_act:
            on_toggle_exclude(msg_idx)

    view.customContextMenuRequested.connect(_open_menu)
