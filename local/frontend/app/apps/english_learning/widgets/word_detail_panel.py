# -*- coding: utf-8 -*-
"""
单词词条详情面板（左右结构）。

布局策略（严格按比例）：
- 左 50%：单词详解（上=词条主体） | 白线 | 右 50%：网页例句（可滚动）
- 左半区：单词头部（单词/音标/发音/星号/按钮行） + 详情区（可滚动） + 底部批注
- 双击左半区（释义及下方区域）进入编辑模式
- 批注：只读模式下无内容则不显示「单词批注」标题
- 右侧例句：
  - 提供「显示释义 / 关闭释义」按钮（默认显示；关闭后中文释义透明占位，仍占高度）
  - 点击单词时若无本地缓存例句，由主窗口在后台线程爬取；面板显示旋转加载动画
  - 「加入精选」免弹窗：依赖词直接取当前单词本身
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css

from PySide2.QtCore import Qt, Signal, QUrl
from PySide2.QtGui import QDesktopServices
from PySide2.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning import theme as el_theme
from app.apps.english_learning.widgets.selectable_text import SelectableText
from app.apps.english_learning.widgets.spinner import Spinner
from app.common.tts import TTSSpeakerButton, TTSExampleGroup


class _EditEnterArea(QWidget):
    """双击进入编辑模式的容器（仅只读模式使用）。"""

    enter_edit = Signal()

    def mouseDoubleClickEvent(self, event) -> None:
        self.enter_edit.emit()
        super().mouseDoubleClickEvent(event)


class _SelectableSentence(SelectableText):
    """圆角例句卡片内的英文文本：可选中（划词），选中后发信号给面板弹词典。

    继承公共 SelectableText（统一修复「挤成缝」高度自适应问题）。
    """

    def __init__(self, text: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(text, font_size=19, color="#e2e8f0", parent=parent)


def _render_collins_section(
    lay: "QVBoxLayout",
    collins: Any,
    *,
    title_px: int = FONT_EMPH,
    body_px: int = FONT_EMPH,
    sub_px: int = FONT_BODY,
) -> None:
    """在「释义」下方渲染有道柯林斯释义（来自 _fetch_youdao_word 的 collins 字段）。

    collins 可为：
      - list[dict]（结构化：{label, gloss, related, text}）—— 推荐；
      - list[str] / str（旧式 collins_text 回退）。
    """
    if not collins:
        return
    items: List[Dict[str, Any]] = []
    if isinstance(collins, list):
        for c in collins[:8]:
            if isinstance(c, dict):
                items.append(c)
            elif isinstance(c, str) and c.strip():
                items.append({"text": c.strip(), "gloss": c.strip(), "label": "", "related": ""})
    elif isinstance(collins, str) and collins.strip():
        items.append({"text": collins.strip(), "gloss": collins.strip(), "label": "", "related": ""})
    if not items:
        return

    sec = QLabel("柯林斯释义")
    sec.setStyleSheet(label_css(title_px, "#f59e0b", weight=700))
    lay.addWidget(sec)
    for c in items:
        label = str(c.get("label", "") or "").strip()
        gloss = str(c.get("gloss", "") or "").strip()
        related = str(c.get("related", "") or "").strip()
        text = (label + ". " if label else "") + (gloss or str(c.get("text", "")).strip())
        if not text.strip():
            continue
        row = QLabel(text)
        row.setWordWrap(True)
        row.setTextFormat(Qt.RichText)
        row.setStyleSheet(label_css(body_px, "#e2e8f0"))
        lay.addWidget(row)
        if related:
            sub = QLabel(related)
            sub.setWordWrap(True)
            sub.setStyleSheet(label_css(sub_px, "#94a3b8"))
            lay.addWidget(sub)


class RecordDialog(QDialog):
    """录音弹窗：开启麦克风 → 录音 → 试听 → 采用/重录。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("单词录音")
        self.setMinimumWidth(400)
        self.setMinimumHeight(250)
        self._recorded_path = ""
        self._recorder = None

        root = QVBoxLayout(self)
        root.setSpacing(12)

        tip = QLabel("点击「开启麦克风」开始录音，说完后点击「停止」。")
        tip.setWordWrap(True)
        tip.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        root.addWidget(tip)

        self._status = QLabel("未开始")
        self._status.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        self._status.setAlignment(Qt.AlignCenter)
        root.addWidget(self._status)

        btn_row = QHBoxLayout()
        self._btn_start = QPushButton("开启麦克风")
        self._btn_start.setStyleSheet(el_theme.btn_primary_qss())
        self._btn_start.setMinimumHeight(34)
        self._btn_start.clicked.connect(self._start_record)
        btn_row.addWidget(self._btn_start)

        self._btn_stop = QPushButton("停止")
        self._btn_stop.setStyleSheet(el_theme.btn_ghost_qss())
        self._btn_stop.setMinimumHeight(34)
        self._btn_stop.setEnabled(False)
        self._btn_stop.clicked.connect(self._stop_record)
        btn_row.addWidget(self._btn_stop)

        self._btn_play = QPushButton("试听")
        self._btn_play.setStyleSheet(el_theme.btn_ghost_qss())
        self._btn_play.setMinimumHeight(34)
        self._btn_play.setEnabled(False)
        self._btn_play.clicked.connect(self._play_record)
        btn_row.addWidget(self._btn_play)
        root.addLayout(btn_row)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("采用录音")
        bb.button(QDialogButtonBox.Cancel).setText("取消")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

    def _start_record(self) -> None:
        try:
            from app.apps.english_mini.recorder import AudioRecorder
            self._recorder = AudioRecorder(self)
            self._recorder.error.connect(lambda msg: self._status.setText(f"错误：{msg}"))
            if self._recorder.start():
                self._status.setText("录音中…")
                self._btn_start.setEnabled(False)
                self._btn_stop.setEnabled(True)
                self._btn_play.setEnabled(False)
            else:
                self._status.setText("无法开启麦克风")
        except Exception as e:
            self._status.setText(f"录音模块加载失败：{e}")

    def _stop_record(self) -> None:
        if self._recorder:
            self._recorded_path = self._recorder.stop() or ""
        self._btn_start.setEnabled(True)
        self._btn_stop.setEnabled(False)
        if self._recorded_path:
            self._status.setText("录音完成")
            self._btn_play.setEnabled(True)
        else:
            self._status.setText("录音取消或失败")

    def _play_record(self) -> None:
        if self._recorded_path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._recorded_path))

    @property
    def recorded_path(self) -> str:
        return self._recorded_path


