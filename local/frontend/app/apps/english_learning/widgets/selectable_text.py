from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
import re
import weakref
from typing import Any, Optional

from PySide2.QtCore import Qt, QEvent, QPoint, QRect, QSize, QTimer, Signal
from PySide2.QtGui import QTextCursor
from PySide2.QtWidgets import QPushButton, QSizePolicy, QTextEdit, QWidget

_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'\-]*")

# 全局注册表：保证同一时刻只有一个 SelectableText 保留选中高亮与「查询」按钮。
_INSTANCES: list = []


class SelectableText(QTextEdit):
    """可划词的文本控件。

    - 高度按内容自适应收紧（setFixedHeight），不出现滚动条。
    - 划词（鼠标拖选或双击）结束后，在选中区域附近浮现一个「🔍 查询」按钮，
      不再逐字母触发、也不再自动弹出词典。
    - 点击该按钮才真正发起查询（信号 word_selected），与划词动作解耦，避免卡顿。
    - 选中单词、短语或整句都会显示按钮；由接收方决定如何呈现（单词→词典弹窗，
      句子→翻译结果）。
    - 全局保证：任意时刻最多一个段落处于「选中高亮 + 按钮」状态。
    """

    word_selected = Signal(str, object)  # (text, global_pos)

    def __init__(self, text="", font_size: int = 19, color="#e2e8f0",
                 parent: Optional[QWidget] = None):
        super().__init__(text, parent)
        self._font_size = font_size
        self.setReadOnly(True)
        self.setLineWrapMode(QTextEdit.WidgetWidth)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        self.setFrameStyle(QTextEdit.NoFrame)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setViewportMargins(0, 0, 0, 0)
        self.document().setDocumentMargin(0)
        self.setStyleSheet(
            "QTextEdit { background:transparent; border:none; color:%s; "
            "font-size:%dpx; }" % (color, font_size)
        )
        self.setTextInteractionFlags(Qt.TextSelectableByMouse
                                     | Qt.TextSelectableByKeyboard)
        self._pending_text: str = ""
        self._pending_pos: Optional[QPoint] = None
        self._fitting = False
        self._sel_timer = QTimer(self)
        self._sel_timer.setSingleShot(True)
        self._sel_timer.timeout.connect(self._on_sel)
        self.selectionChanged.connect(lambda: self._sel_timer.start(300))
        self._build_sel_button()
        _INSTANCES.append(weakref.ref(self))
        # 内容高度自适应：文档尺寸变化 / 控件 resize 时重新收紧，避免滚动条。
        self.document().documentLayout().documentSizeChanged.connect(
            self._schedule_fit)
        if text:
            QTimer.singleShot(0, self._fit_height)

    def minimumSizeHint(self) -> QSize:  # type: ignore[override]
        # 整句的自然宽度不能把例句列撑出可视区，否则右侧单词被裁掉。
        return QSize(0, 24)

    def sizeHint(self) -> QSize:  # type: ignore[override]
        return QSize(0, max(24, self.height()))

    def set_text(self, text: str) -> None:
        """替换文本并重新自适应高度（保留划词能力）。"""
        self.setPlainText(text)
        QTimer.singleShot(0, self._fit_height)

    def _build_sel_button(self) -> None:
        self._sel_btn = QPushButton("🔍 查询", self)
        self._sel_btn.setCursor(Qt.PointingHandCursor)
        # 关键：按钮不抢焦点，否则点击按钮会触发本控件 focusOut，导致选中文本与
        # 待查询文本被清空、按钮先于 clicked 消失（表现为「点了没反应/弹窗不出现」）。
        self._sel_btn.setFocusPolicy(Qt.NoFocus)
        self._sel_btn.setStyleSheet(
            "QPushButton { background:#2563eb; color:#ffffff; border:none; "
            "border-radius:6px; padding:4px 10px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
            "QPushButton:hover { background:#1d4ed8; }"
        )
        self._sel_btn.hide()
        self._sel_btn.clicked.connect(self._on_sel_clicked)

    def _schedule_fit(self, *_a) -> None:
        QTimer.singleShot(0, self._fit_height)

    def _fit_height(self) -> None:
        """控件高度 = 文档高度 + 边框占用。视口比控件矮时不再留出滚动条。"""
        if self._fitting:
            return
        self._fitting = True
        try:
            vw = max(1, self.viewport().width())
            doc = self.document()
            if abs(doc.textWidth() - vw) > 0.5:
                doc.setTextWidth(vw)
            doc_h = doc.documentLayout().documentSize().height()
            chrome = self.height() - self.viewport().height()
            if chrome < 0:
                chrome = 0
            needed = max(1, int(doc_h + chrome + 2))
            if self.height() != needed:
                self.setFixedHeight(needed)
            overflow = int(self.verticalScrollBar().maximum())
            if overflow > 0:
                self.setFixedHeight(needed + overflow + 2)
        except Exception:
            pass
        finally:
            self._fitting = False

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_height()

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.ignore()

    # ───────────────────────── 选中互斥（全局只保留一个） ─────────────────────────
    @classmethod
    def _clear_others(cls, keep) -> None:
        for ref in list(_INSTANCES):
            obj = ref()
            if obj is None:
                _INSTANCES.remove(ref)
            elif obj is not keep:
                obj._clear_self_selection()

    def _clear_self_selection(self) -> None:
        self._hide_sel_button()
        cur = self.textCursor()
        if cur.hasSelection():
            cur.clearSelection()
            self.setTextCursor(cur)
        self._pending_text = ""
        self._pending_pos = None

    def _on_sel(self) -> None:
        cur = self.textCursor()
        if not cur.hasSelection():
            self._hide_sel_button()
            return
        txt = cur.selectedText().strip()
        if not txt:
            self._hide_sel_button()
            return
        # 全局只保留当前这一个选中：清掉其它段落的选中高亮与按钮
        SelectableText._clear_others(self)
        # 选中结束后展示「查询」按钮（不自动查询，避免逐字母卡顿）
        rect: QRect = self.cursorRect(cur)
        gp = self.viewport().mapToGlobal(rect.bottomRight())
        self._pending_text = txt
        self._pending_pos = gp
        self._show_sel_button(gp)

    def _show_sel_button(self, gp: QPoint) -> None:
        self._sel_btn.show()
        local = self.mapFromGlobal(gp)
        bw = self._sel_btn.width()
        bh = self._sel_btn.height()
        x = local.x()
        y = local.y() + 4
        # 避免超出控件底部导致按钮被推到外部、与下方内容重叠
        if x + bw > self.width():
            x = max(2, self.width() - bw - 2)
        if y + bh > self.height():
            y = max(2, local.y() - bh - 4)
        self._sel_btn.move(x, y)

    def _hide_sel_button(self) -> None:
        self._sel_btn.hide()

    def _on_sel_clicked(self) -> None:
        text = self._pending_text
        pos = self._pending_pos
        self._hide_sel_button()
        if text:
            self.word_selected.emit(text, pos)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        # 点击别处（真正失焦）时清除本段落的选中高亮与按钮，避免「划中态」残留。
        # 若焦点转移到自己的按钮（理论上 NoFocus 不会），则不清除。
        if self._sel_btn is not None and self._sel_btn.hasFocus():
            super().focusOutEvent(event)
            return
        self._clear_self_selection()
        super().focusOutEvent(event)
