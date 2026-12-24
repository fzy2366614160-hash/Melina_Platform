"""写作工作室（legacy）。

新功能请进入 ``WritingApp``（``writing_app.py``）及其 ``NodeEditor`` + ``BlockFlowEditor``。
本模块 ``WritingEditor`` 仅保留供旧引用兼容，不再扩展。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning.widgets.cards import (
    CardBlock,
    KnowledgeCardWidget,
    SentenceCardWidget,
    WordCardWidget,
)

from app.apps.english_learning.widgets.writing_styles import (  # noqa: E402
    BTN_GHOST_COMPACT as _BTN_GHOST,
    BTN_PRIMARY_COMPACT as _BTN,
    CSS_BORDERLESS_COMPACT as _BORDERLESS,
    CSS_FIELD as _FIELD,
)


class _WordsBlockWidget(QWidget):
    """单词 Tab：按词性列表 + 搜索收藏。"""

    def __init__(self, block: Dict[str, Any], workspace: Dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self._block = block
        self._ws = workspace
        self._lookup: Optional[Dict[str, Any]] = None
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)

        search_row = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setPlaceholderText("搜索单词（有道）…")
        self._search.setStyleSheet(_FIELD)
        self._search.returnPressed.connect(self._do_search)
        btn_s = QPushButton("搜索")
        btn_s.setStyleSheet(_BTN)
        btn_s.clicked.connect(self._do_search)
        search_row.addWidget(self._search, 1)
        search_row.addWidget(btn_s)
        root.addLayout(search_row)

        self._result = QLabel("")
        self._result.setWordWrap(True)
        self._result.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        root.addWidget(self._result)

        fav_row = QHBoxLayout()
        self._pos_pick = QComboBox()
        self._pos_pick.addItems(["名词", "动词", "形容词", "其他"])
        self._pos_pick.setStyleSheet(_FIELD)
        self._btn_fav_doc = QPushButton("收藏到本文档")
        self._btn_fav_doc.setStyleSheet(_BTN)
        self._btn_fav_doc.setEnabled(False)
        self._btn_fav_doc.clicked.connect(self._favorite_doc)
        self._btn_fav_bank = QPushButton("加入单词表")
        self._btn_fav_bank.setStyleSheet(_BTN_GHOST)
        self._btn_fav_bank.setEnabled(False)
        self._btn_fav_bank.clicked.connect(self._favorite_bank)
        fav_row.addWidget(QLabel("词性"))
        fav_row.addWidget(self._pos_pick)
        fav_row.addWidget(self._btn_fav_doc)
        fav_row.addWidget(self._btn_fav_bank)
        fav_row.addStretch(1)
        root.addLayout(fav_row)

        self._tabs = QTabWidget()
        self._lists: Dict[str, QListWidget] = {}
        for pos in ("名词", "动词", "形容词", "其他"):
            lw = QListWidget()
            lw.setStyleSheet(
                "QListWidget { background:#0f172a; color:#e2e8f0; border:1px solid #334155; }"
            )
            lw.itemDoubleClicked.connect(self._open_detail)
            self._lists[pos] = lw
            self._tabs.addTab(lw, pos)
        root.addWidget(self._tabs, 1)
        self._detail = QTextEdit()
        self._detail.setReadOnly(True)
        self._detail.setStyleSheet(_FIELD)
        self._detail.setMaximumHeight(100)
        root.addWidget(self._detail)
        self._reload_lists()

    def _reload_lists(self) -> None:
        groups = self._block.setdefault("pos_groups", {"名词": [], "动词": [], "形容词": [], "其他": []})
        for pos, lw in self._lists.items():
            lw.clear()
            for it in groups.get(pos) or []:
                if not isinstance(it, dict):
                    continue
                lemma = str(it.get("lemma", "") or "")
                defin = str(it.get("definition", "") or "")
                row = QListWidgetItem(f"{lemma}  —  {defin}" if defin else lemma)
                row.setData(Qt.UserRole, it)
                lw.addItem(row)

    def _do_search(self) -> None:
        lemma = self._search.text().strip()
        if not lemma:
            return
        hit = elm.find_word_by_lemma(self._ws.get("words") or [], lemma)
        if hit:
            self._lookup = {
                "lemma": hit.get("lemma"),
                "definition": self._first_def(hit),
                "word_id": hit.get("id"),
                "phonetic_uk": hit.get("phonetic_uk", ""),
                "phonetic_us": hit.get("phonetic_us", ""),
            }
            self._result.setText(
                f"本地：{self._lookup['lemma']} [{hit.get('phonetic_uk') or hit.get('phonetic_us') or '—'}] "
                f"{self._lookup['definition']}"
            )
            self._btn_fav_doc.setEnabled(True)
            self._btn_fav_bank.setEnabled(False)
            return
        try:
            from app.apps.english_learning.vocab_crawler import CrawlerClient, apply_crawler_data

            data = CrawlerClient().crawl_word(lemma)
            if not data or data.get("error"):
                self._result.setText(str((data or {}).get("error", "") or "未找到"))
                self._lookup = None
                self._btn_fav_doc.setEnabled(False)
                self._btn_fav_bank.setEnabled(False)
                return
            nw = elm.default_word_shell(lemma)
            apply_crawler_data(nw, data, replace_lists=True)
            self._lookup = {
                "lemma": nw.get("lemma"),
                "definition": self._first_def(nw),
                "word_id": "",
                "phonetic_uk": nw.get("phonetic_uk", ""),
                "phonetic_us": nw.get("phonetic_us", ""),
                "_shell": nw,
            }
            self._result.setText(
                f"有道：{self._lookup['lemma']} "
                f"[{nw.get('phonetic_uk') or nw.get('phonetic_us') or '—'}] {self._lookup['definition']}"
            )
            self._btn_fav_doc.setEnabled(True)
            self._btn_fav_bank.setEnabled(True)
        except Exception as e:  # noqa: BLE001
            self._result.setText(f"搜索失败：{e}")

    @staticmethod
    def _first_def(w: Dict[str, Any]) -> str:
        for m in w.get("meanings") or []:
            if isinstance(m, dict) and str(m.get("definition", "") or "").strip():
                return str(m.get("definition", "")).strip()
        return ""

    def _favorite_doc(self) -> None:
        if not self._lookup:
            return
        pos = self._pos_pick.currentText()
        groups = self._block.setdefault("pos_groups", {"名词": [], "动词": [], "形容词": [], "其他": []})
        groups.setdefault(pos, []).append(
            {
                "lemma": self._lookup.get("lemma"),
                "definition": self._lookup.get("definition"),
                "word_id": self._lookup.get("word_id") or "",
            }
        )
        self._reload_lists()
        self._result.setText(f"已加入本文「{pos}」")

    def _favorite_bank(self) -> None:
        if not self._lookup:
            return
        shell = self._lookup.get("_shell")
        lemma = str(self._lookup.get("lemma") or "")
        if shell and isinstance(shell, dict):
            if not elm.find_word_by_lemma(self._ws.get("words") or [], lemma):
                shell["favorited"] = True
                self._ws.setdefault("words", []).append(shell)
                self._lookup["word_id"] = shell.get("id")
                self._result.setText("已加入单词表（同时仍可点「收藏到本文档」）")
            else:
                self._result.setText("单词表已有该词")
        self._btn_fav_bank.setEnabled(False)

    def _open_detail(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.UserRole)
        if not isinstance(data, dict):
            return
        self._detail.setPlainText(
            f"{data.get('lemma', '')}\n{data.get('definition', '')}\nword_id={data.get('word_id', '')}"
        )


class _SentencesBlockWidget(QWidget):
    def __init__(self, block: Dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self._block = block
        root = QVBoxLayout(self)
        self._list = QListWidget()
        self._list.setStyleSheet("QListWidget { background:#0f172a; color:#e2e8f0; border:1px solid #334155; }")
        root.addWidget(self._list, 1)
        self._en = QTextEdit()
        self._en.setPlaceholderText("英文句子")
        self._en.setStyleSheet(_BORDERLESS)
        self._en.setMaximumHeight(80)
        self._zh = QTextEdit()
        self._zh.setPlaceholderText("中文")
        self._zh.setStyleSheet(_BORDERLESS)
        self._zh.setMaximumHeight(60)
        root.addWidget(self._en)
        root.addWidget(self._zh)
        row = QHBoxLayout()
        btn = QPushButton("添加句子")
        btn.setStyleSheet(_BTN)
        btn.clicked.connect(self._add)
        row.addStretch(1)
        row.addWidget(btn)
        root.addLayout(row)
        self._reload()

    def _reload(self) -> None:
        self._list.clear()
        for it in self._block.get("items") or []:
            if isinstance(it, dict):
                self._list.addItem(str(it.get("en", ""))[:100] or "（空）")

    def _add(self) -> None:
        en = self._en.toPlainText().strip()
        if not en:
            return
        self._block.setdefault("items", []).append(
            {"id": elm.new_id("si"), "en": en, "zh": self._zh.toPlainText().strip(), "note": ""}
        )
        self._en.clear()
        self._zh.clear()
        self._reload()


class _DraftBlockWidget(QWidget):
    def __init__(self, block: Dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self._block = block
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)

        tip = QLabel("文稿：题目 / 解析 / 思路 / 写作实例（提交后保留初稿）")
        tip.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        root.addWidget(tip)

        self._title = QTextEdit()
        self._title.setPlaceholderText("题目")
        self._title.setStyleSheet(_BORDERLESS)
        self._title.setMaximumHeight(60)
        self._title.setPlainText(str(block.get("title", "") or ""))
        root.addWidget(QLabel("题目"))
        root.addWidget(self._title)

        self._analysis = QTextEdit()
        self._analysis.setPlaceholderText("题目解析…")
        self._analysis.setStyleSheet(_BORDERLESS)
        self._analysis.setPlainText(str(block.get("analysis", "") or ""))
        root.addWidget(QLabel("题目解析"))
        root.addWidget(self._analysis, 1)

        self._outline = QTextEdit()
        self._outline.setPlaceholderText("写作思路…")
        self._outline.setStyleSheet(_BORDERLESS)
        self._outline.setPlainText(str(block.get("outline", "") or ""))
        root.addWidget(QLabel("思路"))
        root.addWidget(self._outline, 1)

        self._essay = QTextEdit()
        self._essay.setPlaceholderText("写作实例…")
        self._essay.setStyleSheet(_BORDERLESS)
        root.addWidget(QLabel("写作实例"))
        root.addWidget(self._essay, 2)

        row = QHBoxLayout()
        self._btn_submit = QPushButton("提交（保留初稿）")
        self._btn_submit.setStyleSheet(_BTN)
        self._btn_submit.clicked.connect(self._submit)
        self._btn_ai = QPushButton("AI 批改（雅思严苛）")
        self._btn_ai.setStyleSheet(_BTN_GHOST)
        self._btn_ai.clicked.connect(self._ai_grade)
        self._versions = QComboBox()
        self._versions.setStyleSheet(_FIELD)
        self._versions.currentIndexChanged.connect(self._load_version)
        row.addWidget(self._versions, 1)
        row.addWidget(self._btn_submit)
        row.addWidget(self._btn_ai)
        root.addLayout(row)

        self._feedback = QLabel("")
        self._feedback.setWordWrap(True)
        self._feedback.setStyleSheet("color:#94a3b8;")
        root.addWidget(self._feedback)
        self._refresh_versions()

    def flush(self) -> None:
        self._block["title"] = self._title.toPlainText().strip()
        self._block["analysis"] = self._analysis.toPlainText().strip()
        self._block["outline"] = self._outline.toPlainText().strip()

    def _refresh_versions(self) -> None:
        self._versions.blockSignals(True)
        self._versions.clear()
        essays = self._block.get("essays") or []
        for i, e in enumerate(essays):
            if isinstance(e, dict):
                label = str(e.get("submitted_at", "") or f"v{i+1}")
                if e.get("original") is not None:
                    label += "（有初稿）"
                self._versions.addItem(label, e.get("id"))
        self._versions.blockSignals(False)
        if essays:
            last = essays[-1]
            if isinstance(last, dict):
                self._essay.setPlainText(str(last.get("content", "") or ""))

    def _load_version(self, idx: int) -> None:
        essays = self._block.get("essays") or []
        if 0 <= idx < len(essays) and isinstance(essays[idx], dict):
            self._essay.setPlainText(str(essays[idx].get("content", "") or ""))
            fb = essays[idx].get("ai_feedback") or ""
            sc = essays[idx].get("score")
            self._feedback.setText(f"分数 {sc}/9｜{fb}" if sc is not None else str(fb))

    def _submit(self) -> None:
        self.flush()
        content = self._essay.toPlainText().strip()
        if not content:
            QMessageBox.warning(self, "文稿", "写作实例不能为空。")
            return
        essays = self._block.setdefault("essays", [])
        essays.append(
            {
                "id": elm.new_id("es"),
                "content": content,
                "original": content,  # 永远保留初次提交
                "submitted_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
                "ai_feedback": "",
                "score": None,
            }
        )
        self._refresh_versions()
        self._feedback.setText("已提交；之后可继续改，初稿仍保留。")

    def _ai_grade(self) -> None:
        content = self._essay.toPlainText().strip()
        if not content:
            return
        self.flush()
        from app.apps.english_learning.ai_analyzer import format_grade_plain, safe_grade_essay
        from PySide2.QtWidgets import QMessageBox

        topic = str(self._block.get("title", "") or "IELTS Writing")
        result = safe_grade_essay(content, topic)
        text = format_grade_plain(result)
        self._feedback.setText(text)
        if result.get("error"):
            QMessageBox.warning(self, "AI 批改", text)
            return
        essays = self._block.get("essays") or []
        if essays and isinstance(essays[-1], dict):
            essays[-1]["content"] = content
            essays[-1]["ai_feedback"] = text
            essays[-1]["score"] = result.get("band")
            essays[-1]["grade"] = result


class WritingEditor(QWidget):
    """写作主编辑器（主题 + 无框正文 + 插入块）。"""

    navigate_to_word = Signal(str)
    navigate_to_sentence = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._item: Optional[Dict[str, Any]] = None
        self._ws: Dict[str, Any] = {}
        self._on_save: Optional[Callable[[Dict[str, Any]], None]] = None
        self._block_widgets: List[QWidget] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        head = QHBoxLayout()
        self._title_edit = QLineEdit()
        self._title_edit.setPlaceholderText("文档标题")
        self._title_edit.setStyleSheet(_FIELD)
        self._theme = QComboBox()
        self._theme.addItems(list(elm.WRITING_THEMES))
        self._theme.setStyleSheet(_FIELD)
        head.addWidget(QLabel("主题"))
        head.addWidget(self._theme)
        head.addWidget(self._title_edit, 1)
        root.addLayout(head)

        tools = QHBoxLayout()
        for lab, typ in (("插入单词Tab", "words"), ("插入句子Tab", "sentences"), ("插入文稿", "draft")):
            btn = QPushButton(lab)
            btn.setStyleSheet(_BTN_GHOST)
            btn.clicked.connect(lambda _=False, t=typ: self._insert_block(t))
            tools.addWidget(btn)
        for lab, typ in (
            ("插入单词卡", "word_card"),
            ("插入句子卡", "sentence_card"),
            ("插入知识卡", "knowledge_card"),
        ):
            btn = QPushButton(lab)
            btn.setStyleSheet(_BTN_GHOST)
            btn.clicked.connect(lambda _=False, t=typ: self._insert_block(t))
            tools.addWidget(btn)
        tools.addStretch(1)
        self._btn_save = QPushButton("保存")
        self._btn_save.setStyleSheet(_BTN)
        self._btn_save.clicked.connect(self._save)
        tools.addWidget(self._btn_save)
        root.addLayout(tools)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        self._body_host = QWidget()
        self._body_lay = QVBoxLayout(self._body_host)
        self._body_lay.setContentsMargins(0, 0, 0, 0)
        self._body_lay.setSpacing(12)

        self._body = QTextEdit()
        self._body.setPlaceholderText("在此自由书写（无边框文本区）…")
        self._body.setStyleSheet(_BORDERLESS)
        self._body.setMinimumHeight(220)
        self._body_lay.addWidget(self._body)

        self._blocks_host = QVBoxLayout()
        self._body_lay.addLayout(self._blocks_host)
        self._body_lay.addStretch(1)
        scroll.setWidget(self._body_host)
        root.addWidget(scroll, 1)

        self._hint = QLabel("从左侧选择写作文档，或点击添加。")
        self._hint.setStyleSheet("color:#64748b;")
        root.addWidget(self._hint)
        self._set_enabled(False)

    def set_workspace(self, ws: Dict[str, Any]) -> None:
        self._ws = ws

    def set_save_handler(self, handler: Callable[[Dict[str, Any]], None]) -> None:
        self._on_save = handler

    def _set_enabled(self, on: bool) -> None:
        for w in (self._title_edit, self._theme, self._body, self._btn_save):
            w.setEnabled(on)

    def clear_editor(self) -> None:
        self._item = None
        self._title_edit.clear()
        self._body.clear()
        self._clear_blocks_ui()
        self._hint.show()
        self._set_enabled(False)

    def _clear_blocks_ui(self) -> None:
        while self._blocks_host.count():
            it = self._blocks_host.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        self._block_widgets = []

    def load_item(self, item: Dict[str, Any]) -> None:
        elm.migrate_writing_excerpt(item)
        self._item = item
        self._hint.hide()
        self._set_enabled(True)
        self._title_edit.setText(str(item.get("title", "") or ""))
        theme = str(item.get("theme", "") or "其他")
        idx = self._theme.findText(theme)
        self._theme.setCurrentIndex(idx if idx >= 0 else self._theme.findText("其他"))
        self._body.setPlainText(str(item.get("body", "") or item.get("en", "") or ""))
        self._rebuild_blocks()

    def _rebuild_blocks(self) -> None:
        self._clear_blocks_ui()
        if not self._item:
            return
        blocks = sorted(
            [b for b in (self._item.get("blocks") or []) if isinstance(b, dict)],
            key=lambda x: int(x.get("order", 0) or 0),
        )
        for b in blocks:
            wrap = self._make_block_frame(b)
            self._blocks_host.addWidget(wrap)
            self._block_widgets.append(wrap)

    def _make_block_frame(self, block: Dict[str, Any]) -> QFrame:
        fr = QFrame()
        fr.setStyleSheet(
            "QFrame#_WB { background:#111827; border:1px solid #334155; border-radius:8px; }"
        )
        fr.setObjectName("_WB")
        lay = QVBoxLayout(fr)
        lay.setContentsMargins(8, 8, 8, 8)
        head = QHBoxLayout()
        t = str(block.get("type", "") or "")
        label = {
            "words": "单词表", "sentences": "句子表", "draft": "文稿",
            "word_card": "单词卡", "sentence_card": "句子卡",
            "knowledge_card": "知识卡", "card_block": "卡片容器",
        }.get(t, t)
        lab = QLabel(label)
        lab.setAlignment(Qt.AlignCenter)
        lab.setStyleSheet(label_css(FONT_BODY, "#93c5fd", weight=800))
        head.addStretch(1)
        head.addWidget(lab)
        head.addStretch(1)
        lay.addLayout(head)

        if t == "words":
            w = _WordsBlockWidget(block, self._ws, fr)
        elif t == "sentences":
            w = _SentencesBlockWidget(block, fr)
        elif t == "draft":
            w = _DraftBlockWidget(block, fr)
        elif t == "word_card":
            w = WordCardWidget(block, self._ws, self._on_save, fr)
            w.navigate_to_word.connect(self.navigate_to_word.emit)
        elif t == "sentence_card":
            w = SentenceCardWidget(block, self._ws, self._on_save, fr)
            w.navigate_to_sentence.connect(self.navigate_to_sentence.emit)
        elif t == "knowledge_card":
            w = KnowledgeCardWidget(block, self._on_save, fr)
        elif t == "card_block":
            w = CardBlock(block, self._ws, self._on_save, fr)
            w.add_card_requested.connect(lambda tp: w.add_card(tp))
            w.navigate_to_word.connect(self.navigate_to_word.emit)
            w.navigate_to_sentence.connect(self.navigate_to_sentence.emit)
        else:
            w = _DraftBlockWidget(block, fr)
        lay.addWidget(w)
        fr._inner = w  # type: ignore[attr-defined]

        # 删除入口：卡片类用卡片内部右上角的删除按钮；非卡片类（单词/句子/文稿表）保留外层「移除」
        bid = str(block.get("id", ""))
        if hasattr(w, "delete_requested"):
            w.delete_requested.connect(lambda _=False, i=bid: self._remove_block(i))
        else:
            btn_rm = QPushButton("移除")
            btn_rm.setStyleSheet(_BTN_GHOST)
            btn_rm.clicked.connect(lambda _=False, i=bid: self._remove_block(i))
            head.addWidget(btn_rm)
        return fr

    def _insert_block(self, typ: str) -> None:
        if not self._item:
            return
        if typ == "word_card":
            block = elm.default_word_card()
            block["type"] = "word_card"
        elif typ == "sentence_card":
            block = elm.default_sentence_card()
            block["type"] = "sentence_card"
        elif typ == "knowledge_card":
            block = elm.default_knowledge_card()
            block["type"] = "knowledge_card"
        elif typ == "card_block":
            block = elm.default_card_block()
        else:
            block = elm.default_writing_block(typ)
        block["order"] = len(self._item.get("blocks") or [])
        self._item.setdefault("blocks", []).append(block)
        self._rebuild_blocks()

    def _remove_block(self, block_id: str) -> None:
        if not self._item:
            return
        blocks = [b for b in (self._item.get("blocks") or []) if isinstance(b, dict) and str(b.get("id")) != block_id]
        self._item["blocks"] = blocks
        self._rebuild_blocks()

    def _flush_blocks(self) -> None:
        for fr in self._block_widgets:
            inner = getattr(fr, "_inner", None)
            if hasattr(inner, "flush"):
                inner.flush()

    def _save(self) -> None:
        if not self._item:
            return
        self._flush_blocks()
        title = self._title_edit.text().strip() or "未命名写作"
        body = self._body.toPlainText()
        self._item["title"] = title
        self._item["theme"] = self._theme.currentText()
        self._item["body"] = body
        self._item["en"] = body  # 兼容旧预览
        if self._on_save:
            self._on_save(self._item)
