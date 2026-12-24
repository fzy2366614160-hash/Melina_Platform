"""PPT Studio 顶栏。"""

from __future__ import annotations

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget

from app.apps.ppt_studio.ppt_studio_theme import PPT_HEADER, PPT_ORANGE, ppt_header_btn


class PptHeaderBar(QFrame):
    new_project_clicked = Signal()
    open_project_clicked = Signal()
    import_document_clicked = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("pptHeaderBar")
        self.setFixedHeight(52)
        self.setStyleSheet(f"QFrame#pptHeaderBar {{ background:{PPT_HEADER}; border-bottom:1px solid #2A3446; }}")

        root = QHBoxLayout(self)
        root.setContentsMargins(16, 0, 16, 0)
        root.setSpacing(16)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel("P")
        logo.setFixedSize(28, 28)
        logo.setAlignment(Qt.AlignCenter)
        logo.setStyleSheet(
            f"background:{PPT_ORANGE}; color:#ffffff; font-size:15px; font-weight:800;"
            f"border-radius:6px;"
        )
        brand.addWidget(logo)
        title = QLabel("PPT Studio")
        title.setStyleSheet("font-size:16px;font-weight:700;color:#ffffff;")
        brand.addWidget(title)
        root.addLayout(brand)

        root.addStretch(1)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self._btn_new = QPushButton("＋  新建项目")
        self._btn_open = QPushButton("📂  打开项目")
        self._btn_import = QPushButton("📄  导入文档  ▾")
        for btn in (self._btn_new, self._btn_open, self._btn_import):
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(ppt_header_btn())
        self._btn_new.clicked.connect(self.new_project_clicked.emit)
        self._btn_open.clicked.connect(self.open_project_clicked.emit)
        import_menu = QMenu(self)
        for label, kind in (("Word 文档 (.docx)", "word"), ("PDF 文档", "pdf"), ("文本 (.txt)", "txt")):
            import_menu.addAction(label, lambda k=kind: self.import_document_clicked.emit(k))
        self._btn_import.setMenu(import_menu)
        actions.addWidget(self._btn_new)
        actions.addWidget(self._btn_open)
        actions.addWidget(self._btn_import)
        root.addLayout(actions)

        root.addStretch(1)

        user_wrap = QHBoxLayout()
        user_wrap.setSpacing(8)
        avatar = QLabel("助")
        avatar.setFixedSize(30, 30)
        avatar.setAlignment(Qt.AlignCenter)
        avatar.setStyleSheet(
            "background:#1e293b;color:#e2e8f0;font-size:12px;font-weight:700;border-radius:15px;"
        )
        user_wrap.addWidget(avatar)
        user_col = QVBoxLayout()
        user_col.setSpacing(0)
        user_name = QLabel("开发小助手")
        user_name.setStyleSheet("font-size:13px;font-weight:600;color:#e2e8f0;")
        user_role = QLabel("PPT Studio")
        user_role.setStyleSheet("font-size:11px;color:#64748b;")
        user_col.addWidget(user_name)
        user_col.addWidget(user_role)
        user_wrap.addLayout(user_col)
        root.addLayout(user_wrap)
