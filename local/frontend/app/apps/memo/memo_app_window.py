"""备忘录应用窗口。"""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

class MemoAppWindow(QDialog):
    def __init__(self, memo_tags: List[Dict[str, str]], parent=None, embedded: bool = False) -> None:
        super().__init__(parent)
        self.setWindowTitle("备忘录")
        self.resize(760, 560)
        self._embedded = embedded
        if embedded:
            self.setWindowFlags(Qt.Widget)
        self.memo_tags = [dict(m) for m in memo_tags]
        self.current_id = ""
        self._build_ui()
        self._refresh_list()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        left = QVBoxLayout()
        right = QVBoxLayout()
        root.addLayout(left, 2)
        root.addLayout(right, 3)
        self.list_widget = QListWidget()
        self.list_widget.itemClicked.connect(self._on_select)
        left.addWidget(self.list_widget)

        form = QFormLayout()
        self.input_title = QLineEdit()
        self.input_time = QLineEdit()
        self.input_content = QPlainTextEdit()
        self.input_title.setReadOnly(True)
        self.input_time.setReadOnly(True)
        form.addRow("标题", self.input_title)
        form.addRow("执行时间", self.input_time)
        form.addRow("内容", self.input_content)
        right.addLayout(form)
        btns = QHBoxLayout()
        self.btn_save = QPushButton("保存修改")
        self.btn_del = QPushButton("删除")
        self.btn_close = QPushButton("关闭")
        self.btn_save.clicked.connect(self._save_item)
        self.btn_del.clicked.connect(self._delete_item)
        self.btn_close.clicked.connect(self.accept)
        btns.addWidget(self.btn_save)
        btns.addWidget(self.btn_del)
        if not getattr(self, "_embedded", False):
            btns.addWidget(self.btn_close)
        right.addLayout(btns)

    def _refresh_list(self) -> None:
        self.list_widget.clear()
        for memo in sorted(self.memo_tags, key=lambda x: x.get("execute_time", "")):
            title = memo.get("title", "未命名")
            execute_time = memo.get("execute_time", "")
            item = QListWidgetItem(f"{title}    {execute_time}")
            item.setData(Qt.UserRole, memo.get("id", ""))
            self.list_widget.addItem(item)

    def _find_item(self, memo_id: str) -> Optional[Dict[str, str]]:
        for memo in self.memo_tags:
            if memo.get("id") == memo_id:
                return memo
        return None

    def _on_select(self, item: QListWidgetItem) -> None:
        memo = self._find_item(item.data(Qt.UserRole))
        if not memo:
            return
        self.current_id = memo.get("id", "")
        self.input_title.setText(memo.get("title", ""))
        self.input_time.setText(memo.get("execute_time", ""))
        self.input_content.setPlainText(memo.get("content", ""))

    def _save_item(self) -> None:
        if not self.current_id:
            return
        memo = self._find_item(self.current_id)
        if memo:
            memo["content"] = self.input_content.toPlainText().strip()
            QMessageBox.information(self, "提示", "已保存。")

    def _delete_item(self) -> None:
        if not self.current_id:
            return
        ok = QMessageBox.question(self, "确认", "确定删除该备忘录标签吗？")
        if ok != QMessageBox.Yes:
            return
        self.memo_tags = [m for m in self.memo_tags if m.get("id") != self.current_id]
        self.current_id = ""
        self.input_title.clear()
        self.input_time.clear()
        self.input_content.clear()
        self._refresh_list()


