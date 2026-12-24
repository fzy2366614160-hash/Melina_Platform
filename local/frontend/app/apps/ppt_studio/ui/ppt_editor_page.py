"""PPT 编辑器完整页面 — Phase 2：绑定 Slide Structure Model。"""

from __future__ import annotations

from typing import List, Optional

from PySide2.QtCore import Qt, QTimer, Signal
from PySide2.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.ppt_studio.model.project_model import PptProject
from app.apps.ppt_studio.model.slide_model import SlideStructure
from app.apps.ppt_studio.ppt_studio_theme import PPT_PRIMARY, ppt_header_btn
from app.apps.ppt_studio.ui.ppt_canvas_widget import PptCanvasWidget
from app.apps.ppt_studio.ui.ppt_slide_thumbnail import PptSlideThumbnail
from app.apps.ppt_studio.ui.ppt_editor_inspector import PptEditorInspector


class PptEditorPage(QWidget):
    """编辑模式主视图；三种状态：空白 / 已有PPT / AI编辑当前页。"""

    back_to_home_requested = Signal()
    ai_prompt_submitted = Signal(str)
    slide_selected = Signal(int)
    add_slide_requested = Signal()
    delete_slide_requested = Signal()
    export_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("pptEditorPage")
        self._project: Optional[PptProject] = None
        self._current_slide_index = 0
        self._thumb_frames: List[QFrame] = []
        self._filmstrip_layout: Optional[QVBoxLayout] = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_toolbar())

        split = QSplitter(Qt.Horizontal)
        split.addWidget(self._build_filmstrip())
        split.addWidget(self._build_center())
        self._inspector = PptEditorInspector()
        split.addWidget(self._inspector)
        split.setSizes([180, 720, 320])
        split.setHandleWidth(1)
        root.addWidget(split, 1)

        root.addWidget(self._build_bottom_bar())

    def chat_host_layout(self):
        return self._inspector.chat_host_layout()

    def chat_spacer(self) -> QWidget:
        return self._inspector.chat_spacer()

    def select_chat_tab(self) -> None:
        self._inspector.select_chat_tab()

    def load_project(self, project: PptProject) -> None:
        self._project = project
        self._current_slide_index = 0
        self.set_project_title(project.title)
        self._refresh_filmstrip()
        self._refresh_canvas()
        self._refresh_status()
        self._update_inspector()
        QTimer.singleShot(50, self._refresh_canvas)

    def current_slide_index(self) -> int:
        return self._current_slide_index

    def set_project_title(self, title: str) -> None:
        name = str(title or "新建演示文稿").strip() or "新建演示文稿"
        self._lbl_file.setText(f"{name}.pptx")

    def _build_toolbar(self) -> QFrame:
        bar = QFrame()
        bar.setFixedHeight(48)
        bar.setStyleSheet("background:#141820;border-bottom:1px solid #2A3446;")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(8)

        btn_back = QPushButton("← 返回")
        btn_back.setCursor(Qt.PointingHandCursor)
        btn_back.setStyleSheet(ppt_header_btn())
        btn_back.clicked.connect(self.back_to_home_requested.emit)
        lay.addWidget(btn_back)

        self._lbl_file = QLabel("新建演示文稿.pptx")
        self._lbl_file.setStyleSheet("font-size:14px;font-weight:600;color:#e2e8f0;")
        lay.addWidget(self._lbl_file)

        self._lbl_saved = QLabel("✓ 已保存")
        self._lbl_saved.setStyleSheet("font-size:12px;color:#10B981;")
        lay.addWidget(self._lbl_saved)
        lay.addStretch(1)

        self._btn_add_slide = QPushButton("新建幻灯片")
        self._btn_add_slide.setStyleSheet(
            "QPushButton{background:transparent;color:#94a3b8;border:none;padding:4px 8px;font-size:12px;}"
            "QPushButton:hover{color:#e2e8f0;}"
        )
        self._btn_add_slide.clicked.connect(self.add_slide_requested.emit)
        lay.addWidget(self._btn_add_slide)

        self._btn_delete_slide = QPushButton("删除页")
        self._btn_delete_slide.setStyleSheet(
            "QPushButton{background:transparent;color:#94a3b8;border:none;padding:4px 8px;font-size:12px;}"
            "QPushButton:hover{color:#ef4444;}"
        )
        self._btn_delete_slide.clicked.connect(self.delete_slide_requested.emit)
        lay.addWidget(self._btn_delete_slide)

        btn_export = QPushButton("导出 pptx")
        btn_export.setStyleSheet(
            f"QPushButton{{background:{PPT_PRIMARY};color:#fff;border:none;border-radius:6px;"
            f"padding:6px 14px;font-weight:700;}}"
        )
        btn_export.clicked.connect(self.export_requested.emit)
        lay.addWidget(btn_export)
        return bar

    def _build_filmstrip(self) -> QFrame:
        panel = QFrame()
        panel.setMinimumWidth(160)
        panel.setMaximumWidth(200)
        panel.setStyleSheet("background:#0f1219;border-right:1px solid #2A3446;")
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        head = QHBoxLayout()
        head.addWidget(QLabel("幻灯片"))
        self._btn_film_add = QPushButton("+ 新建")
        self._btn_film_add.setStyleSheet(
            f"QPushButton{{background:{PPT_PRIMARY};color:#fff;border:none;border-radius:4px;padding:2px 8px;font-size:11px;}}"
        )
        self._btn_film_add.clicked.connect(self.add_slide_requested.emit)
        head.addStretch(1)
        head.addWidget(self._btn_film_add)
        lay.addLayout(head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._filmstrip_host = QWidget()
        self._filmstrip_layout = QVBoxLayout(self._filmstrip_host)
        self._filmstrip_layout.setSpacing(8)
        self._filmstrip_layout.addStretch(1)
        scroll.setWidget(self._filmstrip_host)
        lay.addWidget(scroll, 1)

        foot = QHBoxLayout()
        self._lbl_slide_pos = QLabel("0 / 0")
        foot.addWidget(self._lbl_slide_pos)
        foot.addStretch(1)
        lay.addLayout(foot)
        return panel

    def _slide_thumb(self, index: int, slide: Optional[SlideStructure], *, selected: bool) -> QFrame:
        frame = QFrame()
        frame.setCursor(Qt.PointingHandCursor)
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        preview = PptSlideThumbnail()
        preview.set_slide(slide)
        preview.set_selected(selected)
        lay.addWidget(preview)

        title = slide.primary_title()[:14] if slide else "空白"
        lbl = QLabel(f"{index + 1}. {title}")
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setStyleSheet("font-size:10px;color:#64748b;background:transparent;")
        lay.addWidget(lbl)

        def _on_click(_checked=False, idx=index):
            self._select_slide(idx)

        frame.mousePressEvent = lambda e, fn=_on_click: fn()  # type: ignore[assignment]
        return frame

    def _build_center(self) -> QWidget:
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        canvas_area = QFrame()
        canvas_area.setStyleSheet("background:#0a0e14;")
        ca = QVBoxLayout(canvas_area)
        ca.setContentsMargins(24, 16, 24, 16)
        self._canvas = PptCanvasWidget()
        ca.addWidget(self._canvas, 1)
        lay.addWidget(canvas_area, 3)

        bottom = QFrame()
        bottom.setFixedHeight(140)
        bottom.setStyleSheet("background:#141820;border-top:1px solid #2A3446;")
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(12)

        notes_wrap = QFrame()
        notes_wrap.setStyleSheet("background:#1a1d26;border:1px solid #2A3446;border-radius:8px;")
        nl = QVBoxLayout(notes_wrap)
        nl.setContentsMargins(8, 6, 8, 6)
        tabs = QTabWidget()
        self._notes_edit = QPlainTextEdit()
        self._notes_edit.setPlaceholderText("在此输入当前幻灯片的演讲备注…")
        self._notes_edit.setStyleSheet(
            "background:transparent;color:#cbd5e1;border:none;font-size:12px;"
        )
        self._notes_edit.textChanged.connect(self._on_notes_changed)
        tabs.addTab(self._notes_edit, "备注")
        nl.addWidget(tabs)
        bl.addWidget(notes_wrap, 3)

        ai_mini = QFrame()
        ai_mini.setStyleSheet("background:#1a1d26;border:1px solid #2A3446;border-radius:8px;")
        al = QVBoxLayout(ai_mini)
        al.setContentsMargins(8, 6, 8, 6)
        hint = QLabel("AI 输入 — 描述「这一页要讲什么」或编辑指令")
        hint.setStyleSheet("font-size:11px;color:#64748b;")
        al.addWidget(hint)
        row = QHBoxLayout()
        self._ai_input = QPlainTextEdit()
        self._ai_input.setPlaceholderText("例如：介绍 AI 赋能 PPT 创作的三项核心能力…")
        self._ai_input.setMaximumHeight(56)
        self._ai_input.setStyleSheet(
            "background:#0f1219;color:#e2e8f0;border:1px solid #2A3446;border-radius:6px;padding:6px;font-size:12px;"
        )
        row.addWidget(self._ai_input, 1)
        btn_go = QPushButton("生成")
        btn_go.setStyleSheet(
            f"QPushButton{{background:{PPT_PRIMARY};color:#fff;border:none;border-radius:6px;padding:8px 16px;font-weight:700;}}"
        )
        btn_go.clicked.connect(self._submit_ai_prompt)
        row.addWidget(btn_go)
        al.addLayout(row)
        bl.addWidget(ai_mini, 2)

        lay.addWidget(bottom, 0)
        return wrap

    def _build_bottom_bar(self) -> QFrame:
        bar = QFrame()
        bar.setFixedHeight(28)
        bar.setStyleSheet("background:#0d1017;border-top:1px solid #2A3446;")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(16, 0, 16, 0)
        self._lbl_editor_state = QLabel("空白 PPT")
        lay.addWidget(self._lbl_editor_state)
        lay.addStretch(1)
        self._lbl_zoom = QLabel("100%")
        lay.addWidget(self._lbl_zoom)
        return bar

    def _submit_ai_prompt(self) -> None:
        text = self._ai_input.toPlainText().strip()
        if text:
            self.ai_prompt_submitted.emit(text)
            self._ai_input.clear()

    def _select_slide(self, index: int) -> None:
        if not self._project:
            return
        if index < 0 or index >= len(self._project.slides):
            return
        self._current_slide_index = index
        self._refresh_filmstrip()
        self._refresh_canvas()
        self._update_inspector()
        self.slide_selected.emit(index)

    def _on_notes_changed(self) -> None:
        if not self._project or not self._project.slides:
            return
        idx = self._current_slide_index
        if 0 <= idx < len(self._project.slides):
            self._project.slides[idx].notes = self._notes_edit.toPlainText()

    def _refresh_filmstrip(self) -> None:
        if self._filmstrip_layout is None:
            return
        for f in self._thumb_frames:
            f.deleteLater()
        self._thumb_frames.clear()

        while self._filmstrip_layout.count() > 1:
            item = self._filmstrip_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        if not self._project or self._project.slide_count == 0:
            frame = self._slide_thumb(0, None, selected=True)
            self._filmstrip_layout.insertWidget(0, frame)
            self._thumb_frames.append(frame)
        else:
            for i, slide in enumerate(self._project.slides):
                frame = self._slide_thumb(i, slide, selected=(i == self._current_slide_index))
                self._filmstrip_layout.insertWidget(i, frame)
                self._thumb_frames.append(frame)

    def _refresh_canvas(self) -> None:
        if not self._project or self._project.slide_count == 0:
            self._canvas.show_blank()
            self._notes_edit.clear()
            return
        idx = min(self._current_slide_index, self._project.slide_count - 1)
        self._current_slide_index = idx
        slide = self._project.slides[idx]
        self._canvas.show_slide(slide)
        self._notes_edit.blockSignals(True)
        self._notes_edit.setPlainText(slide.notes or "")
        self._notes_edit.blockSignals(False)

    def _refresh_status(self) -> None:
        count = self._project.slide_count if self._project else 0
        if count == 0:
            self._lbl_slide_pos.setText("0 / 0")
            self._lbl_editor_state.setText("状态 A · 空白 PPT")
        else:
            cur = min(self._current_slide_index + 1, count)
            self._lbl_slide_pos.setText(f"{cur} / {count}")
            state = str((self._project.meta or {}).get("editor_state") or "loaded")
            label = {"blank": "空白", "loaded": "已有 PPT", "generated": "AI 生成"}.get(state, state)
            self._lbl_editor_state.setText(f"状态 B · {label}")

    def _update_inspector(self) -> None:
        if not self._project or not self._project.slides:
            self._inspector.set_slide_info(None)
            return
        idx = self._current_slide_index
        if 0 <= idx < len(self._project.slides):
            self._inspector.set_slide_info(self._project.slides[idx])

    def mark_dirty(self, saved: bool = True) -> None:
        self._lbl_saved.setText("✓ 已保存" if saved else "● 未保存")
        self._lbl_saved.setStyleSheet(
            "font-size:12px;color:#10B981;" if saved else "font-size:12px;color:#f59e0b;"
        )

    def refresh_view(self) -> None:
        self._refresh_filmstrip()
        self._refresh_canvas()
        self._refresh_status()
        self._update_inspector()
