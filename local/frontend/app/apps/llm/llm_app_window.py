"""AI Runtime Studio — 桌面入口（替代旧模型管理/chat 主界面）。"""

from __future__ import annotations

from typing import Any, Optional

from PySide2.QtWidgets import QMainWindow, QVBoxLayout, QWidget

from app.apps.llm.studio.shell import StudioShell


class LlmAppWindow(QMainWindow):
    """嵌入主 Shell 的 Runtime Studio。"""

    def __init__(self, project_root: str, embedded: bool = False) -> None:
        super().__init__()
        self._embedded_in_main = embedded
        self._project_root = project_root
        self._agent_shell: Any = None

        self.setWindowTitle("Agent 运行时工作台")
        self.resize(1400, 900)

        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        self._studio = StudioShell(project_root, agent_shell=None)
        lay.addWidget(self._studio, 1)

    def activate_embedded_view(self) -> None:
        self._studio.activate()

    @property
    def storage(self):
        return self._studio.context.storage
