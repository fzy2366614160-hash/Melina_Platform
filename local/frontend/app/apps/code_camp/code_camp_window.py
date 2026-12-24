"""Code Camp 主窗口 — PySide 前端。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide2.QtCore import QEvent, Qt, Signal
from PySide2.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.budget.workers import is_any_running, run_worker
from app.apps.code_camp import theme as cc_theme
from app.apps.code_camp.api_client import CodeCampApiClient
from app.apps.code_camp.code_edit import CodeEdit
from app.apps.code_camp.practice_panel import PracticePanel
from app.apps.code_camp.workers import ApiWorker as _ApiWorker
from app.apps.code_camp.workspace_store import CodeCampWorkspaceStore
from app.common.storage import JsonStorage
from app.common.typography import FONT_BODY, FONT_XS


class CodeCampWindow(QWidget):
    """语言训练、算法、场景。"""

    focusChanged = Signal()

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        storage: Optional[JsonStorage] = None,
        embedded: bool = True,
    ) -> None:
        super().__init__(parent)
        self._storage = storage
        if embedded:
            self.setWindowFlags(Qt.Widget)
        self.setObjectName("codeCampRoot")
        self.setStyleSheet(cc_theme.root_qss())

        local_store = None
        if storage is not None:
            local_store = CodeCampWorkspaceStore(storage.code_camp_workspace_path)
        self._client = CodeCampApiClient(local_store=local_store)
        self._workers: list = []
        self._languages: List[Dict[str, Any]] = []
        self._l1_tree: List[Dict[str, Any]] = []
        self._doc: Optional[Dict[str, Any]] = None
        self._selected_lang = "python"
        self._selected_l1_id: Optional[str] = None
        self._edit_mode = False
        self._busy = False
        self._code_edits: Dict[str, QPlainTextEdit] = {}
        self._text_edits: Dict[str, QPlainTextEdit] = {}
        self._code_drafts: Dict[str, str] = {}
        self._quiz_drafts: Dict[str, str] = {}
        self._track = "home"

        self._build_ui()
        self._bootstrap()

    # ── UI ──────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_track_bar())
        self._track_stack = QStackedWidget()
        from app.apps.code_camp.home_panel import HomePanel

        self._home = HomePanel(self._client)
        self._home.open_task.connect(self._open_daily_task)
        self._home.open_module.connect(self._open_bank_module)
        self._track_stack.addWidget(self._home)
        self._track_stack.addWidget(self._build_language_page())
        self._practice = PracticePanel(self._client)
        self._practice.focusChanged.connect(self.focusChanged.emit)
        self._track_stack.addWidget(self._practice)
        root.addWidget(self._track_stack, 1)

    def _build_track_bar(self) -> QWidget:
        bar = QFrame()
        bar.setStyleSheet(cc_theme.toolbar_qss())
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(8)
        self._btn_home = self._track_button("首页", "home")
        self._btn_lang = self._track_button("语言训练", "language")
        self._btn_algo = self._track_button("算法", "algorithm")
        self._btn_scene = self._track_button("场景", "scenario")
        self._track_buttons = {
            "home": self._btn_home,
            "language": self._btn_lang,
            "algorithm": self._btn_algo,
            "scenario": self._btn_scene,
        }
        for btn in self._track_buttons.values():
            lay.addWidget(btn)
        lay.addStretch(1)
        return bar

    def _track_button(self, text: str, track: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setCheckable(True)
        btn.setChecked(track == "home")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setMinimumHeight(int(FONT_BODY * 1.6) + 12)
        btn.setStyleSheet(cc_theme.nav_btn_qss(track == "home"))
        btn.clicked.connect(lambda _=False, name=track: self._show_track(name))
        return btn

    def _apply_track(self, track: str) -> None:
        if track == "practice":
            track = "scenario"
        if track not in ("home", "language", "algorithm", "scenario"):
            track = "home"
        self._track = track
        index = {"home": 0, "language": 1}.get(track, 2)
        self._track_stack.setCurrentIndex(index)
        for name, btn in self._track_buttons.items():
            on = name == track
            btn.setChecked(on)
            btn.setStyleSheet(cc_theme.nav_btn_qss(on))
        if track in ("algorithm", "scenario"):
            self._practice.set_pillar(track)

    def _show_track(self, track: str) -> None:
        self._apply_track(track)
        self.focusChanged.emit()

    def _build_language_page(self) -> QWidget:
        page = QWidget()
        root = QHBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(1)
        splitter.addWidget(self._build_lang_panel())
        splitter.addWidget(self._build_l1_panel())
        splitter.addWidget(self._build_editor_panel())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 0)
        splitter.setStretchFactor(2, 1)
        splitter.setSizes([100, 100, 500])
        from app.common.widgets.left_panel_guard import configure_protected_side_splitter

        configure_protected_side_splitter(splitter, fixed_indices=(0, 1))
        self._code_camp_split = splitter
        self._locked_side_sizes = [100, 100]
        splitter.splitterMoved.connect(self._on_code_camp_splitter_moved)
        root.addWidget(splitter)
        return page

    def _on_code_camp_splitter_moved(self, *_args) -> None:
        sizes = self._code_camp_split.sizes()
        if len(sizes) >= 2 and sizes[0] >= 80 and sizes[1] >= 80:
            self._locked_side_sizes = [int(sizes[0]), int(sizes[1])]

    def on_shell_right_panel_changed(self, collapsed: bool = False) -> None:
        del collapsed
        sizes = list(self._code_camp_split.sizes())
        if len(sizes) < 3 or not self._locked_side_sizes:
            return
        locked = self._locked_side_sizes
        total = sum(sizes) if sum(sizes) > 0 else self._code_camp_split.width()
        left0, left1 = int(locked[0]), int(locked[1])
        rest = max(200, total - left0 - left1)
        self._code_camp_split.setSizes([left0, left1, rest])

    def _build_lang_panel(self) -> QWidget:
        wrap = QFrame()
        wrap.setStyleSheet(cc_theme.panel_frame_qss())
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(8, 12, 8, 12)
        lay.setSpacing(4)
        header = QHBoxLayout()
        header.setSpacing(4)
        header.addWidget(self._section_title("语言"))
        header.addStretch(1)
        self._btn_new_lang = QPushButton("+")
        self._btn_new_lang.setFixedSize(28, 28)
        self._btn_new_lang.setStyleSheet(cc_theme.btn_add_qss())
        self._btn_new_lang.setCursor(Qt.PointingHandCursor)
        self._btn_new_lang.setVisible(False)
        self._btn_new_lang.clicked.connect(self._on_create_language)
        header.addWidget(self._btn_new_lang)
        lay.addLayout(header)
        self._lang_container = QVBoxLayout()
        self._lang_container.setSpacing(2)
        lay.addLayout(self._lang_container)
        lay.addStretch(1)
        return wrap

    def _build_l1_panel(self) -> QWidget:
        wrap = QFrame()
        wrap.setStyleSheet(cc_theme.panel_frame_qss())
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(8, 12, 8, 12)
        lay.setSpacing(4)
        header = QHBoxLayout()
        header.setSpacing(4)
        header.addWidget(self._section_title("知识篇章"))
        header.addStretch(1)
        self._btn_new_l1 = QPushButton("+")
        self._btn_new_l1.setFixedSize(28, 28)
        self._btn_new_l1.setStyleSheet(cc_theme.btn_add_qss())
        self._btn_new_l1.setCursor(Qt.PointingHandCursor)
        self._btn_new_l1.setVisible(False)
        self._btn_new_l1.clicked.connect(self._on_create_l1)
        header.addWidget(self._btn_new_l1)
        lay.addLayout(header)
        self._l1_container = QVBoxLayout()
        self._l1_container.setSpacing(4)
        lay.addLayout(self._l1_container)
        lay.addStretch(1)
        return wrap

    def _build_editor_panel(self) -> QWidget:
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        toolbar = QFrame()
        toolbar.setStyleSheet(cc_theme.toolbar_qss())
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(16, 12, 16, 12)
        self._doc_title = QLabel("选择左侧知识篇章")
        self._doc_title.setStyleSheet(cc_theme.doc_title_css())
        tb.addWidget(self._doc_title)
        tb.addStretch(1)

        self._edit_chk = QCheckBox("编辑模式")
        self._edit_chk.setStyleSheet(cc_theme.muted_css())
        self._edit_chk.toggled.connect(self._on_edit_mode_toggled)
        tb.addWidget(self._edit_chk)

        self._btn_quiz = QPushButton("生成题目")
        self._btn_quiz.setStyleSheet(cc_theme.btn_primary_qss())
        self._btn_quiz.setEnabled(False)
        self._btn_quiz.clicked.connect(self._on_generate_quiz)
        tb.addWidget(self._btn_quiz)

        self._status_label = QLabel("")
        self._status_label.setStyleSheet(cc_theme.muted_css())
        tb.addWidget(self._status_label)

        lay.addWidget(toolbar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self._doc_body = QWidget()
        self._doc_layout = QVBoxLayout(self._doc_body)
        self._doc_layout.setContentsMargins(16, 16, 16, 16)
        self._doc_layout.setSpacing(16)
        self._doc_layout.addStretch(1)
        scroll.setWidget(self._doc_body)
        lay.addWidget(scroll, 1)
        return wrap

    def _section_title(self, text: str) -> QLabel:
        lbl = QLabel(text.upper())
        lbl.setStyleSheet(cc_theme.section_title_css())
        return lbl

    # ── 数据加载 ────────────────────────────────────────────────────────

    def _bootstrap(self) -> None:
        self._set_busy(True, "加载中…")
        run_worker(self._workers, _ApiWorker(self._client.list_languages))

        worker = self._workers[-1]
        worker.finished.connect(self._on_languages_loaded)
        worker.error.connect(self._on_api_error)

    def _on_languages_loaded(self, langs: object) -> None:
        self._languages = [dict(x) for x in langs if isinstance(x, dict)] if isinstance(langs, list) else []
        if not self._languages:
            self._set_busy(False)
            self._status_label.setText("无语言数据")
            return
        self._rebuild_lang_buttons()
        if not any(str(x.get("id")) == self._selected_lang for x in self._languages):
            self._selected_lang = str(self._languages[0].get("id") or "python")
        if self._client.using_local:
            self._status_label.setText("本地模式（AI 需重启 backend）")
        self._load_l1_tree()

    def _load_l1_tree(self) -> None:
        lang = self._selected_lang
        run_worker(self._workers, _ApiWorker(lambda: self._client.knowledge_tree(lang)))
        worker = self._workers[-1]
        worker.finished.connect(self._on_l1_tree_loaded)
        worker.error.connect(self._on_api_error)

    def _on_l1_tree_loaded(self, blocks: object) -> None:
        self._l1_tree = [dict(x) for x in blocks if isinstance(x, dict)] if isinstance(blocks, list) else []
        self._rebuild_l1_buttons()
        self._set_busy(False)
        if self._selected_l1_id and any(str(x.get("block_id")) == self._selected_l1_id for x in self._l1_tree):
            self._load_doc(self._selected_l1_id)
        elif self._l1_tree:
            self._select_l1(str(self._l1_tree[0].get("block_id") or ""))
        else:
            self._selected_l1_id = None
            self._doc = None
            self._render_doc()

    def _load_doc(self, l1_id: str) -> None:
        if not l1_id:
            return
        self._set_busy(True, "加载文档…")
        run_worker(self._workers, _ApiWorker(lambda: self._client.get_doc(l1_id)))
        worker = self._workers[-1]
        worker.finished.connect(self._on_doc_loaded)
        worker.error.connect(self._on_api_error)

    def _on_doc_loaded(self, doc: object) -> None:
        self._doc = dict(doc) if isinstance(doc, dict) else None
        self._set_busy(False)
        self._render_doc()
        self.focusChanged.emit()

    def _on_api_error(self, message: str) -> None:
        self._set_busy(False)
        QMessageBox.warning(self, "Code Camp", message or "请求失败")

    def _set_busy(self, busy: bool, hint: str = "") -> None:
        self._busy = busy
        self._status_label.setText(hint if busy else "")
        self._btn_quiz.setEnabled(not busy and bool(self._selected_l1_id))
        self._edit_chk.setEnabled(not busy)

    # ── 左侧栏重建 ──────────────────────────────────────────────────────

    def _clear_layout(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _rebuild_lang_buttons(self) -> None:
        self._clear_layout(self._lang_container)
        for lang in self._languages:
            lang_id = str(lang.get("id") or "")
            btn = QPushButton(str(lang.get("title") or lang_id))
            btn.setCursor(Qt.PointingHandCursor)
            btn.setCheckable(True)
            btn.setChecked(lang_id == self._selected_lang)
            btn.setStyleSheet(self._nav_btn_style(lang_id == self._selected_lang))
            btn.clicked.connect(lambda _=False, lid=lang_id: self._select_language(lid))
            self._lang_container.addWidget(btn)

    def _rebuild_l1_buttons(self) -> None:
        self._clear_layout(self._l1_container)
        if not self._l1_tree:
            empty = QLabel("暂无知识篇章，可在编辑模式新增")
            empty.setStyleSheet(cc_theme.muted_css())
            empty.setWordWrap(True)
            self._l1_container.addWidget(empty)
            return
        for l1 in self._l1_tree:
            block_id = str(l1.get("block_id") or "")
            title = str(l1.get("title") or block_id)
            row = QWidget()
            row_lay = QHBoxLayout(row)
            row_lay.setContentsMargins(0, 0, 0, 0)
            row_lay.setSpacing(4)
            btn = QPushButton(title)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setCheckable(True)
            btn.setChecked(block_id == self._selected_l1_id)
            btn.setStyleSheet(self._nav_btn_style(block_id == self._selected_l1_id, full_width=True))
            btn.clicked.connect(lambda _=False, bid=block_id: self._select_l1(bid))
            row_lay.addWidget(btn, 1)
            if self._edit_mode:
                order = int(l1.get("order") or 0)
                ren = QPushButton("✎")
                ren.setFixedSize(28, 28)
                ren.setStyleSheet(cc_theme.btn_qss())
                ren.setToolTip("重命名知识篇章")
                ren.clicked.connect(lambda _=False, bid=block_id, t=title: self._on_rename_l1(bid, t))
                up = QPushButton("↑")
                up.setFixedSize(28, 28)
                up.setStyleSheet(cc_theme.btn_qss())
                up.setEnabled(order > 0)
                up.clicked.connect(lambda _=False, bid=block_id, o=order: self._move_l1(bid, o - 1))
                down = QPushButton("↓")
                down.setFixedSize(28, 28)
                down.setStyleSheet(cc_theme.btn_qss())
                down.clicked.connect(lambda _=False, bid=block_id, o=order: self._move_l1(bid, o + 1))
                rm = QPushButton("×")
                rm.setFixedSize(28, 28)
                rm.setStyleSheet(cc_theme.btn_qss())
                rm.setToolTip("删除知识篇章")
                rm.clicked.connect(lambda _=False, bid=block_id, t=title: self._on_delete_l1(bid, t))
                row_lay.addWidget(ren)
                row_lay.addWidget(up)
                row_lay.addWidget(down)
                row_lay.addWidget(rm)
            self._l1_container.addWidget(row)

    def _nav_btn_style(self, active: bool, *, full_width: bool = False) -> str:
        return cc_theme.nav_btn_qss(active, full_width=full_width)

    # ── 选择与模式 ──────────────────────────────────────────────────────

    def _select_language(self, lang_id: str) -> None:
        if lang_id == self._selected_lang or self._busy:
            return
        self._selected_lang = lang_id
        self._selected_l1_id = None
        self._doc = None
        self._l1_tree = []
        self._rebuild_lang_buttons()
        self._rebuild_l1_buttons()
        self._render_doc()
        self._load_l1_tree()
        self.focusChanged.emit()

    def _select_l1(self, l1_id: str) -> None:
        if not l1_id or (l1_id == self._selected_l1_id and self._doc):
            return
        self._selected_l1_id = l1_id
        self._rebuild_l1_buttons()
        self._load_doc(l1_id)

    def _on_edit_mode_toggled(self, checked: bool) -> None:
        self._edit_mode = checked
        self._btn_new_lang.setVisible(checked)
        self._btn_new_l1.setVisible(checked)
        self._rebuild_l1_buttons()
        self._render_doc()

    # ── 文档渲染 ────────────────────────────────────────────────────────

    def _clear_doc_layout(self) -> None:
        self._code_edits.clear()
        self._text_edits.clear()
        while self._doc_layout.count():
            item = self._doc_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _render_doc(self) -> None:
        self._clear_doc_layout()
        self._btn_quiz.setEnabled(not self._busy and bool(self._selected_l1_id))

        if not self._doc:
            self._doc_title.setText("选择左侧知识篇章")
            self._doc_layout.addStretch(1)
            return

        l1 = self._doc.get("l1") if isinstance(self._doc.get("l1"), dict) else {}
        lang = str(self._doc.get("language") or self._selected_lang)
        self._doc_title.setText(str(l1.get("title") or "知识篇章"))

        l2_blocks = self._doc.get("l2_blocks")
        has_l2 = isinstance(l2_blocks, list) and bool(l2_blocks)
        if isinstance(l2_blocks, list):
            for l2 in l2_blocks:
                if isinstance(l2, dict):
                    self._doc_layout.addWidget(self._build_l2_section(l1_id=str(l1.get("block_id") or ""), l2=l2, lang=lang))

        if self._edit_mode and self._selected_l1_id:
            add_btn = QPushButton("+ 新建知识块")
            add_btn.setStyleSheet(cc_theme.btn_add_qss())
            add_btn.setCursor(Qt.PointingHandCursor)
            after = None
            if has_l2 and isinstance(l2_blocks, list):
                last = l2_blocks[-1] if l2_blocks else None
                if isinstance(last, dict):
                    after = int(last.get("order") or 0)
            add_btn.clicked.connect(lambda _=False, o=after: self._on_create_l2(after_order=o))
            self._doc_layout.addWidget(add_btn)

        quiz_bank = self._doc.get("quiz_bank")
        if isinstance(quiz_bank, list) and quiz_bank:
            self._doc_layout.addWidget(self._build_quiz_section(quiz_bank))

        self._doc_layout.addStretch(1)

    def _build_l2_section(self, l1_id: str, l2: Dict[str, Any], lang: str) -> QWidget:
        section = QFrame()
        section.setStyleSheet(
            f"QFrame {{ background: transparent; border-bottom:1px solid {cc_theme.BORDER}; padding-bottom:8px; }}"
        )
        lay = QVBoxLayout(section)
        lay.setContentsMargins(0, 0, 0, 12)
        lay.setSpacing(10)

        l2_id = str(l2.get("sub_block_id") or "")
        l2_order = int(l2.get("order") or 0)
        l2_title = str(l2.get("title") or "知识块")

        head = QHBoxLayout()
        title = QLabel(l2_title)
        title.setStyleSheet(cc_theme.l2_title_css())
        head.addWidget(title)
        sub = QLabel("知识块")
        sub.setStyleSheet(cc_theme.muted_css())
        head.addWidget(sub)
        head.addStretch(1)
        if self._edit_mode:
            ren = QPushButton("重命名")
            ren.setStyleSheet(cc_theme.btn_qss())
            ren.clicked.connect(lambda _=False, lid=l2_id, t=l2_title: self._on_rename_l2(lid, t))
            up = QPushButton("↑")
            up.setFixedSize(28, 28)
            up.setStyleSheet(cc_theme.btn_qss())
            up.setEnabled(l2_order > 0)
            up.clicked.connect(lambda _=False, lid=l2_id, o=l2_order: self._move_l2(lid, o - 1))
            down = QPushButton("↓")
            down.setFixedSize(28, 28)
            down.setStyleSheet(cc_theme.btn_qss())
            down.clicked.connect(lambda _=False, lid=l2_id, o=l2_order: self._move_l2(lid, o + 1))
            rm = QPushButton("删除")
            rm.setStyleSheet(cc_theme.btn_qss())
            rm.clicked.connect(lambda _=False, lid=l2_id, t=l2_title: self._on_delete_l2(lid, t))
            head.addWidget(ren)
            head.addWidget(up)
            head.addWidget(down)
            head.addWidget(rm)
        lay.addLayout(head)

        blocks = l2.get("content_blocks")
        if not isinstance(blocks, list):
            blocks = []

        for i, block in enumerate(blocks):
            if not isinstance(block, dict):
                continue
            btype = str(block.get("type") or "")
            if btype == "text":
                lay.addWidget(self._build_text_block(l1_id, l2_id, i, block))
            elif btype == "code":
                lay.addWidget(self._build_code_block(l1_id, l2_id, i, block, lang))

        if self._edit_mode:
            add_row = QHBoxLayout()
            add_text = QPushButton("+ 插入文本块")
            add_text.setStyleSheet(cc_theme.btn_add_qss())
            add_text.setCursor(Qt.PointingHandCursor)
            add_text.clicked.connect(lambda _=False: self._on_append_block(l1_id, l2_id, "text"))
            add_code = QPushButton("+ 插入代码块")
            add_code.setStyleSheet(cc_theme.btn_add_qss())
            add_code.setCursor(Qt.PointingHandCursor)
            add_code.clicked.connect(lambda _=False: self._on_append_block(l1_id, l2_id, "code"))
            add_row.addWidget(add_text)
            add_row.addWidget(add_code)
            add_row.addStretch(1)
            lay.addLayout(add_row)

        return section

    def _build_text_block(self, l1_id: str, l2_id: str, index: int, block: Dict[str, Any]) -> QWidget:
        content = str(block.get("content") or "")
        if self._edit_mode:
            wrap = QWidget()
            wl = QVBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.setSpacing(4)
            edit = QPlainTextEdit(content)
            edit.setMinimumHeight(60)
            edit.setFrameShape(QFrame.NoFrame)
            edit.setStyleSheet(cc_theme.text_edit_qss())
            edit.setContextMenuPolicy(Qt.CustomContextMenu)
            edit.customContextMenuRequested.connect(
                lambda pos, e=edit, idx=index: self._show_text_context_menu(e, idx, l1_id, l2_id, pos)
            )
            edit._dirty = False
            edit.textChanged.connect(lambda e=edit: setattr(e, "_dirty", True))
            edit.installEventFilter(self)
            key = f"{l1_id}:{l2_id}:{index}"
            self._text_edits[key] = edit
            wl.addWidget(edit)
            del_btn = QPushButton("删除此文本块")
            del_btn.setStyleSheet(cc_theme.btn_qss())
            del_btn.clicked.connect(lambda _=False: self._on_delete_block(l1_id, l2_id, index))
            wl.addWidget(del_btn, 0, Qt.AlignLeft)
            return wrap
        lbl = QLabel(content or "（空）")
        lbl.setWordWrap(True)
        lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lbl.setStyleSheet(cc_theme.body_css())
        return lbl

    def _build_code_block(
        self,
        l1_id: str,
        l2_id: str,
        index: int,
        block: Dict[str, Any],
        default_lang: str,
    ) -> QWidget:
        content = str(block.get("content") or "")
        code_lang = str(block.get("language") or default_lang)
        key = f"{l1_id}:{l2_id}:{index}"
        if not self._edit_mode and key in self._code_drafts:
            content = self._code_drafts[key]
        edit = CodeEdit(content)
        edit.set_fit_bounds(72, 280)
        edit.setStyleSheet(cc_theme.code_edit_qss())
        if not self._edit_mode:
            edit.textChanged.connect(
                lambda key=key, box=edit: self._code_drafts.__setitem__(key, box.toPlainText())
            )
        self._code_edits[key] = edit

        wrap = QWidget()
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(6)

        # 顶部行：语言名（可编辑） + 保存
        head = QHBoxLayout()
        head.setSpacing(8)
        lang_label = QLabel("语言：")
        lang_label.setStyleSheet(cc_theme.muted_css())
        head.addWidget(lang_label)
        lang_edit = QLineEdit(code_lang)
        lang_edit.setFixedWidth(120)
        lang_edit.setStyleSheet(cc_theme.lang_input_qss())
        lang_edit.setReadOnly(not self._edit_mode)
        head.addWidget(lang_edit)
        head.addStretch(1)
        if self._edit_mode:
            del_btn = QPushButton("删除此代码块")
            del_btn.setStyleSheet(cc_theme.btn_qss())
            del_btn.clicked.connect(lambda _=False: self._on_delete_block(l1_id, l2_id, index))
            head.addWidget(del_btn)
        wl.addLayout(head)

        wl.addWidget(edit)

        actions = QHBoxLayout()
        save_btn = QPushButton("保存代码")
        save_btn.setStyleSheet(cc_theme.btn_qss())
        save_btn.setEnabled(self._edit_mode)
        save_btn.clicked.connect(
            lambda _=False, e=edit, le=lang_edit: self._save_code_block(l1_id, l2_id, index, e.toPlainText(), le.text())
        )
        actions.addWidget(save_btn)

        gen_btn = QPushButton("① 根据上文生成代码")
        gen_btn.setStyleSheet(cc_theme.btn_qss())
        gen_btn.clicked.connect(
            lambda _=False, idx=index, le=lang_edit: self._on_generate_code(l1_id, l2_id, idx, le.text())
        )
        actions.addWidget(gen_btn)

        explain_btn = QPushButton("③ 讲解代码")
        explain_btn.setStyleSheet(cc_theme.btn_qss())
        actions.addWidget(explain_btn)
        actions.addStretch(1)
        wl.addLayout(actions)

        ask_row = QHBoxLayout()
        ask_input = QLineEdit()
        ask_input.setPlaceholderText("问这个知识块")
        ask_input.setStyleSheet(cc_theme.ask_input_qss())
        ask_btn = QPushButton("提问")
        ask_btn.setStyleSheet(cc_theme.btn_qss())
        ask_row.addWidget(ask_input, 1)
        ask_row.addWidget(ask_btn)
        wl.addLayout(ask_row)

        result_box = QLabel("")
        result_box.setWordWrap(True)
        result_box.setTextInteractionFlags(Qt.TextSelectableByMouse)
        result_box.setStyleSheet(
            f"color:{cc_theme.TEXT}; background:{cc_theme.BG_INPUT}; border:1px solid {cc_theme.BORDER}; "
            "border-radius:6px; padding:8px;"
        )
        result_box.setVisible(False)

        explain_btn.clicked.connect(
            lambda _=False, idx=index, box=result_box, le=lang_edit: self._on_explain_code(
                l1_id, l2_id, idx, le.text(), box
            )
        )
        ask_btn.clicked.connect(
            lambda _=False, idx=index, inp=ask_input, box=result_box, le=lang_edit: self._on_ask_code(
                l1_id, l2_id, idx, le.text(), inp, box
            )
        )
        wl.addWidget(result_box)

        return wrap

    def _build_quiz_section(self, quiz_bank: List[Any]) -> QWidget:
        section = QFrame()
        lay = QVBoxLayout(section)
        lay.setContentsMargins(0, 8, 0, 0)
        title = QLabel(f"题库 · {len(quiz_bank)} 题")
        title.setStyleSheet(cc_theme.doc_title_css())
        lay.addWidget(title)
        for q in quiz_bank:
            if not isinstance(q, dict):
                continue
            card = QFrame()
            card.setStyleSheet(cc_theme.quiz_card_qss())
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 10, 12, 10)
            meta = QHBoxLayout()
            tag = QLabel(str(q.get("quiz_type") or "theory"))
            tag.setStyleSheet(
                f"background:{cc_theme.BTN_BG}; color:{cc_theme.ACCENT}; font-size:{FONT_XS}px; "
                "padding:2px 8px; border-radius:10px;"
            )
            meta.addWidget(tag)
            meta.addWidget(QLabel(f"#{q.get('order', '')}"))
            meta.addStretch(1)
            cl.addLayout(meta)
            q_lbl = QLabel(str(q.get("question") or ""))
            q_lbl.setWordWrap(True)
            q_lbl.setStyleSheet(cc_theme.body_css())
            cl.addWidget(q_lbl)
            kind = str(q.get("quiz_type") or "theory")
            snippet = str(q.get("code_snippet") or "").strip()
            qid = str(q.get("quiz_id") or f"{kind}:{q.get('order', '')}")
            if kind in ("write", "fill_code", "debug"):
                hint_text = "按题干把程序写在骨架里。不会写回这一篇。" if kind == "write" else "在下面改这段代码。不会写回这一篇。"
                hint = QLabel(hint_text)
                hint.setWordWrap(True)
                hint.setStyleSheet(cc_theme.muted_css())
                cl.addWidget(hint)
                editor = CodeEdit(self._quiz_drafts.get(qid, snippet))
                editor.set_fit_bounds(72, 240)
                editor.setStyleSheet(cc_theme.code_edit_qss())
                editor.textChanged.connect(lambda qid=qid, box=editor: self._quiz_drafts.__setitem__(qid, box.toPlainText()))
                cl.addWidget(editor)
            elif snippet:
                sample = CodeEdit(snippet)
                sample.setReadOnly(True)
                sample.set_fit_bounds(72, 200)
                sample.setStyleSheet(cc_theme.code_edit_qss())
                cl.addWidget(sample)
            if kind == "output_predict":
                answer = QLineEdit(self._quiz_drafts.get(qid + ":out", ""))
                answer.setPlaceholderText("写出你预测的输出")
                answer.setStyleSheet(cc_theme.ask_input_qss())
                answer.setMinimumHeight(int(FONT_BODY * 1.6) + 12)
                answer.textChanged.connect(lambda text, key=qid + ":out": self._quiz_drafts.__setitem__(key, text))
                cl.addWidget(answer)
            elif kind == "theory":
                answer = QLineEdit(self._quiz_drafts.get(qid + ":text", ""))
                answer.setPlaceholderText("写下你的回答")
                answer.setStyleSheet(cc_theme.ask_input_qss())
                answer.setMinimumHeight(int(FONT_BODY * 1.6) + 12)
                answer.textChanged.connect(lambda text, key=qid + ":text": self._quiz_drafts.__setitem__(key, text))
                cl.addWidget(answer)
            lay.addWidget(card)
        return section

    def _show_block_result(self, box: QLabel, title: str, text: str) -> None:
        box.setText(f"{title}\n{text}")
        box.setVisible(bool(text.strip()))

    def _show_text_context_menu(self, edit: QPlainTextEdit, index: int, l1_id: str, l2_id: str, pos) -> None:
        menu = edit.createStandardContextMenu()
        menu.addSeparator()
        act_code = menu.addAction("▼ 在下方插入代码块")
        act_text = menu.addAction("▼ 在下方插入文本块")
        act_del = menu.addAction("删除此块")
        chosen = menu.exec_(edit.viewport().mapToGlobal(pos))
        if chosen is act_code:
            self._on_insert_code_block(l1_id, l2_id, index, edit)
        elif chosen is act_text:
            self._on_insert_text_block(l1_id, l2_id, index, edit)
        elif chosen is act_del:
            self._on_delete_block(l1_id, l2_id, index)

    def _on_insert_code_block(self, l1_id: str, l2_id: str, after_index: int, text_edit: QPlainTextEdit) -> None:
        content = text_edit.toPlainText()
        lang = self._selected_lang
        self._set_busy(True, "插入代码块…")

        def _call() -> Dict[str, Any]:
            self._client.update_block(l1_id, l2_id, after_index, {"type": "text", "content": content})
            return self._client.append_block(
                l1_id,
                l2_id,
                {"type": "code", "language": lang, "content": ""},
                index=after_index + 1,
            )

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(lambda _: self._load_doc(l1_id))
        worker.error.connect(self._on_api_error)

    def _on_insert_text_block(self, l1_id: str, l2_id: str, after_index: int, text_edit: QPlainTextEdit) -> None:
        content = text_edit.toPlainText()
        self._set_busy(True, "插入文本块…")

        def _call() -> Dict[str, Any]:
            self._client.update_block(l1_id, l2_id, after_index, {"type": "text", "content": content})
            return self._client.append_block(
                l1_id,
                l2_id,
                {"type": "text", "content": ""},
                index=after_index + 1,
            )

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(lambda _: self._load_doc(l1_id))
        worker.error.connect(self._on_api_error)

    def _on_append_block(self, l1_id: str, l2_id: str, block_type: str) -> None:
        self._set_busy(True, "插入块…")
        if block_type == "code":
            block = {"type": "code", "language": self._selected_lang, "content": ""}
        else:
            block = {"type": "text", "content": ""}

        def _call() -> Dict[str, Any]:
            return self._client.append_block(l1_id, l2_id, block)

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(lambda _: self._load_doc(l1_id))
        worker.error.connect(self._on_api_error)

    def _on_delete_block(self, l1_id: str, l2_id: str, index: int) -> None:
        reply = QMessageBox.question(self, "删除块", "确定删除此内容块？", QMessageBox.Yes | QMessageBox.No)
        if reply != QMessageBox.Yes:
            return
        self._set_busy(True, "删除块…")

        def _call() -> Dict[str, Any]:
            return self._client.delete_block(l1_id, l2_id, index)

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(lambda _: self._load_doc(l1_id))
        worker.error.connect(self._on_api_error)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.FocusOut and isinstance(obj, QPlainTextEdit) and not self._busy:
            for key, edit in self._text_edits.items():
                if edit is obj and getattr(edit, "_dirty", False):
                    edit._dirty = False
                    parts = key.rsplit(":", 2)
                    if len(parts) == 3:
                        l1_id, l2_id, idx_str = parts
                        content = obj.toPlainText()

                        def _call(l1=l1_id, l2=l2_id, i=int(idx_str), c=content):
                            return self._client.update_block(l1, l2, i, {"type": "text", "content": c})

                        run_worker(self._workers, _ApiWorker(_call))
                        w = self._workers[-1]
                        w.error.connect(lambda _: None)
                    break
        return False

    # ── 写操作 ──────────────────────────────────────────────────────────

    def _save_text_block(self, l1_id: str, l2_id: str, index: int, content: str) -> None:
        self._save_block(l1_id, l2_id, index, {"type": "text", "content": content})

    def _save_code_block(self, l1_id: str, l2_id: str, index: int, content: str, language: str) -> None:
        self._save_block(l1_id, l2_id, index, {"type": "code", "language": language, "content": content})

    def _save_block(self, l1_id: str, l2_id: str, index: int, block: Dict[str, Any]) -> None:
        self._set_busy(True, "保存中…")

        def _call() -> Dict[str, Any]:
            return self._client.update_block(l1_id, l2_id, index, block)

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(lambda res: self._on_workspace_updated(res, "已保存"))
        worker.error.connect(self._on_api_error)

    def _move_l1(self, block_id: str, new_order: int) -> None:
        if new_order < 0:
            return
        self._set_busy(True, "排序中…")

        def _call() -> Dict[str, Any]:
            return self._client.move_l1(block_id, self._selected_lang, new_order)

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(lambda res: self._on_l1_moved(res))
        worker.error.connect(self._on_api_error)

    def _on_l1_moved(self, res: object) -> None:
        ws = res.get("workspace") if isinstance(res, dict) else None
        self._set_busy(False)
        if isinstance(ws, dict):
            blocks = ws.get("l1_blocks", {}).get(self._selected_lang, [])
            if isinstance(blocks, list):
                self._l1_tree = sorted(
                    [dict(x) for x in blocks if isinstance(x, dict)],
                    key=lambda x: int(x.get("order") or 0),
                )
        self._rebuild_l1_buttons()

    def _on_workspace_updated(self, res: object, hint: str) -> None:
        ws = res.get("workspace") if isinstance(res, dict) else None
        self._set_busy(False, hint)
        if isinstance(ws, dict) and self._selected_l1_id:
            try:
                self._doc = self._client.get_doc(self._selected_l1_id)
            except Exception:
                pass
            self._render_doc()

    def _on_create_l1(self) -> None:
        title, ok = QInputDialog.getText(self, "新建知识篇章", "标题：")
        if not ok or not title.strip():
            return
        self._set_busy(True, "创建知识篇章…")

        def _call() -> Dict[str, Any]:
            return self._client.create_l1(self._selected_lang, title.strip())

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(lambda res: self._on_l1_created(res))
        worker.error.connect(self._on_api_error)

    def _on_l1_created(self, res: object) -> None:
        self._set_busy(False)
        new_id = ""
        ws = res.get("workspace") if isinstance(res, dict) else None
        if isinstance(ws, dict):
            blocks = ws.get("l1_blocks", {}).get(self._selected_lang, [])
            if isinstance(blocks, list) and blocks:
                sorted_blocks = sorted(
                    [b for b in blocks if isinstance(b, dict)],
                    key=lambda x: int(x.get("order") or 0),
                )
                if sorted_blocks:
                    new_id = str(sorted_blocks[-1].get("block_id") or "")
        if new_id:
            self._selected_l1_id = new_id
        self._load_l1_tree()

    def _on_rename_l1(self, block_id: str, current_title: str) -> None:
        title, ok = QInputDialog.getText(self, "重命名知识篇章", "标题：", text=current_title)
        if not ok or not title.strip():
            return
        self._set_busy(True, "重命名…")

        def _call() -> Dict[str, Any]:
            return self._client.update_l1(block_id, title.strip())

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(lambda _: self._after_l1_meta_change(block_id))
        worker.error.connect(self._on_api_error)

    def _on_delete_l1(self, block_id: str, title: str) -> None:
        reply = QMessageBox.question(
            self,
            "删除知识篇章",
            f"确定删除「{title}」？其下知识块与题库将一并删除。",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        self._set_busy(True, "删除…")

        def _call() -> Dict[str, Any]:
            return self._client.delete_l1(block_id, self._selected_lang)

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]

        def _done(_: object) -> None:
            if self._selected_l1_id == block_id:
                self._selected_l1_id = None
                self._doc = None
            self._load_l1_tree()
            self._render_doc()

        worker.finished.connect(_done)
        worker.error.connect(self._on_api_error)

    def _after_l1_meta_change(self, block_id: str) -> None:
        self._set_busy(False)
        self._load_l1_tree()
        if self._selected_l1_id == block_id:
            self._load_doc(block_id)

    def _on_create_language(self) -> None:
        lang_id, ok = QInputDialog.getText(self, "新建语言", "语言标识（如 python / rust）：")
        if not ok or not lang_id.strip():
            return
        lang_id = lang_id.strip().lower()
        title, ok2 = QInputDialog.getText(self, "新建语言", "显示名称：", text=lang_id.title())
        if not ok2 or not title.strip():
            title = lang_id
        self._set_busy(True, "创建语言…")

        def _call() -> Dict[str, Any]:
            return self._client.create_language(lang_id, title.strip())

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(lambda _: self._bootstrap())
        worker.error.connect(self._on_api_error)

    def _on_create_l2(self, after_order: Optional[int] = None) -> None:
        if not self._selected_l1_id:
            return
        title, ok = QInputDialog.getText(self, "新建知识块", "知识块标题：")
        if not ok or not title.strip():
            return
        l1_id = self._selected_l1_id
        order = after_order + 1 if after_order is not None else None
        self._set_busy(True, "创建知识块…")

        def _call() -> Dict[str, Any]:
            return self._client.create_l2(l1_id, title.strip(), order)

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(lambda _: self._load_doc(l1_id))
        worker.error.connect(self._on_api_error)

    def _on_rename_l2(self, l2_id: str, current_title: str) -> None:
        if not self._selected_l1_id:
            return
        title, ok = QInputDialog.getText(self, "重命名知识块", "标题：", text=current_title)
        if not ok or not title.strip():
            return
        l1_id = self._selected_l1_id
        self._set_busy(True, "重命名知识块…")

        def _call() -> Dict[str, Any]:
            return self._client.update_l2(l1_id, l2_id, title.strip())

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(lambda _: self._load_doc(l1_id))
        worker.error.connect(self._on_api_error)

    def _move_l2(self, l2_id: str, new_order: int) -> None:
        if not self._selected_l1_id or new_order < 0:
            return
        l1_id = self._selected_l1_id
        self._set_busy(True, "排序知识块…")

        def _call() -> Dict[str, Any]:
            return self._client.move_l2(l1_id, l2_id, new_order)

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(lambda _: self._load_doc(l1_id))
        worker.error.connect(self._on_api_error)

    def _on_delete_l2(self, l2_id: str, title: str) -> None:
        if not self._selected_l1_id:
            return
        reply = QMessageBox.question(
            self,
            "删除知识块",
            f"确定删除知识块「{title}」？",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        l1_id = self._selected_l1_id
        self._set_busy(True, "删除知识块…")

        def _call() -> Dict[str, Any]:
            return self._client.delete_l2(l1_id, l2_id)

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(lambda _: self._load_doc(l1_id))
        worker.error.connect(self._on_api_error)

    # ── AI 操作 ─────────────────────────────────────────────────────────

    def _on_generate_code(self, l1_id: str, l2_id: str, block_index: int, language: str = "") -> None:
        hint, ok = QInputDialog.getText(self, "生成代码", "提示（可选）：")
        if not ok:
            return
        self._set_busy(True, "AI 生成代码…")

        def _call() -> Dict[str, Any]:
            return self._client.ai_generate_code(l1_id, l2_id, block_index, hint.strip(), language)

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(lambda res: self._on_ai_code_generated(res, l1_id, l2_id, block_index))
        worker.error.connect(self._on_api_error)

    def _on_ai_code_generated(self, res: object, l1_id: str, l2_id: str, block_index: int) -> None:
        self._set_busy(False)
        if isinstance(res, dict):
            code = str(res.get("code") or "")
            key = f"{l1_id}:{l2_id}:{block_index}"
            edit = self._code_edits.get(key)
            if edit is not None and code:
                edit.setPlainText(code)
            ws = res.get("workspace")
            if isinstance(ws, dict):
                self._doc = self._client.get_doc(l1_id) if self._selected_l1_id else self._doc

    def _on_explain_code(
        self,
        l1_id: str,
        l2_id: str,
        block_index: int,
        language: str,
        result_box: QLabel,
    ) -> None:
        self._set_busy(True, "AI 讲解中…")

        def _call() -> Dict[str, Any]:
            live = self._code_edits.get(f"{l1_id}:{l2_id}:{block_index}")
            code = live.toPlainText() if live is not None else ""
            return self._client.ai_explain_code(l1_id, l2_id, block_index, language, code)

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(
            lambda res, box=result_box: self._on_ai_text_result(res, "讲解", "explanation", box)
        )
        worker.error.connect(self._on_api_error)

    def _on_ask_code(
        self,
        l1_id: str,
        l2_id: str,
        block_index: int,
        language: str,
        inp: QLineEdit,
        result_box: QLabel,
    ) -> None:
        question = inp.text().strip()
        if not question:
            return
        self._set_busy(True, "AI 回答中…")

        def _call() -> Dict[str, Any]:
            live = self._code_edits.get(f"{l1_id}:{l2_id}:{block_index}")
            code = live.toPlainText() if live is not None else ""
            return self._client.ai_ask_code(l1_id, l2_id, block_index, question, language, code)

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(
            lambda res, box=result_box: self._on_ai_text_result(res, "回答", "answer", box)
        )
        worker.error.connect(self._on_api_error)

    def _on_ai_text_result(self, res: object, title: str, key: str, result_box: QLabel) -> None:
        self._set_busy(False)
        if not isinstance(res, dict):
            return
        text = str(res.get(key) or "")
        self._show_block_result(result_box, title, text)

    def _on_generate_quiz(self) -> None:
        if not self._selected_l1_id:
            return
        l1_id = self._selected_l1_id
        self._set_busy(True, "AI 生成题目…")

        def _call() -> Dict[str, Any]:
            return self._client.ai_generate_quiz(l1_id, 3)

        run_worker(self._workers, _ApiWorker(_call))
        worker = self._workers[-1]
        worker.finished.connect(lambda _: self._load_doc(l1_id))
        worker.error.connect(self._on_api_error)

    # ── Agent 上下文（供全局 Chat 侧边栏） ───────────────────────────────

    def agent_refresh(self, mode: str = "code_camp") -> None:
        if mode == "code_camp_practice":
            if self._track == "language":
                self._apply_track("scenario")
            self._practice.reload()
            self.focusChanged.emit()
            return
        self._apply_track("language")
        if mode == "code_camp_language":
            run_worker(self._workers, _ApiWorker(self._client.language_cursor))
            worker = self._workers[-1]
            worker.finished.connect(self._on_language_cursor)
            worker.error.connect(lambda _msg: self._bootstrap())
            return
        self._bootstrap()
        self.focusChanged.emit()

    def _on_language_cursor(self, res: object) -> None:
        cursor = {}
        if isinstance(res, dict) and isinstance(res.get("cursor"), dict):
            cursor = res["cursor"]
        lang = str(cursor.get("language") or "")
        l1_id = str(cursor.get("l1_id") or "")
        if lang:
            self._selected_lang = lang
        if l1_id:
            self._selected_l1_id = l1_id
            self._doc = None
        self._bootstrap()
        self.focusChanged.emit()

    def _open_daily_task(self, pillar: str, path: str) -> None:
        self._apply_track("algorithm" if pillar != "scenario" else "scenario")
        self._practice.open_path(path)
        self.focusChanged.emit()

    def _open_bank_module(self, pillar: str, module_id: str) -> None:
        self._apply_track("scenario" if pillar == "scenario" else "algorithm")
        self._practice.open_module(pillar, module_id)
        self.focusChanged.emit()

    def agent_context_for_agent(self) -> Dict[str, str]:
        if self._track == "home":
            return self._home.agent_context()
        if self._track != "language":
            return self._practice.agent_context()
        title = ""
        methods: List[str] = []
        if isinstance(self._doc, dict):
            l1 = self._doc.get("l1")
            if isinstance(l1, dict):
                title = str(l1.get("title") or "")
            for block in self._doc.get("l2_blocks") or []:
                if isinstance(block, dict) and block.get("title"):
                    methods.append(str(block.get("title")))
        lang = self._selected_lang
        plain = "语言训练。当前知识篇章里的知识块：" + ("、".join(methods) if methods else "还没有打开知识篇章")
        return {
            "title": title or "语言训练",
            "scope_folder_title": lang,
            "chat_key": f"cc:lang:{lang}:{self._selected_l1_id or ''}",
            "plain_text": plain,
            "track": "language",
            "app_zone": "code_camp",
        }

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._languages and not is_any_running(self._workers):
            self._bootstrap()
