"""PPT Studio 首页主工作区（设计图中间区域）。"""

from __future__ import annotations

from typing import Callable, List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.apps.ppt_studio.ppt_studio_theme import (
    PPT_BLUE,
    PPT_ORANGE,
    PPT_PURPLE,
    ppt_ghost_link,
    ppt_mode_card,
    ppt_quick_tile,
    ppt_template_thumb,
)
from app.apps.ppt_studio.ui.ppt_click_frame import PptClickFrame

RECOMMENDED_TEMPLATES: List[tuple] = [
    ("科技风格", "#1e3a5f", "#3b82f6"),
    ("商务风格", "#1a2332", "#64748b"),
    ("产品发布", "#2d1f3d", "#8b5cf6"),
    ("数据报告", "#1a2e2a", "#10b981"),
    ("创意展示", "#3d2a1a", "#f97316"),
]


class PptHomePage(QScrollArea):
    """可滚动首页内容。"""

    mode_free_clicked = Signal()
    mode_matched_clicked = Signal()
    mode_edit_existing_clicked = Signal()
    quick_blank_clicked = Signal()
    quick_import_clicked = Signal()
    quick_image_workspace_clicked = Signal()
    quick_select_template_clicked = Signal()
    quick_asset_search_clicked = Signal()
    view_more_templates_clicked = Signal()
    recommended_template_clicked = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        self.setWidget(body)
        root = QVBoxLayout(body)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(24)

        header = QHBoxLayout()
        welcome_col = QVBoxLayout()
        welcome_col.setSpacing(6)
        w1 = QLabel("欢迎使用 PPT Studio")
        w1.setStyleSheet("font-size:26px;font-weight:700;color:#ffffff;")
        w2 = QLabel("选择生成模式，AI 将协助您快速创建专业演示文稿")
        w2.setStyleSheet("font-size:14px;color:#64748b;")
        welcome_col.addWidget(w1)
        welcome_col.addWidget(w2)
        header.addLayout(welcome_col, 1)
        root.addLayout(header)

        modes = QHBoxLayout()
        modes.setSpacing(16)
        modes.addWidget(self._mode_card(
            "01", "全自由生成", PPT_PURPLE,
            "AI 自由创作",
            ["从主题/文档出发", "支持 Word/TXT/PDF", "AI 文案 + 智能配图", "页数与风格可控"],
            "开始生成 →",
            self.mode_free_clicked.emit,
        ), 1)
        modes.addWidget(self._mode_card(
            "02", "匹配式全局生成", PPT_BLUE,
            "可控生成",
            ["逐步输入内容", "选择布局模板", "全局图片匹配", "灵活调整顺序"],
            "开始生成 →",
            self.mode_matched_clicked.emit,
        ), 1)
        modes.addWidget(self._mode_card(
            "03", "编辑现有 PPT", PPT_ORANGE,
            "插入 / 编辑单页",
            ["导入已有 PPT", "AI 优化单页内容", "智能替换图片", "保持原有风格"],
            "打开并编辑 →",
            self.mode_edit_existing_clicked.emit,
        ), 1)
        root.addLayout(modes)

        root.addWidget(self._section_header("快速开始"))
        quick = QHBoxLayout()
        quick.setSpacing(12)
        for icon, label, slot in (
            ("📄", "新建空白PPT", self.quick_blank_clicked.emit),
            ("📥", "导入文档", self.quick_import_clicked.emit),
            ("🖼", "图片库管理", self.quick_image_workspace_clicked.emit),
            ("◫", "选择模板", self.quick_select_template_clicked.emit),
            ("🔍", "AI素材检索", self.quick_asset_search_clicked.emit),
        ):
            quick.addWidget(self._quick_tile(icon, label, slot), 1)
        root.addLayout(quick)

        tpl_header = QHBoxLayout()
        tpl_header.addWidget(self._section_header("模板推荐"))
        tpl_header.addStretch(1)
        btn_more = QPushButton("查看更多模板 →")
        btn_more.setCursor(Qt.PointingHandCursor)
        btn_more.setStyleSheet(ppt_ghost_link())
        btn_more.clicked.connect(self.view_more_templates_clicked.emit)
        tpl_header.addWidget(btn_more)
        root.addLayout(tpl_header)

        gallery = QHBoxLayout()
        gallery.setSpacing(12)
        for name, bg1, bg2 in RECOMMENDED_TEMPLATES:
            gallery.addWidget(self._template_thumb(name, bg1, bg2), 1)
        root.addLayout(gallery)
        root.addStretch(1)

    @staticmethod
    def _section_header(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet("font-size:16px;font-weight:700;color:#ffffff;")
        return lbl

    def _mode_card(
        self,
        num: str,
        title: str,
        accent: str,
        badge: str,
        bullets: List[str],
        btn_text: str,
        on_click: Callable[[], None],
    ) -> QFrame:
        card = PptClickFrame(on_click)
        card.setObjectName("pptModeCard")
        card.setStyleSheet(ppt_mode_card(accent))
        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)

        top = QHBoxLayout()
        num_lbl = QLabel(num)
        num_lbl.setStyleSheet(f"font-size:28px;font-weight:800;color:{accent};")
        top.addWidget(num_lbl)
        top.addStretch(1)
        badge_lbl = QLabel(badge)
        badge_lbl.setStyleSheet(
            f"font-size:11px;font-weight:600;color:{accent};"
            f"background:rgba(255,255,255,0.06);border:1px solid {accent};"
            f"border-radius:10px;padding:2px 8px;"
        )
        top.addWidget(badge_lbl)
        lay.addLayout(top)

        title_lbl = QLabel(title)
        title_lbl.setStyleSheet("font-size:18px;font-weight:700;color:#ffffff;")
        lay.addWidget(title_lbl)

        for line in bullets:
            row = QHBoxLayout()
            row.setSpacing(8)
            dot = QLabel("✓")
            dot.setStyleSheet(f"font-size:12px;color:{accent};font-weight:700;")
            txt = QLabel(line)
            txt.setStyleSheet("font-size:13px;color:#94a3b8;")
            row.addWidget(dot, 0)
            row.addWidget(txt, 1)
            lay.addLayout(row)

        lay.addStretch(1)
        btn = QPushButton(btn_text)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet(
            f"QPushButton {{ background:{accent}; color:#ffffff; border:none;"
            f"border-radius:8px; min-height:38px; font-size:13px; font-weight:700; }}"
            f"QPushButton:hover {{ opacity:0.9; }}"
        )
        btn.clicked.connect(on_click)
        lay.addWidget(btn)
        return card

    def _quick_tile(self, icon: str, label: str, on_click: Callable[[], None]) -> QFrame:
        tile = PptClickFrame(on_click)
        tile.setObjectName("pptQuickTile")
        tile.setStyleSheet(ppt_quick_tile())
        tile.setMinimumHeight(88)
        lay = QVBoxLayout(tile)
        lay.setAlignment(Qt.AlignCenter)
        lay.setSpacing(8)
        ic = QLabel(icon)
        ic.setAlignment(Qt.AlignCenter)
        ic.setStyleSheet("font-size:22px;")
        lb = QLabel(label)
        lb.setAlignment(Qt.AlignCenter)
        lb.setStyleSheet("font-size:12px;font-weight:600;color:#cbd5e1;")
        lay.addWidget(ic)
        lay.addWidget(lb)
        return tile

    def _template_thumb(self, name: str, bg1: str, bg2: str) -> QFrame:
        def _click() -> None:
            self.recommended_template_clicked.emit(name)

        frame = PptClickFrame(_click)
        frame.setObjectName("pptTemplateThumb")
        frame.setStyleSheet(ppt_template_thumb())
        frame.setMinimumHeight(120)
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        preview = QFrame()
        preview.setMinimumHeight(72)
        preview.setStyleSheet(
            f"background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {bg1},stop:1 {bg2});"
            f"border-radius:6px;border:none;"
        )
        lay.addWidget(preview)
        lbl = QLabel(name)
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setStyleSheet("font-size:12px;color:#94a3b8;")
        lay.addWidget(lbl)
        return frame
