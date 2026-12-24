"""图片工作区 Dialog（项目级 Workspace）。"""

from __future__ import annotations

import os
from typing import List, Optional

from PySide2.QtCore import Qt
from PySide2.QtGui import QPixmap
from PySide2.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
    QFileDialog,
)

from app.apps.ppt_studio.ppt_studio_theme import ppt_header_btn
from app.apps.ppt_studio.services.image_workspace import ImageAsset, ImageWorkspaceService
from app.apps.tasks.work_system_theme import DS_PAGE


class ImageWorkspaceDialog(QDialog):
    """项目级图片 Workspace：导入文件夹、缩略图、Caption。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("图片工作区")
        self.setModal(False)
        self.resize(720, 480)
        self.setStyleSheet(f"QDialog {{ background:{DS_PAGE}; color:#e2e8f0; }}")
        self._project_dir = ""
        self._service: Optional[ImageWorkspaceService] = None
        self._grid_host: Optional[QWidget] = None
        self._grid_layout: Optional[QGridLayout] = None
        self._build_ui()

    def set_project_dir(self, project_dir: str) -> None:
        self._project_dir = str(project_dir or "").strip()
        self._service = ImageWorkspaceService(self._project_dir) if self._project_dir else None
        self._refresh_grid()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(16)

        head = QHBoxLayout()
        title = QLabel("图片工作区")
        title.setStyleSheet("font-size:18px;font-weight:700;color:#ffffff;")
        head.addWidget(title)
        head.addStretch(1)
        self._btn_import = QPushButton("导入文件夹")
        self._btn_import.setCursor(Qt.PointingHandCursor)
        self._btn_import.setStyleSheet(ppt_header_btn())
        self._btn_import.clicked.connect(self._import_folder)
        head.addWidget(self._btn_import)
        root.addLayout(head)

        hint = QLabel(
            "项目级图片 Workspace。导入后自动生成缩略图与 Caption；"
            "AI 按页面语义弱匹配，每张图片最多使用一次。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("font-size:13px;color:#64748b;")
        root.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._grid_host = QWidget()
        self._grid_layout = QGridLayout(self._grid_host)
        self._grid_layout.setSpacing(12)
        scroll.setWidget(self._grid_host)
        root.addWidget(scroll, 1)

        foot = QHBoxLayout()
        self._lbl_count = QLabel("0 张图片")
        self._lbl_count.setStyleSheet("font-size:12px;color:#64748b;")
        foot.addWidget(self._lbl_count)
        foot.addStretch(1)
        btn_close = QPushButton("关闭")
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.setStyleSheet(ppt_header_btn())
        btn_close.clicked.connect(self.accept)
        foot.addWidget(btn_close)
        root.addLayout(foot)

    def _import_folder(self) -> None:
        if not self._service:
            QMessageBox.warning(self, "提示", "请先打开或创建一个 PPT 项目。")
            return
        folder = QFileDialog.getExistingDirectory(self, "选择图片文件夹")
        if not folder:
            return
        try:
            imported = self._service.import_folder(folder)
            self._refresh_grid()
            QMessageBox.information(self, "导入完成", f"成功导入 {len(imported)} 张图片。")
        except Exception as exc:
            QMessageBox.warning(self, "导入失败", str(exc))

    def _refresh_grid(self) -> None:
        if self._grid_layout is None or self._grid_host is None:
            return
        while self._grid_layout.count():
            item = self._grid_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        assets: List[ImageAsset] = self._service.load_assets() if self._service else []
        self._lbl_count.setText(f"{len(assets)} 张图片")

        if not assets:
            empty = QLabel("暂无图片，点击「导入文件夹」添加")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet("color:#64748b;font-size:13px;padding:40px;")
            self._grid_layout.addWidget(empty, 0, 0, 1, 4)
            return

        for i, asset in enumerate(assets):
            self._grid_layout.addWidget(self._asset_cell(asset), i // 4, i % 4)

    def _asset_cell(self, asset: ImageAsset) -> QFrame:
        cell = QFrame()
        cell.setMinimumSize(140, 120)
        cell.setStyleSheet(
            "background:#1a1d26;border:1px solid #2A3446;border-radius:8px;"
        )
        lay = QVBoxLayout(cell)
        lay.setContentsMargins(8, 8, 8, 8)
        img = QLabel()
        img.setFixedHeight(72)
        img.setAlignment(Qt.AlignCenter)
        thumb = asset.thumbnail_path or asset.path
        if os.path.isfile(thumb):
            pix = QPixmap(thumb)
            if not pix.isNull():
                img.setPixmap(pix.scaled(120, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        img.setStyleSheet("background:#0f1219;border-radius:4px;")
        lay.addWidget(img)
        cap = QLabel(asset.caption or asset.filename)
        cap.setWordWrap(True)
        cap.setStyleSheet("font-size:10px;color:#94a3b8;")
        lay.addWidget(cap)
        return cell
