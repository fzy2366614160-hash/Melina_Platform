"""文档树选择对话框（深色主题）：另存为 / 打开文稿。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.apps.notebook import model as nbm
from app.common.storage import JsonStorage
from app.common.typography import FONT_BODY

ROLE_NB_PICK = Qt.UserRole + 71
ROLE_NB_KIND = Qt.UserRole + 72

_NB_DIALOG_QSS = f"""
QDialog, QWidget {{ background: #0F141C; color: #E2E8F0; }}
QLabel {{ color: #E2E8F0; font-size: {FONT_BODY}px; }}
QLineEdit {{
    background: #1E2633; color: #E2E8F0; border: 1px solid #2A3446;
    border-radius: 8px; padding: 8px 12px; font-size: {FONT_BODY}px;
}}
QTreeWidget {{
    background: #151B26; color: #E2E8F0; border: 1px solid #2A3446;
    border-radius: 8px; font-size: {FONT_BODY}px;
}}
QTreeWidget::item {{ padding: 6px 4px; color: #E2E8F0; }}
QTreeWidget::item:selected {{ background: #2563EB; color: #FFFFFF; }}
QTreeWidget::item:hover {{ background: rgba(37, 99, 235, 0.25); }}
QPushButton {{
    background: #1E2633; color: #E2E8F0; border: 1px solid #2A3446;
    border-radius: 8px; padding: 8px 16px; font-size: {FONT_BODY}px; font-weight: 600;
    min-height: 36px;
}}
QPushButton:hover {{ background: #273449; }}
QMessageBox {{ background: #0F141C; }}
QMessageBox QLabel {{ color: #E2E8F0; font-size: {FONT_BODY}px; min-width: 280px; }}
QInputDialog {{ background: #0F141C; }}
QInputDialog QLabel {{ color: #E2E8F0; font-size: {FONT_BODY}px; }}
QMenu {{ background: #1E2633; color: #E2E8F0; border: 1px solid #2A3446; padding: 4px; }}
QMenu::item {{ padding: 8px 24px; font-size: {FONT_BODY}px; }}
QMenu::item:selected {{ background: #2563EB; color: #FFFFFF; }}
QDialogButtonBox {{ padding-top: 14px; }}
QDialogButtonBox QPushButton {{
    background: #1E2633; color: #E2E8F0; border: 1px solid #2A3446;
    border-radius: 8px; padding: 8px 16px; font-size: {FONT_BODY}px; font-weight: 600;
    min-width: 88px; min-height: 36px;
}}
QDialogButtonBox QPushButton:hover {{ background: #273449; }}
QDialogButtonBox QPushButton:default {{
    background: #2563EB; color: #FFFFFF; border: 1px solid #2563EB;
}}
QDialogButtonBox QPushButton:default:hover {{ background: #1D4ED8; }}
"""


def _apply_dark_theme(widget: QWidget) -> None:
    widget.setStyleSheet(_NB_DIALOG_QSS)


def _styled_message_box(
    parent: Optional[QWidget],
    icon: QMessageBox.Icon,
    title: str,
    text: str,
    buttons: QMessageBox.StandardButtons = QMessageBox.Ok,
    default_button: QMessageBox.StandardButton = QMessageBox.Ok,
) -> int:
    box = QMessageBox(parent)
    box.setIcon(icon)
    box.setWindowTitle(title)
    box.setText(text)
    box.setStandardButtons(buttons)
    box.setDefaultButton(default_button)
    _apply_dark_theme(box)
    return box.exec_()


def dark_information(parent: Optional[QWidget], title: str, text: str) -> int:
    return _styled_message_box(parent, QMessageBox.Information, title, text)


def dark_warning(parent: Optional[QWidget], title: str, text: str) -> int:
    return _styled_message_box(parent, QMessageBox.Warning, title, text)


def dark_question(
    parent: Optional[QWidget],
    title: str,
    text: str,
    buttons: QMessageBox.StandardButtons = QMessageBox.Yes | QMessageBox.No,
    default_button: QMessageBox.StandardButton = QMessageBox.No,
) -> int:
    return _styled_message_box(parent, QMessageBox.Question, title, text, buttons, default_button)


def dark_confirm_discard(
    parent: Optional[QWidget],
    title: str,
    text: str,
) -> int:
    return _styled_message_box(
        parent,
        QMessageBox.Warning,
        title,
        text,
        QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
        QMessageBox.Cancel,
    )


def dark_input_text(
    parent: Optional[QWidget],
    title: str,
    label: str,
    default: str = "",
) -> tuple:
    dlg = QInputDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setLabelText(label)
    dlg.setTextValue(default)
    _apply_dark_theme(dlg)
    ok = dlg.exec_() == QDialog.Accepted
    return str(dlg.textValue()).strip(), ok


def _fill_folder_tree_only(parent_it: QTreeWidgetItem, children: List[Any]) -> None:
    """仅填充文件夹节点（另存为时不可选文件作父节点）。"""
    nodes = nbm._sort_nodes_by_title([c for c in children if isinstance(c, dict)])  # noqa: SLF001
    for n in nodes:
        if str(n.get("node_type", "")) != "folder":
            continue
        it = QTreeWidgetItem(parent_it)
        it.setText(0, str(n.get("title", "未命名")))
        it.setData(0, ROLE_NB_PICK, str(n.get("id", "")))
        it.setData(0, ROLE_NB_KIND, "folder")
        ch = n.get("children") or []
        if isinstance(ch, list) and ch:
            _fill_folder_tree_only(it, ch)


def _fill_tree_sorted(parent_it: QTreeWidgetItem, children: List[Any]) -> None:
    nodes = nbm._sort_nodes_by_title([c for c in children if isinstance(c, dict)])  # noqa: SLF001
    for n in nodes:
        nt = str(n.get("node_type", ""))
        it = QTreeWidgetItem(parent_it)
        it.setText(0, str(n.get("title", "未命名")))
        it.setData(0, ROLE_NB_PICK, str(n.get("id", "")))
        it.setData(0, ROLE_NB_KIND, nt)
        if nt == "file":
            it.setToolTip(0, "双击打开")
        ch = n.get("children") or []
        if isinstance(ch, list) and ch:
            _fill_tree_sorted(it, ch)


class SaveToNotebookDialog(QDialog):
    """在「文稿」或「知识库」子树中选文件夹位置并输入标题。"""

    def __init__(self, storage: JsonStorage, default_title: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._storage = storage
        self.setWindowTitle("另存为文稿")
        self.resize(440, 520)
        _apply_dark_theme(self)
        self._chosen_target = ""
        self._chosen_title = ""
        self._ws = storage.load_notebook_workspace()
        nbm.migrate_workspace_flatten(self._ws)
        nbm.ensure_knowledge_root(self._ws)
        self._roots: List[Dict[str, Any]] = self._ws.get("roots") or []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)
        lay.addWidget(QLabel("选择保存位置（文稿 / 知识库，右键可新建子文件夹）："))
        self._tree = QTreeWidget()
        self._tree.setHeaderHidden(True)
        self._tree.setMinimumHeight(280)
        self._tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._on_tree_context_menu)
        self._rebuild_tree()
        lay.addWidget(self._tree, 1)
        lay.addWidget(QLabel("文稿标题："))
        self._title_edit = QLineEdit((default_title or "").strip()[:80])
        lay.addWidget(self._title_edit)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._try_accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _rebuild_tree(self) -> None:
        self._tree.clear()
        # 显示「文稿」和「知识库」两棵树
        for root_id in (nbm.NB_WENGao, nbm.NB_KNOWLEDGE):
            root_node = nbm.find_node(self._roots, root_id)
            if not root_node:
                continue
            top = QTreeWidgetItem(self._tree)
            top.setText(0, str(root_node.get("title", root_id)))
            top.setData(0, ROLE_NB_PICK, str(root_node.get("id", "")))
            top.setData(0, ROLE_NB_KIND, "folder")
            _fill_folder_tree_only(top, root_node.get("children") or [])
        self._tree.expandAll()
        # 默认选中「文稿」根节点
        if self._tree.topLevelItemCount() > 0:
            self._tree.setCurrentItem(self._tree.topLevelItem(0))

    def _persist_workspace(self) -> None:
        self._storage.save_notebook_workspace(self._ws)

    def _on_tree_context_menu(self, pos) -> None:
        it = self._tree.itemAt(pos)
        if not it:
            return
        nid = str(it.data(0, ROLE_NB_PICK) or "")
        if not nid:
            return
        # 允许在「文稿」和「知识库」树下新建子文件夹
        if not (nid == nbm.NB_WENGao or nid == nbm.NB_KNOWLEDGE
                or nbm.is_under_wengao(self._roots, nid)
                or nbm.is_under_knowledge(self._roots, nid)):
            return
        if str(it.data(0, ROLE_NB_KIND) or "") != "folder":
            return
        menu = QMenu(self)
        _apply_dark_theme(menu)
        act = menu.addAction("新建文件夹")
        act.triggered.connect(lambda: self._add_folder_under(nid))
        menu.exec_(self._tree.mapToGlobal(pos))

    def _add_folder_under(self, parent_id: str) -> None:
        title, ok = dark_input_text(self, "新建文件夹", "文件夹名称：")
        if not ok or not title:
            return
        title = title[:80]
        folder_node: Dict[str, Any] = {
            "id": nbm.new_folder_id(),
            "title": title,
            "node_type": "folder",
            "children": [],
        }
        if not nbm.insert_folder_under(self._roots, parent_id, folder_node):
            dark_warning(self, "提示", "无法在该位置创建文件夹。")
            return
        self._persist_workspace()
        self._rebuild_tree()
        new_id = folder_node["id"]
        it = self._find_tree_item_by_id(new_id)
        if it is not None:
            self._tree.setCurrentItem(it)
            self._tree.scrollToItem(it)

    def _find_tree_item_by_id(self, node_id: str) -> Optional[QTreeWidgetItem]:
        def walk(item: QTreeWidgetItem) -> Optional[QTreeWidgetItem]:
            if str(item.data(0, ROLE_NB_PICK) or "") == node_id:
                return item
            for i in range(item.childCount()):
                got = walk(item.child(i))
                if got is not None:
                    return got
            return None

        for i in range(self._tree.topLevelItemCount()):
            got = walk(self._tree.topLevelItem(i))
            if got is not None:
                return got
        return None

    def _try_accept(self) -> None:
        it = self._tree.currentItem()
        if not it:
            dark_warning(self, "提示", "请选择保存位置。")
            return
        tid = str(it.data(0, ROLE_NB_PICK) or "")
        kind = str(it.data(0, ROLE_NB_KIND) or "")
        if kind != "folder":
            dark_warning(self, "提示", "只能选择文件夹作为保存位置，不能选择文稿文件。")
            return
        if not tid or not (
            tid == nbm.NB_WENGao
            or tid == nbm.NB_KNOWLEDGE
            or nbm.is_under_wengao(self._roots, tid)
            or nbm.is_under_knowledge(self._roots, tid)
        ):
            dark_warning(self, "提示", "只能选择「文稿」或「知识库」树内的文件夹。")
            return
        title = self._title_edit.text().strip()
        if not title:
            dark_warning(self, "提示", "请输入文稿标题。")
            return
        self._chosen_target = tid
        self._chosen_title = title[:80]
        self.accept()

    def chosen_target_id(self) -> str:
        return self._chosen_target

    def chosen_title(self) -> str:
        return self._chosen_title


class OpenFromNotebookDialog(QDialog):
    """浏览文档树，双击文件打开。"""

    def __init__(self, storage: JsonStorage, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("打开文稿")
        self.resize(480, 560)
        _apply_dark_theme(self)
        self.selected_file_id = ""
        self.selected_title = ""
        self.selected_html = ""

        ws = storage.load_notebook_workspace()
        nbm.migrate_workspace_flatten(ws)
        nbm.ensure_knowledge_root(ws)
        roots: List[Dict[str, Any]] = ws.get("roots") or []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)
        lay.addWidget(QLabel("双击文件即可打开（文稿 / 知识库）："))
        self._tree = QTreeWidget()
        self._tree.setHeaderHidden(True)
        self._tree.itemDoubleClicked.connect(self._on_double_click)
        for root in roots:
            if not isinstance(root, dict):
                continue
            rid = str(root.get("id", ""))
            if rid == nbm.NB_ROOT_MEMO:
                continue
            top = QTreeWidgetItem(self._tree)
            top.setText(0, str(root.get("title", "未命名")))
            top.setData(0, ROLE_NB_PICK, rid)
            top.setData(0, ROLE_NB_KIND, "folder")
            _fill_tree_sorted(top, root.get("children") or [])
        self._tree.expandToDepth(1)
        lay.addWidget(self._tree, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._roots = roots

    def _on_double_click(self, item: QTreeWidgetItem, _col: int) -> None:
        if str(item.data(0, ROLE_NB_KIND) or "") != "file":
            return
        nid = str(item.data(0, ROLE_NB_PICK) or "")
        node = nbm.find_node(self._roots, nid)
        if not node:
            return
        self.selected_file_id = nid
        self.selected_title = str(node.get("title", "未命名"))
        self.selected_html = str(node.get("content", "") or "")
        self.accept()