class WordDetailPanel(QWidget):
    """
    单词词条详情面板（左右结构）。

    Signals:
        favorite_toggled(str, bool): 单词ID, 是否收藏
        edit_saved(dict): 编辑后的单词数据（交由主窗口重渲染，保留例句缓存）
        ai_analyze_requested(str): 单词 lemma
        ai_fill_requested(str): 单词ID
        example_starred(str, dict): 单词ID, 例句dict（依赖词已自动填入）
    """

    favorite_toggled = Signal(str, str)  # (word_id, fav_type); fav_type: "yellow"(检索收藏) | "red"(应用加强) | ""(取消收藏)
    consider_toggled = Signal(str, bool)  # (word_id, consider); 点击「不考虑该单词」→ (id, False)
    edit_saved = Signal(dict)
    ai_analyze_requested = Signal(str)
    ai_fill_requested = Signal(str)
    example_starred = Signal(str, dict)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._current_word: Optional[Dict[str, Any]] = None
        self._edit_mode = False
        self._sentences_v2: List[Dict[str, Any]] = []
        self._show_zh = True
        self._zh_labels: List[QLabel] = []
        self._zh_toggle_btn: Optional[QPushButton] = None
        self._left_detail_lay: Optional[QVBoxLayout] = None
        self._ex_list_widget: Optional[QWidget] = None
        self._ex_lay: Optional[QVBoxLayout] = None
        self._link_ws: Optional[Dict[str, Any]] = None
        self._link_save = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._container = QWidget()
        self._container.setStyleSheet("background:transparent;")
        self._lay = QVBoxLayout(self._container)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(0)
        root.addWidget(self._container, 1)

    def set_workspace(self, ws: Dict[str, Any], on_save=None) -> None:
        """搜索到这个词时，用 workspace 里的联系组，不走黄星 / 红星收藏。"""
        self._link_ws = ws if isinstance(ws, dict) else None
        self._link_save = on_save

    def set_sentences_v2(self, sentences: List[Dict[str, Any]]) -> None:
        self._sentences_v2 = sentences

    def _get_starred_examples(self, word: Dict[str, Any]) -> List[Dict[str, Any]]:
        return elm.get_starred_examples(word, self._sentences_v2)

    # ── 主入口 ────────────────────────────────────────────────────────────────

    def show_word(
        self,
        word: Dict[str, Any],
        *,
        edit_mode: bool = False,
        examples: Optional[List[Dict[str, str]]] = None,
        loading: bool = False,
        in_library: bool = True,
    ) -> None:
        self._current_word = word
        self._edit_mode = edit_mode
        self._show_zh = True
        self._zh_labels = []
        self._zh_toggle_btn = None
        self._ex_list_widget = None
        self._clear()

        # 左右分割：左 50% / 白线 / 右 50%，锁定
        main_split = QSplitter(Qt.Horizontal)
        main_split.setChildrenCollapsible(False)

        # ══ 左侧 50% ══
        left = QWidget()
        left.setStyleSheet("background:transparent;")
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(16, 12, 8, 12)
        left_lay.setSpacing(8)

        self._build_word_header(left_lay, word, edit_mode, in_library)

        body: QWidget = _EditEnterArea() if not edit_mode else QWidget()
        body.setStyleSheet("background:transparent;")
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(8)
        if not edit_mode:
            body.enter_edit.connect(lambda: self.show_word(word, edit_mode=True, in_library=in_library))

        detail_scroll = QScrollArea()
        detail_scroll.setWidgetResizable(True)
        detail_scroll.setFrameShape(QFrame.NoFrame)
        detail_scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        detail_inner = QWidget()
        detail_inner.setStyleSheet("background:transparent;")
        detail_inner_lay = QVBoxLayout(detail_inner)
        detail_inner_lay.setContentsMargins(0, 0, 0, 0)
        detail_inner_lay.setSpacing(8)
        if isinstance(self._link_ws, dict):
            from app.apps.english_learning.widgets.word_link_panel import WordLinkButtons

            detail_inner_lay.addWidget(
                WordLinkButtons(self._link_ws, str(word.get("lemma") or ""))
            )
        self._build_word_detail(detail_inner_lay, word, edit_mode)
        detail_inner_lay.addStretch(1)
        detail_scroll.setWidget(detail_inner)
        self._left_detail_lay = detail_inner_lay
        body_lay.addWidget(detail_scroll, 1)

        self._build_notes_section(body_lay, word, edit_mode)

        left_lay.addWidget(body, 1)
        main_split.addWidget(left)

        # 白线
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setStyleSheet("QFrame { background:#334155; max-width:1px; }")
        main_split.addWidget(sep)

        # ══ 右侧 50%：网页例句 ══
        right = QWidget()
        right.setStyleSheet("background:transparent;")
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(8, 12, 16, 12)
        right_lay.setSpacing(8)

        self._build_examples_header(right_lay, word, in_library)

        ex_scroll = QScrollArea()
        ex_scroll.setWidgetResizable(True)
        ex_scroll.setFrameShape(QFrame.NoFrame)
        ex_scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        ex_inner = QWidget()
        ex_inner.setStyleSheet("background:transparent;")
        ex_inner_lay = QVBoxLayout(ex_inner)
        ex_inner_lay.setContentsMargins(0, 0, 0, 0)
        ex_inner_lay.setSpacing(8)

        self._ex_list_widget = ex_inner
        self._ex_lay = ex_inner_lay
        self._render_examples(str(word.get("id", "")), examples, loading)

        ex_scroll.setWidget(ex_inner)
        right_lay.addWidget(ex_scroll, 1)

        main_split.addWidget(right)

        main_split.setSizes([500, 1, 500])
        main_split.handle(1).setEnabled(False)
        main_split.handle(2).setEnabled(False)
        self._lay.addWidget(main_split, 1)

    # ── 例句区域渲染 ──────────────────────────────────────────────────────────

    def _render_examples(
        self, word_id: str, examples: Optional[List[Dict[str, str]]], loading: bool
    ) -> None:
        if self._ex_lay is None:
            return
        self._clear_ex_list()
        if loading:
            row = QHBoxLayout()
            row.setSpacing(10)
            row.addWidget(Spinner(size=22), 0)
            lab = QLabel("正在加载例句…")
            lab.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
            row.addWidget(lab, 0)
            row.addStretch(1)
            wrap = QWidget()
            wrap.setLayout(row)
            self._ex_lay.addWidget(wrap)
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
                    self._add_example_card(self._ex_lay, word_id, ex)
        else:
            hint = QLabel("暂无网页例句")
            hint.setStyleSheet(label_css(FONT_BODY, "#64748b"))
            self._ex_lay.addWidget(hint)
        self._ex_lay.addStretch(1)

    def show_examples(self, examples: List[Dict[str, str]]) -> None:
        if self._current_word is None or self._ex_lay is None:
            return
        self._render_examples(str(self._current_word.get("id", "")), examples, loading=False)

    def show_examples_loading(self) -> None:
        if self._current_word is None or self._ex_lay is None:
            return
        self._render_examples(str(self._current_word.get("id", "")), None, loading=True)

    def _clear_ex_list(self) -> None:
        self._zh_labels = []
        if self._ex_lay is None:
            return
        while self._ex_lay.count():
            it = self._ex_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

    # ── 左侧头部 ──────────────────────────────────────────────────────────────

    def _build_word_header(
        self, lay: QVBoxLayout, word: Dict[str, Any], edit_mode: bool, in_library: bool
    ) -> None:
        lemma = str(word.get("lemma", "") or word.get("text", ""))
        wid = str(word.get("id", ""))

        lab_lemma = QLabel(lemma)
        lab_lemma.setStyleSheet(label_css(FONT_H2, "#f8fafc", weight=800))
        lay.addWidget(lab_lemma)

        info_row = QHBoxLayout()
        info_row.setSpacing(10)

        uk = str(word.get("phonetic_uk", "") or "")
        us = str(word.get("phonetic_us", "") or "")
        ph_css = "font-size:" + str(FONT_BODY) + "px; color:#94a3b8;"
        if uk:
            uk_lab = QLabel(f"英 {uk}")
            uk_lab.setStyleSheet(ph_css)
            info_row.addWidget(uk_lab, 0)
        if us:
            us_lab = QLabel(f"美 {us}")
            us_lab.setStyleSheet(ph_css)
            info_row.addWidget(us_lab, 0)

        speak = QPushButton("朗读")
        speak.setStyleSheet(el_theme.btn_ghost_qss())
        speak.setMinimumHeight(36)
        speak.clicked.connect(lambda _=False, text=lemma: self._speak_lemma(text))
        info_row.addWidget(speak, 0)

        ap = str(word.get("audio_path", "") or "").strip()
        if ap:
            btn_play = QPushButton("原声")
            btn_play.setStyleSheet(el_theme.btn_ghost_qss())
            btn_play.setMinimumHeight(36)
            btn_play.clicked.connect(lambda _=False, p=ap: self._play_word_audio(p))
            info_row.addWidget(btn_play, 0)

        info_row.addStretch(1)

        # 收藏星标：黄（检索收藏）/ 红（应用加强），二选一，点同色取消
        fav = bool(word.get("favorited"))
        cur_ft = elm.fav_type_of(word) if fav else ""
        yellow_star = self._mk_star_btn("yellow", cur_ft == "yellow")
        yellow_star.setToolTip("检索收藏" if cur_ft != "yellow" else "取消检索收藏")
        yellow_star.clicked.connect(lambda: self._set_fav_type(word, "yellow"))
        info_row.addWidget(yellow_star, 0)

        red_star = self._mk_star_btn("red", cur_ft == "red")
        red_star.setToolTip("应用加强" if cur_ft != "red" else "取消应用加强")
        red_star.clicked.connect(lambda: self._set_fav_type(word, "red"))
        info_row.addWidget(red_star, 0)
        lay.addLayout(info_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        if not edit_mode:
            btn_edit = self._mk_btn("编辑词条")
            btn_edit.clicked.connect(
                lambda: self.show_word(word, edit_mode=True, in_library=in_library)
            )
            btn_row.addWidget(btn_edit, 0)

            btn_ai = self._mk_ai_btn("AI解析")
            btn_ai.clicked.connect(lambda: self.ai_analyze_requested.emit(lemma))
            btn_row.addWidget(btn_ai, 0)

            btn_fill = self._mk_ai_btn("AI填充")
            btn_fill.clicked.connect(lambda: self.ai_fill_requested.emit(wid))
            btn_row.addWidget(btn_fill, 0)

            btn_rec = self._mk_btn("录音")
            btn_rec.clicked.connect(lambda: self._show_record_dialog(word))
            btn_row.addWidget(btn_rec, 0)

            # 「不考虑该单词」：已忽略则置灰禁用；否则为绿色矩形（点击 → 设为不考虑）。
            # 收藏（黄/红星标）会把 consider 重设为 True，使本按钮解除置灰并变绿。
            consider = bool(word.get("consider", True))
            btn_consider = QPushButton("不考虑该单词")
            btn_consider.setMinimumHeight(34)
            btn_consider.setCursor(Qt.PointingHandCursor)
            if consider:
                btn_consider.setStyleSheet(
                    "QPushButton { background:#16a34a; color:white; border:none; "
                    "border-radius:8px; padding:8px 12px; font-weight:700; font-size:" + str(FONT_XS) + "px; }"
                    "QPushButton:hover { background:#15803d; }"
                )
                btn_consider.clicked.connect(
                    lambda: self.consider_toggled.emit(str(word.get("id", "")), False)
                )
            else:
                btn_consider.setStyleSheet(
                    "QPushButton { background:#334155; color:#64748b; border:none; "
                    "border-radius:8px; padding:8px 12px; font-weight:700; font-size:" + str(FONT_XS) + "px; }"
                )
                btn_consider.setEnabled(False)
            btn_row.addWidget(btn_consider, 0)
        else:
            btn_save = self._mk_primary_btn("保存")
            btn_save.clicked.connect(self._save_edit)
            btn_row.addWidget(btn_save, 0)

            btn_cancel = self._mk_btn("取消编辑")
            btn_cancel.clicked.connect(
                lambda: self.show_word(word, edit_mode=False, in_library=in_library)
            )
            btn_row.addWidget(btn_cancel, 0)
        btn_row.addStretch(1)
        lay.addLayout(btn_row)

    # ── 左侧详情 ──────────────────────────────────────────────────────────────

    def _build_word_detail(self, lay: QVBoxLayout, word: Dict[str, Any], edit_mode: bool) -> None:
        if edit_mode:
            self._build_word_edit_form(lay, word)
            return

        self._section_title(lay, "释义")
        meanings = sorted(
            [m for m in (word.get("meanings") or []) if isinstance(m, dict)],
            key=lambda x: int(x.get("frequency_rank", 9999) or 9999),
        )
        if not meanings:
            lay.addWidget(self._tip_label("（暂无释义）"))
        for m in meanings[:6]:
            pos = str(m.get("pos", "")).strip()
            txt = str(m.get("definition", "")).strip()
            row = QLabel(f"<b>{pos}</b> {txt}" if pos else txt)
            row.setTextFormat(Qt.RichText)
            row.setWordWrap(True)
            row.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
            lay.addWidget(row)

        # 柯林斯释义（有道「柯林斯」tab）：释义下方
        _render_collins_section(lay, word.get("collins"))

        # 艾宾浩斯复习进度条（节点 = 各阶段间隔天数；当前所处阶段高亮）
        self._build_ebbinghaus_bar(lay, word)

        variants = word.get("variant_words") or []
        if variants:
            self._section_title(lay, "变体词")
            for v in variants:
                if isinstance(v, dict):
                    w = str(v.get("word", ""))
                    note = str(v.get("note", ""))
                    row = QLabel(f"<b>{w}</b>　{note}")
                    row.setTextFormat(Qt.RichText)
                    row.setWordWrap(True)
                    row.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
                    lay.addWidget(row)

        syns = word.get("synonym_refs") or []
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

        confs = word.get("confusing_refs") or []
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

        starred = self._get_starred_examples(word)
        if starred:
            en_texts = [
                str(ex.get("en", "")).strip()
                for ex in starred[:8]
                if isinstance(ex, dict) and str(ex.get("en", "")).strip()
            ]
            group = TTSExampleGroup("精选例句")
            group.set_texts(en_texts)
            lay.addWidget(group)
            for ex in starred[:8]:
                if isinstance(ex, dict):
                    en = str(ex.get("en", ""))
                    zh = str(ex.get("zh", ""))
                    ex_w = QLabel(f"{en}<br><span style='color:#94A3B8'>{zh}</span>")
                    ex_w.setTextFormat(Qt.RichText)
                    ex_w.setWordWrap(True)
                    ex_w.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
                    lay.addWidget(ex_w)

    def _build_word_edit_form(self, lay: QVBoxLayout, word: Dict[str, Any]) -> None:
        self._section_title(lay, "释义")
        self._edit_custom_chk = QCheckBox("自定义释义（开启后爬取不再覆盖）")
        self._edit_custom_chk.setChecked(bool(word.get("custom_definition")))
        self._edit_custom_chk.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        lay.addWidget(self._edit_custom_chk)

        self._edit_defs = QTextEdit()
        lines: List[str] = []
        for m in word.get("meanings") or []:
            if isinstance(m, dict):
                pos = str(m.get("pos", "")).strip()
                dfn = str(m.get("definition", "")).strip()
                lines.append(f"{pos}|{dfn}" if pos else dfn)
        self._edit_defs.setPlainText("\n".join(lines))
        self._edit_defs.setStyleSheet(
            "QTextEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; padding:8px; font-size:" + str(FONT_BODY) + "px; }"
        )
        self._edit_defs.setMaximumHeight(140)
        lay.addWidget(self._edit_defs)

        self._section_title(lay, "变体词")
        self._edit_variants = QTextEdit()
        vlines = [f"{v.get('word','')}|{v.get('note','')}" for v in (word.get("variant_words") or []) if isinstance(v, dict)]
        self._edit_variants.setPlainText("\n".join(vlines))
        self._edit_variants.setPlaceholderText("每行一个：单词|说明")
        self._edit_variants.setStyleSheet(
            "QTextEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; padding:8px; font-size:" + str(FONT_BODY) + "px; }"
        )
        self._edit_variants.setMaximumHeight(90)
        lay.addWidget(self._edit_variants)

        self._section_title(lay, "近义词")
        self._edit_syns = QLineEdit()
        self._edit_syns.setText(", ".join(str(r.get("term", "")) for r in (word.get("synonym_refs") or []) if isinstance(r, dict) and r.get("term")))
        self._edit_syns.setPlaceholderText("逗号分隔")
        self._edit_syns.setStyleSheet(el_theme.dialog_input_qss())
        lay.addWidget(self._edit_syns)

        self._section_title(lay, "易混淆词")
        self._edit_conf = QLineEdit()
        self._edit_conf.setText(", ".join(str(r.get("term", "")) for r in (word.get("confusing_refs") or []) if isinstance(r, dict) and r.get("term")))
        self._edit_conf.setPlaceholderText("逗号分隔")
        self._edit_conf.setStyleSheet(el_theme.dialog_input_qss())
        lay.addWidget(self._edit_conf)

    def _build_ebbinghaus_bar(self, lay: QVBoxLayout, word: Dict[str, Any]) -> None:
        """艾宾浩斯复习进度条：用 N 个阶段节点（圆点 + 间隔天数）呈现当前复习到第几阶段。"""
        info = elm.ebbinghaus_stage_info(word)
        curve = info["curve"]
        if not curve:
            return
        rep = info["repetition"]
        n = info["stage_total"]

        self._section_title(lay, "艾宾浩斯复习进度")
        dots_row = QHBoxLayout()
        dots_row.setSpacing(4)
        for i in range(n):
            dot = QLabel("●" if i < rep else "○")
            dot.setStyleSheet(
                f"font-size:" + str(FONT_BODY) + "px; color:{'#22c55e' if i < rep else '#475569'};"
            )
            dots_row.addWidget(dot, 0)
            if i < n - 1:
                link = QLabel(f"{curve[i]}d")
                link.setStyleSheet(
                    f"font-size:" + str(FONT_XS) + "px; color:{'#22c55e' if i < rep else '#475569'};"
                )
                dots_row.addWidget(link, 0)
        dots_row.addStretch(1)
        lay.addLayout(dots_row)

        stage_txt = (
            f"已复习到第 {min(rep, n)}/{n} 阶段 · 已完成全部阶段"
            if info["is_complete"]
            else f"已复习到第 {rep}/{n} 阶段（下一间隔 {info['next_interval']} 天，方法 {info.get('method') or 1}）"
        )
        lab = QLabel(stage_txt)
        lab.setWordWrap(True)
        lab.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        lay.addWidget(lab)

    def _build_notes_section(self, lay: QVBoxLayout, word: Dict[str, Any], edit_mode: bool) -> None:
        if edit_mode:
            self._section_title(lay, "单词批注")
            tip = QLabel("提示：输入「标题：」后回车换行，标题会自动加粗变大。")
            tip.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
            lay.addWidget(tip)
            self._edit_notes = QTextEdit()
            self._edit_notes.setPlainText(str(word.get("notes", "") or ""))
            self._edit_notes.setStyleSheet(
                "QTextEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
                "border-radius:8px; padding:8px; font-size:" + str(FONT_BODY) + "px; }"
            )
            lay.addWidget(self._edit_notes, 1)
            return

        notes_text = str(word.get("notes", "") or "").strip()
        if not notes_text:
            return
        self._section_title(lay, "单词批注")
        for line in notes_text.split("\n"):
            stripped = line.strip()
            if stripped.endswith("：") or stripped.endswith(":"):
                header = QLabel(stripped)
                header.setStyleSheet(label_css(FONT_EMPH, "#93C5FD", weight=700))
                lay.addWidget(header)
            elif stripped:
                body = QLabel(stripped)
                body.setWordWrap(True)
                body.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
                lay.addWidget(body)

    # ── 右侧头部 ──────────────────────────────────────────────────────────────

    def _build_examples_header(self, lay: QVBoxLayout, word: Dict[str, Any], in_library: bool
    ) -> None:
        head_row = QHBoxLayout()
        head_row.setSpacing(8)

        self._zh_toggle_btn = self._mk_btn("关闭释义")
        self._zh_toggle_btn.clicked.connect(self._toggle_zh)
        head_row.addWidget(self._zh_toggle_btn, 0)
        head_row.addStretch(1)
        lay.addLayout(head_row)

    def _toggle_zh(self) -> None:
        self._show_zh = not self._show_zh
        zh_css = "font-size:" + str(FONT_XS) + "px; color:#94a3b8;"
        zh_hidden = "font-size:" + str(FONT_XS) + "px; color:transparent;"
        for lab in self._zh_labels:
            lab.setStyleSheet(zh_css if self._show_zh else zh_hidden)
        if self._zh_toggle_btn is not None:
            self._zh_toggle_btn.setText("关闭释义" if self._show_zh else "显示释义")

    # ── 右侧例句卡片 ──────────────────────────────────────────────────────────

    def _add_example_card(self, lay: QVBoxLayout, word_id: str, ex: Dict[str, str]) -> None:
        en = str(ex.get("en", ""))
        zh = str(ex.get("zh", ""))
        src = str(ex.get("source", ""))

        card = QFrame()
        card.setStyleSheet(
            "QFrame { background:#1e293b; border:none; border-radius:8px; padding:6px; }"
        )
        card_lay = QHBoxLayout(card)
        card_lay.setContentsMargins(10, 8, 10, 8)
        card_lay.setSpacing(10)

        left = QWidget()
        left.setStyleSheet("background:transparent;")
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(0, 0, 0, 0)
        left_lay.setSpacing(6)

        en_lab = _SelectableSentence(en)
        en_lab.word_selected.connect(self._on_example_word_selected)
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
        # 免弹窗：依赖词直接取当前单词本身
        btn_add.clicked.connect(lambda _=False, e=dict(ex): self._on_star_example(word_id, e))
        btn_row.addWidget(btn_add, 0)
        left_lay.addLayout(btn_row)

        card_lay.addWidget(left, 1)

        spk = TTSSpeakerButton(en)
        spk.setFixedSize(34, 34)
        card_lay.addWidget(spk, 0)

        lay.addWidget(card)

    def _on_star_example(self, word_id: str, example: Dict[str, str]) -> None:
        """加入精选：依赖词直接取当前单词 lemma，不再弹窗。按钮宽度不变，页面也不重画。"""
        btn = self.sender()
        if isinstance(btn, QPushButton):
            btn.setText("已精选")
            btn.setEnabled(False)
        ex = dict(example)
        ex["_dependency"] = str(self._current_word.get("lemma", "") or self._current_word.get("text", "")) if self._current_word else ""
        self.example_starred.emit(word_id, ex)

    def _on_example_word_selected(self, text: str, global_pos: Any) -> None:
        """例句卡片内划词：选中英文单词/短语后直接查词并弹窗（先 loading 再填充）。"""
        from app.apps.english_learning.unified_lookup import classify_query, QueryKind
        try:
            kind = classify_query(text)
        except Exception:
            return
        if kind not in (QueryKind.WORD, QueryKind.PHRASE, QueryKind.SENTENCE):
            return
        if not hasattr(self, "_example_popup") or self._example_popup is None:
            from app.apps.english_learning.widgets.mini_dict_popup import MiniDictPopup, invoke_owner
            self._example_popup = MiniDictPopup(self)
            self._example_popup.favorite_toggled.connect(
                lambda w, ft: (invoke_owner(self, "_on_popup_favorite", w, ft))
            )
            self._example_popup.detail_requested.connect(
                lambda w: (invoke_owner(self, "_on_popup_detail", w))
            )
        self._example_popup.lookup_and_show(text, global_pos)

    # ── 辅助 ──────────────────────────────────────────────────────────────────

    def _section_title(self, lay: QVBoxLayout, text: str) -> None:
        sec = QLabel(text)
        sec.setStyleSheet(label_css(FONT_EMPH, "#93C5FD", weight=700))
        lay.addWidget(sec)

    def _tip_label(self, text: str) -> QLabel:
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

    def _mk_star_btn(self, kind: str, active: bool) -> QPushButton:
        """收藏星标按钮：kind='yellow'(检索收藏) / 'red'(应用加强)。active 表示当前是否已选该类型。"""
        b = QPushButton("★" if active else "☆")
        b.setFixedSize(44, 44)
        b.setCursor(Qt.PointingHandCursor)
        if kind == "red":
            on_color, hover_color = "#f87171", "#f87171"
        else:
            on_color, hover_color = "#fbbf24", "#fbbf24"
        color = on_color if active else "#64748b"
        b.setStyleSheet(
            f"QPushButton {{ background:transparent; color:{color}; border:none;"
            f" font-size:" + str(FONT_H2) + "px; padding:0; margin:0; }}"
            f"QPushButton:hover {{ color:{hover_color}; }}"
        )
        return b

    def _speak_lemma(self, text: str) -> None:
        lemma = str(text or "").strip()
        if not lemma:
            return
        from app.common.tts import Speaker

        Speaker.instance().play(lemma)

    def _play_word_audio(self, stored_path: str) -> None:
        from app.common.recorder import play_stored_wav

        ok, err = play_stored_wav(stored_path)
        if not ok:
            QMessageBox.warning(self, "播放录音", err or "播放失败")

    def _set_fav_type(self, word: Dict[str, Any], fav_type: str) -> None:
        """点击黄/红星标：已选同色则取消收藏，否则切换为对应类型。

        fav_type: "yellow"(检索收藏) | "red"(应用加强)
        发射 favorite_toggled(word_id, fav_type) 或 (word_id, "")（取消）。
        """
        cur = elm.fav_type_of(word) if word.get("favorited") else ""
        if word.get("favorited") and cur == fav_type:
            self.favorite_toggled.emit(str(word.get("id", "")), "")
        else:
            self.favorite_toggled.emit(str(word.get("id", "")), fav_type)

    def _save_edit(self) -> None:
        if not self._current_word:
            return
        w = self._current_word

        if hasattr(self, "_edit_custom_chk"):
            w["custom_definition"] = self._edit_custom_chk.isChecked()
        if hasattr(self, "_edit_defs"):
            self._parse_meanings(w)
        if hasattr(self, "_edit_variants"):
            self._parse_variants(w)
        if hasattr(self, "_edit_syns"):
            self._parse_synonyms(w)
        if hasattr(self, "_edit_conf"):
            self._parse_confusing(w)
        if hasattr(self, "_edit_notes"):
            w["notes"] = self._edit_notes.toPlainText().strip()[:4000]

        elm.migrate_word_shape(w)
        self._edit_mode = False
        # 交由主窗口统一重渲染（保留例句缓存）
        self.edit_saved.emit(w)

    def _parse_meanings(self, w: Dict[str, Any]) -> None:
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
        old_exs: List[Dict[str, Any]] = []
        for m in w.get("meanings") or []:
            if isinstance(m, dict):
                for ex in m.get("examples") or []:
                    if isinstance(ex, dict):
                        old_exs.append(ex)
        if old_exs and meanings:
            meanings[0]["examples"] = old_exs
        w["meanings"] = meanings
        w["pos_summary"] = " / ".join(
            [str(m.get("pos", "")).strip() for m in meanings if isinstance(m, dict) and str(m.get("pos", "")).strip()][:4]
        )

    def _parse_variants(self, w: Dict[str, Any]) -> None:
        lines = [l.strip() for l in self._edit_variants.toPlainText().strip().splitlines() if l.strip()]
        out: List[Dict[str, Any]] = []
        for line in lines:
            if "|" in line:
                word, note = line.split("|", 1)
                out.append({"word": word.strip(), "note": note.strip()})
            else:
                out.append({"word": line, "note": ""})
        w["variant_words"] = out

    def _parse_synonyms(self, w: Dict[str, Any]) -> None:
        terms = [t.strip() for t in self._edit_syns.text().split(",") if t.strip()]
        w["synonym_refs"] = [{"term": t, "note": ""} for t in terms]

    def _parse_confusing(self, w: Dict[str, Any]) -> None:
        terms = [t.strip() for t in self._edit_conf.text().split(",") if t.strip()]
        w["confusing_refs"] = [{"term": t, "note": ""} for t in terms]

    def _show_record_dialog(self, word: Dict[str, Any]) -> None:
        dlg = RecordDialog(self)
        if dlg.exec_() == QDialog.Accepted and dlg.recorded_path:
            from app.common.data_paths import normalize_media_ref

            word["audio_path"] = normalize_media_ref(dlg.recorded_path)
            self.edit_saved.emit(word)

    def show_empty(self) -> None:
        self._clear()
        lab = QLabel("在搜索栏输入单词查询，或从左侧词库选择。")
        lab.setWordWrap(True)
        lab.setStyleSheet(label_css(FONT_XS, "#64748b", extra="padding:24px"))
        self._lay.addWidget(lab)
        self._lay.addStretch(1)

    def show_ai_result(self, text: str) -> None:
        if self._left_detail_lay is None:
            return
        card = QFrame()
        card.setStyleSheet(
            "QFrame { background:#1e293b; border:1px solid #7c3aed; border-radius:10px; }"
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        sec = QLabel("AI 解析")
        sec.setStyleSheet(label_css(FONT_EMPH, "#a78bfa", weight=700))
        lay.addWidget(sec)
        body = QLabel(text)
        body.setWordWrap(True)
        body.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        lay.addWidget(body)
        self._left_detail_lay.addWidget(card, 0)

    def _clear(self) -> None:
        while self._lay.count():
            it = self._lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
