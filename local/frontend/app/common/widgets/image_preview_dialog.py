"""富文本内嵌图片：全屏预览对话框。"""

from typing import Optional

from PySide2.QtCore import Qt
from PySide2.QtGui import QPixmap
from PySide2.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget


class ImagePreviewDialog(QDialog):
    def __init__(self, pixmap: QPixmap, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("图片预览")
        self.setModal(True)
        lay = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QLabel()
        inner.setAlignment(Qt.AlignCenter)
        inner.setPixmap(pixmap)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        btn = QPushButton("关闭")
        btn.clicked.connect(self.accept)
        row.addWidget(btn)
        lay.addLayout(row)
        w = min(920, max(420, pixmap.width() + 48))
        h = min(780, max(320, pixmap.height() + 100))
        self.resize(w, h)
