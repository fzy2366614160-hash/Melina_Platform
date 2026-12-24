# -*- coding: utf-8 -*-
"""
例句面板：
- SentenceTreePanel：最左侧依赖词/短语树（含检索框）
- SentenceListPanel：中间例句列表（卡片可点击）
- SentenceDetailPanel：右侧例句详情（可编辑，保存时校验依赖词/短语仍被包含）
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Any, Dict, List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtGui import QColor
from PySide2.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning import theme as el_theme
from app.common.tts import TTSSpeakerButton
from app.apps.english_learning.widgets.mini_dict_popup import MiniDictPopup, invoke_owner
from app.apps.english_learning.widgets.selectable_text import SelectableText
from app.apps.english_learning.widgets.spinner import Spinner


class SentenceDependencyDialog(QDialog):
    """例句保存弹窗：填写依赖词汇/短语 + 释义（可编辑）。"""

    def __init__(
        self,
        sentence_text: str,
        translation: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("保存例句")
        self.setMinimumWidth(520)
        self.setMinimumHeight(360)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        title = QLabel("例句：")
        title.setStyleSheet(el_theme.body_label_css())
        root.addWidget(title)
        sent_lab = QLabel(sentence_text)
        sent_lab.setWordWrap(True)
        sent_lab.setStyleSheet(
            f"font-size:{el_theme.FONT_BODY}px; color:{el_theme.TEXT}; "
            "background:#1e293b; border:1px solid #334155; border-radius:8px; padding:10px;"
        )
        root.addWidget(sent_lab)

        if translation:
            tr_lab = QLabel(f"翻译：{translation}")
            tr_lab.setWordWrap(True)
            tr_lab.setStyleSheet(el_theme.tip_label_css())
            root.addWidget(tr_lab)

        dep_row = QHBoxLayout()
        dep_lab = QLabel("依赖词汇/短语：")
        dep_lab.setStyleSheet(el_theme.body_label_css())
        dep_lab.setFixedWidth(110)
        self._dep_input = QLineEdit()
        self._dep_input.setPlaceholderText("如 come up with")
        self._dep_input.setStyleSheet(el_theme.dialog_input_qss())
        dep_row.addWidget(dep_lab)
        dep_row.addWidget(self._dep_input, 1)
        root.addLayout(dep_row)

        mean_lab = QLabel("释义/批注：")
        mean_lab.setStyleSheet(el_theme.body_label_css())
        root.addWidget(mean_lab)
        self._notes_edit = QTextEdit()
        self._notes_edit.setPlainText(translation)
        self._notes_edit.setPlaceholderText("例句的中文释义或学习笔记…")
        self._notes_edit.setStyleSheet(
            "QTextEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; padding:8px; font-size:" + str(FONT_XS) + "px; }"
        )
        root.addWidget(self._notes_edit, 1)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

    @property
    def dependency(self) -> str:
        return self._dep_input.text().strip()

    @property
    def notes(self) -> str:
        return self._notes_edit.toPlainText().strip()


class SentenceTreePanel(QWidget):
    """左侧例句依赖树：节点=依赖词，点击展示右侧例句列表。顶部含检索框。"""

    dependency_selected = Signal(str)  # 依赖词名

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        self._filter = QLineEdit()
        self._filter.setPlaceholderText("检索依赖词/短语…")
        self._filter.setStyleSheet(el_theme.dialog_input_qss())
        self._filter.setMinimumHeight(34)
        self._filter.textChanged.connect(self._apply_filter)
        root.addWidget(self._filter)

        self._tree = QTreeWidget()
        self._tree.setHeaderHidden(True)
        self._tree.setStyleSheet(
            "QTreeWidget { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; font-size:" + str(FONT_BODY) + "px; padding:4px; }"
            "QTreeWidget::item { padding:4px 6px; border-radius:6px; min-height:28px; }"
            "QTreeWidget::item:selected { background:#1e3a8a; color:#f8fafc; }"
            "QTreeWidget::item:hover { background:#1e293b; }"
        )
        self._tree.itemClicked.connect(self._on_item_clicked)
        root.addWidget(self._tree, 1)
        self._sentences: List[Dict[str, Any]] = []
        self._items: List[QTreeWidgetItem] = []

    def reload(self, sentences: List[Dict[str, Any]]) -> None:
        self._sentences = sentences
        self._tree.blockSignals(True)
        self._tree.clear()
        self._items = []
        # 顶部固定“显示全部”项：点击后展示全部例句，不按依赖词过滤
        self._all_item = QTreeWidgetItem(self._tree, [f"显示全部 ({len(sentences)})"])
        self._all_item.setData(0, Qt.UserRole, "")
        self._all_item.setForeground(0, QColor("#60a5fa"))
        deps = elm.sentence_dependencies(sentences)
        for dep in deps:
            count = len(elm.sentences_for_dependency(sentences, dep))
            item = QTreeWidgetItem(self._tree, [f"{dep} ({count})"])
            item.setData(0, Qt.UserRole, dep)
            self._items.append(item)
        self._tree.blockSignals(False)
        self._apply_filter(self._filter.text())

    def _apply_filter(self, text: str) -> None:
        t = text.strip().lower()
        for item in self._items:
            dep = item.data(0, Qt.UserRole)
            item.setHidden(bool(t) and t not in str(dep).lower())
        # “显示全部”始终可见
        if getattr(self, "_all_item", None) is not None:
            self._all_item.setHidden(False)

    def _on_item_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        dep = item.data(0, Qt.UserRole)
        if dep is not None and not item.isHidden():
            self.dependency_selected.emit(str(dep))

    def highlight_dependency(self, dep: str) -> None:
        self._tree.blockSignals(True)
        for item in self._items:
            if item.data(0, Qt.UserRole) == dep and not item.isHidden():
                self._tree.setCurrentItem(item)
                break
        self._tree.blockSignals(False)


class SentenceListPanel(QWidget):
    """中间例句列表面板（卡片可点击）。"""

    sentence_clicked = Signal(str)       # sentence_id（只读详情）
    edit_sentence = Signal(str)           # sentence_id（进入编辑）
    save_sentence = Signal(dict)          # sentence_dict（编辑保存）
    delete_sentence = Signal(str)         # sentence_id
    record_requested = Signal(str)        # sentence_id

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        self._inner = QWidget()
        self._inner.setStyleSheet("background:transparent;")
        self._lay = QVBoxLayout(self._inner)
        self._lay.setContentsMargins(8, 8, 8, 8)
        self._lay.setSpacing(10)
        self._scroll.setWidget(self._inner)
        root.addWidget(self._scroll, 1)

        self._sentences: List[Dict[str, Any]] = []
        self._current_dep = ""

    def show_sentences(self, dep: str, sentences: List[Dict[str, Any]]) -> None:
        """展示某个依赖词下的所有例句。"""
        self._current_dep = dep
        self._sentences = sentences
        self._clear()

        title = QLabel("全部例句" if not dep else f"依赖：{dep}")
        title.setStyleSheet(
            f"font-size:{el_theme.FONT_PAGE}px; font-weight:800; color:{el_theme.TEXT};"
        )
        self._lay.addWidget(title)

        if not sentences:
            empty = QLabel("该依赖词下暂无例句。")
            empty.setStyleSheet(el_theme.tip_label_css())
            self._lay.addWidget(empty)
            self._lay.addStretch(1)
            return

        for s in sentences:
            if isinstance(s, dict):
                self._lay.addWidget(self._make_sentence_card(s))

        self._lay.addStretch(1)

    def _make_sentence_card(self, s: Dict[str, Any]) -> QFrame:
        sid = str(s.get("id", ""))
        card = _SentenceCard(s, parent=self)
        card.clicked.connect(lambda _=False, i=sid: self.sentence_clicked.emit(i))
        return card

    def _clear(self) -> None:
        while self._lay.count():
            it = self._lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

    def show_empty(self) -> None:
        self._clear()
        lab = QLabel("在左侧选择依赖词，或在顶部搜索例句。")
        lab.setWordWrap(True)
        lab.setStyleSheet(label_css(FONT_BODY, "#64748b", extra="padding:24px"))
        self._lay.addWidget(lab)
        self._lay.addStretch(1)

    def show_loading(self) -> None:
        self._clear()
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(Spinner(size=22), 0)
        lab = QLabel("正在加载…")
        lab.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
        row.addWidget(lab, 0)
        row.addStretch(1)
        wrap = QWidget()
        wrap.setLayout(row)
        self._lay.addWidget(wrap)

    def select_by_ref_id(self, ref_id: str) -> None:
        """由每日计划摊位跳转：定位并高亮指定例句卡片。"""
        if not ref_id:
            return
        # 在全部例句内查找其依赖词，确保该依赖词已展开显示
        target = None
        for s in self._sentences:
            if isinstance(s, dict) and str(s.get("id")) == str(ref_id):
                target = s
                break
        if target is None:
            # 可能当前依赖词未展开，尝试在全局 sentences 里找
            return
        self._highlight_card(ref_id)
        self.sentence_clicked.emit(str(ref_id))

    def _highlight_card(self, ref_id: str) -> None:
        for i in range(self._lay.count()):
            w = self._lay.itemAt(i).widget()
            if w is not None and getattr(w, "_sentence_id", None) == str(ref_id):
                w.setStyleSheet(
                    "QFrame { background:#1e293b; border:2px solid #3b82f6;"
                    " border-radius:10px; padding:10px; }"
                )
                self._scroll.ensureWidgetVisible(w)
                break


class _SentenceCard(QFrame):
    """可点击的例句卡片。"""

    clicked = Signal()

    def __init__(self, s: Dict[str, Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._sentence_id = str(s.get("id", ""))
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(
            "QFrame { background:#1e293b; border:none; border-radius:10px; }"
            "QFrame:hover { background:#253548; }"
        )
        outer = QHBoxLayout(self)
        outer.setContentsMargins(14, 10, 14, 10)
        outer.setSpacing(10)

        left = QWidget()
        left.setStyleSheet("background:transparent;")
        lay = QVBoxLayout(left)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        en = str(s.get("en", ""))
        zh = str(s.get("zh", ""))
        notes = str(s.get("notes", "") or "")

        en_lab = QLabel(en)
        en_lab.setWordWrap(True)
        en_lab.setStyleSheet(f"font-size:" + str(FONT_XS) + "px; color:{el_theme.TEXT}; font-weight:600;")
        lay.addWidget(en_lab)

        if zh:
            zh_lab = QLabel(zh)
            zh_lab.setWordWrap(True)
            zh_lab.setStyleSheet(f"font-size:" + str(FONT_XS) + "px; color:{el_theme.TEXT_SECONDARY};")
            lay.addWidget(zh_lab)

        if notes:
            for line in notes.split("\n"):
                stripped = line.strip()
                if stripped.endswith("：") or stripped.endswith(":"):
                    header = QLabel(stripped)
                    header.setStyleSheet(
                        f"font-size:{el_theme.FONT_EMPH}px; font-weight:700; color:{el_theme.ACCENT};"
                    )
                    lay.addWidget(header)
                elif stripped:
                    body = QLabel(stripped)
                    body.setWordWrap(True)
                    body.setStyleSheet(el_theme.body_label_css(muted=True))
                    lay.addWidget(body)

        outer.addWidget(left, 1)
        spk = TTSSpeakerButton(en)
        spk.setFixedSize(30, 30)
        outer.addWidget(spk, 0)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class SentenceDetailPanel(QWidget):
    """右侧例句详情（可编辑，保存校验依赖词/短语）。"""

    save_sentence = Signal(dict)
    delete_sentence = Signal(str)
    record_requested = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        self._inner = QWidget()
        self._inner.setStyleSheet("background:transparent;")
        self._lay = QVBoxLayout(self._inner)
        self._lay.setContentsMargins(8, 8, 8, 8)
        self._lay.setSpacing(10)
        self._scroll.setWidget(self._inner)
        root.addWidget(self._scroll, 1)

        self._current: Optional[Dict[str, Any]] = None
        self._edit_mode = False

        # 划词弹窗（点击外部自动消失；黄星/红星收藏落到主窗口）
        self._popup = MiniDictPopup(self)
        self._popup.favorite_toggled.connect(
            lambda w, ft: (invoke_owner(self, "_on_popup_favorite", w, ft))
        )
        self._popup.detail_requested.connect(
            lambda w: (invoke_owner(self, "_on_popup_detail", w))
        )

    def show_sentence(self, s: Dict[str, Any], *, edit_mode: bool = False) -> None:
        self._current = s
        self._edit_mode = edit_mode
        self._clear()

        en = str(s.get("en", ""))
        zh = str(s.get("zh", ""))
        dep = str(s.get("dependency", "") or "")
        notes = str(s.get("notes", "") or "")
        audio = str(s.get("audio_path", "") or "")
        sid = str(s.get("id", ""))

        # 顶部按钮行
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        if audio:
            audio_lab = QLabel("🎤 已录音")
            audio_lab.setStyleSheet(el_theme.tip_label_css(color=el_theme.OK))
            btn_row.addWidget(audio_lab, 0)

        if not edit_mode:
            btn_edit = QPushButton("编辑")
            btn_edit.setStyleSheet(el_theme.btn_ghost_qss())
            btn_edit.setMinimumHeight(34)
            btn_edit.clicked.connect(lambda: self.show_sentence(s, edit_mode=True))
            btn_row.addWidget(btn_edit, 0)
        else:
            btn_save = QPushButton("保存")
            btn_save.setStyleSheet(el_theme.btn_primary_qss())
            btn_save.setMinimumHeight(34)
            btn_save.clicked.connect(self._save)
            btn_row.addWidget(btn_save, 0)
            btn_cancel = QPushButton("取消编辑")
            btn_cancel.setStyleSheet(el_theme.btn_ghost_qss())
            btn_cancel.setMinimumHeight(34)
            btn_cancel.clicked.connect(lambda: self.show_sentence(s, edit_mode=False))
            btn_row.addWidget(btn_cancel, 0)

        btn_del = QPushButton("删除")
        btn_del.setStyleSheet(
            f"QPushButton {{ font-family:'{el_theme.FONT_FAMILY}'; font-size:{el_theme.FONT_BODY}px; font-weight:700; "
            "background:#7f1d1d; color:#fca5a5; border:none; border-radius:8px; padding:8px 16px; }"
            "QPushButton:hover { background:#991b1b; }"
        )
        btn_del.setMinimumHeight(34)
        btn_del.clicked.connect(lambda: self.delete_sentence.emit(sid))
        btn_row.addWidget(btn_del, 0)

        btn_rec = QPushButton("录音")
        btn_rec.setStyleSheet(el_theme.btn_ghost_qss())
        btn_rec.setMinimumHeight(34)
        btn_rec.clicked.connect(lambda: self.record_requested.emit(sid))
        btn_row.addWidget(btn_rec, 0)
        btn_row.addStretch(1)
        self._lay.addLayout(btn_row)

        if edit_mode:
            self._build_edit_form(en, zh, dep, notes)
        else:
            self._build_read_form(en, zh, dep, notes)

        self._lay.addStretch(1)

    def _on_example_word_selected(self, text: str, global_pos: object) -> None:
        from app.apps.english_learning.unified_lookup import classify_query, QueryKind
        from app.apps.english_learning.widgets.mini_dict_popup import find_owner
        try:
            kind = classify_query(text)
        except Exception:
            kind = QueryKind.WORD
        if kind == QueryKind.SENTENCE:
            owner = find_owner(self, "handle_sentence_lookup_text")
            if owner is not None:
                owner.handle_sentence_lookup_text(text)
            return
        self._popup.lookup_and_show(text, global_pos)

    def _build_read_form(self, en: str, zh: str, dep: str, notes: str) -> None:
        self._section_title("例句本身")
        en_row = QHBoxLayout()
        en_lab = SelectableText(en, font_size=23, color=el_theme.TEXT)
        en_lab.word_selected.connect(self._on_example_word_selected)
        en_row.addWidget(en_lab, 1)
        spk = TTSSpeakerButton(en)
        spk.setFixedSize(30, 30)
        en_row.addWidget(spk, 0)
        self._lay.addLayout(en_row)

        if zh:
            self._section_title("汉语意思")
            zh_lab = QLabel(zh)
            zh_lab.setWordWrap(True)
            zh_lab.setStyleSheet(f"font-size:" + str(FONT_XS) + "px; color:{el_theme.TEXT_SECONDARY}; line-height:1.5;")
            self._lay.addWidget(zh_lab)

        if dep:
            self._section_title("依赖词汇/短语")
            dep_lab = QLabel(dep)
            dep_lab.setWordWrap(True)
            dep_lab.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
            self._lay.addWidget(dep_lab)

        if notes:
            self._section_title("讲解释义")
            for line in notes.split("\n"):
                stripped = line.strip()
                if stripped.endswith("：") or stripped.endswith(":"):
                    header = QLabel(stripped)
                    header.setStyleSheet(
                        f"font-size:{el_theme.FONT_EMPH}px; font-weight:700; color:{el_theme.ACCENT};"
                    )
                    self._lay.addWidget(header)
                elif stripped:
                    body = QLabel(stripped)
                    body.setWordWrap(True)
                    body.setStyleSheet(el_theme.body_label_css(muted=True))
                    self._lay.addWidget(body)

    def _build_edit_form(self, en: str, zh: str, dep: str, notes: str) -> None:
        self._section_title("例句本身")
        self._en_edit = QTextEdit()
        self._en_edit.setPlainText(en)
        self._en_edit.setStyleSheet(
            "QTextEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; padding:8px; font-size:" + str(FONT_BODY) + "px; }"
        )
        self._en_edit.setMaximumHeight(110)
        self._lay.addWidget(self._en_edit)

        self._section_title("汉语意思")
        self._zh_edit = QTextEdit()
        self._zh_edit.setPlainText(zh)
        self._zh_edit.setStyleSheet(
            "QTextEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; padding:8px; font-size:" + str(FONT_BODY) + "px; }"
        )
        self._zh_edit.setMaximumHeight(70)
        self._lay.addWidget(self._zh_edit)

        self._section_title("依赖词汇/短语")
        self._dep_edit = QLineEdit(dep)
        self._dep_edit.setPlaceholderText("修改后会自动调整左侧依赖树")
        self._dep_edit.setStyleSheet(el_theme.dialog_input_qss())
        self._lay.addWidget(self._dep_edit)

        self._section_title("讲解释义")
        self._notes_edit = QTextEdit()
        self._notes_edit.setPlainText(notes)
        self._notes_edit.setPlaceholderText("批注…")
        self._notes_edit.setStyleSheet(
            "QTextEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; padding:8px; font-size:" + str(FONT_BODY) + "px; }"
        )
        self._notes_edit.setMaximumHeight(120)
        self._lay.addWidget(self._notes_edit)

    def _save(self) -> None:
        if not self._current:
            return
        s = self._current
        new_en = self._en_edit.toPlainText().strip()
        new_zh = self._zh_edit.toPlainText().strip()
        new_dep = self._dep_edit.text().strip()
        new_notes = self._notes_edit.toPlainText().strip()[:4000]

        if not new_en:
            QMessageBox.warning(self, "保存", "例句内容不能为空。")
            return
        # 校验：例句内容必须仍包含依赖词/短语
        if new_dep and new_dep.lower() not in new_en.lower():
            QMessageBox.warning(
                self, "保存",
                f"例句内容中未包含依赖词/短语「{new_dep}」，无法保存。\n请保留该依赖词/短语，或修改依赖词/短语以匹配例句。",
            )
            return

        s["en"] = new_en
        s["zh"] = new_zh
        s["dependency"] = new_dep
        s["notes"] = new_notes
        self._edit_mode = False
        self.save_sentence.emit(s)

    def _section_title(self, text: str) -> None:
        sec = QLabel(text)
        sec.setStyleSheet(label_css(FONT_EMPH, "#93C5FD", weight=700))
        self._lay.addWidget(sec)

    def _clear(self) -> None:
        while self._lay.count():
            it = self._lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
            else:
                # 子布局（如顶部按钮行、例句本身行）也要清理，否则会叠加
                sub = it.layout()
                if sub is not None:
                    while sub.count():
                        si = sub.takeAt(0)
                        sw = si.widget()
                        if sw is not None:
                            sw.deleteLater()
                    sub.deleteLater()

    def show_empty(self) -> None:
        self._clear()
        lab = QLabel("选择左侧例句查看详情，或点击卡片编辑。")
        lab.setWordWrap(True)
        lab.setStyleSheet(label_css(FONT_BODY, "#64748b", extra="padding:24px"))
        self._lay.addWidget(lab)
        self._lay.addStretch(1)
