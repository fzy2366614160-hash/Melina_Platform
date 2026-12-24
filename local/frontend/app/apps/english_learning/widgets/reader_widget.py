# -*- coding: utf-8 -*-
"""
阅读/听力 公共阅读器组件（平台版，仿 English_Component/reading_engine/common/reader）。

与 demo 的差异（按需求「摘选必要代码」改造）：
  - TTS 改用系统公共工具 app.common.tts.Speaker（进程内单例，离线 Kokoro 英文 TTS），
    不再直接依赖 reading_engine 内部的 TTSController。
  - 划词查词改用英语模块统一查词弹窗（unified_lookup + mini_dict_popup），
    选中单词时抓取有道释义并弹出迷你卡片（含「加入词库」）。
  - 新增「阅读 / 听力」双模式：
      · 阅读模式：分段渲染 + 悬浮高亮 + 段落翻译 + 划词 + 单句/全文朗读；
      · 逐句听力：上一句 / 重复本句 / 下一句，一次只读一句，读完停住；
      · 听力模式：同一套逐句游标，外加显隐原文。

对外主要方法：
  set_rows(rows) / set_segmented_text(text, translations=None, title=None) 注入内容
  set_mode("read" | "listen")                                          切换模式
  set_image_pixmap(pixmap) / hide_image()                             可选配图
  clear()
"""
from __future__ import annotations

import re
from typing import Any

from PySide2.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, Signal, QThread, QTimer

from app.common.typography import FONT_EMPH, FONT_H2, FONT_PAGE, FONT_XS, font, label_css
from PySide2.QtGui import QColor, QTextCursor, QTextBlockUserData
from PySide2.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning.theme import btn_ghost_qss, btn_primary_qss
from app.common.tts import Speaker
from app.apps.english_learning.word_ai_service import (
    is_llm_ready,
    ai_generate_reading_questions,
    ai_grade_reading_answer,
)
from .learning_events import record, READING_DONE
from .sentence_cursor import SentenceCursor, split_listen_sentences

# 段落之间的留白（用于放置悬浮按钮，避免遮挡正文；只需留出按钮高度区域）
ROW_GAP = 18


# ======================================================================
# 数据行
# ======================================================================
class ReadRow:
    __slots__ = ("text", "translation", "html")

    def __init__(self, text: str = "", translation: str = "", html: bool = False):
        self.text = text
        self.translation = translation
        self.html = html


# ======================================================================
# 段落下标标记
# ======================================================================
class _ParaData(QTextBlockUserData):
    pass


def _set_block_para(block, para: int) -> None:
    ud = _ParaData()
    ud.para = para
    block.setUserData(ud)


def _block_para(block) -> int:
    ud = block.userData()
    return getattr(ud, "para", -1) if ud is not None else -1


_MISSING = object()


def _lookup_ready(word: Any) -> bool:
    """有释义或译文才算查到。带 error 的空页是限流，不能当成词条。"""
    if not isinstance(word, dict) or str(word.get("error") or "").strip():
        return False
    if str(word.get("translation") or "").strip():
        return True
    if word.get("meanings") or word.get("examples"):
        return True
    return bool(word.get("phonetic_uk") or word.get("phonetic_us"))


def _esc(s: str) -> str:
    return (str(s or "")).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _strip_html(html: str) -> str:
    return re.sub(r"<[^>]+>", "", html or "")


class _ViewportFilter(QObject):
    def __init__(self, reader: "SegmentedReader"):
        super().__init__(reader)
        self._reader = reader

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        try:
            vp = self._reader.text_view.viewport()
        except RuntimeError:
            return False
        if obj is not vp:
            return False
        et = event.type()
        if et == QEvent.MouseMove:
            self._reader.hover_sentence_at(event.pos())
        elif et == QEvent.Leave:
            self._reader.hover_sentence_at(None)
        elif et == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            QTimer.singleShot(0, self._reader._show_selection_button)
        return False


