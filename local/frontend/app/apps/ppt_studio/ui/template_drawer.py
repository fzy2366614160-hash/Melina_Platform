"""模板管理 Drawer（非独立页面）。"""

from __future__ import annotations

from typing import List

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from app.apps.ppt_studio.ppt_studio_theme import ppt_drawer_panel, ppt_template_thumb
from app.apps.ppt_studio.ui.ppt_click_frame import PptClickFrame
from app.apps.ppt_studio.ui.ppt_home_page import RECOMMENDED_TEMPLATES

_DRAWER_W = 400


class TemplateDrawer(QFrame):
    closed = Signal()
    template_selected = Signal(str, str)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("pptTemplateDrawer")
        self.setFixedWidth(_DRAWER_W)
        self.setStyleSheet(ppt_drawer_panel())
        self.hide()
        self._category = ""

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        head = QHBoxLayout()
        self._title = QLabel("模板管理")
        self._title.setStyleSheet("font-size:16px;font-weight:700;color:#ffffff;")
        btn_close = QPushButton("✕")
        btn_close.setFixedSize(28, 28)
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.setStyleSheet(
            "QPushButton{background:transparent;color:#94a3b8;border:none;font-size:16px;}"
            "QPushButton:hover{color:#ffffff;}"
        )
        btn_close.clicked.connect(self.close_drawer)
        head.addWidget(self._title)
        head.addStretch(1)
        head.addWidget(btn_close)
        lay.addLayout(head)

        self._subtitle = QLabel("")
        self._subtitle.setWordWrap(True)
        self._subtitle.setStyleSheet("font-size:12px;color:#64748b;")
        lay.addWidget(self._subtitle)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        grid_host = QWidget()
        self._grid = QGridLayout(grid_host)
        self._grid.setSpacing(12)
        scroll.setWidget(grid_host)
        lay.addWidget(scroll, 1)

    def open_drawer(self, category_id: str, category_label: str) -> None:
        self._category = category_id
        self._title.setText("模板管理")
        self._subtitle.setText(f"分类：{category_label}（Phase 3 接入 Template Engine）")
        self._rebuild_grid(category_label)
        self._position()
        self.show()
        self.raise_()

    def close_drawer(self) -> None:
        self.hide()
        self.closed.emit()

    def resize_event_parent(self) -> None:
        if self.isVisible():
            self._position()

    def _position(self) -> None:
        p = self.parentWidget()
        if p is None:
            return
        self.setGeometry(p.width() - _DRAWER_W, 0, _DRAWER_W, p.height())

    def _rebuild_grid(self, category_label: str) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        names: List[str] = [category_label] + [t[0] for t in RECOMMENDED_TEMPLATES]
        for i, name in enumerate(names[:8]):
            bg1, bg2 = RECOMMENDED_TEMPLATES[i % len(RECOMMENDED_TEMPLATES)][1:3]
            cell = self._make_cell(name, bg1, bg2)
            self._grid.addWidget(cell, i // 2, i % 2)

    def _make_cell(self, name: str, bg1: str, bg2: str) -> QFrame:
        def _click() -> None:
            self.template_selected.emit(self._category, name)

        cell = PptClickFrame(_click)
        cell.setObjectName("pptTemplateThumb")
        cell.setStyleSheet(ppt_template_thumb())
        cell.setMinimumHeight(100)
        vl = QVBoxLayout(cell)
        vl.setContentsMargins(8, 8, 8, 8)
        prev = QFrame()
        prev.setMinimumHeight(56)
        prev.setStyleSheet(
            f"background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {bg1},stop:1 {bg2});border-radius:6px;"
        )
        vl.addWidget(prev)
        lbl = QLabel(name)
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setStyleSheet("font-size:11px;color:#94a3b8;")
        vl.addWidget(lbl)
        return cell
