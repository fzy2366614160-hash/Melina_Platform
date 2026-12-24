"""添加/编辑网页助手对话框。"""

from __future__ import annotations

from typing import Optional

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
)


class AssistantDialog(QDialog):
    def __init__(
        self,
        parent=None,
        *,
        name: str = "",
        url: str = "",
        title: str = "添加网页助手",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(420)
        self.setModal(True)

        root = QVBoxLayout(self)
        hint = QLabel("输入助手名称与目标网页地址（如 doubao.com/chat）。")
        hint.setWordWrap(True)
        hint.setObjectName("WebAgentMuted")
        root.addWidget(hint)

        form = QFormLayout()
        self.name_edit = QLineEdit(name)
        self.name_edit.setPlaceholderText("例如：豆包")
        self.url_edit = QLineEdit(url)
        self.url_edit.setPlaceholderText("例如：https://www.doubao.com/chat")
        form.addRow("助手名称", self.name_edit)
        form.addRow("网页地址", self.url_edit)
        root.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def values(self) -> tuple[str, str]:
        return self.name_edit.text().strip(), self.url_edit.text().strip()
