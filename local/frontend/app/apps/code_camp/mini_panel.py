"""小窗里的代码训练营：先选题，再进入题目。菜单和题目不同时占用这块窄区域。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.budget.workers import run_worker
from app.apps.code_camp import theme as cc_theme
from app.apps.code_camp.api_client import CodeCampApiClient
from app.apps.code_camp.code_edit import CodeEdit
from app.apps.code_camp.practice_panel import PracticePanel
from app.apps.code_camp.workers import ApiWorker
from app.apps.code_camp.workspace_store import CodeCampWorkspaceStore
from app.common.storage import JsonStorage
from app.common.typography import FONT_BODY

_BTN_H = int(FONT_BODY * 1.6) + 12


class CodeCampMiniPanel(QWidget):
    """算法、场景、语言训练都是整页切换，不把目录和题目并排。"""

    def __init__(self, storage: Optional[JsonStorage] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("codeCampRoot")
        self.setStyleSheet(cc_theme.root_qss())
        local_store = None
        if storage is not None:
            local_store = CodeCampWorkspaceStore(storage.code_camp_workspace_path)
        self._client = CodeCampApiClient(local_store=local_store)
        self._workers: list = []
        self._languages: List[Dict[str, Any]] = []
        self._chapters: List[Dict[str, Any]] = []
        self._lang = ""
        self._build()

    def ensure_loaded(self) -> None:
        self._practice.ensure_loaded()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._status = QLabel("")
        self._status.setWordWrap(True)
        self._status.setStyleSheet(cc_theme.muted_css())
        self._status.setContentsMargins(12, 8, 12, 0)
        self._status.hide()
        self._pages = QStackedWidget()
        self._pages.addWidget(self._directions_page())
        self._practice = PracticePanel(self._client, compact=True)
        self._pages.addWidget(self._practice_page())
        self._pages.addWidget(self._language_page())
        self._pages.addWidget(self._chapter_page())
        self._pages.addWidget(self._doc_page())
        root.addWidget(self._status, 0)
        root.addWidget(self._pages, 1)

    def _directions_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        hint = QLabel("先选题，再进入题目。")
        hint.setWordWrap(True)
        hint.setStyleSheet(cc_theme.muted_css())
        lay.addWidget(hint)
        lay.addWidget(self._choice("算法", lambda: self._open_practice("algorithm")))
        lay.addWidget(self._choice("场景", lambda: self._open_practice("scenario")))
        lay.addWidget(self._choice("语言训练", self._open_languages))
        lay.addStretch(1)
        return page

    def _practice_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self._choice("返回", self._show_directions, expand=False))
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(self._practice, 1)
        return page

    def _language_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self._choice("返回", self._show_directions, expand=False))
        title = QLabel("选择语言")
        title.setStyleSheet(cc_theme.doc_title_css())
        row.addWidget(title, 1)
        self._lang_lay = QVBoxLayout()
        self._lang_lay.setSpacing(4)
        lay.addLayout(row)
        lay.addWidget(self._scroll(self._lang_lay), 1)
        return page

    def _chapter_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self._choice("返回语言", self._open_languages, expand=False))
        self._chapter_title = QLabel("选择篇章")
        self._chapter_title.setWordWrap(True)
        self._chapter_title.setStyleSheet(cc_theme.doc_title_css())
        row.addWidget(self._chapter_title, 1)
        self._chapter_lay = QVBoxLayout()
        self._chapter_lay.setSpacing(4)
        lay.addLayout(row)
        lay.addWidget(self._scroll(self._chapter_lay), 1)
        return page

    def _doc_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self._choice("返回篇章", self._back_to_chapters, expand=False))
        self._doc_title = QLabel("篇章")
        self._doc_title.setWordWrap(True)
        self._doc_title.setStyleSheet(cc_theme.doc_title_css())
        row.addWidget(self._doc_title, 1)
        self._doc_lay = QVBoxLayout()
        self._doc_lay.setSpacing(12)
        lay.addLayout(row)
        lay.addWidget(self._scroll(self._doc_lay), 1)
        return page

    def _show_directions(self) -> None:
        self._set_status("")
        self._pages.setCurrentIndex(0)

    def _open_practice(self, pillar: str) -> None:
        self._set_status("")
        self._practice.set_pillar(pillar)
        self._pages.setCurrentIndex(1)

    def _open_languages(self) -> None:
        self._pages.setCurrentIndex(2)
        self._set_status("读取语言…")
        self._run(self._client.list_languages, self._on_languages)

    def _on_languages(self, langs: object) -> None:
        self._set_status("")
        self._languages = [dict(x) for x in langs if isinstance(x, dict)] if isinstance(langs, list) else []
        self._clear(self._lang_lay)
        if not self._languages:
            self._lang_lay.addWidget(self._muted("还没有语言。"))
            return
        for lang in self._languages:
            lang_id = str(lang.get("id") or "")
            title = str(lang.get("title") or lang_id)
            self._lang_lay.addWidget(self._choice(title, lambda lid=lang_id, name=title: self._open_chapters(lid, name)))
        self._lang_lay.addStretch(1)

    def _open_chapters(self, lang_id: str, title: str) -> None:
        self._lang = lang_id
        self._chapter_title.setText(title or "选择篇章")
        self._pages.setCurrentIndex(3)
        self._set_status("读取篇章…")
        self._run(lambda lid=lang_id: self._client.knowledge_tree(lid), self._on_chapters)

    def _on_chapters(self, blocks: object) -> None:
        self._set_status("")
        self._chapters = [dict(x) for x in blocks if isinstance(x, dict)] if isinstance(blocks, list) else []
        self._clear(self._chapter_lay)
        if not self._chapters:
            self._chapter_lay.addWidget(self._muted("这一门还没有篇章。"))
            return
        for chapter in self._chapters:
            block_id = str(chapter.get("block_id") or "")
            title = str(chapter.get("title") or block_id)
            self._chapter_lay.addWidget(self._choice(title, lambda bid=block_id: self._open_doc(bid)))
        self._chapter_lay.addStretch(1)

    def _back_to_chapters(self) -> None:
        self._set_status("")
        self._pages.setCurrentIndex(3)

    def _open_doc(self, block_id: str) -> None:
        self._pages.setCurrentIndex(4)
        self._set_status("读取篇章…")
        self._run(lambda bid=block_id: self._client.get_doc(bid), self._on_doc)

    def _on_doc(self, doc: object) -> None:
        self._set_status("")
        data = dict(doc) if isinstance(doc, dict) else {}
        l1 = data.get("l1") if isinstance(data.get("l1"), dict) else {}
        self._doc_title.setText(str(l1.get("title") or "篇章"))
        self._clear(self._doc_lay)
        lang = str(data.get("language") or self._lang)
        blocks = data.get("l2_blocks")
        if isinstance(blocks, list):
            for l2 in blocks:
                if isinstance(l2, dict):
                    self._doc_lay.addWidget(self._l2_section(l2, lang))
        if self._doc_lay.count() == 0:
            self._doc_lay.addWidget(self._muted("这篇还没有内容。"))
        self._doc_lay.addStretch(1)

    def _l2_section(self, l2: Dict[str, Any], lang: str) -> QWidget:
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        title = QLabel(str(l2.get("title") or "知识块"))
        title.setWordWrap(True)
        title.setStyleSheet(cc_theme.l2_title_css())
        lay.addWidget(title)
        blocks = l2.get("content_blocks")
        if not isinstance(blocks, list):
            return host
        for block in blocks:
            if not isinstance(block, dict):
                continue
            kind = str(block.get("type") or "")
            content = str(block.get("content") or "")
            if kind == "code":
                edit = CodeEdit(content)
                edit.setReadOnly(True)
                edit.set_fit_bounds(72, 280)
                edit.setStyleSheet(cc_theme.code_edit_qss())
                code_lang = str(block.get("language") or lang)
                if code_lang:
                    cap = QLabel(code_lang)
                    cap.setStyleSheet(cc_theme.muted_css())
                    lay.addWidget(cap)
                lay.addWidget(edit)
            elif content.strip():
                text = QLabel(content)
                text.setWordWrap(True)
                text.setTextInteractionFlags(Qt.TextSelectableByMouse)
                text.setAlignment(Qt.AlignLeft | Qt.AlignTop)
                text.setStyleSheet(cc_theme.body_css())
                lay.addWidget(text)
        return host

    def _choice(self, text: str, slot, *, expand: bool = True) -> QPushButton:
        btn = QPushButton(text)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setMinimumHeight(_BTN_H)
        if expand:
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        btn.setStyleSheet(cc_theme.nav_btn_qss(False, full_width=expand))
        btn.clicked.connect(lambda _=False: slot())
        return btn

    def _muted(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(cc_theme.muted_css())
        return lbl

    def _scroll(self, layout: QVBoxLayout) -> QScrollArea:
        host = QWidget()
        host.setLayout(layout)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(host)
        return scroll

    def _clear(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _set_status(self, text: str) -> None:
        self._status.setText(text)
        self._status.setVisible(bool(text))

    def _run(self, fn, ok) -> None:
        worker = ApiWorker(fn)
        worker.finished.connect(ok)
        worker.error.connect(self._on_error)
        run_worker(self._workers, worker)

    def _on_error(self, message: str) -> None:
        self._set_status(message or "读取失败")
