"""算法或场景练习：题库列表、函数编辑、自测和陪练。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.budget.workers import run_worker
from app.apps.code_camp import theme as cc_theme
from app.apps.code_camp.api_client import CodeCampApiClient
from app.apps.code_camp.code_edit import CodeEdit
from app.apps.code_camp.workers import ApiWorker
from app.common.typography import FONT_BODY, FONT_EMPH, font

_BTN_H = int(FONT_BODY * 1.6) + 12
_L1_H = int(FONT_EMPH * 1.6) + 16
_L2_H = int(FONT_BODY * 1.6) + 12


class PracticePanel(QWidget):
    """左模块、中题目、右题面和函数。陪练按钮对着当前光标。"""

    focusChanged = Signal()

    def __init__(
        self,
        client: CodeCampApiClient,
        parent: Optional[QWidget] = None,
        *,
        compact: bool = False,
    ) -> None:
        super().__init__(parent)
        self._client = client
        self._compact = compact
        self._workers: list = []
        self._modules: List[Dict[str, Any]] = []
        self._problems: List[Dict[str, Any]] = []
        self._problem_lists: Dict[str, List[Dict[str, Any]]] = {"algorithm": [], "scenario": []}
        self._cached: Dict[str, List[Dict[str, Any]]] = {}
        self._module_gen = 0
        self._problem_gen = 0
        self._problem: Dict[str, Any] = {}
        self._module = ""
        self._category = ""
        self._pick = ""
        self._pillar = "algorithm"
        self._side_state: Dict[str, Dict[str, Any]] = {}
        self._loaded = False
        self._busy = False
        self._pending_open = ""
        self._pending_module = ""
        self._notice = ""
        self._action_buttons: List[QPushButton] = []
        self._turns: List[str] = []
        self._turn_at = -1
        self._build()

    def set_pillar(self, pillar: str) -> None:
        pillar = "scenario" if pillar == "scenario" else "algorithm"
        changed = pillar != self._pillar
        if changed:
            self._problem_lists[self._pillar] = list(self._problems)
            self._pick = ""
            self._category = ""
            self._module = ""
            self._problems = list(self._problem_lists.get(pillar) or [])
        self._pillar = pillar
        if not self._loaded:
            self.ensure_loaded()
            return
        self._fill_modules()
        if changed:
            self._fill_problems()
            if not self._problem:
                self._meta.setText(self._pillar_hint())

    def ensure_loaded(self) -> None:
        if not self._loaded and not self._busy:
            self.reload()

    def invalidate(self) -> None:
        self._loaded = False

    def agent_context(self) -> Dict[str, str]:
        title = str(self._problem.get("title") or "算法与场景")
        module = str(self._problem.get("module") or self._module or "")
        path = str(self._problem.get("path") or "")
        statement = str(self._problem.get("statement") or "")
        code = self._code.toPlainText() if self._problem else ""
        if path:
            plain = f"题面：\n{statement[:3500]}\n\n学生正在写的代码：\n{code[:2500]}"
            key = "cc:problem:" + path
        else:
            plain = "还没有打开题目。用户可能要新建场景，或先选一个模块。"
            key = "cc:practice:" + module
        return {
            "title": title,
            "scope_folder_title": module,
            "chat_key": key,
            "plain_text": plain,
            "track": self._pillar,
            "app_zone": "code_camp",
        }

    def reload(self) -> None:
        prev = {str(m.get("id") or "") for m in self._modules}
        self._module_gen += 1
        generation = self._module_gen
        self._set_busy(True, "读取题库…")

        def _ok(res: object) -> None:
            if generation != self._module_gen:
                return
            from app.common import shared_modules

            self._loaded = True
            data = res if isinstance(res, dict) else {}
            incoming = [m for m in (data.get("modules") or []) if isinstance(m, dict)]
            kept = shared_modules.load("llm_stream").keep_rows(self._modules, incoming, "id")
            self._modules = kept
            self._fill_modules()
            if incoming:
                today = data.get("today") if isinstance(data.get("today"), dict) else {}
                excerpt = str(today.get("excerpt") or "").strip()
                self._today.setText(excerpt.splitlines()[0][:80] if excerpt else "题库已连接")
            elif self._modules:
                self._today.setText("这次没有读到题库，仍显示上次的题目。")
            fresh = [m for m in incoming if str(m.get("id") or "") not in prev]
            if prev and fresh:
                self._select_module(str(fresh[-1].get("id") or ""))
            elif self._module and self._module in self._cached:
                self._apply_problem_filter()
            elif self._module:
                self._load_module_problems(self._module)
            pending = self._pending_module
            if pending:
                self._pending_module = ""
                self._select_module(pending)
            self.focusChanged.emit()

        self._run(self._client.practice_modules, _ok, "读取题库…")

    def _build(self) -> None:
        if self._compact:
            self._build_compact()
            return
        self._build_desk()

    def _build_compact(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._pages = QStackedWidget()
        self._pages.addWidget(self._catalog_page())
        self._pages.addWidget(self._pick_page())
        self._pages.addWidget(self._work_page())
        root.addWidget(self._pages, 1)

    def _build_desk(self) -> None:
        """主应用：左边选题，右边题目。两栏一直都在。"""
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(6)
        left = QWidget()
        left.setMinimumWidth(240)
        lay = QVBoxLayout(left)
        lay.setContentsMargins(12, 12, 8, 12)
        lay.setSpacing(8)
        self._today = QLabel("切到这一页时读取题库")
        self._today.setWordWrap(True)
        self._today.setStyleSheet(cc_theme.muted_css())
        self._module_lay = QVBoxLayout()
        self._module_lay.setSpacing(4)
        self._pick_title = QLabel("题目")
        self._pick_title.setWordWrap(True)
        self._pick_title.setMinimumHeight(_L1_H)
        self._pick_title.setStyleSheet(cc_theme.doc_title_css())
        self._problem_lay = QVBoxLayout()
        self._problem_lay.setSpacing(4)
        lay.addWidget(self._today)
        lay.addWidget(self._scroll(self._module_lay), 1)
        lay.addWidget(self._pick_title)
        lay.addWidget(self._scroll(self._problem_lay), 1)
        split.addWidget(left)
        split.addWidget(self._practice_body(back=False))
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([260, 720])
        root.addWidget(split, 1)

    def _show_catalog(self) -> None:
        if self._compact:
            self._pages.setCurrentIndex(0)

    def _show_pick(self) -> None:
        if self._compact:
            self._pages.setCurrentIndex(1)

    def _show_work(self) -> None:
        if self._compact:
            self._pages.setCurrentIndex(2)

    def _catalog_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        title = QLabel("先选考点")
        title.setStyleSheet(cc_theme.doc_title_css())
        self._today = QLabel("切到这一页时读取题库")
        self._today.setWordWrap(True)
        self._today.setStyleSheet(cc_theme.muted_css())
        self._module_lay = QVBoxLayout()
        self._module_lay.setSpacing(4)
        lay.addWidget(title)
        lay.addWidget(self._today)
        lay.addWidget(self._scroll(self._module_lay), 1)
        return page

    def _pick_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self._button("返回目录", self._show_catalog))
        self._pick_title = QLabel("选题")
        self._pick_title.setWordWrap(True)
        self._pick_title.setStyleSheet(cc_theme.doc_title_css())
        row.addWidget(self._pick_title, 1)
        self._problem_lay = QVBoxLayout()
        self._problem_lay.setSpacing(4)
        lay.addLayout(row)
        lay.addWidget(self._scroll(self._problem_lay), 1)
        return page

    def _work_page(self) -> QWidget:
        return self._practice_body(back=True)

    def _practice_body(self, *, back: bool) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        if back:
            bar.addWidget(self._button("返回选题", self._show_pick))
        self._statement_open = True
        self._stmt_toggle = self._button("收起题目", self._toggle_statement)
        bar.addWidget(self._stmt_toggle)
        bar.addStretch(1)
        lay.addLayout(bar)
        self._statement_host = self._statement_pane()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        host = QWidget()
        host_lay = QVBoxLayout(host)
        host_lay.setContentsMargins(0, 0, 0, 0)
        host_lay.setSpacing(8)
        host_lay.addWidget(self._statement_host)
        host_lay.addWidget(self._code_pane())
        host_lay.addStretch(1)
        scroll.setWidget(host)
        lay.addWidget(scroll, 1)
        return page

    def _toggle_statement(self) -> None:
        self._statement_open = not self._statement_open
        self._statement_host.setVisible(self._statement_open)
        self._stmt_toggle.setText("展开题目" if not self._statement_open else "收起题目")

    def _statement_pane(self) -> QWidget:
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(8)
        self._title = QLabel("选一道题")
        self._title.setWordWrap(True)
        self._title.setStyleSheet(cc_theme.doc_title_css())
        self._meta = QLabel(self._pillar_hint())
        self._meta.setWordWrap(True)
        self._meta.setStyleSheet(cc_theme.muted_css())
        self._statement = QLabel("题面会出现在这里。")
        self._statement.setWordWrap(True)
        self._statement.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._statement.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._statement.setStyleSheet(cc_theme.body_css())
        lay.addWidget(self._title)
        lay.addWidget(self._meta)
        lay.addWidget(self._statement, 1)
        return host

    def _code_pane(self) -> QWidget:
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(8)
        self._code = CodeEdit()
        self._code.set_fit_lines(10, 30)
        self._code.setStyleSheet(cc_theme.code_edit_qss())
        self._code.setPlaceholderText("只改函数体。保存后自测会跑这个文件。")
        lay.addWidget(self._code, 0)
        row = QHBoxLayout()
        row.setSpacing(8)
        self._btn_save = self._button("保存", self._on_save)
        self._btn_grade = self._button("自测批改", self._on_grade, primary=True)
        self._btn_hint = self._button("思路提示", self._on_hint)
        self._btn_review = self._button("代码查看", self._on_review)
        self._btn_variant = self._button("出一道变式", self._on_variant)
        for btn in (self._btn_save, self._btn_grade, self._btn_hint, self._btn_review, self._btn_variant):
            row.addWidget(btn, 1)
        lay.addLayout(row)
        ask_row = QHBoxLayout()
        ask_row.setSpacing(8)
        self._ask = QLineEdit()
        self._ask.setPlaceholderText("对着这道题问一句")
        self._ask.setStyleSheet(cc_theme.ask_input_qss())
        self._ask.setMinimumHeight(_BTN_H)
        self._ask.returnPressed.connect(self._on_ask)
        ask_row.addWidget(self._ask, 1)
        ask_row.addWidget(self._button("提问", self._on_ask))
        lay.addLayout(ask_row)
        hist = QHBoxLayout()
        hist.setSpacing(8)
        self._btn_prev = QPushButton("<")
        self._btn_next = QPushButton(">")
        for btn, slot in ((self._btn_prev, self._hist_prev), (self._btn_next, self._hist_next)):
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumHeight(_BTN_H)
            btn.setMinimumWidth(_BTN_H)
            btn.setStyleSheet(cc_theme.btn_qss())
            btn.clicked.connect(slot)
        self._hist = QLabel("")
        self._hist.setStyleSheet(cc_theme.muted_css())
        hist.addWidget(self._btn_prev)
        hist.addWidget(self._hist, 1)
        hist.addWidget(self._btn_next)
        lay.addLayout(hist)
        self._reply = QPlainTextEdit()
        self._reply.setReadOnly(True)
        self._reply.setFont(font(FONT_BODY))
        self._reply.setStyleSheet(cc_theme.text_edit_qss())
        self._reply.setPlaceholderText("思路、代码查看和批改出现在这里。")
        self._reply.setFixedHeight(int(FONT_BODY * 1.6 * 8) + 16)
        lay.addWidget(self._reply)
        return host

    def _pillar_hint(self) -> str:
        if self._pillar == "scenario":
            return "这里是场景题。新场景让右侧管理者来建。"
        return "这里只放算法。语言训练在旁边那一页。"

    def _module_box(self) -> QVBoxLayout:
        self._module_lay = QVBoxLayout()
        self._module_lay.setSpacing(4)
        scroll = self._scroll(self._module_lay)
        box = QVBoxLayout()
        self._today = QLabel("切到这一页时读取题库")
        self._today.setWordWrap(True)
        self._today.setStyleSheet(cc_theme.muted_css())
        box.addWidget(self._today)
        box.addWidget(scroll, 1)
        return box

    def _problem_box(self) -> QVBoxLayout:
        self._problem_lay = QVBoxLayout()
        self._problem_lay.setSpacing(4)
        box = QVBoxLayout()
        box.addWidget(self._scroll(self._problem_lay), 1)
        return box

    def _scroll(self, inner: QVBoxLayout) -> QScrollArea:
        host = QWidget()
        host_lay = QVBoxLayout(host)
        host_lay.setContentsMargins(0, 0, 0, 0)
        host_lay.setSpacing(4)
        host_lay.addLayout(inner)
        host_lay.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.setWidget(host)
        return scroll

    def _editor(self) -> QWidget:
        wrap = QWidget()
        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        split = QSplitter(Qt.Horizontal)
        split.setObjectName("PracticeWork")
        split.setHandleWidth(4)
        split.setStyleSheet("QSplitter#PracticeWork::handle { background:#1f2937; }")
        split.addWidget(self._problem_body())
        split.addWidget(self._coach_column())
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([680, 320])
        lay.addWidget(split)
        return wrap

    def _problem_body(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(16, 12, 16, 16)
        lay.setSpacing(8)
        self._title = QLabel("选一道题")
        self._title.setWordWrap(True)
        self._title.setStyleSheet(cc_theme.doc_title_css())
        self._meta = QLabel(self._pillar_hint())
        self._meta.setWordWrap(True)
        self._meta.setStyleSheet(cc_theme.muted_css())
        self._statement = QLabel("题面会出现在这里。")
        self._statement.setWordWrap(True)
        self._statement.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._statement.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._statement.setStyleSheet(cc_theme.body_css())
        self._code = CodeEdit()
        self._code.set_fit_lines(10, 30)
        self._code.setStyleSheet(cc_theme.code_edit_qss())
        self._code.setPlaceholderText("只改函数体。保存后自测会跑这个文件。")
        lay.addWidget(self._title)
        lay.addWidget(self._meta)
        lay.addWidget(self._statement)
        lay.addWidget(self._code)
        lay.addStretch(1)
        scroll.setWidget(host)
        return scroll

    def _coach_column(self) -> QWidget:
        wrap = QFrame()
        wrap.setStyleSheet(cc_theme.panel_frame_qss(right_border=False))
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        ask_row = QHBoxLayout()
        ask_row.setSpacing(8)
        self._ask = QLineEdit()
        self._ask.setPlaceholderText("对着这道题问一句")
        self._ask.setStyleSheet(cc_theme.ask_input_qss())
        self._ask.setMinimumHeight(_BTN_H)
        self._ask.returnPressed.connect(self._on_ask)
        ask_row.addWidget(self._ask, 1)
        self._btn_ask = self._button("提问", self._on_ask)
        ask_row.addWidget(self._btn_ask)
        lay.addLayout(ask_row)
        self._btn_save = self._button("保存", self._on_save)
        self._btn_grade = self._button("自测批改", self._on_grade, primary=True)
        self._btn_hint = self._button("思路提示", self._on_hint)
        self._btn_review = self._button("代码查看", self._on_review)
        self._btn_variant = self._button("出一道变式", self._on_variant)
        for btn in (self._btn_save, self._btn_grade, self._btn_hint, self._btn_review, self._btn_variant):
            lay.addWidget(btn)
        self._reply = QPlainTextEdit()
        self._reply.setReadOnly(True)
        self._reply.setFont(font(FONT_BODY))
        self._reply.setStyleSheet(cc_theme.text_edit_qss())
        self._reply.setPlaceholderText("思路、代码查看和批改出现在这里。代码查看不会改你的代码。")
        lay.addWidget(self._reply, 1)
        return wrap

    def _button(self, text: str, slot, *, primary: bool = False) -> QPushButton:
        btn = QPushButton(text)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setMinimumHeight(_BTN_H)
        btn.setStyleSheet(cc_theme.btn_primary_qss() if primary else cc_theme.btn_qss())
        btn.clicked.connect(lambda _checked=False, fn=slot: fn())
        self._action_buttons.append(btn)
        return btn

    def _heading(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setMinimumHeight(_L1_H)
        label.setStyleSheet(cc_theme.doc_title_css())
        return label

    def _nav_button(self, label: str, active: bool, slot) -> QPushButton:
        btn = QPushButton(label)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setMinimumHeight(_L1_H)
        btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        btn.setStyleSheet(cc_theme.tree_l1_qss(active))
        btn.clicked.connect(lambda _=False, fn=slot: fn())
        return btn

    def _fill_modules(self) -> None:
        self._clear(self._module_lay)
        if self._pillar == "algorithm":
            self._module_lay.addWidget(self._heading("算法"))
            for item in self._modules:
                if item.get("kind") != "algorithm":
                    continue
                module_id = str(item.get("id") or "")
                categories = item.get("categories") if isinstance(item.get("categories"), list) else []
                if not categories:
                    active = self._pick == "scenario" and self._module == module_id
                    self._module_lay.addWidget(
                        self._nav_button(
                            str(item.get("title") or module_id),
                            active,
                            lambda mid=module_id: self._select_module(mid),
                        )
                    )
                    continue
                for cat in categories:
                    if not isinstance(cat, dict):
                        continue
                    cid = str(cat.get("id") or "")
                    active = self._pick == "category" and self._module == module_id and self._category == cid
                    self._module_lay.addWidget(
                        self._nav_button(
                            str(cat.get("title") or cid),
                            active,
                            lambda mid=module_id, name=cid: self._select_category(mid, name),
                        )
                    )
            return
        self._module_lay.addWidget(self._heading("场景"))
        for item in self._modules:
            if item.get("kind") == "algorithm":
                continue
            module_id = str(item.get("id") or "")
            active = self._pick == "scenario" and self._module == module_id
            self._module_lay.addWidget(
                self._nav_button(
                    str(item.get("title") or module_id),
                    active,
                    lambda mid=module_id: self._select_module(mid),
                )
            )

    def _fill_problems(self) -> None:
        self._clear(self._problem_lay)
        for item in self._problems:
            path = str(item.get("path") or "")
            status = str(item.get("status") or "")
            passed = status in ("passed", "done")
            label = "  ".join(
                part
                for part in (str(item.get("no") or ""), str(item.get("title") or ""))
                if part
            )
            btn = QPushButton(label or path)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumHeight(_L2_H)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            active = _same_path(path, str(self._problem.get("path") or ""))
            btn.setStyleSheet(cc_theme.problem_node_qss(active, passed))
            btn.clicked.connect(lambda _=False, p=path: self._open(p))
            self._problem_lay.addWidget(btn)

    def _select_category(self, module_id: str, category: str) -> None:
        self._pick = "category"
        self._module = module_id
        self._category = category
        self._pick_title.setText(category or "选题")
        self._show_pick()
        self._fill_modules()
        self._load_module_problems(module_id)

    def _select_module(self, module_id: str) -> None:
        self._pick = "scenario"
        self._module = module_id
        self._category = ""
        title = module_id
        for item in self._modules:
            if str(item.get("id") or "") == module_id:
                title = str(item.get("title") or module_id)
                break
        self._pick_title.setText(title)
        self._show_pick()
        self._fill_modules()
        self._load_module_problems(module_id)

    def _load_module_problems(self, module_id: str, force: bool = False) -> None:
        cached = self._cached.get(module_id)
        if cached is not None and not force:
            self._apply_problem_filter()
            return
        self._problem_gen += 1
        generation = self._problem_gen
        self._set_busy(True, "读取题目…")
        self._run(
            lambda mid=module_id: self._client.practice_problems(mid),
            lambda res, mid=module_id, gen=generation: self._on_problems(mid, res, gen),
            "读取题目…",
        )

    def _on_problems(self, module_id: str, res: object, generation: int = 0) -> None:
        if generation and generation != self._problem_gen:
            return
        from app.common import shared_modules

        data = res if isinstance(res, dict) else {}
        incoming = [p for p in (data.get("problems") or []) if isinstance(p, dict)]
        previous = self._cached.get(module_id) or []
        self._cached[module_id] = shared_modules.load("llm_stream").keep_rows(previous, incoming, "path")
        self._apply_problem_filter()

    def _apply_problem_filter(self) -> None:
        rows = list(self._cached.get(self._module) or [])
        if self._pick == "category" and self._category:
            rows = [item for item in rows if str(item.get("category") or "") == self._category]
        self._problems = rows
        self._fill_problems()
        pending = self._pending_open
        if pending:
            self._pending_open = ""
            self._open(pending)
            return
        self.focusChanged.emit()

    def open_path(self, path: str) -> None:
        self._open(path)

    def open_module(self, pillar: str, module_id: str) -> None:
        self._pending_module = module_id
        self.set_pillar("scenario" if pillar == "scenario" else "algorithm")
        if self._loaded:
            self._pending_module = ""
            self._select_module(module_id)

    def _open(self, path: str) -> None:
        if self._compact:
            self._show_work()
        name = path.replace("\\", "/").rsplit("/", 1)[-1]
        self._title.setText(name or "正在打开")
        self._meta.setText("正在打开这道题…")
        self._set_busy(True, "打开题目…")
        self._run(lambda p=path: self._client.practice_problem(p), self._on_problem, "打开题目…")

    def _on_problem(self, res: object) -> None:
        self._problem = res if isinstance(res, dict) else {}
        self._title.setText(str(self._problem.get("title") or "题目"))
        bits = [
            str(self._problem.get("module") or ""),
            str(self._problem.get("grade") or ""),
            str(self._problem.get("topic") or ""),
        ]
        self._meta.setText(" · ".join(b for b in bits if b))
        self._statement.setText(str(self._problem.get("statement") or "这道题没有题面。"))
        self._code.setPlainText(str(self._problem.get("code") or ""))
        notice = self._notice
        self._notice = ""
        if notice:
            self._answer(notice)
        else:
            self._show_turn()
        editable = bool(self._problem.get("editable"))
        self._code.setReadOnly(not editable)
        self._fill_problems()
        self.focusChanged.emit()

    def _on_save(self) -> None:
        path = str(self._problem.get("path") or "")
        if not path:
            self._say("先打开一道题。")
            return
        code = self._code.toPlainText()
        self._run(lambda: self._client.practice_save(path, code), lambda _r: self._say("已写回题目文件。"), "保存…")

    def _on_grade(self) -> None:
        path = str(self._problem.get("path") or "")
        if not path:
            self._say("先打开一道题。")
            return
        code = self._code.toPlainText()

        def _call() -> Dict[str, Any]:
            if self._problem.get("editable"):
                self._client.practice_save(path, code)
            graded = self._client.practice_grade(path)
            note = ""
            try:
                reply = self._client.practice_coach(
                    path,
                    mode="comment",
                    question=str(graded.get("output") or ""),
                    code=code,
                )
                note = str(reply.get("answer") or "")
            except Exception as e:
                note = f"自测已经跑完。评语没有生成：{e}"
            return {"grade": graded, "note": note}

        def _ok(res: object) -> None:
            data = res if isinstance(res, dict) else {}
            graded = data.get("grade") if isinstance(data.get("grade"), dict) else {}
            passed = graded.get("passed")
            total = graded.get("total")
            head = f"自测 {passed}/{total}"
            if graded.get("ok"):
                head += "，通过。"
            else:
                head += "，还没通过。"
            output = str(graded.get("output") or "")
            added = int(graded.get("cases_added") or 0)
            if added:
                head += f" 已补上 {added} 个边界用例。"
            note = str(data.get("note") or "")
            extra = str(graded.get("cases_note") or "")
            if extra:
                note = extra + ("\n\n" + note if note else "")
            self._answer(head + "\n\n" + note + ("\n\n" + output if output else ""))
            self._mark_local_status(path, "passed" if graded.get("ok") else "submitted")

        self._run(_call, _ok, "正在批改…")

    def _on_hint(self) -> None:
        self._coach("hint", "")

    def _on_review(self) -> None:
        self._coach("review", "")

    def _on_variant(self) -> None:
        path = str(self._problem.get("path") or "")
        if not path:
            self._say("先打开一道题。")
            return
        module = str(self._problem.get("module") or self._module)

        def _ok(res: object) -> None:
            data = res if isinstance(res, dict) else {}
            title = str(data.get("title") or "变式")
            new_path = str(data.get("path") or "")
            self._notice = f"已加进当前模块：{title}"
            if new_path:
                self._pending_open = new_path
                self._load_module_problems(module, force=True)
            self.focusChanged.emit()

        self._run(lambda: self._client.practice_variant(path), _ok, "正在把变式写进当前模块…")

    def _on_ask(self) -> None:
        text = self._ask.text().strip()
        if not text:
            self._say("先写一句想问的。")
            return
        self._ask.clear()
        self._coach("ask", text)

    def _coach(self, mode: str, question: str) -> None:
        path = str(self._problem.get("path") or "")
        if not path:
            self._say("先打开一道题。")
            return
        code = self._code.toPlainText()
        snap = _cursor_snap(self._code)

        def _call() -> Dict[str, Any]:
            return self._client.practice_coach(path, mode=mode, question=question, code=code, cursor=snap)

        self._run(_call, lambda res: self._answer(str((res or {}).get("answer") or "模型没有返回内容。")), "正在回复…")

    def _say(self, text: str) -> None:
        self._reply.setPlainText(text)

    def _answer(self, text: str) -> None:
        body = str(text or "").strip()
        if not body:
            return
        self._turns.append(body)
        self._turn_at = len(self._turns) - 1
        self._show_turn()

    def _show_turn(self) -> None:
        if not self._turns:
            self._reply.clear()
            self._hist.setText("还没有对话")
            return
        self._turn_at = max(0, min(self._turn_at, len(self._turns) - 1))
        self._reply.setPlainText(self._turns[self._turn_at])
        self._hist.setText(f"{self._turn_at + 1} / {len(self._turns)}")

    def _hist_prev(self) -> None:
        if self._turn_at > 0:
            self._turn_at -= 1
            self._show_turn()

    def _hist_next(self) -> None:
        if 0 <= self._turn_at < len(self._turns) - 1:
            self._turn_at += 1
            self._show_turn()

    def _run(self, fn, ok, hint: str) -> None:
        self._set_busy(True, hint)
        worker = ApiWorker(fn)
        worker.finished.connect(lambda res, done=ok: self._finish(done, res))
        worker.error.connect(self._fail)
        run_worker(self._workers, worker)

    def _finish(self, ok, res: object) -> None:
        self._set_busy(False, "")
        ok(res)

    def _fail(self, message: str) -> None:
        self._set_busy(False, "")
        if "正在打开" in self._meta.text():
            self._meta.setText("这道题没有打开")
        self._answer(message)

    def _mark_local_status(self, path: str, status: str) -> None:
        self._problem["status"] = status
        for bucket in (self._problems, self._cached.get(self._module) or []):
            for item in bucket:
                if _same_path(str(item.get("path") or ""), path):
                    item["status"] = status
        self._fill_problems()

    def _set_busy(self, busy: bool, hint: str) -> None:
        self._busy = busy
        for btn in self._action_buttons:
            btn.setEnabled(not busy)
        ask = getattr(self, "_ask", None)
        if ask is not None:
            ask.setReadOnly(busy)
        reply = getattr(self, "_reply", None)
        if hint and reply is not None:
            reply.setPlainText(hint)

    def _clear(self, lay: QVBoxLayout) -> None:
        while lay.count():
            item = lay.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()


def _same_path(left: str, right: str) -> bool:
    return str(left or "").replace("\\", "/").lstrip("/") == str(right or "").replace("\\", "/").lstrip("/")


def _cursor_snap(edit: QPlainTextEdit) -> Dict[str, Any]:
    cursor = edit.textCursor()
    block = cursor.block()
    prev = []
    node = block.previous()
    for _ in range(6):
        if not node.isValid():
            break
        prev.append(node.text())
        node = node.previous()
    prev.reverse()
    return {"before": "\n".join(prev), "line": block.text(), "column": cursor.positionInBlock()}
