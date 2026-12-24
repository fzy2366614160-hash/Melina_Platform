"""PPT 编辑器 — 右侧 Inspector（版式 / 图片 / 文本设计 / Chat）。"""

from __future__ import annotations

from typing import Optional

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.ppt_studio.model.slide_model import SlideStructure
from app.apps.ppt_studio.ppt_studio_theme import PPT_PRIMARY, ppt_header_btn, ppt_template_thumb
from app.apps.ppt_studio.ui.ppt_home_page import RECOMMENDED_TEMPLATES

_LAYOUT_FILTERS = ["全部", "封面", "目录", "内容", "图文", "数据", "结束"]


class PptEditorInspector(QFrame):
    """右侧属性栏；Chat 页签为平台 Agent 挂载点。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("pptEditorInspector")
        self.setMinimumWidth(300)
        self.setMaximumWidth(360)
        self.setStyleSheet(
            "QFrame#pptEditorInspector { background:#141820; border-left:1px solid #2A3446; }"
            "QTabWidget::pane { border:none; background:transparent; }"
            "QTabBar::tab { color:#64748b; padding:8px 14px; font-size:13px; font-weight:600; border:none; }"
            "QTabBar::tab:selected { color:#3B82F6; border-bottom:2px solid #3B82F6; }"
        )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self._slide_info = QLabel("未选中页面")
        self._slide_info.setWordWrap(True)
        self._slide_info.setStyleSheet(
            "font-size:12px;color:#94a3b8;padding:10px 12px;border-bottom:1px solid #2A3446;"
        )
        lay.addWidget(self._slide_info)

        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_layout_tab(), "版式")
        self._tabs.addTab(self._build_image_tab(), "图片")
        self._tabs.addTab(self._build_text_design_tab(), "文本设计")

        self._chat_host = QWidget()
        self._chat_host_lay = QVBoxLayout(self._chat_host)
        self._chat_host_lay.setContentsMargins(8, 8, 8, 8)
        self._chat_host_lay.setSpacing(6)
        chat_hint = QLabel("PPT 助手（平台 Agent Chat）")
        chat_hint.setStyleSheet("font-size:12px;color:#64748b;")
        self._chat_host_lay.addWidget(chat_hint)
        self._chat_spacer = QWidget()
        self._chat_host_lay.addWidget(self._chat_spacer, 1)
        self._tabs.addTab(self._chat_host, "Chat")
        self._tabs.setCurrentIndex(0)

        lay.addWidget(self._tabs, 1)

    def chat_host_layout(self) -> QVBoxLayout:
        """Agent Chat 容器插入点（在 hint 下方）。"""
        return self._chat_host_lay

    def chat_spacer(self) -> QWidget:
        return self._chat_spacer

    def select_chat_tab(self) -> None:
        self._tabs.setCurrentIndex(3)

    def set_slide_info(self, slide: Optional[SlideStructure]) -> None:
        if slide is None:
            self._slide_info.setText("空白 PPT · 在底部输入内容，由 AI 生成页面结构")
            return
        self._slide_info.setText(
            f"第 {slide.index + 1} 页 · {slide.slide_type.value}\n"
            f"标题：{slide.primary_title()}\n"
            f"版式：{slide.layout_id or '默认'}"
        )

    def _build_layout_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(14)

        lay.addWidget(self._section("当前版式"))
        cur = QFrame()
        cur.setStyleSheet(
            "background:#1a1d26;border:1px solid #2A3446;border-radius:8px;padding:8px;"
        )
        cl = QVBoxLayout(cur)
        thumb = QFrame()
        thumb.setFixedHeight(72)
        thumb.setStyleSheet(
            "background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #1e3a5f,stop:1 #0f172a);border-radius:6px;"
        )
        cl.addWidget(thumb)
        cl.addWidget(QLabel("封面页 - 深色科技风"))
        btn_change = QPushButton("更换版式")
        btn_change.setEnabled(False)
        btn_change.setStyleSheet(ppt_header_btn())
        cl.addWidget(btn_change)
        lay.addWidget(cur)

        lay.addWidget(self._section("推荐版式"))
        filters = QHBoxLayout()
        filters.setSpacing(4)
        for i, name in enumerate(_LAYOUT_FILTERS):
            b = QPushButton(name)
            b.setCursor(Qt.PointingHandCursor)
            if i == 0:
                b.setStyleSheet(
                    f"QPushButton{{background:{PPT_PRIMARY};color:#fff;border:none;border-radius:4px;"
                    f"padding:4px 8px;font-size:11px;}}"
                )
            else:
                b.setStyleSheet(
                    "QPushButton{background:transparent;color:#64748b;border:none;"
                    "padding:4px 8px;font-size:11px;}"
                    "QPushButton:hover{color:#e2e8f0;}"
                )
            filters.addWidget(b)
        filters.addStretch(1)
        lay.addLayout(filters)

        grid = QGridLayout()
        grid.setSpacing(8)
        for i, (name, bg1, bg2) in enumerate(RECOMMENDED_TEMPLATES[:4]):
            cell = QFrame()
            cell.setStyleSheet(ppt_template_thumb())
            vl = QVBoxLayout(cell)
            prev = QFrame()
            prev.setFixedHeight(48)
            prev.setStyleSheet(
                f"background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {bg1},stop:1 {bg2});border-radius:4px;"
            )
            vl.addWidget(prev)
            lb = QLabel(name)
            lb.setAlignment(Qt.AlignCenter)
            lb.setStyleSheet("font-size:10px;color:#94a3b8;")
            vl.addWidget(lb)
            grid.addWidget(cell, i // 2, i % 2)
        lay.addLayout(grid)

        lay.addWidget(self._section("文本输入（AI 智能排版）"))
        form = QVBoxLayout()
        form.setSpacing(8)
        for label, placeholder in (
            ("主标题", "AI 赋能演示文稿创作"),
            ("副标题", "智能生成 · 高效协作 · 专业呈现"),
            ("汇报人", "张三"),
            ("日期", "2024年4月"),
        ):
            form.addWidget(self._field(label, placeholder))
        lay.addLayout(form)

        btn_apply = QPushButton("应用版式")
        btn_apply.setEnabled(False)
        btn_apply.setStyleSheet(
            f"QPushButton{{background:{PPT_PRIMARY};color:#fff;border:none;border-radius:8px;"
            f"min-height:40px;font-weight:700;}}"
        )
        lay.addWidget(btn_apply)

        custom = QPushButton("▾ 自定义文本框")
        custom.setStyleSheet(
            "QPushButton{background:transparent;color:#64748b;border:1px solid #2A3446;"
            "border-radius:6px;padding:8px;text-align:left;}"
        )
        lay.addWidget(custom)
        lay.addStretch(1)
        scroll.setWidget(body)
        return scroll

    def _build_image_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        hint = QLabel("图片占位区（Phase 5 接入 Image Workspace）")
        hint.setWordWrap(True)
        hint.setStyleSheet("font-size:13px;color:#64748b;")
        lay.addWidget(hint)
        placeholder = QFrame()
        placeholder.setMinimumHeight(160)
        placeholder.setStyleSheet(
            "background:#1a1d26;border:1px dashed #2A3446;border-radius:8px;"
        )
        lay.addWidget(placeholder)
        lay.addStretch(1)
        return w

    def _build_text_design_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)
        lay.addWidget(self._section("字体"))
        lay.addWidget(self._field("标题字体", "思源黑体 Bold"))
        lay.addWidget(self._field("正文字体", "思源黑体 Regular"))
        lay.addWidget(self._section("颜色"))
        row = QHBoxLayout()
        for c, name in (("#ffffff", "标题"), ("#94a3b8", "正文"), ("#3B82F6", "强调")):
            sw = QFrame()
            sw.setFixedSize(32, 32)
            sw.setStyleSheet(f"background:{c};border:1px solid #2A3446;border-radius:4px;")
            sw.setToolTip(name)
            row.addWidget(sw)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        return w

    @staticmethod
    def _section(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet("font-size:13px;font-weight:700;color:#e2e8f0;")
        return lbl

    @staticmethod
    def _field(label: str, placeholder: str) -> QWidget:
        wrap = QVBoxLayout()
        host = QWidget()
        host.setLayout(wrap)
        wrap.setSpacing(4)
        lb = QLabel(label)
        lb.setStyleSheet("font-size:11px;color:#64748b;")
        edit = QLineEdit(placeholder)
        edit.setStyleSheet(
            "background:#1a1d26;color:#e2e8f0;border:1px solid #2A3446;border-radius:6px;padding:8px;font-size:13px;"
        )
        wrap.addWidget(lb)
        wrap.addWidget(edit)
        return host
