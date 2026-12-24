# -*- coding: utf-8 -*-
"""
短语面板：
- PhraseLeftPanel：短语 tab 左侧两栏（依赖词栏 | 当前依赖词下的短语栏）
- PhraseDetailPanel：右侧短语详情（左详情 + 右例句，例句异步加载，加入精选免弹窗）

布局（短语详情）：左右结构
- 左 50%：短语名/星号/按钮 + 释义/近义/易混/批注/精选例句（可滚动）
- 白线
- 右 50%：网页例句（可滚动，提供「显示释义/关闭释义」开关；无缓存时显示旋转加载）
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSplitter,
    QTextEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning import theme as el_theme
from app.apps.english_learning.widgets.spinner import Spinner
from app.common.tts import TTSSpeakerButton, TTSExampleGroup


def _card_css() -> str:
    return (
        "QFrame { background:#1e293b; border:none; border-radius:10px; }"
        "QFrame:hover { background:#253548; }"
    )


def _list_css(extra: str = "") -> str:
    return (
        "QListWidget { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
        f"border-radius:8px; font-size:" + str(FONT_BODY) + "px; padding:4px; {extra} }}"
        "QListWidget::item { padding:4px 6px; border-radius:6px; min-height:30px; }"
        "QListWidget::item:selected { background:#1e3a8a; color:#f8fafc; }"
        "QListWidget::item:hover { background:#1e293b; }"
    )


class PhraseDependencyDialog(QDialog):
    """短语保存弹窗：填写依赖词 + 释义（可编辑）。"""

    def __init__(
        self,
        phrase_text: str,
        crawled_meaning: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"保存短语 — {phrase_text}")
        self.setMinimumWidth(480)
        self.setMinimumHeight(320)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        title = QLabel(f"短语：{phrase_text}")
        title.setStyleSheet(label_css(FONT_H3, "#e2e8f0", weight=800))
        root.addWidget(title)

        dep_row = QHBoxLayout()
        dep_lab = QLabel("依赖词：")
        dep_lab.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        dep_lab.setFixedWidth(70)
        self._dep_input = QLineEdit()
        self._dep_input.setPlaceholderText("如 give（give up 依赖 give）")
        self._dep_input.setStyleSheet(el_theme.dialog_input_qss())
        dep_row.addWidget(dep_lab)
        dep_row.addWidget(self._dep_input, 1)
        root.addLayout(dep_row)

        mean_lab = QLabel("短语释义：")
        mean_lab.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        root.addWidget(mean_lab)
        self._meaning_edit = QTextEdit()
        self._meaning_edit.setPlainText(crawled_meaning)
        self._meaning_edit.setPlaceholderText("短语的中文释义…")
        self._meaning_edit.setStyleSheet(
            "QTextEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; padding:8px; font-size:" + str(FONT_BODY) + "px; }"
        )
        root.addWidget(self._meaning_edit, 1)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

    @property
    def dependency(self) -> str:
        return self._dep_input.text().strip()

    @property
    def meaning(self) -> str:
        return self._meaning_edit.toPlainText().strip()


class PhraseCard(QFrame):
    """短语卡片：横向布局，左短语右释义。"""

    clicked = Signal(str)  # phrase_id

    def __init__(self, phrase: Dict[str, Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._phrase_id = str(phrase.get("id", ""))
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(_card_css())
        self.setMinimumHeight(60)
        self.setSizePolicy(self.sizePolicy().horizontalPolicy(), self.sizePolicy().Fixed)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(12)

        text = str(phrase.get("text", ""))
        lab_text = QLabel(text)
        lab_text.setStyleSheet(
            "font-size:" + str(FONT_BODY) + "px; font-weight:700; color:#e2e8f0; background:transparent; border:none;"
        )
        lay.addWidget(lab_text, 1)

        meaning = ""
        for m in phrase.get("meanings") or []:
            if isinstance(m, dict):
                meaning = str(m.get("definition", "") or "").strip()
                if meaning:
                    break
        if not meaning:
            meaning = str(phrase.get("notes", "") or "")[:60]
        lab_mean = QLabel(meaning)
        lab_mean.setStyleSheet(
            "font-size:" + str(FONT_XS) + "px; color:#94a3b8; background:transparent; border:none;"
        )
        lab_mean.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lab_mean.setWordWrap(True)
        lay.addWidget(lab_mean, 1)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self._phrase_id)
        super().mousePressEvent(event)


class PhraseLeftPanel(QWidget):
    """短语 tab 左侧两栏：依赖词栏 | 当前依赖词下的短语栏。"""

    dependency_selected = Signal(str)
    phrase_selected = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        self._split = QSplitter(Qt.Horizontal)
        self._split.setChildrenCollapsible(False)

        self._dep_list = QListWidget()
        self._dep_list.setStyleSheet(_list_css("font-weight:700;"))
        self._dep_list.currentItemChanged.connect(self._on_dep_changed)
        self._split.addWidget(self._dep_list)

        self._phrase_list = QListWidget()
        self._phrase_list.setStyleSheet(_list_css())
        self._phrase_list.currentItemChanged.connect(self._on_phrase_changed)
        self._split.addWidget(self._phrase_list)

        self._split.setSizes([120, 170])
        root.addWidget(self._split, 1)

        self._phrases: List[Dict[str, Any]] = []
        self._dep_items: Dict[str, QListWidgetItem] = {}
        self._phrase_items: Dict[str, QListWidgetItem] = {}

    def reload(self, phrases: List[Dict[str, Any]]) -> None:
        self._phrases = phrases
        self._dep_list.blockSignals(True)
        self._dep_list.clear()
        self._phrase_list.clear()
        self._dep_items = {}
        self._phrase_items = {}
        deps = elm.phrase_dependencies(phrases)
        for dep in deps:
            it = QListWidgetItem(dep)
            it.setData(Qt.UserRole, dep)
            self._dep_list.addItem(it)
            self._dep_items[dep] = it
        self._dep_list.blockSignals(False)
        if deps:
            first = deps[0]
            self.show_phrases_for_dependency(first, elm.phrases_for_dependency(phrases, first))
            self._dep_list.blockSignals(True)
            self._dep_list.setCurrentItem(self._dep_items.get(first))
            self._dep_list.blockSignals(False)

    def show_phrases_for_dependency(self, dep: str, phrases: List[Dict[str, Any]]) -> None:
        self._phrase_list.blockSignals(True)
        self._phrase_list.clear()
        self._phrase_items = {}
        for p in phrases:
            pid = str(p.get("id", ""))
            it = QListWidgetItem(str(p.get("text", "")))
            it.setData(Qt.UserRole, pid)
            self._phrase_list.addItem(it)
            self._phrase_items[pid] = it
        self._phrase_list.blockSignals(False)

    def _on_dep_changed(self, cur: Optional[QListWidgetItem], _prev: Optional[QListWidgetItem]) -> None:
        if not cur:
            return
        dep = str(cur.data(Qt.UserRole) or "")
        if dep:
            self.dependency_selected.emit(dep)

    def _on_phrase_changed(self, cur: Optional[QListWidgetItem], _prev: Optional[QListWidgetItem]) -> None:
        if not cur:
            return
        pid = str(cur.data(Qt.UserRole) or "")
        if pid:
            self.phrase_selected.emit(pid)

    def highlight_dependency(self, dep: str) -> None:
        self._dep_list.blockSignals(True)
        it = self._dep_items.get(dep)
        if it:
            self._dep_list.setCurrentItem(it)
        self._dep_list.blockSignals(False)

    def select_by_ref_id(self, ref_id: str) -> None:
        """由每日计划摊位跳转：选中并高亮指定短语，并加载详情。"""
        if not ref_id:
            return
        for p in self._phrases:
            if isinstance(p, dict) and str(p.get("id")) == str(ref_id):
                pid = str(p.get("id"))
                self.highlight_phrase(pid)
                self.phrase_selected.emit(pid)
                return

    def highlight_phrase(self, phrase_id: str) -> None:
        # 先确保依赖词高亮
        dep = ""
        for p in self._phrases:
            if isinstance(p, dict) and str(p.get("id")) == phrase_id:
                dep = str(p.get("dependency", ""))
                break
        self._dep_list.blockSignals(True)
        if dep and dep in self._dep_items:
            self._dep_list.setCurrentItem(self._dep_items[dep])
        self._dep_list.blockSignals(False)
        self._phrase_list.blockSignals(True)
        it = self._phrase_items.get(phrase_id)
        if it:
            self._phrase_list.setCurrentItem(it)
        self._phrase_list.blockSignals(False)


class PhraseDetailPanel(QWidget):
    """右侧短语详情面板（或依赖词卡片列表）。"""

    favorite_toggled = Signal(str, bool)   # phrase_id, favorited
    edit_requested = Signal(str)
    edit_saved = Signal(dict)               # 编辑保存后回传（含最新数据）
    ai_fill_requested = Signal(str)
    ai_analyze_requested = Signal(str)
    record_requested = Signal(str)
    phrase_card_clicked = Signal(str)
    example_starred = Signal(str, dict)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(0, 0, 0, 0)
        self._root.setSpacing(0)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        self._root.addWidget(self._scroll, 1)
        self._current_phrase: Optional[Dict[str, Any]] = None
        self._phrases: List[Dict[str, Any]] = []
        self._edit_mode = False
        self._sentences_v2: List[Dict[str, Any]] = []
        self._show_zh = True
        self._zh_labels: List[QLabel] = []
        self._zh_toggle_btn: Optional[QPushButton] = None
        self._ex_list_widget: Optional[QWidget] = None

    def _rebuild_inner(self) -> QVBoxLayout:
        """彻底重建内部 widget，避免内容重叠。"""
        old = self._scroll.takeWidget()
        if old is not None:
            old.deleteLater()
        self._inner = QWidget()
        self._inner.setStyleSheet("background:transparent;")
        self._lay = QVBoxLayout(self._inner)
        self._lay.setContentsMargins(8, 8, 8, 8)
        self._lay.setSpacing(10)
        self._scroll.setWidget(self._inner)
        self._zh_labels = []
        self._zh_toggle_btn = None
        self._show_zh = True
        self._ex_list_widget = None
        return self._lay

    def show_dependency_cards(self, dep: str, phrases: List[Dict[str, Any]]) -> None:
        self._phrases = phrases
        self._current_phrase = None
        lay = self._rebuild_inner()
        title = QLabel(f"依赖词：{dep}")
        title.setStyleSheet(label_css(FONT_H3, "#e2e8f0", weight=800))
        lay.addWidget(title)
        if not phrases:
            lab = QLabel("该依赖词下暂无短语。")
            lab.setStyleSheet(label_css(FONT_BODY, "#64748b"))
            lay.addWidget(lab)
        for p in phrases:
            card = PhraseCard(p)
            card.clicked.connect(self.phrase_card_clicked.emit)
            lay.addWidget(card)
        lay.addStretch(1)

    def show_phrase_detail(
        self,
        phrase: Dict[str, Any],
        *,
        edit_mode: bool = False,
        examples: Optional[List[Dict[str, str]]] = None,
        loading: bool = False,
    ) -> None:
        self._current_phrase = phrase
        self._edit_mode = edit_mode
        lay = self._rebuild_inner()

        pid = str(phrase.get("id", ""))
        text = str(phrase.get("text", ""))

        # 顶部：短语名 + 星号 + 按钮行
        top_row = QHBoxLayout()
        top_row.setSpacing(10)
        lab = QLabel(text)
        lab.setStyleSheet(label_css(FONT_PAGE, "#e2e8f0", weight=800))
        top_row.addWidget(lab, 0)

        fav = bool(phrase.get("favorited"))
        star_btn = QPushButton("★" if fav else "☆")
        star_btn.setFixedSize(38, 38)
        star_btn.setCursor(Qt.PointingHandCursor)
        star_color = "#fbbf24" if fav else "#64748b"
        star_btn.setStyleSheet(
            f"QPushButton {{ background:transparent; color:{star_color}; border:none; "
            f"font-size:" + str(FONT_XS) + "px; }}"
            f"QPushButton:hover {{ color:#fbbf24; }}"
        )
        star_btn.setToolTip("收藏/取消收藏")
        star_btn.clicked.connect(lambda: self._toggle_favorite(phrase))
        top_row.addWidget(star_btn, 0)
        top_row.addStretch(1)

        if not edit_mode:
            btn_edit = self._mk_btn("编辑")
            btn_edit.clicked.connect(lambda: self.edit_requested.emit(pid))
            top_row.addWidget(btn_edit, 0)
            btn_ai = self._mk_ai_btn("AI解析")
            btn_ai.clicked.connect(lambda: self.ai_analyze_requested.emit(pid))
            top_row.addWidget(btn_ai, 0)
            btn_fill = self._mk_ai_btn("AI填充")
            btn_fill.clicked.connect(lambda: self.ai_fill_requested.emit(pid))
            top_row.addWidget(btn_fill, 0)
        else:
            btn_save = self._mk_primary_btn("保存")
            btn_save.clicked.connect(self._save_edit)
            top_row.addWidget(btn_save, 0)
            btn_cancel = self._mk_btn("取消编辑")
            btn_cancel.clicked.connect(lambda: self.show_phrase_detail(phrase, edit_mode=False))
            top_row.addWidget(btn_cancel, 0)
        btn_rec = self._mk_btn("录音")
        btn_rec.clicked.connect(lambda: self.record_requested.emit(pid))
        top_row.addWidget(btn_rec, 0)
        lay.addLayout(top_row)

        # 左右分割：左详情 + 右例句
        content_split = QSplitter(Qt.Horizontal)
        content_split.setChildrenCollapsible(False)

        # 左侧
        left_widget = QWidget()
        left_widget.setStyleSheet("background:transparent;")
        left_lay = QVBoxLayout(left_widget)
        left_lay.setContentsMargins(0, 0, 8, 0)
        left_lay.setSpacing(10)
        self._build_phrase_body(left_lay, phrase, edit_mode)
        left_lay.addStretch(1)
        content_split.addWidget(left_widget)

        # 白线
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setStyleSheet("QFrame { background:#334155; max-width:1px; }")
        content_split.addWidget(sep)

        # 右侧例句
        right_widget = QWidget()
        right_widget.setStyleSheet("background:transparent;")
        right_lay = QVBoxLayout(right_widget)
        right_lay.setContentsMargins(8, 0, 0, 0)
        right_lay.setSpacing(8)

        zh_row = QHBoxLayout()
        zh_row.setSpacing(8)
        self._zh_toggle_btn = self._mk_btn("关闭释义")
        self._zh_toggle_btn.clicked.connect(self._toggle_zh)
        zh_row.addWidget(self._zh_toggle_btn, 0)
        zh_row.addStretch(1)
        right_lay.addLayout(zh_row)

        # 可替换的例句容器
        self._ex_list_widget = QWidget()
        self._ex_list_widget.setStyleSheet("background:transparent;")
        self._ex_lay = QVBoxLayout(self._ex_list_widget)
        self._ex_lay.setContentsMargins(0, 0, 0, 0)
        self._ex_lay.setSpacing(8)
        right_lay.addWidget(self._ex_list_widget, 1)

        self._render_examples(pid, examples, loading)

        right_lay.addStretch(1)
        content_split.addWidget(right_widget)

        content_split.setSizes([500, 1, 500])
        content_split.handle(1).setEnabled(False)
        content_split.handle(2).setEnabled(False)
        lay.addWidget(content_split, 1)

    # ── 例句区域渲染（可被异步结果刷新） ──────────────────────────────────────

    def _render_examples(
        self,
        phrase_id: str,
        examples: Optional[List[Dict[str, str]]],
        loading: bool,
    ) -> None:
        if self._ex_list_widget is None:
            return
        self._clear_ex_list()
        if loading:
            self._render_loading(self._ex_lay)
            return
        if examples:
            en_texts = [
                str(ex.get("en", "")).strip()
                for ex in examples
                if isinstance(ex, dict) and str(ex.get("en", "")).strip()
            ]
            group = TTSExampleGroup(f"网页例句（{len(examples)} 条）")
            group.set_texts(en_texts)
            self._ex_lay.addWidget(group)
            for ex in examples:
                if isinstance(ex, dict):
                    self._add_example_card(self._ex_lay, phrase_id, ex)
        else:
            hint = QLabel("暂无网页例句")
            hint.setStyleSheet(label_css(FONT_BODY, "#64748b"))
            self._ex_lay.addWidget(hint)
        self._ex_lay.addStretch(1)

    def show_examples(self, examples: List[Dict[str, str]]) -> None:
        if self._current_phrase is None or self._ex_list_widget is None:
            return
        pid = str(self._current_phrase.get("id", ""))
        self._render_examples(pid, examples, loading=False)

    def show_examples_loading(self) -> None:
        if self._current_phrase is None or self._ex_list_widget is None:
            return
        pid = str(self._current_phrase.get("id", ""))
        self._render_examples(pid, None, loading=True)

    def _clear_ex_list(self) -> None:
        self._zh_labels = []
        if self._ex_list_widget is None:
            return
        while self._ex_lay.count():
            it = self._ex_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

    @staticmethod
    def _render_loading(lay: QVBoxLayout) -> None:
        row = QHBoxLayout()
        row.setSpacing(10)
        sp = Spinner(size=22)
        row.addWidget(sp, 0)
        lab = QLabel("正在加载例句…")
        lab.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
        row.addWidget(lab, 0)
        row.addStretch(1)
        wrap = QWidget()
        wrap.setLayout(row)
        lay.addWidget(wrap)

    def _build_phrase_body(self, lay: QVBoxLayout, phrase: Dict[str, Any], edit_mode: bool) -> None:
        if edit_mode:
            self._build_phrase_edit_form(lay, phrase)
            return

        uk = str(phrase.get("phonetic_uk", "") or "")
        us = str(phrase.get("phonetic_us", "") or "")
        if uk or us:
            ph = QLabel(f"英 {uk or '—'}    美 {us or '—'}")
            ph.setStyleSheet(label_css(FONT_EMPH, "#94a3b8"))
            lay.addWidget(ph)

        self._section_title(lay, "释义")
        meanings = phrase.get("meanings") or []
        if not meanings:
            lay.addWidget(self._tip("（暂无释义）"))
        for m in meanings:
            if not isinstance(m, dict):
                continue
            pos = str(m.get("pos", "")).strip()
            dfn = str(m.get("definition", "")).strip()
            row = QLabel(f"<b>{pos}</b> {dfn}" if pos else dfn)
            row.setTextFormat(Qt.RichText)
            row.setWordWrap(True)
            row.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
            lay.addWidget(row)

        custom = str(phrase.get("custom_content", "") or "").strip()
        if custom:
            self._section_title(lay, "自定义内容")
            body = QLabel(custom)
            body.setWordWrap(True)
            body.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
            lay.addWidget(body)

        syns = phrase.get("synonym_refs") or []
        if syns:
            self._section_title(lay, "近义词")
            syn_row = QHBoxLayout()
            syn_row.setSpacing(8)
            for ref in syns[:6]:
                if isinstance(ref, dict):
                    term = str(ref.get("term", "")).strip()
                    if term:
                        btn = QPushButton(term)
                        btn.setStyleSheet(el_theme.syn_button_qss())
                        btn.setMinimumHeight(30)
                        syn_row.addWidget(btn, 0)
            syn_row.addStretch(1)
            lay.addLayout(syn_row)

        confs = phrase.get("confusing_refs") or []
        if confs:
            self._section_title(lay, "易混淆词")
            for ref in confs[:3]:
                if isinstance(ref, dict):
                    term = str(ref.get("term", ""))
                    note = str(ref.get("note", ""))
                    row = QLabel(f"<b>{term}</b>：{note}")
                    row.setTextFormat(Qt.RichText)
                    row.setWordWrap(True)
                    row.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
                    lay.addWidget(row)

        notes_text = str(phrase.get("notes", "") or "").strip()
        if notes_text:
            self._section_title(lay, "批注")
            for line in notes_text.split("\n"):
                stripped = line.strip()
                if stripped.endswith("：") or stripped.endswith(":"):
                    header = QLabel(stripped)
                    header.setStyleSheet(label_css(FONT_EMPH, "#93C5FD", weight=700))
                    lay.addWidget(header)
                elif stripped:
                    body_line = QLabel(stripped)
                    body_line.setWordWrap(True)
                    body_line.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
                    lay.addWidget(body_line)

        starred = self._get_starred_examples(phrase)
        if starred:
            en_texts = [
                str(ex.get("en", "")).strip()
                for ex in starred
                if isinstance(ex, dict) and str(ex.get("en", "")).strip()
            ]
            group = TTSExampleGroup("精选例句")
            group.set_texts(en_texts)
            lay.addWidget(group)
            for ex in starred:
                if isinstance(ex, dict):
                    en = str(ex.get("en", ""))
                    zh = str(ex.get("zh", ""))
                    ex_w = QLabel(f"{en}<br><span style='color:#94A3B8'>{zh}</span>")
                    ex_w.setTextFormat(Qt.RichText)
                    ex_w.setWordWrap(True)
                    ex_w.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
                    lay.addWidget(ex_w)

    def _build_phrase_edit_form(self, lay: QVBoxLayout, phrase: Dict[str, Any]) -> None:
        dep_row = QHBoxLayout()
        dep_lab = QLabel("依赖词：")
        dep_lab.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        self._edit_dep = QLineEdit(str(phrase.get("dependency", "")))
        self._edit_dep.setStyleSheet(el_theme.dialog_input_qss())
        dep_row.addWidget(dep_lab)
        dep_row.addWidget(self._edit_dep, 1)
        lay.addLayout(dep_row)

        self._section_title(lay, "释义")
        self._edit_defs = QTextEdit()
        lines = []
        for m in phrase.get("meanings") or []:
            if isinstance(m, dict):
                pos = str(m.get("pos", "")).strip()
                dfn = str(m.get("definition", "")).strip()
                lines.append(f"{pos}|{dfn}" if pos else dfn)
        self._edit_defs.setPlainText("\n".join(lines))
        self._edit_defs.setStyleSheet(
            "QTextEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; padding:8px; font-size:" + str(FONT_BODY) + "px; }"
        )
        self._edit_defs.setMaximumHeight(120)
        lay.addWidget(self._edit_defs)

        self._section_title(lay, "批注")
        self._edit_notes = QTextEdit()
        self._edit_notes.setPlainText(str(phrase.get("notes", "") or ""))
        self._edit_notes.setStyleSheet(
            "QTextEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; padding:8px; font-size:" + str(FONT_BODY) + "px; }"
        )
        lay.addWidget(self._edit_notes, 1)

    def _add_example_card(self, lay: QVBoxLayout, phrase_id: str, ex: Dict[str, str]) -> None:
        en = str(ex.get("en", ""))
        zh = str(ex.get("zh", ""))
        src = str(ex.get("source", ""))
        card = QFrame()
        card.setStyleSheet("QFrame { background:#1e293b; border:none; border-radius:8px; padding:6px; }")
        card_lay = QHBoxLayout(card)
        card_lay.setContentsMargins(10, 8, 10, 8)
        card_lay.setSpacing(10)

        left = QWidget()
        left.setStyleSheet("background:transparent;")
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(0, 0, 0, 0)
        left_lay.setSpacing(6)

        en_lab = QLabel(en)
        en_lab.setWordWrap(True)
        en_lab.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
        left_lay.addWidget(en_lab)

        if zh:
            zh_lab = QLabel(zh)
            zh_lab.setWordWrap(True)
            zh_lab.setStyleSheet(
                "font-size:" + str(FONT_XS) + "px; color:#94a3b8;" if self._show_zh else "font-size:" + str(FONT_XS) + "px; color:transparent;"
            )
            self._zh_labels.append(zh_lab)
            left_lay.addWidget(zh_lab)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        if src:
            src_lab = QLabel(src)
            src_lab.setStyleSheet(label_css(FONT_XS, "#64748b"))
            btn_row.addWidget(src_lab, 0)
        btn_add = self._mk_btn("加入精选")
        btn_add.setFocusPolicy(Qt.NoFocus)
        btn_add.setFixedWidth(140)
        # 免弹窗：依赖词直接取当前短语本身
        btn_add.clicked.connect(lambda _=False, e=dict(ex): self._on_star_example(phrase_id, e))
        btn_row.addWidget(btn_add, 0)
        left_lay.addLayout(btn_row)

        card_lay.addWidget(left, 1)

        spk = TTSSpeakerButton(en)
        spk.setFixedSize(34, 34)
        card_lay.addWidget(spk, 0)

        lay.addWidget(card)

    def _on_star_example(self, phrase_id: str, example: Dict[str, str]) -> None:
        """加入精选：依赖词直接取当前短语文本，不再弹窗。按钮宽度不变，页面也不重画。"""
        btn = self.sender()
        if isinstance(btn, QPushButton):
            btn.setText("已精选")
            btn.setEnabled(False)
        ex = dict(example)
        ex["_dependency"] = str(self._current_phrase.get("text", "")) if self._current_phrase else ""
        self.example_starred.emit(phrase_id, ex)

    def _toggle_zh(self) -> None:
        self._show_zh = not self._show_zh
        for lab in self._zh_labels:
            lab.setStyleSheet(
                "font-size:" + str(FONT_XS) + "px; color:#94a3b8;" if self._show_zh else "font-size:" + str(FONT_XS) + "px; color:transparent;"
            )
        if self._zh_toggle_btn is not None:
            self._zh_toggle_btn.setText("关闭释义" if self._show_zh else "显示释义")

    def _get_starred_examples(self, phrase: Dict[str, Any]) -> List[Dict[str, Any]]:
        return elm.get_starred_examples(phrase, self._sentences_v2)

    def set_sentences_v2(self, sentences: List[Dict[str, Any]]) -> None:
        self._sentences_v2 = sentences

    def _toggle_favorite(self, phrase: Dict[str, Any]) -> None:
        new_fav = not phrase.get("favorited")
        self.favorite_toggled.emit(str(phrase.get("id", "")), new_fav)

    def _save_edit(self) -> None:
        if not self._current_phrase:
            return
        p = self._current_phrase
        if hasattr(self, "_edit_dep"):
            p["dependency"] = self._edit_dep.text().strip()
        if hasattr(self, "_edit_defs"):
            lines = [l.strip() for l in self._edit_defs.toPlainText().strip().splitlines() if l.strip()]
            meanings: List[Dict[str, Any]] = []
            for i, line in enumerate(lines):
                if "|" in line:
                    pos, rest = line.split("|", 1)
                    meanings.append({"id": "", "pos": pos.strip(), "definition": rest.strip(),
                                     "frequency_rank": i + 1, "examples": []})
                else:
                    meanings.append({"id": "", "pos": "", "definition": line,
                                     "frequency_rank": i + 1, "examples": []})
            p["meanings"] = meanings
        if hasattr(self, "_edit_notes"):
            p["notes"] = self._edit_notes.toPlainText().strip()[:4000]
        # 交由主窗口统一重渲染（带例句缓存）
        self.edit_saved.emit(dict(p))

    def _section_title(self, lay: QVBoxLayout, text: str) -> None:
        sec = QLabel(text)
        sec.setStyleSheet(label_css(FONT_EMPH, "#93C5FD", weight=700))
        lay.addWidget(sec)

    def _tip(self, text: str) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet(label_css(FONT_BODY, "#64748b"))
        return lab

    def _mk_btn(self, text: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setStyleSheet(el_theme.btn_ghost_qss())
        btn.setMinimumHeight(34)
        return btn

    def _mk_primary_btn(self, text: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setStyleSheet(el_theme.btn_primary_qss())
        btn.setMinimumHeight(34)
        return btn

    def _mk_ai_btn(self, text: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setStyleSheet(
            "QPushButton { background:#7c3aed; color:white; border:none; border-radius:8px; "
            "padding:8px 14px; font-weight:700; font-size:" + str(FONT_BODY) + "px; }"
            "QPushButton:hover { background:#6d28d9; }"
        )
        btn.setMinimumHeight(34)
        return btn

    def show_empty(self) -> None:
        lay = self._rebuild_inner()
        lab = QLabel("在左侧选择依赖词或短语，或在顶部搜索。")
        lab.setWordWrap(True)
        lab.setStyleSheet(label_css(FONT_XS, "#64748b", extra="padding:24px"))
        lay.addWidget(lab)
        lay.addStretch(1)
