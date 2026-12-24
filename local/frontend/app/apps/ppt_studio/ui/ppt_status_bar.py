"""PPT Studio 底部状态栏。"""

from __future__ import annotations

from PySide2.QtCore import Qt
from PySide2.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSlider

from app.apps.ppt_studio.ppt_studio_theme import PPT_STATUS


class PptStatusBar(QFrame):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("pptStatusBar")
        self.setFixedHeight(32)
        self.setStyleSheet(f"QFrame#pptStatusBar {{ background:{PPT_STATUS}; border-top:1px solid #2A3446; }}")

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 0, 16, 0)
        lay.setSpacing(16)

        self._lbl_project = QLabel("当前项目：—")
        self._lbl_project.setStyleSheet("font-size:12px;color:#94a3b8;")
        lay.addWidget(self._lbl_project)
        lay.addStretch(1)

        self._lbl_pages = QLabel("共 0 页")
        self._lbl_words = QLabel("字数: 0")
        self._lbl_duration = QLabel("预估时长: —")
        for lbl in (self._lbl_pages, self._lbl_words, self._lbl_duration):
            lbl.setStyleSheet("font-size:12px;color:#64748b;")
            lay.addWidget(lbl)

        lay.addSpacing(12)
        btn_minus = QPushButton("−")
        btn_plus = QPushButton("＋")
        for btn in (btn_minus, btn_plus):
            btn.setFixedSize(22, 22)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(
                "QPushButton{background:#1a1d26;color:#94a3b8;border:1px solid #2A3446;border-radius:4px;font-weight:700;}"
                "QPushButton:hover{color:#ffffff;}"
            )
        self._slider = QSlider(Qt.Horizontal)
        self._slider.setRange(50, 150)
        self._slider.setValue(100)
        self._slider.setFixedWidth(80)
        self._lbl_zoom = QLabel("100%")
        self._lbl_zoom.setFixedWidth(36)
        self._lbl_zoom.setStyleSheet("font-size:12px;color:#94a3b8;")
        self._slider.valueChanged.connect(lambda v: self._lbl_zoom.setText(f"{v}%"))
        btn_minus.clicked.connect(lambda: self._slider.setValue(max(50, self._slider.value() - 10)))
        btn_plus.clicked.connect(lambda: self._slider.setValue(min(150, self._slider.value() + 10)))
        lay.addWidget(btn_minus)
        lay.addWidget(self._slider)
        lay.addWidget(self._lbl_zoom)
        lay.addWidget(btn_plus)

    def set_project_info(
        self,
        *,
        title: str = "",
        pages: int = 0,
        words: int = 0,
        duration_min: int = 0,
    ) -> None:
        self._lbl_project.setText(f"当前项目：{title}" if title else "当前项目：—")
        self._lbl_pages.setText(f"共 {pages} 页")
        self._lbl_words.setText(f"字数: {words:,}")
        self._lbl_duration.setText(f"预估时长: {duration_min} 分钟" if duration_min > 0 else "预估时长: —")

    def set_demo_stats(self) -> None:
        self.set_project_info(title="智能制造解决方案汇报", pages=25, words=15680, duration_min=18)