# ======================================================================
# 翻译弹窗（原句 + 翻译）
# ======================================================================
class TranslationDialog(QDialog):
    def __init__(self, original: str, translation: str, on_speak=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("句子翻译")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<b>原句</b>"))
        ov = QTextBrowser()
        ov.setMaximumHeight(140)
        ov.setHtml(f"<p style='line-height:1.7'>{_esc(original)}</p>")
        lay.addWidget(ov)
        lay.addWidget(QLabel("<b>翻译</b>"))
        tv = QTextBrowser()
        tv.setMaximumHeight(180)
        if translation:
            tv.setHtml(f"<p style='line-height:1.7; color:#16a085'>{_esc(translation)}</p>")
        else:
            tv.setHtml("<i>（暂无翻译）</i>")
        lay.addWidget(tv)
        btns = QHBoxLayout()
        speak_btn = QPushButton("▶ 朗读本句")
        if callable(on_speak):
            speak_btn.clicked.connect(lambda: on_speak(original))
        else:
            speak_btn.setEnabled(False)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        btns.addWidget(speak_btn)
        btns.addStretch(1)
        btns.addWidget(close_btn)
        lay.addLayout(btns)


class _WrapBarLayout(QLayout):
    """控制条流式布局：一行放不下就换行，避免正文和目录被挤出横向滚动条。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setContentsMargins(8, 6, 8, 6)
        self.setSpacing(6)
        self._items: list[QLayoutItem] = []

    def addItem(self, item: QLayoutItem) -> None:  # type: ignore[override]
        self._items.append(item)

    def count(self) -> int:  # type: ignore[override]
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # type: ignore[override]
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:  # type: ignore[override]
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientations:  # type: ignore[override]
        return Qt.Orientations(Qt.Horizontal)

    def hasHeightForWidth(self) -> bool:  # type: ignore[override]
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect: QRect) -> None:  # type: ignore[override]
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self) -> QSize:  # type: ignore[override]
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # type: ignore[override]
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size.setWidth(size.width() + m.left() + m.right())
        size.setHeight(size.height() + m.top() + m.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        effective = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = effective.left()
        y = effective.top()
        line_height = 0
        spacing = self.spacing()
        for item in self._items:
            w = item.widget()
            if w is None or not w.isVisible():
                continue
            item_size = item.sizeHint()
            next_x = x + item_size.width() + spacing
            if next_x - spacing > effective.right() and line_height > 0:
                x = effective.left()
                y += line_height + spacing
                next_x = x + item_size.width() + spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), item_size))
            x = next_x
            line_height = max(line_height, item_size.height())
        if line_height <= 0:
            return m.top() + m.bottom()
        return y + line_height - rect.y() + m.bottom()


# ======================================================================
# 公共分段阅读器
# ======================================================================
class SegmentedReader(QWidget):
    """分段阅读器（平台版）：阅读/听力 双模式。"""

    info = Signal(str)
    listen_index = Signal(int, int)
    listen_done = Signal(int)
    MODE_READ = "read"
    MODE_LISTEN = "listen"
    # 阅读子模式（普通 / 速读 / 测试）
    SUB_NORMAL = "normal"
    SUB_SPEED = "speed"
    SUB_TEST = "test"

    def __init__(self, parent=None, *, word_lookup: bool = True):
        super().__init__(parent)
        self._rows: List[ReadRow] = []
        self._seg_to_row: List[int] = []
        self._hover_para = -1
        self._playing_para = -1
        self._selection_text = ""
        self._mode = self.MODE_READ
        self._submode = self.SUB_NORMAL
        self._source = None
        self._read_done_emitted = False
        self._word_lookup = word_lookup
        self._lookup_cache: Dict[str, Any] = {}  # text -> 查词结果（查询中为 None）
        self._lookup_thread = None
        self._lookup_workers: List[Any] = []
        self._listening = False
        self._listen_q: List[int] = []
        self._listen_idx = -1
        self._listen_origin = 0
        self._listen_gen = 0
        self._speaker = Speaker.instance()
        self._cursor = SentenceCursor()

        self._build_ui()
        self._speaker.state_changed.connect(self._on_speaker_state)
        self.listen_index.connect(self._on_listen_index)
        self.listen_done.connect(self._on_listen_done)

    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        # 顶部控制条
        self._bar = QFrame()
        self._bar.setObjectName("readerBar")
        self._bar.setStyleSheet(
            "QFrame#readerBar { background:#0f172a; border:1px solid #1f2937; border-radius:8px; }"
        )
        self._bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        bl = _WrapBarLayout(self._bar)

        self._karaoke = QLabel("")
        self._karaoke.setWordWrap(True)
        self._karaoke.setStyleSheet(
            "QLabel { color:#e2e8f0; font-size:" + str(FONT_EMPH) + "px; font-weight:700; padding:4px 8px; }"
        )
        self._karaoke.setVisible(False)
        root.addWidget(self._karaoke, 0)

        # 阅读子模式：普通 / 速读 / 测试
        self._sub_lbl = QLabel("阅读模式：")
        self._sub_lbl.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        self._sub_combo = QComboBox()
        self._sub_combo.addItem("普通模式", self.SUB_NORMAL)
        self._sub_combo.addItem("速读模式", self.SUB_SPEED)
        self._sub_combo.addItem("测试模式", self.SUB_TEST)
        self._sub_combo.setFixedHeight(36)
        self._sub_combo.currentIndexChanged.connect(
            lambda _: self.set_read_submode(self._sub_combo.currentData())
        )
        bl.addWidget(self._sub_lbl)
        bl.addWidget(self._sub_combo)

        # 阅读模式控件
        self._play_all = QPushButton("▶ 朗读全文")
        self._stop = QPushButton("⏹ 停止")
        self._toggle_orig = QPushButton("隐藏原文")
        for b in (self._play_all, self._stop, self._toggle_orig):
            b.setFixedHeight(36)
        self._play_all.clicked.connect(self.play_all)
        self._stop.clicked.connect(self.stop)
        self._toggle_orig.clicked.connect(self._on_toggle_orig)
        self._fill_btn = QPushButton("全屏")
        self._fill_btn.setCheckable(True)
        self._fill_btn.setFixedHeight(36)
        self._fill_btn.toggled.connect(self._on_fill_toggled)
        self._tts_note = QLabel("")
        self._tts_note.setWordWrap(True)
        self._tts_note.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        bl.addWidget(self._play_all)
        bl.addWidget(self._stop)
        bl.addWidget(self._toggle_orig)
        bl.addWidget(self._fill_btn)
        bl.addWidget(self._tts_note)
        self._on_fill = None
        self._speaker.info.connect(self._tts_note.setText)

        # 听力模式控件
        self._listen_start = QPushButton("▶ 开始听力")
        self._prev = QPushButton("⏮ 上一句")
        self._next = QPushButton("下一句 ⏭")
        self._replay = QPushButton("🔁 重播")
        for b in (self._listen_start, self._prev, self._next, self._replay):
            b.setFixedHeight(36)
        self._listen_start.clicked.connect(self._sentence_from_start)
        self._prev.clicked.connect(self._sentence_prev)
        self._next.clicked.connect(self._sentence_next)
        self._replay.clicked.connect(self._sentence_repeat)
        bl.addWidget(self._listen_start)
        bl.addWidget(self._prev)
        bl.addWidget(self._next)
        bl.addWidget(self._replay)
        root.addWidget(self._bar, 0)
        self._build_sentence_deck(root)

        # 正文：堆叠（普通正文页 / 速读页 / 测试页）
        self._content = QStackedWidget()

        # 普通页：配图 + 正文
        self._normal_page = QWidget()
        body = QHBoxLayout(self._normal_page)
        body.setContentsMargins(0, 0, 0, 0)
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        self.image_label.setFixedWidth(240)
        self.image_label.setVisible(False)
        body.addWidget(self.image_label, 0, Qt.AlignTop)

        self.text_view = QTextBrowser()
        self.text_view.setOpenExternalLinks(False)
        self.text_view.setLineWrapMode(QTextEdit.WidgetWidth)
        self.text_view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.text_view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.text_view.setStyleSheet(
            "QTextBrowser { background:#0b1220; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:8px; font-size:" + str(FONT_EMPH) + "px; }"
        )
        body.addWidget(self.text_view, 1)

        # 速读页（RSVP）
        self._speed_page = _RsvpWidget(self)
        # 测试页
        self._test_page = _ReadingTestPanel(self)

        self._content.addWidget(self._normal_page)
        self._content.addWidget(self._speed_page)
        self._content.addWidget(self._test_page)
        root.addWidget(self._content, 1)

        # 悬浮 / 划词 浮层（挂 viewport）
        self._vp_filter = _ViewportFilter(self)
        self.text_view.viewport().installEventFilter(self._vp_filter)
        self.text_view.viewport().setMouseTracking(True)

        # 悬浮段工具条
        self._sentence_bar = QWidget(self.text_view.viewport())
        self._sentence_bar.setObjectName("sentenceBar")
        self._sentence_bar.setStyleSheet(
            "#sentenceBar { background:#1e293b; border:1px solid #475569; border-radius:6px; }"
        )
        sbl = QHBoxLayout(self._sentence_bar)
        sbl.setContentsMargins(4, 2, 4, 2)
        sbl.setSpacing(4)
        self._bar_play_one = QPushButton("▶ 播放本段")
        self._bar_play_one.setFixedHeight(26)
        self._bar_play_one.setStyleSheet(
            "QPushButton { background:#334155; color:#e2e8f0; border:none; border-radius:5px;"
            " font-size:" + str(FONT_XS) + "px; padding:2px 8px; }"
            "QPushButton:hover { background:#475569; }"
        )
        self._bar_play_from = QPushButton("从这句开始")
        self._bar_play_from.setFixedHeight(26)
        self._bar_play_from.setStyleSheet(
            "QPushButton { background:#334155; color:#e2e8f0; border:none; border-radius:5px;"
            " font-size:" + str(FONT_XS) + "px; padding:2px 8px; }"
            "QPushButton:hover { background:#475569; }"
        )
        self._bar_play_one.clicked.connect(self._play_hover_sentence)
        self._bar_play_from.clicked.connect(self._play_from_hover_sentence)
        sbl.addWidget(self._bar_play_one)
        sbl.addWidget(self._bar_play_from)
        self._sentence_bar.adjustSize()
        self._sentence_bar.setVisible(False)
        self._sentence_bar.installEventFilter(self)

        # 左缘翻译按钮
        self._translate_btn = QPushButton("翻译")
        self._translate_btn.setObjectName("translateBtn")
        self._translate_btn.setFixedSize(52, 26)
        self._translate_btn.setStyleSheet(
            "QPushButton#translateBtn { background:#1e293b; color:#93c5fd;"
            " border:1px solid #475569; border-radius:6px; font-size:" + str(FONT_XS) + "px; padding:2px 8px; }"
        )
        self._translate_btn.clicked.connect(self._on_translate_clicked)
        self._translate_btn.setParent(self.text_view.viewport())
        self._translate_btn.setVisible(False)
        self._translate_btn.installEventFilter(self)

        # 划词朗读图标
        self._speaker_icon = QPushButton("🔊")
        self._speaker_icon.setObjectName("spkIcon")
        self._speaker_icon.setFixedSize(26, 26)
        self._speaker_icon.setStyleSheet(
            "QPushButton#spkIcon { background:#2563eb; color:#fff; border:none;"
            " border-radius:13px; font-size:" + str(FONT_XS) + "px; }"
        )
        self._speaker_icon.setToolTip("查询选中的单词、短语或句子")
        self._speaker_icon.setFocusPolicy(Qt.NoFocus)
        self._speaker_icon.clicked.connect(self._on_speaker_icon_clicked)
        self._speaker_icon.setParent(self.text_view.viewport())
        self._speaker_icon.installEventFilter(self)
        self._speaker_icon.setVisible(False)

        self.text_view.selectionChanged.connect(self._on_selection_changed)

        self.set_mode(self.MODE_READ)
        self._show_deck_idle()

    def _build_sentence_deck(self, root: QVBoxLayout) -> None:
        """逐句听力台。一次只停在一句上，读完不自动往下走。"""
        self._deck = QFrame()
        self._deck.setObjectName("SentenceDeck")
        self._deck.setStyleSheet(
            "#SentenceDeck { background:#111c33; border:1px solid #334155; border-radius:12px; }"
        )
        lay = QVBoxLayout(self._deck)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        self._deck_meta = QLabel("共 0 句")
        self._deck_meta.setStyleSheet(label_css(FONT_XS, "#93C5FD"))
        lay.addWidget(self._deck_meta)

        self._deck_text = QLabel("点「下一句」，只朗读这一句。")
        self._deck_text.setWordWrap(True)
        self._deck_text.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._deck_text.setFont(font(FONT_H2))
        self._deck_text.setStyleSheet(label_css(FONT_H2, "#F8FAFC"))
        self._deck_text.setMinimumHeight(int(FONT_H2 * 1.6 * 2 + 8))
        lay.addWidget(self._deck_text)

        row = QHBoxLayout()
        row.setSpacing(8)
        ghost = btn_ghost_qss() + "QPushButton:disabled { color:#64748b; background:#1e293b; }"
        self._deck_prev = QPushButton("上一句")
        self._deck_repeat = QPushButton("重复本句")
        self._deck_next = QPushButton("下一句")
        self._deck_prev.setStyleSheet(ghost)
        self._deck_repeat.setStyleSheet(ghost)
        self._deck_next.setStyleSheet(btn_primary_qss())
        self._deck_prev.clicked.connect(self._sentence_prev)
        self._deck_repeat.clicked.connect(self._sentence_repeat)
        self._deck_next.clicked.connect(self._sentence_next)
        row.addWidget(self._deck_prev, 1)
        row.addWidget(self._deck_repeat, 1)
        row.addWidget(self._deck_next, 1)
        lay.addLayout(row)

        self._deck_hint = QLabel("上一句、重复本句、下一句都只动一句，读完会停住。")
        self._deck_hint.setWordWrap(True)
        self._deck_hint.setStyleSheet(label_css(FONT_XS, "#94A3B8"))
        lay.addWidget(self._deck_hint)
        root.addWidget(self._deck, 0)

    # ------------------------------------------------------------------
    # 模式切换
    # ------------------------------------------------------------------
    def set_mode(self, mode: str) -> None:
        self._mode = mode if mode in (self.MODE_READ, self.MODE_LISTEN) else self.MODE_READ
        is_listen = self._mode == self.MODE_LISTEN
        self._karaoke.setVisible(is_listen)
        self._listen_start.setVisible(is_listen)
        self._prev.setVisible(is_listen)
        self._next.setVisible(is_listen)
        self._replay.setVisible(is_listen)
        self._play_all.setVisible(not is_listen)
        self._toggle_orig.setVisible(not is_listen)
        self._deck.setVisible(is_listen)
        # 阅读子模式控件仅在「阅读模式」可见
        self._sub_lbl.setVisible(not is_listen)
        self._sub_combo.setVisible(not is_listen)
        self._stop.setVisible(True)
        self._tts_note.setVisible(True)
        self._fill_btn.setVisible(True)
        if self._fill_btn.isChecked():
            self._apply_fill_chrome(True)
            return
        if is_listen:
            self._toggle_orig.setText("隐藏原文")
            self.text_view.setVisible(True)
            self._content.setCurrentWidget(self._normal_page)
        else:
            self.stop()
            self._karaoke.setText("")
            self._apply_submode()
        lay = self._bar.layout()
        if lay is not None:
            lay.invalidate()
        self._bar.updateGeometry()
        if not is_listen and self._mode == self.MODE_READ:
            pass

    @property
    def mode(self) -> str:
        return self._mode

    # ------------------------------------------------------------------
    # 阅读子模式（普通 / 速读 / 测试）
    # ------------------------------------------------------------------
    def set_read_submode(self, sub: str) -> None:
        if sub not in (self.SUB_NORMAL, self.SUB_SPEED, self.SUB_TEST):
            sub = self.SUB_NORMAL
        self._submode = sub
        idx = self._sub_combo.findData(sub)
        if idx >= 0:
            self._sub_combo.setCurrentIndex(idx)
        self._apply_submode()

    def _apply_submode(self) -> None:
        """根据当前子模式切换内容页，并在进入测试模式时记一次阅读完成。"""
        if self._mode != self.MODE_READ:
            return
        if self._submode == self.SUB_SPEED:
            self._speed_page.refresh()
            self._content.setCurrentWidget(self._speed_page)
        elif self._submode == self.SUB_TEST:
            self._test_page.refresh()
            self._content.setCurrentWidget(self._test_page)
            self._emit_reading_done()
        else:
            self._content.setCurrentWidget(self._normal_page)

    def _emit_reading_done(self) -> None:
        """进入测试模式即视为「已阅读完该文」，记一次阅读（去重）。"""
        if self._read_done_emitted:
            return
        self._read_done_emitted = True
        record(READING_DONE, meta={"source": self._source or "news"})

    # ------------------------------------------------------------------
    # 内容注入
    # ------------------------------------------------------------------
    def set_rows(self, rows, title: str = None, source: str = None) -> None:
        self._rows = list(rows)
        self._source = source
        self._read_done_emitted = False
        self._hover_para = -1
        self._playing_para = -1
        self._listening = False
        self._listen_q = []
        self.stop()
        head = f"<h3 style='color:#60a5fa'>{_esc(title)}</h3>" if title else ""
        paras = "".join(self._row_html(r) for r in self._rows)
        self.text_view.setHtml(head + paras if paras else head + "<i>（暂无内容）</i>")
        self._mark_rows()
        # 重置为普通模式（新文章）
        self._submode = self.SUB_NORMAL
        self._sub_combo.setCurrentIndex(self._sub_combo.findData(self.SUB_NORMAL))
        self._test_page.reset_for_new_article()
        self._apply_submode()
        self._rebuild_sentence_cursor()

    def set_segmented_text(self, text, translations=None, title=None, source=None) -> None:
        lines = [ln.strip() for ln in (text or "").split("\n") if ln.strip()]
        if translations:
            rows = [
                ReadRow(text=ln, translation=(translations[i] if i < len(translations) else ""))
                for i, ln in enumerate(lines)
            ]
        else:
            rows = [ReadRow(text=ln) for ln in lines]
        self.set_rows(rows, title=title, source=source)

    def _article_text(self) -> str:
        """拼接去标签后的纯文本正文，供速读/测试使用。"""
        return "\n".join(_strip_html(r.text) for r in self._rows)

    def set_loading(self, msg: str = "加载中...") -> None:
        self._rows = []
        self._seg_to_row = []
        self.stop()
        self._cursor.reset([])
        self._show_deck_idle()
        self.text_view.setHtml(f"<i>{_esc(msg)}</i>")

    def clear(self) -> None:
        self.set_rows([])

    def set_image_pixmap(self, pixmap) -> None:
        if pixmap is None or pixmap.isNull():
            self.hide_image()
            return
        self.image_label.setPixmap(pixmap.scaledToWidth(240, Qt.SmoothTransformation))
        self.image_label.setVisible(True)

    def hide_image(self) -> None:
        self.image_label.clear()
        self.image_label.setVisible(False)

    # ------------------------------------------------------------------
    # 段落渲染
    # ------------------------------------------------------------------
    @staticmethod
    def _row_html(row: ReadRow) -> str:
        inner = row.text if row.html else _esc(row.text)
        tag = "div" if row.html else "p"
        return (f"<{tag} style='line-height:1.5; margin:0 0 {ROW_GAP}px 0;"
                f"padding:7px 6px 7px 44px'>{inner}</{tag}>")

    def _mark_rows(self) -> None:
        if not self._rows:
            return
        doc = self.text_view.document()
        idx = 0
        block = doc.begin()
        first = True
        while block.isValid():
            if first:
                first = False
            else:
                _set_block_para(block, idx)
                idx += 1
            block = block.next()

    def _para_block(self, para: int):
        doc = self.text_view.document()
        block = doc.begin()
        while block.isValid():
            if _block_para(block) == para:
                return block
            block = block.next()
        return None

    def _para_at_pos(self, pos) -> int:
        """段与段之间的空白属于上面那段，不算悬浮在下一段上。"""
        if not self._rows or pos is None:
            return -1
        doc = self.text_view.document()
        layout = doc.documentLayout()
        y = float(pos.y()) + float(self.text_view.verticalScrollBar().value())
        spans = []
        block = doc.begin()
        while block.isValid():
            para = _block_para(block)
            if para >= 0:
                rect = layout.blockBoundingRect(block)
                bl = block.layout()
                if bl is not None and bl.lineCount() > 0:
                    text_top = float(rect.top()) + float(bl.lineAt(0).y())
                else:
                    text_top = float(rect.top())
                spans.append((para, text_top))
            block = block.next()
        if not spans:
            return -1
        for i, (para, text_top) in enumerate(spans):
            end = spans[i + 1][1] if i + 1 < len(spans) else text_top + 100000.0
            if text_top <= y < end:
                return para
        if y >= spans[-1][1]:
            return spans[-1][0]
        return -1

    # ------------------------------------------------------------------
    # 悬浮 / 翻译 / 划词
    # ------------------------------------------------------------------
    def hover_sentence_at(self, pos) -> None:
        para = self._para_at_pos(pos) if pos is not None else -1
        if para == self._hover_para:
            return
        if self._hover_para >= 0 and self._hover_para != self._playing_para:
            self._set_para_bg(self._hover_para, None)
        self._hover_para = para
        if para >= 0:
            if para != self._playing_para:
                self._set_para_bg(para, "#1b2942")
            self._show_sentence_bar(para)
            self._show_translate_btn(para)
        else:
            self._sentence_bar.setVisible(False)
            self._translate_btn.setVisible(False)

    def _show_translate_btn(self, para: int) -> None:
        block = self._para_block(para)
        if block is None:
            self._translate_btn.setVisible(False)
            return
        rect = self.text_view.document().documentLayout().blockBoundingRect(block)
        scroll = self.text_view.verticalScrollBar().value()
        # 放在段落下方的留白（margin）里，避免遮挡正文
        y = int(rect.bottom()) - scroll + max(0, (ROW_GAP - self._translate_btn.height()) // 2)
        self._translate_btn.move(2, max(0, y))
        self._translate_btn.setVisible(True)
        self._translate_btn.raise_()

    def _on_translate_clicked(self) -> None:
        self._open_translation(self._hover_para)

    def _open_translation(self, para: int) -> None:
        if para < 0 or para >= len(self._rows):
            return
        row = self._rows[para]
        dlg = TranslationDialog(row.text, row.translation,
                                on_speak=lambda t: self._speaker.play(t), parent=self)
        dlg.exec_()

    def _show_sentence_bar(self, para: int) -> None:
        block = self._para_block(para)
        if block is None:
            self._sentence_bar.setVisible(False)
            return
        rect = self.text_view.document().documentLayout().blockBoundingRect(block)
        vp = self.text_view.viewport()
        x = max(0, vp.width() - self._sentence_bar.width() - 6)
        # 放在段落下方的留白（margin）里，避免遮挡正文
        y = int(rect.bottom()) - self.text_view.verticalScrollBar().value() + max(
            0, (ROW_GAP - self._sentence_bar.height()) // 2
        )
        self._sentence_bar.move(x, max(0, y))
        self._sentence_bar.setVisible(True)
        self._sentence_bar.raise_()

    def _play_hover_sentence(self) -> None:
        if 0 <= self._hover_para < len(self._rows):
            self._speaker.play(self._rows[self._hover_para].text)

    def _play_from_hover_sentence(self) -> None:
        if self._hover_para < 0:
            return
        self._play_step(self._cursor.jump_row(self._hover_para))

    def _on_selection_changed(self) -> None:
        cursor = self.text_view.textCursor()
        if cursor.hasSelection():
            text = cursor.selectedText().replace("\u2029", " ").strip()
            if text:
                from app.apps.english_learning.unified_lookup import normalize_lookup_text

                self._selection_text = normalize_lookup_text(text)
                if QApplication.mouseButtons() & Qt.LeftButton:
                    self._speaker_icon.setVisible(False)
                    return
                self._show_speaker_icon(cursor)
                return
        if self._speaker_icon.underMouse():
            return
        self._selection_text = ""
        self._speaker_icon.setVisible(False)

    def _show_selection_button(self) -> None:
        """松手之后才把查询按钮放出来，拖动过程中不查。"""
        cursor = self.text_view.textCursor()
        if not cursor.hasSelection():
            return
        text = cursor.selectedText().replace("\u2029", " ").strip()
        if not text:
            return
        from app.apps.english_learning.unified_lookup import normalize_lookup_text

        self._selection_text = normalize_lookup_text(text)
        self._show_speaker_icon(cursor)

    def _show_speaker_icon(self, cursor) -> None:
        end_cursor = self.text_view.textCursor()
        end_cursor.setPosition(cursor.selectionEnd())
        rect = self.text_view.cursorRect(end_cursor)
        vp = self.text_view.viewport()
        icon_w = self._speaker_icon.width()
        icon_h = self._speaker_icon.height()
        x = rect.right() + 4
        y = rect.top() - icon_h - 4
        if y < 0:
            y = rect.bottom() + 4
        if x + icon_w > vp.width():
            x = vp.width() - icon_w - 2
        self._speaker_icon.move(max(2, x), max(0, min(y, vp.height() - icon_h - 2)))
        self._speaker_icon.setVisible(True)
        self._speaker_icon.raise_()

    def _on_speaker_icon_clicked(self) -> None:
        text = self._selection_text.strip()
        if not text:
            return
        self._speaker_icon.setVisible(False)
        if self._word_lookup:
            self._reveal_popup(text)
            return
        self._speaker.play(text)

    def _reveal_popup(self, text: str) -> None:
        """点击/悬浮喇叭图标时展示弹窗：查词已完成则直接显示，未完成则显示 loading。"""
        text = text.strip()
        if not text:
            return
        if not hasattr(self, "_mini_popup") or self._mini_popup is None:
            from app.apps.english_learning.widgets.mini_dict_popup import MiniDictPopup, invoke_owner
            self._mini_popup = MiniDictPopup(self)
            self._mini_popup.favorite_toggled.connect(
                lambda w, ft: (invoke_owner(self, "_on_popup_favorite", w, ft))
            )
            self._mini_popup.detail_requested.connect(
                lambda w: (invoke_owner(self, "_on_popup_detail", w))
            )
        popup = self._mini_popup
        gp = self._speaker_icon.mapToGlobal(self._speaker_icon.rect().bottomLeft())
        res = self._lookup_cache.get(text)
        if _lookup_ready(res):
            self._show_lookup_result(popup, text, res, gp)
            return
        # 没有查到、上次失败、或还在查：都重新走查询。失败结果不能留在缓存里，
        # 否则下次划同一个词会立刻显示「没搜到」，请求根本不会发出去。
        self._start_lookup(text, force=not _lookup_ready(res) and res is not None)
        popup.show_loading(text, gp)

    def _show_lookup_result(self, popup, text: str, word: Dict[str, Any], pos) -> None:
        if word.get("meanings") or word.get("examples") or word.get("phonetic_uk") or word.get("phonetic_us"):
            popup.show_word(word, pos)
            return
        popup.show_translation(text, str(word.get("translation") or ""), pos)

    def _start_lookup(self, text: str, force: bool = False) -> None:
        """点查询按钮后才查。线程留在列表里，划多个词时不会把还在跑的线程丢掉。"""
        text = text.strip()
        if not text:
            return
        cached = self._lookup_cache.get(text, _MISSING)
        if cached is None and not force:
            return
        if _lookup_ready(cached):
            return
        self._lookup_cache[text] = None
        from reading_engine.common.worker import Worker
        from app.apps.english_learning.vocab_crawler import lookup_reader_selection

        worker = Worker(lookup_reader_selection, text)
        worker.setParent(self)
        self._lookup_workers.append(worker)
        self._lookup_thread = worker
        worker.finished_ok.connect(lambda payload, key=text, w=worker: self._finish_lookup(key, payload, w))
        worker.failed.connect(lambda _e, key=text, w=worker: self._finish_lookup(key, None, w))
        worker.start()

    def _finish_lookup(self, text: str, word: Any, worker) -> None:
        self._on_lookup_done(text, word)
        if worker in self._lookup_workers:
            self._lookup_workers.remove(worker)
        worker.deleteLater()

    def _on_lookup_done(self, text: str, word: Any) -> None:
        if _lookup_ready(word):
            self._lookup_cache[text] = word
        else:
            self._lookup_cache.pop(text, None)
        popup = getattr(self, "_mini_popup", None)
        if popup is not None and popup.is_loading_for(text):
            if _lookup_ready(word):
                self._show_lookup_result(popup, text, word, popup._last_pos)
            else:
                reason = str(word.get("error") or "") if isinstance(word, dict) else ""
                popup.show_not_found(text, reason)

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Leave:
            if obj is self._sentence_bar:
                self._sentence_bar.setVisible(False)
            elif obj is self._translate_btn:
                self._translate_btn.setVisible(False)
        return super().eventFilter(obj, event)

    def _set_para_bg(self, para: int, color: str | None) -> None:
        block = self._para_block(para)
        if block is None:
            return
        cursor = QTextCursor(block)
        fmt = cursor.blockFormat()
        if color:
            fmt.setBackground(QColor(color))
        else:
            fmt.clearBackground()
        cursor.setBlockFormat(fmt)

    # ------------------------------------------------------------------
    # 朗读（阅读模式：全文）
    # ------------------------------------------------------------------
    def set_fill_handler(self, handler) -> None:
        """章节页额外收起自己的目录或标题栏。"""
        self._on_fill = handler

    def _apply_fill_chrome(self, on: bool) -> None:
        """全屏只留退出按钮，模式、朗读和提示都让给正文。"""
        is_listen = self._mode == self.MODE_LISTEN
        if on:
            for widget in (
                self._karaoke,
                self._sub_lbl,
                self._sub_combo,
                self._play_all,
                self._stop,
                self._toggle_orig,
                self._tts_note,
                self._listen_start,
                self._prev,
                self._next,
                self._replay,
                self._deck,
            ):
                widget.setVisible(False)
            self._bar.setStyleSheet(
                "QFrame#readerBar { background:transparent; border:none; }"
            )
        else:
            self._bar.setStyleSheet(
                "QFrame#readerBar { background:#0f172a; border:1px solid #1f2937; border-radius:8px; }"
            )
            self._karaoke.setVisible(is_listen)
            self._listen_start.setVisible(is_listen)
            self._prev.setVisible(is_listen)
            self._next.setVisible(is_listen)
            self._replay.setVisible(is_listen)
            self._play_all.setVisible(not is_listen)
            self._toggle_orig.setVisible(not is_listen)
            self._sub_lbl.setVisible(not is_listen)
            self._sub_combo.setVisible(not is_listen)
            self._stop.setVisible(True)
            self._tts_note.setVisible(True)
            self._deck.setVisible(is_listen)
        self._fill_btn.setVisible(True)
        lay = self._bar.layout()
        if lay is not None:
            lay.invalidate()
        self._bar.updateGeometry()
        self.updateGeometry()

    def set_filled(self, on: bool) -> None:
        self._fill_btn.blockSignals(True)
        self._fill_btn.setChecked(bool(on))
        self._fill_btn.setText("退出全屏" if on else "全屏")
        self._fill_btn.blockSignals(False)
        self._apply_fill_chrome(bool(on))
        if not on:
            from app.apps.english_learning.widgets.reading_app import request_reader_fill

            request_reader_fill(self, False)
            if callable(self._on_fill):
                self._on_fill(False)

    def _on_fill_toggled(self, on: bool) -> None:
        self._fill_btn.setText("退出全屏" if on else "全屏")
        self._apply_fill_chrome(bool(on))
        from app.apps.english_learning.widgets.reading_app import request_reader_fill

        request_reader_fill(self, on)
        if callable(self._on_fill):
            self._on_fill(on)

    def play_all(self) -> None:
        if not self._rows:
            self._tts_note.setText("当前章节没有可朗读的正文")
            return
        self._tts_note.setText("正在准备朗读…")
        self._start_listen_from(0)

    def stop(self) -> None:
        self._listening = False
        self._listen_q = []
        self._listen_idx = -1
        self._speaker.stop()
        if self._playing_para >= 0:
            self._set_para_bg(self._playing_para, None)
        self._playing_para = -1
        self._karaoke.setText("")
        self.text_view.setExtraSelections([])

    # ------------------------------------------------------------------
    # 逐句听力：一次一句。全文朗读仍按段连续播出。
    # ------------------------------------------------------------------
    def _rebuild_sentence_cursor(self) -> None:
        pairs = []
        for index, row in enumerate(self._rows):
            plain = _strip_html(row.text) if row.html else row.text
            for sentence in split_listen_sentences(plain):
                pairs.append((index, sentence))
        self._cursor.reset(pairs)
        self._show_deck_idle()

    def _show_deck_idle(self) -> None:
        total = len(self._cursor)
        if total <= 0:
            self._deck_meta.setText("还没有正文")
            self._deck_text.setText("打开一章小说、一篇新闻或专题后，从第一句开始听。")
        else:
            self._deck_meta.setText(f"共 {total} 句")
            self._deck_text.setText("点「下一句」，从第一句开始。读完会停住，不会自动往下。")
        self._deck_hint.setText("上一句、重复本句、下一句都只动一句。")
        self._sync_deck_buttons()

    def _sync_deck_buttons(self) -> None:
        total = len(self._cursor)
        index = self._cursor.index
        can_prev = total > 0 and index > 0
        can_next = total > 0 and index + 1 < total
        can_repeat = total > 0 and index >= 0
        self._deck_prev.setEnabled(can_prev)
        self._deck_next.setEnabled(can_next)
        self._deck_repeat.setEnabled(can_repeat)
        self._prev.setEnabled(can_prev)
        self._next.setEnabled(can_next)
        self._replay.setEnabled(can_repeat)

    def current_sentence_text(self) -> str:
        step = self._cursor.current()
        return step.text if step is not None else ""

    def set_transcript_hidden(self, hidden: bool) -> None:
        hidden = bool(hidden)
        self.text_view.setVisible(not hidden)
        self._deck_text.setVisible(not hidden)
        if hidden:
            self._sentence_bar.setVisible(False)
            self._translate_btn.setVisible(False)

    def _sentence_from_start(self) -> None:
        self._cursor.index = -1
        self._play_step(self._cursor.next())

    def _sentence_next(self) -> None:
        self._play_step(self._cursor.next())

    def _sentence_prev(self) -> None:
        self._play_step(self._cursor.prev())

    def _sentence_repeat(self) -> None:
        self._play_step(self._cursor.repeat())

    def _play_step(self, step) -> None:
        self._listen_gen += 1
        self._listening = False
        if step is None:
            if self._cursor.index >= 0 and len(self._cursor) and self._cursor.index >= len(self._cursor) - 1:
                self._deck_hint.setText("已经是最后一句。")
            self._sync_deck_buttons()
            return
        self._speaker.play(step.text)
        self._highlight_listen(step.row, sentence=step.text)
        self._deck_text.setText(step.text)
        self._deck_meta.setText(f"第 {step.index + 1} / {step.total} 句")
        self._deck_hint.setText("这一句读完会停住。")
        self._sync_deck_buttons()

    def start_listen(self) -> None:
        if not self._rows:
            return
        self._start_listen_from(0)

    def _start_listen_from(self, start: int) -> None:
        if not self._rows or start < 0 or start >= len(self._rows):
            return
        self._listen_gen += 1
        gen = self._listen_gen
        self._listen_origin = start
        self._listening = True
        self._listen_q = []
        self._listen_idx = start
        self._highlight_listen(start)
        texts = [self._rows[i].text for i in range(start, len(self._rows))]
        if not any(str(t).strip() for t in texts):
            self._listening = False
            self._tts_note.setText("当前章节没有可朗读的正文")
            return
        self._tts_note.setText("正在准备朗读…")
        self._speaker.play_sequence(
            texts,
            on_index=lambda i, g=gen: self.listen_index.emit(g, int(i)),
            on_done=lambda g=gen: self.listen_done.emit(g),
        )

    def _on_listen_index(self, gen: int, index: int) -> None:
        if gen != self._listen_gen or not self._listening:
            return
        if self._tts_note.text().startswith("正在准备"):
            self._tts_note.setText("")
        idx = self._listen_origin + int(index)
        if not (0 <= idx < len(self._rows)):
            return
        if idx == self._listen_idx and self._playing_para == idx:
            return
        self._listen_idx = idx
        self._highlight_listen(idx)

    def _highlight_listen(self, idx: int, sentence: str | None = None) -> None:
        if self._playing_para >= 0 and self._playing_para != self._hover_para:
            self._set_para_bg(self._playing_para, None)
        self._playing_para = idx
        if idx < 0 or idx >= len(self._rows):
            return
        self._set_para_bg(idx, "#172554" if sentence else "#1e3a8a")
        row = self._rows[idx]
        plain = _strip_html(row.text) if row.html else row.text
        self._karaoke.setText(sentence if sentence is not None else plain)
        if sentence:
            self._mark_sentence(idx, sentence)
        else:
            self.text_view.setExtraSelections([])
            block = self._para_block(idx)
            if block is not None:
                self.text_view.setTextCursor(QTextCursor(block))
                self.text_view.ensureCursorVisible()
        if sentence is None and plain:
            self._deck_meta.setText(f"连续朗读 · 第 {idx + 1} / {len(self._rows)} 段")
            self._deck_text.setText(plain)
            self._deck_hint.setText("这是整段连读。一句一句听，用下面的「下一句」。")

    def _mark_sentence(self, row: int, sentence: str) -> None:
        """在段落里只点亮当前这一句。"""
        block = self._para_block(row)
        if block is None or not sentence:
            self.text_view.setExtraSelections([])
            return
        text = block.text()
        start = text.find(sentence)
        if start < 0:
            start = text.find(sentence[:48])
        if start < 0:
            self.text_view.setExtraSelections([])
            return
        length = min(len(sentence), max(0, len(text) - start))
        cursor = QTextCursor(block)
        cursor.setPosition(block.position() + start)
        cursor.setPosition(block.position() + start + length, QTextCursor.KeepAnchor)
        selection = QTextEdit.ExtraSelection()
        selection.cursor = cursor
        selection.format.setBackground(QColor("#1d4ed8"))
        selection.format.setForeground(QColor("#f8fafc"))
        self.text_view.setExtraSelections([selection])
        anchor = QTextCursor(block)
        anchor.setPosition(block.position() + start)
        self.text_view.setTextCursor(anchor)
        self.text_view.ensureCursorVisible()

    def _step_listen(self, delta: int) -> None:
        if delta < 0:
            self._sentence_prev()
        elif delta > 0:
            self._sentence_next()

    def _replay_current(self) -> None:
        self._sentence_repeat()

    def _on_listen_done(self, gen: int) -> None:
        if gen == self._listen_gen:
            self._listening = False
            self._deck_hint.setText("这一章已经连读完。")

    def _on_speaker_state(self, state: str) -> None:
        if state == "failed":
            self._listening = False

    def _on_toggle_orig(self) -> None:
        visible = self.text_view.isVisible()
        self.text_view.setVisible(not visible)
        self._toggle_orig.setText("显示原文" if visible else "隐藏原文")

    # ------------------------------------------------------------------
    def current_title(self) -> str:
        return ""


# ======================================================================
# 速读模式（RSVP：逐词/逐组快速闪现）
# ======================================================================
class _RsvpWidget(QWidget):
    def __init__(self, reader: "SegmentedReader"):
        super().__init__(reader)
        self._reader = reader
        self._words: List[str] = []
        self._idx = 0
        self._wpm = 350
        self._chunk = 2
        self._playing = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)

        self._word_lbl = QLabel("（进入速读模式后点击下方「开始」）")
        self._word_lbl.setAlignment(Qt.AlignCenter)
        self._word_lbl.setStyleSheet(
            "QLabel { "
            + label_css(FONT_PAGE, "#e2e8f0", weight=700, extra="padding:16px 12px;")
            + " background:#0b1220; border:1px solid #334155; border-radius:12px; }"
        )
        root.addWidget(self._word_lbl, 1)

        self._prog = QLabel("")
        self._prog.setAlignment(Qt.AlignCenter)
        self._prog.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        root.addWidget(self._prog)

        ctl = QHBoxLayout()
        ctl.setSpacing(10)
        self._start_btn = QPushButton("▶ 开始")
        self._start_btn.setFixedHeight(34)
        self._start_btn.clicked.connect(self._toggle)
        self._stop_btn = QPushButton("⏹ 停止")
        self._stop_btn.setFixedHeight(34)
        self._stop_btn.clicked.connect(self._reset)
        ctl.addWidget(self._start_btn)
        ctl.addWidget(self._stop_btn)

        self._wpm_slider = QSlider(Qt.Horizontal)
        self._wpm_slider.setRange(150, 800)
        self._wpm_slider.setValue(self._wpm)
        self._wpm_slider.setFixedWidth(160)
        self._wpm_slider.valueChanged.connect(self._on_wpm)
        self._wpm_lbl = QLabel(f"速度 {self._wpm} wpm")
        self._wpm_lbl.setStyleSheet("QLabel { color:#94a3b8; }")
        ctl.addWidget(QLabel("速度"))
        ctl.addWidget(self._wpm_slider)
        ctl.addWidget(self._wpm_lbl)

        self._chunk_slider = QSlider(Qt.Horizontal)
        self._chunk_slider.setRange(1, 4)
        self._chunk_slider.setValue(self._chunk)
        self._chunk_slider.setFixedWidth(120)
        self._chunk_slider.valueChanged.connect(self._on_chunk)
        self._chunk_lbl = QLabel(f"每组 {self._chunk} 词")
        self._chunk_lbl.setStyleSheet("QLabel { color:#94a3b8; }")
        ctl.addWidget(QLabel("每组"))
        ctl.addWidget(self._chunk_slider)
        ctl.addWidget(self._chunk_lbl)
        ctl.addStretch(1)
        root.addLayout(ctl)

    def refresh(self) -> None:
        self._reset()
        text = self._reader._article_text()
        toks = re.findall(r"[A-Za-z0-9'’\-]+|[^\sA-Za-z0-9'’\-]", text)
        self._words = toks
        if not self._words:
            self._word_lbl.setText("（当前文章没有可速读的文本）")
            self._prog.setText("")
        else:
            self._word_lbl.setText("准备就绪，点击「开始」")
            self._prog.setText(f"共 {len(self._words)} 个词")

    def _on_wpm(self, v: int) -> None:
        self._wpm = v
        self._wpm_lbl.setText(f"速度 {v} wpm")

    def _on_chunk(self, v: int) -> None:
        self._chunk = v
        self._chunk_lbl.setText(f"每组 {v} 词")

    def _toggle(self) -> None:
        if self._playing:
            self._pause()
        else:
            self._play()

    def _play(self) -> None:
        if not self._words:
            return
        if self._idx >= len(self._words):
            self._idx = 0
        self._playing = True
        self._start_btn.setText("⏸ 暂停")
        self._timer.start(max(40, int(60000 / self._wpm * self._chunk)))

    def _pause(self) -> None:
        self._playing = False
        self._start_btn.setText("▶ 开始")
        self._timer.stop()

    def _reset(self) -> None:
        self._pause()
        self._idx = 0
        self._start_btn.setText("▶ 开始")
        if self._words:
            self._word_lbl.setText("准备就绪，点击「开始」")
            self._prog.setText(f"共 {len(self._words)} 个词")
        else:
            self._word_lbl.setText("（当前文章没有可速读的文本）")
            self._prog.setText("")

    def _tick(self) -> None:
        if self._idx >= len(self._words):
            self._reset()
            return
        chunk = self._words[self._idx: self._idx + self._chunk]
        self._word_lbl.setText(" ".join(chunk))
        self._prog.setText(f"{self._idx + 1} / {len(self._words)}")
        self._idx += self._chunk


# ======================================================================
# 测试模式：异步生成阅读理解题 + 主观批改
# ======================================================================
class _QuestionGenWorker(QThread):
    finished = Signal(list)
    error = Signal(str)

    def __init__(self, text: str, num: int):
        super().__init__()
        self._text = text
        self._num = num

    def run(self) -> None:
        try:
            self.finished.emit(ai_generate_reading_questions(self._text, self._num))
        except Exception as e:  # noqa: BLE001
            self.error.emit(str(e))


class _GradeWorker(QThread):
    finished = Signal(list)  # list of {"score":int,"comment":str}
    error = Signal(str)

    def __init__(self, items: List[Dict[str, Any]]):
        super().__init__()
        self._items = items

    def run(self) -> None:
        try:
            out = []
            for it in self._items:
                out.append(ai_grade_reading_answer(it["q"], it["ref"], it["ans"]))
            self.finished.emit(out)
        except Exception as e:  # noqa: BLE001
            self.error.emit(str(e))


class _ReadingTestPanel(QWidget):
    def __init__(self, reader: "SegmentedReader"):
        super().__init__(reader)
        self._reader = reader
        self._questions: List[Dict[str, Any]] = []
        self._edits: List[QTextEdit] = []
        self._answers_shown = False
        self._gen = None
        self._grader = None

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        top = QHBoxLayout()
        self._gen_btn = QPushButton("🔄 生成测试题")
        self._gen_btn.setFixedHeight(32)
        self._gen_btn.clicked.connect(self._generate)
        self._grade_btn = QPushButton("✅ 提交批改")
        self._grade_btn.setFixedHeight(32)
        self._grade_btn.setVisible(False)
        self._grade_btn.clicked.connect(self._grade)
        self._status = QLabel("")
        self._status.setStyleSheet("QLabel { color:#94a3b8; }")
        top.addWidget(self._gen_btn)
        top.addWidget(self._grade_btn)
        top.addWidget(self._status, 1)
        root.addLayout(top)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        self._inner = QWidget()
        self._inner_lay = QVBoxLayout(self._inner)
        self._inner_lay.setContentsMargins(0, 0, 0, 0)
        self._inner_lay.setSpacing(10)
        self._scroll.setWidget(self._inner)
        root.addWidget(self._scroll, 1)

    def refresh(self) -> None:
        # 进入测试模式：若尚未生成且文章非空，则自动异步生成
        if not self._questions and self._reader._article_text().strip():
            self._generate()

    def reset_for_new_article(self) -> None:
        """切到新文章时清空旧题目，避免串题。"""
        if self._gen and self._gen.isRunning():
            self._gen.quit()
        self._questions = []
        self._grade_btn.setVisible(False)
        self._status.setText("")
        while self._inner_lay.count():
            w = self._inner_lay.takeAt(0).widget()
            if w:
                w.deleteLater()

    def _questions_count(self) -> int:
        wc = len(self._reader._article_text().split())
        return max(5, min(15, wc // 120))

    def _generate(self) -> None:
        text = self._reader._article_text().strip()
        if not text:
            self._status.setText("（当前文章没有文本，无法生成题目）")
            return
        self._gen_btn.setEnabled(False)
        self._status.setText("AI 生成测试题中…（依据文章长度 5-15 题）")
        self._gen = _QuestionGenWorker(text, self._questions_count())
        self._gen.finished.connect(self._on_generated)
        self._gen.error.connect(lambda e: self._status.setText(f"生成失败：{e}"))
        self._gen.start()

    def _on_generated(self, qs: List[Dict[str, Any]]) -> None:
        self._gen_btn.setEnabled(True)
        if not qs:
            self._status.setText("未能生成题目。")
            return
        import random
        shuffled = list(qs)
        random.shuffle(shuffled)
        self._questions = shuffled
        self._render()
        self._status.setText(f"已生成 {len(shuffled)} 题（已打乱顺序）。")
        self._grade_btn.setVisible(True)

    def _render(self) -> None:
        # 清空
        while self._inner_lay.count():
            w = self._inner_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        self._edits = []
        for i, q in enumerate(self._questions, 1):
            card = QFrame()
            card.setStyleSheet(
                "QFrame { background:#0f172a; border:1px solid #1f2937; border-radius:8px;"
                " padding:8px 10px; }"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(8, 8, 8, 8)
            cl.setSpacing(6)
            qt = QLabel(f"<b>Q{i}.</b> {_esc(q.get('q', ''))}")
            qt.setWordWrap(True)
            qt.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
            cl.addWidget(qt)
            ed = QTextEdit()
            ed.setPlaceholderText("在此作答…")
            ed.setMaximumHeight(70)
            ed.setStyleSheet(
                "QTextEdit { background:#0b1220; color:#e2e8f0; border:1px solid #334155;"
                " border-radius:6px; font-size:" + str(FONT_XS) + "px; }"
            )
            cl.addWidget(ed)
            self._edits.append(ed)
            self._inner_lay.addWidget(card)
        self._inner_lay.addStretch(1)

    def _grade(self) -> None:
        items = []
        for q, ed in zip(self._questions, self._edits):
            items.append({"q": q.get("q", ""), "ref": q.get("ref", ""), "ans": ed.toPlainText()})
        if not any(it["ans"].strip() for it in items):
            self._status.setText("请先作答再提交。")
            return
        self._grade_btn.setEnabled(False)
        self._status.setText("AI 批改中…")
        self._grader = _GradeWorker(items)
        self._grader.finished.connect(lambda scores: self._on_graded(scores, items))
        self._grader.error.connect(lambda e: self._status.setText(f"批改失败：{e}"))
        self._grader.start()

    def _on_graded(self, scores: List[Dict[str, Any]], items: List[Dict[str, Any]]) -> None:
        self._grade_btn.setEnabled(True)
        total = 0
        for i, (q, ed, sc) in enumerate(zip(self._questions, self._edits, scores), 1):
            score = int(sc.get("score", 0))
            total += score
            comment = sc.get("comment", "")
            qlabel = self._inner_lay.itemAt(i - 1).widget().layout().itemAt(0).widget()
            qlabel.setText(
                f"<b>Q{i}.</b> {_esc(q.get('q', ''))} "
                f"<span style='color:#22c55e'>得分 {score}</span>"
            )
            # 在答案框下追加点评
            hint = QLabel(f"<span style='color:#94a3b8'>参考要点：{_esc(q.get('ref',''))}</span><br>"
                          f"<span style='color:#fbbf24'>{_esc(comment)}</span>")
            hint.setWordWrap(True)
            hint.setStyleSheet("QLabel { font-size:" + str(FONT_XS) + "px; }")
            self._inner_lay.itemAt(i - 1).widget().layout().addWidget(hint)
        avg = total // len(scores) if scores else 0
        self._status.setText(f"批改完成：平均 {avg} 分（共 {len(scores)} 题）。")

