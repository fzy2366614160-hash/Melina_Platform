# -*- coding: utf-8 -*-
"""通用组件：单词卡 / 句子卡 / 知识卡 + 卡片容器（block）。

写作 / 口语中的单词卡、句子卡样式重做（对应需求）：
- 卡片宽度拉伸到 100%，高度约 2×（初始化即给定固定宽高下限）。
- 取消 tab 机制，只展示「列表」；列表最后一行永远是「添加单词+ / 添加句子+」。
- 双击「添加」行 → 进入输入模式，并在其下方新建一行「添加」；回车添加：
  * 先做 单词/短语/句子 校验（单词卡只能添加单词，句子卡只能添加短语/句子）；
  * 再做本卡内重复性校验，重复则 warning 且保留该行继续编辑；
  * 失焦（未回车）则删除新增编辑行，回到「添加」行（取消添加）。
- 拥有「开启释义 / 关闭释义」开关，释义显示在每行最右侧。
- 添加单词执行信息存储（单词、释义、音标），不触发全局收藏。
- 单词显示在左侧（固定宽度容纳约 30 字母），释义区占满剩余宽度。
- 双击 / 单击词条 → 右侧详情区展示单词详情（左侧列表充当树），并查询例句；
  详情信息同收藏词条详情，例句置于最下方且可滚动。
"""

from __future__ import annotations

import difflib
import html
import re
import threading
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import QEvent, Qt, QPoint, QRect, QSize, QThread, Signal, QTimer
from PySide2.QtGui import QCursor, QTextBlockFormat, QTextCursor
from PySide2.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QLayout,
    QLayoutItem,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QAbstractItemView,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QInputDialog,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning import theme as el_theme
from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, font, label_css
from app.apps.english_learning.widgets.essay_assist import EssayAssistPanel, writing_snapshot
from app.apps.english_learning.widgets.essay_diff import (
    comment_plain,
    fill_diff,
    fill_plain,
)
from app.apps.english_learning.unified_lookup import (
    QueryKind,
    classify_query,
    _fetch_youdao_sentence_translation,
    _fetch_youdao_word,
)
from app.common.tts import TTSExampleGroup


class _FlowLayout(QLayout):
    """极简流式布局：一行放不下时自动换行，避免按钮超出窗口。"""

    def __init__(self, parent: Optional[QWidget] = None, margin: int = 0, spacing: int = -1) -> None:
        super().__init__(parent)
        if parent is not None:
            self.setContentsMargins(margin, margin, margin, margin)
        self.setSpacing(spacing if spacing >= 0 else 6)
        self._items: List[QLayoutItem] = []

    def addItem(self, item: QLayoutItem) -> None:  # type: ignore[override]
        self._items.append(item)

    def count(self) -> int:  # type: ignore[override]
        return len(self._items)

    def itemAt(self, index: int) -> Optional[QLayoutItem]:  # type: ignore[override]
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> Optional[QLayoutItem]:  # type: ignore[override]
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientations:  # type: ignore[override]
        return Qt.Orientations(0)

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
        for item in self._items:
            w = item.widget()
            if w is None or not w.isVisible():
                continue
            space_x = self.spacing()
            item_size = item.sizeHint()
            next_x = x + item_size.width() + space_x
            if next_x - space_x > effective.right() and line_height > 0:
                x = effective.left()
                y += line_height + space_x
                next_x = x + item_size.width() + space_x
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), item_size))
            x = next_x
            line_height = max(line_height, item_size.height())
        return y + line_height - rect.y()


# 通用按钮样式（文章卡片等复用）
_BTN_PRIMARY = (
    "QPushButton { background:#2563eb; color:#ffffff; border:none; "
    "border-radius:8px; padding:6px 12px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
    "QPushButton:hover { background:#1d4ed8; }"
    "QPushButton:disabled { background:#475569; }"
)
_BTN_GHOST = (
    "QPushButton { background:#1e293b; color:#cbd5e1; border:none; "
    "border-radius:8px; padding:6px 12px; font-size:" + str(FONT_XS) + "px; }"
    "QPushButton:hover { background:#334155; }"
)


# 卡片类型强调色（左条），与全局深色主题统一
_ACCENT_WORD = "#3b82f6"       # 蓝
_ACCENT_SENTENCE = "#14b8a6"   # 青
_ACCENT_KNOWLEDGE = "#a78bfa"  # 紫


def _card_border(accent: str) -> str:
    """钉钉文档式卡片外框：深面板 + 细边框 + 左侧彩色强调条。"""
    return (
        f"QFrame#_Card {{ background:{el_theme.BG_PANEL}; color:{el_theme.TEXT}; "
        f"border:1px solid {el_theme.BORDER}; border-left:4px solid {accent}; "
        f"border-radius:12px; }}"
    )


_CSS_TITLE = (
    f"QLabel {{ background:transparent; color:{el_theme.TEXT}; "
    f"font-size:{el_theme.FONT_PAGE}px; font-weight:800; padding:4px 6px; }}"
)
_CSS_FIELD = el_theme.dialog_input_qss()
_CSS_BTN = el_theme.btn_primary_qss()
_CSS_BTN_GHOST = el_theme.btn_ghost_qss()

# 左侧竖向 header 栏专用样式：横向 padding 极小，确保竖排单字不被两侧夹住/裁切。
_CSS_TITLE_SIDE = (
    f"QLabel {{ background:transparent; color:{el_theme.TEXT}; "
    f"font-size:" + str(FONT_XS) + "px; font-weight:800; padding:2px 1px; line-height:1.3; }}"
)
_CSS_SIDE_BTN = (
    f"QPushButton {{ font-family:'{el_theme.FONT_FAMILY}'; font-size:" + str(FONT_XS) + "px; font-weight:700; "
    f"color:{el_theme.TEXT}; background:#334155; border:1px solid {el_theme.BORDER_MUTED}; "
    f"border-radius:8px; padding:6px 2px; }}"
    f"QPushButton:hover {{ background:#475569; }}"
)
# 释义「开启」态：蓝色高亮，与「关闭」态（灰）区分；文字固定竖排「释义」2 字。
_CSS_SIDE_BTN_ON = (
    f"QPushButton {{ font-family:'{el_theme.FONT_FAMILY}'; font-size:" + str(FONT_XS) + "px; font-weight:700; "
    f"color:white; background:{el_theme.PRIMARY}; border:1px solid {el_theme.PRIMARY}; "
    f"border-radius:8px; padding:6px 2px; }}"
    f"QPushButton:hover {{ background:{el_theme.PRIMARY_HOVER}; }}"
)


def _vtext(s: str) -> str:
    """把文字按字符竖排（每个字符一行），用于左侧栏标题 / 按钮。"""
    s = (s or "").strip()
    return "\n".join(s) if s else ""


# ─────────────────────────────────────────────────────────────────────────────
# 后台查询线程（单词 / 句子）
# ─────────────────────────────────────────────────────────────────────────────

class _CardFetchThread(QThread):
    """后台查询有道 / 句子翻译，避免输入框与详情卡顿。"""

    result_ready = Signal(str, object)  # lemma, data(dict)

    def __init__(self, ws: Dict[str, Any], kind: str, lemma: str, parent=None) -> None:
        super().__init__(parent)
        self._ws = ws
        self._kind = kind
        self._lemma = lemma

    def run(self) -> None:
        try:
            if self._kind == "word":
                data = _fetch_youdao_word(self._lemma)
            else:
                data = {"translation": _fetch_youdao_sentence_translation(self._lemma)}
        except Exception as e:  # noqa: BLE001
            data = {"error": str(e)}
        self.result_ready.emit(self._lemma, data)


# ─────────────────────────────────────────────────────────────────────────────
# 列表行 / 添加行 / 编辑行（写作 / 口语单词·句子卡复用）
# ─────────────────────────────────────────────────────────────────────────────

class _ElidedLabel(QLabel):
    """单行标签：占满剩余宽度，文字超出用省略号（…）截断，绝不换行。"""

    def __init__(self, text: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self._full = text
        self.setWordWrap(False)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802
        self._full = text or ""
        super().setText(self._full)
        self._elide()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        if self.width() <= 0:
            return
        el = self.fontMetrics().elidedText(self._full, Qt.ElideRight, self.width())
        if el != self.text():
            super().setText(el)


class _TermRow(QFrame):
    """单词 / 句子列表中的一行：左=词 右=释义。

    选中（蓝色背景）时，行最右侧浮出两个小图标：红色删除、白色详情；
    图标以浮层覆盖在行最右侧，释义模式下会遮住释义尾部文字。
    """

    selected = Signal(str)
    double_clicked = Signal(str)
    delete_requested = Signal(str)
    detail_requested = Signal(str)

    def __init__(self, lemma: str, meaning: str, *, term_fixed_width: int = 0,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._lemma = lemma
        self.setFrameShape(QFrame.NoFrame)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(34)
        # 纵向 Fixed：禁止在「卡片被拖高、列表区用 Expanding 撑满」时被 QVBoxLayout 拉伸。
        # 否则单行会被拉到接近整卡高、而行内文字 AlignVCenter 居中 → 看起来「单词浮在卡片中间」。
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 3, 8, 3)
        lay.setSpacing(10)
        self._lay = lay

        self._term = QLabel(lemma)
        self._term.setStyleSheet(
            f"background:transparent; color:{el_theme.TEXT}; "
            f"font-size:" + str(FONT_XS) + "px; font-weight:800;"
        )
        # 单词占据「固定宽度」（约 30 个字母），其余宽度全部送给释义。
        # 用 min/max 约束而非 setFixedWidth——setFixedWidth 会把 sizePolicy 钉成 Fixed
        # 且后续 setSizePolicy 无法清除，导致隐藏释义时单词无法拉伸占满整行。
        if term_fixed_width:
            self._term.setMinimumWidth(term_fixed_width)
            self._term.setMaximumWidth(term_fixed_width)
        self._term.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        # addWidget 不带 Qt.AlignLeft 布局对齐标志——该标志会让 item 被视为固定尺寸、
        # 不可被 stretch 拉伸，导致隐藏释义时 term 缩在左侧一小块（横向居中 bug）。
        lay.addWidget(self._term, 0)

        # 释义：占满剩余宽度、单行不换行、超出用 … 截断。
        self._mean = _ElidedLabel(meaning)
        self._mean.setStyleSheet(
            f"background:transparent; color:{el_theme.TEXT_SECONDARY}; font-size:" + str(FONT_XS) + "px;"
        )
        self._mean.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lay.addWidget(self._mean, 1)

        # 选中时浮出的小图标：红色删除 + 白色详情（覆盖在行最右侧，遮住释义尾部）。
        self._icon_box = QWidget(self)
        self._icon_box.setObjectName("_RowIcons")
        self._icon_box.setStyleSheet(
            "QWidget#_RowIcons { background:#0f172a; border-radius:6px; }"
        )
        ibl = QHBoxLayout(self._icon_box)
        ibl.setContentsMargins(2, 0, 2, 0)
        ibl.setSpacing(2)
        self._del_icon = QPushButton("✕")
        self._del_icon.setFixedSize(20, 22)
        self._del_icon.setCursor(Qt.PointingHandCursor)
        self._del_icon.setStyleSheet(
            "QPushButton { background:transparent; color:#ef4444; border:none;"
            " font-size:" + str(FONT_XS) + "px; font-weight:700; }"
            "QPushButton:hover { color:#f87171; }"
        )
        self._det_icon = QPushButton("ⓘ")
        self._det_icon.setFixedSize(20, 22)
        self._det_icon.setCursor(Qt.PointingHandCursor)
        self._det_icon.setToolTip("查看详情（跳转单词表）")
        self._det_icon.setStyleSheet(
            "QPushButton { background:transparent; color:#e2e8f0; border:none;"
            " font-size:" + str(FONT_XS) + "px; font-weight:700; }"
            "QPushButton:hover { color:#93c5fd; }"
        )
        ibl.addWidget(self._del_icon)
        ibl.addWidget(self._det_icon)
        self._icon_box.setFixedSize(48, 26)
        self._icon_box.hide()
        self._del_icon.clicked.connect(lambda _=False: self.delete_requested.emit(self._lemma))
        self._det_icon.clicked.connect(lambda _=False: self.detail_requested.emit(self._lemma))

        self._selected = False
        self._term_fixed_width = term_fixed_width
        # mean 已在布局中（见上方 addWidget），记录以便释义开关时增删。
        self._mean_added = True
        self._apply_style()
        self._update_icon_pos()

    def set_meaning(self, text: str) -> None:
        self._mean.setText(text)

    def set_meaning_visible(self, visible: bool) -> None:
        if bool(visible) and bool(self._mean.text()):
            # 显示释义：单词固定宽（约 30 字母），释义占满剩余宽度。
            if not self._mean_added:
                self._lay.addWidget(self._mean, 1, Qt.AlignLeft)
                self._mean_added = True
            self._mean.setVisible(True)
            self._term.setMinimumWidth(self._term_fixed_width)
            self._term.setMaximumWidth(self._term_fixed_width)
            self._term.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
            self._lay.setStretch(0, 0)
            self._lay.setStretch(1, 1)
        else:
            # 不显示释义：单词拉伸占满整行且居左，杜绝「横向居中」bug。
            self._mean.setVisible(False)
            if self._mean_added:
                self._lay.removeWidget(self._mean)
                self._mean_added = False
            self._term.setMinimumWidth(0)
            self._term.setMaximumWidth(16777215)
            self._term.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            self._lay.setStretch(0, 1)
            self._lay.invalidate()

    def set_selected(self, on: bool) -> None:
        self._selected = on
        self._apply_style()
        self._icon_box.setVisible(on)
        if on:
            self._icon_box.raise_()
        self._update_icon_pos()

    def _apply_style(self) -> None:
        bg = "#1e3a8a" if self._selected else "transparent"
        # 行之间用细分隔线（border-bottom），使相邻单词清晰分隔；
        # 选中时整行高亮蓝底，分隔线仍保留以便辨识相邻行。
        self.setStyleSheet(
            f"background:{bg}; border-radius:6px; "
            f"border-bottom:1px solid {el_theme.BORDER};"
        )

    def _update_icon_pos(self) -> None:
        if not self._icon_box.isVisible():
            return
        w = self._icon_box.width()
        h = self._icon_box.height()
        x = max(0, self.width() - w - 4)
        y = max(0, (self.height() - h) // 2)
        self._icon_box.move(x, y)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_icon_pos()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.selected.emit(self._lemma)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.double_clicked.emit(self._lemma)
        super().mouseDoubleClickEvent(event)


class _AddRow(QLabel):
    """列表底部常驻的「添加单词+ / 添加句子+」行（双击进入输入）。"""

    add_requested = Signal()

    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignCenter)
        self.setCursor(Qt.PointingHandCursor)
        # 比单词行更高、更醒目（单词行约 36~40px），避免「添加按钮与词条等高」的观感
        self.setMinimumHeight(46)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setStyleSheet(
            f"QLabel {{ background:{el_theme.BG_INPUT}; color:{el_theme.ACCENT}; "
            f"border:1px dashed {el_theme.BORDER_MUTED}; border-radius:8px; "
            f"padding:8px; font-size:" + str(FONT_XS) + "px; font-weight:800; }}"
            f"QLabel:hover {{ border-color:{el_theme.ACCENT}; }}"
        )

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.add_requested.emit()
        super().mouseDoubleClickEvent(event)


class _CommitLine(QLineEdit):
    """回车在这里被吃掉，避免冒泡到草稿纸对话框把小窗关掉。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.from_return = False

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            event.accept()
            self.from_return = True
            self.clearFocus()
            return
        super().keyPressEvent(event)


class _EditRow(QWidget):
    """添加行：回车或失焦都提交。编辑已有词条时，失焦仍取消。"""

    committed = Signal(str)
    cancelled = Signal()

    def __init__(self, placeholder: str, text: str = "", parent: Optional[QWidget] = None,
                 *, commit_on_blur: bool = False) -> None:
        super().__init__(parent)
        self._commit_on_blur = commit_on_blur
        self._handled = False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 2, 8, 2)
        lay.setSpacing(8)
        self._le = _CommitLine()
        self._le.setPlaceholderText(placeholder)
        if text:
            self._le.setText(text)
        self._le.setStyleSheet(_CSS_FIELD)
        self._le.setMinimumHeight(32)
        lay.addWidget(self._le, 1)
        self._le.editingFinished.connect(self._on_finished)

    def take_focus(self) -> None:
        self._handled = False
        self._le.from_return = False
        self._le.setFocus()
        self._le.selectAll()

    def _on_finished(self) -> None:
        if self._handled:
            return
        self._handled = True
        from_return = self._le.from_return
        self._le.from_return = False
        if from_return or self._commit_on_blur:
            self.committed.emit(self._le.text().strip())
        else:
            self.cancelled.emit()


# ─────────────────────────────────────────────────────────────────────────────
# 列表式卡片基类（单词卡 / 句子卡 共用）
# ─────────────────────────────────────────────────────────────────────────────

class _CardVResizeGrip(QWidget):
    """卡片底部可拖动手柄：上下拖动改变卡片固定高度。

    卡片高度本就由内容算出并 setFixedHeight；拖动手柄时在「内容高度」基础上
    让用户再拉高/拉低（解除主体 QSplitter 的固定高度，让主体随卡片填满，
    内部 QScrollArea 负责滚动）。手动设过高度后，内容增删不再自动覆盖。
    """

    def __init__(self, card: "_ListCardWidget", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._card = card
        self._drag = False
        self._start_y = 0
        self._start_h = 0
        self.setFixedHeight(7)
        self.setCursor(Qt.SizeVerCursor)
        self.setStyleSheet(
            "QWidget { background:transparent; border-top:1px solid #334155; }"
            "QWidget:hover { background:rgba(148,163,184,0.16); }"
        )

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._drag = True
            self._start_y = event.globalY()
            self._start_h = self._card.height()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            dy = event.globalY() - self._start_y
            self._card.set_manual_height(self._start_h + dy)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False
        super().mouseReleaseEvent(event)


class _ListCardWidget(QFrame):
    changed = Signal()
    navigate_to_word = Signal(str)
    navigate_to_sentence = Signal(str)
    delete_requested = Signal()

    def __init__(self, card: Dict[str, Any], workspace: Dict[str, Any],
                 on_change: Optional[Callable[[], None]] = None, parent: Optional[QWidget] = None,
                 *, kind: str, add_label: str, term_fixed_width: int, left_width: int) -> None:
        super().__init__(parent)
        self._card = card
        self._ws = workspace
        self._on_change = on_change
        self._kind = kind
        self._add_label = add_label
        self._term_fixed_width = term_fixed_width
        self._left_width = left_width

        self._show_def = not bool(card.get("hide_definition", False))
        self._editing = False
        self._awaiting = False
        self._edit_row: Optional[_EditRow] = None
        # 「添加」按钮已移到右栏右下角（见 _build_ui 的 right_bar），这里仅占位声明。
        self._add_btn: Optional[_AddRow] = None
        self._rows: Dict[str, _TermRow] = {}
        self._selected_lemma = ""
        self._pending: Optional[Dict[str, Any]] = None
        self._thread: Optional[_CardFetchThread] = None
        # 用户是否手动拖拽过卡片高度。一旦手动拖过，后续「内容变化重算高度」不再覆盖，
        # 让卡片高度由用户决定（仍可继续拖）。
        self._manual_height = False
        # 不显示释义时的列数（1~4）：按卡片内容宽度 ÷ 40 字母宽度 自动计算。
        self._cols = 1
        # 正在编辑（双击单词进入）的单词 lemma。
        self._editing_lemma: Optional[str] = None

        # 关键：卡片拥有「确定的高度」，不随外部窗口高度变化而变化。
        # 用 Fixed 垂直策略 + 固定高度（由内容计算），窗口再高卡片也不被拉伸；
        # 内容过多时由卡片内部的 QScrollArea 滚动，而不是撑高整张卡片。
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        accent = _ACCENT_WORD if kind == "word" else _ACCENT_SENTENCE
        self.setStyleSheet(
            _card_border(accent)
            + f"QFrame#_Card:focus {{ border:1px solid #334155; border-left:4px solid {accent}; }}"
        )
        self.setObjectName("_Card")
        # 选中单词后卡片抢焦点：点击卡片外（含其它卡片）即失去焦点 → 自动取消蓝色高亮。
        self.setFocusPolicy(Qt.StrongFocus)
        self._build_ui()
        self._rebuild_list()
        self._apply_fixed_height()

    # ── UI ──
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        # 去掉「默认 margin」：卡片内容贴近边框，不再内缩一大圈（之前是 10/8）。
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(6)

        # 主体：左侧竖向 header 栏（X 关闭按钮 + 竖排标题 + 释义开关）+ 右侧列表。
        # 顶部 header 已移除：删除按钮移到左侧栏顶部；标题双击弹窗编辑（见 _on_title_double_click）。
        content = QHBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(6)

        # 左侧竖向 header 栏：顶部 X、中间竖排标题、底部释义开关
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(6)

        # 顶部：X 关闭按钮
        self._del_btn = QPushButton("✕")
        self._del_btn.setFixedSize(30, 30)
        self._del_btn.setCursor(Qt.PointingHandCursor)
        self._del_btn.setToolTip("删除此卡片")
        self._del_btn.setStyleSheet(
            "QPushButton { background:transparent; color:#64748b; border:none; font-size:" + str(FONT_XS) + "px; }"
            "QPushButton:hover { color:#ef4444; }"
        )
        self._del_btn.clicked.connect(lambda _=False: self.delete_requested.emit())
        left.addWidget(self._del_btn, 0, Qt.AlignTop)

        # 中间：竖排标题（占满剩余高度；双击弹窗编辑；横向 padding 极小避免裁切）
        self._title_lab = QLabel(_vtext(str(self._card.get("title", "") or "未命名")))
        self._title_lab.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self._title_lab.setStyleSheet(_CSS_TITLE_SIDE)
        self._title_lab.setCursor(Qt.PointingHandCursor)
        self._title_lab.mouseDoubleClickEvent = self._on_title_double_click  # type: ignore[assignment]
        left.addWidget(self._title_lab, 1)

        left_bar = QWidget()
        left_bar.setLayout(left)
        left_bar.setFixedWidth(46)
        # 左侧栏纵向填满卡片高度：否则 body 变高后 content 变高，left_bar 因默认
        # Preferred 在卡片内纵向居中 → 「✕」与竖排标题不贴顶。
        left_bar.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        content.addWidget(left_bar, 0)

        # 右侧：单词列表（不再有右侧详情区）。
        # 双击单词条 → 进入编辑模式；选中后右侧浮出删除/详情图标。
        body = QWidget()
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(4)
        self._list_host = QWidget()
        self._list_lay = QVBoxLayout(self._list_host)
        self._list_lay.setContentsMargins(0, 0, 0, 0)
        self._list_lay.setSpacing(4)  # 行间距；配合 _TermRow 底边分隔线让相邻单词清晰分开
        list_scroll = QScrollArea()
        list_scroll.setWidgetResizable(True)
        list_scroll.setFrameShape(QFrame.NoFrame)
        list_scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        # 关键：QScrollArea 默认 alignment==AlignCenter，当列表内容短于视口时（如仅
        # 剩「添加单词+」一行）会把内容在视口内垂直居中 → 出现「整体垂直居中」观感。
        # 显式置顶对齐，词条与添加行始终贴顶。
        list_scroll.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        list_scroll.setWidget(self._list_host)
        body_lay.addWidget(list_scroll, 1)
        # 列表最小宽度 = 单词固定宽 + 余量，确保「缩小窗口单词也不会被裁切」。
        body.setMinimumWidth(self._term_fixed_width + 24)
        # 关键修复：主体（列表区）纵向用 Expanding 填满卡片剩余空间、放开高度上限，
        # 绝不被封死成定值。否则卡片被拖高时 body 因「小于可用高度」被 QHBoxLayout
        # 在卡片内垂直居中 → 看起来「没贴顶 / 悬空」，且被封死的小高度让内容溢出出滚动条。
        body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        body.setMaximumHeight(16777215)  # QWIDGETSIZE_MAX，放开上限
        # 主体区域跟随卡片高度增长，填满为止（不再给「确定的封死高度」）。
        self._body = body
        content.addWidget(body, 1)

        # 右侧竖向栏：顶部「释义」开关 + 底部「添加单词/句子」按钮（靠右、竖排）。
        # 释义移到右上角、添加移出列表中部改放右下角（用户要求）。
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(6)

        # 顶部：释义开关（竖排「释义」2 字；开/关用背景色区分）。
        self._toggle_btn = QPushButton()
        self._toggle_btn.setStyleSheet(_CSS_SIDE_BTN)
        self._toggle_btn.setMinimumWidth(40)
        self._toggle_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._toggle_btn.clicked.connect(self._toggle_def)
        self._update_toggle_label()
        right.addWidget(self._toggle_btn, 0, Qt.AlignTop)

        right.addStretch(1)  # 把「添加」按钮推到右下角，释义固定在右上角

        # 底部：单击加号插入一行空内容。同时只允许一行空内容。
        self._add_btn = QPushButton("+")
        self._add_btn.setAutoDefault(False)
        self._add_btn.setDefault(False)
        self._add_btn.setFixedSize(36, 36)
        self._add_btn.setCursor(Qt.PointingHandCursor)
        self._add_btn.setToolTip("添加一行")
        self._add_btn.setStyleSheet(
            "QPushButton { background:transparent; color:#93c5fd; border:1px solid #334155; "
            "border-radius:8px; font-size:18px; font-weight:700; }"
            "QPushButton:hover { border-color:#3b82f6; color:#ffffff; }"
        )
        self._add_btn.clicked.connect(self._enter_add_mode)
        right.addWidget(self._add_btn, 0, Qt.AlignBottom)

        right_bar = QWidget()
        right_bar.setLayout(right)
        right_bar.setFixedWidth(46)
        # 右栏纵向填满卡片高度，确保释义贴右上、添加贴右下（不被居中悬空）。
        right_bar.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        content.addWidget(right_bar, 0)

        root.addLayout(content, 1)

        # 底部可拖动手柄：让用户手动拉高/拉低卡片（见 _CardVResizeGrip / set_manual_height）。
        self._grip = _CardVResizeGrip(self)
        root.addWidget(self._grip)

    # ── 标题编辑 ──
    def _on_title_double_click(self, _event) -> None:
        # 顶部 header 已移除，标题编辑改用弹窗输入（双击标签）。
        cur = str(self._card.get("title", "") or "")
        text, ok = QInputDialog.getText(self, "卡片标题", "输入卡片标题：", text=cur)
        if ok:
            self._commit_title(text.strip())

    def _commit_title(self, text: str) -> None:
        self._card["title"] = text
        self._title_lab.setText(_vtext(text or "未命名"))
        self._emit_change()

    # ── 释义开关 ──
    def _update_toggle_label(self) -> None:
        # 竖排「释义」2 字（自适应高度，不被压成缝隙）；开/关用背景色区分，tooltip 说明。
        self._toggle_btn.setText(_vtext("释义"))
        self._toggle_btn.setToolTip("当前：开启释义" if self._show_def else "当前：关闭释义（点击切换）")
        self._toggle_btn.setStyleSheet(_CSS_SIDE_BTN_ON if self._show_def else _CSS_SIDE_BTN)

    def _toggle_def(self) -> None:
        self._show_def = not self._show_def
        self._card["hide_definition"] = not self._show_def
        self._update_toggle_label()
        # 编辑中不重建（避免销毁编辑行）；仅更新状态，重建在编辑结束/下次重建时生效。
        if self._editing:
            self._emit_change()
            return
        # 整表重建：显示释义 → 单列且样式不变；隐藏释义 → 按宽度自动算 1~4 列。
        # 逐行 set_meaning_visible 无法在「单列 ↔ 多列」结构间切换，故统一走重建。
        # 选中态由 _selected_lemma 保留，不会因重建丢失。
        self._rebuild_list()
        self._emit_change()

    # ── 列表 ──
    def _entry_word(self, e: Dict[str, Any]) -> str:
        return str(e.get("word", "") or "")

    def _entry_meaning(self, e: Dict[str, Any]) -> str:
        return str(e.get("definition", "") or "")

    def _clear_list(self) -> None:
        # 递归销毁：多列模式下 _list_lay 内含 QHBoxLayout 子布局，必须连同子布局里的
        # 行一起析构，否则旧行（半宽单词）会残留不消失（单列↔多列切换的显示 bug）。
        def _destroy(lay):
            while lay.count():
                it = lay.takeAt(0)
                w = it.widget()
                if w is not None:
                    w.deleteLater()
                else:
                    sub = it.layout()
                    if sub is not None:
                        _destroy(sub)
                        sub.deleteLater()
        _destroy(self._list_lay)
        self._rows = {}

    def _forty_letter_width(self) -> int:
        """「40 个字母」对应的像素宽度（= 单词列宽 × 40/30，与单词实际字体一致）。

        单词列宽 term_fixed_width 是按约 30 个字母设定的，故 40 字母宽度 = term_fixed_width*40/30，
        与单词字号（14px）严格对应；不依赖卡片默认字体，避免在离线/不同 DPI 下偏差。
        句子卡 term_fixed_width=0，退回用字体平均字宽估算。
        """
        if self._term_fixed_width:
            return max(1, int(self._term_fixed_width * 40 / 30))
        return max(1, int(self.fontMetrics().averageCharWidth() * 40))

    def _compute_columns(self) -> int:
        """不显示释义时，按卡片内容宽度 ÷ 40 字母宽度 自动算列数（1~4）。

        倍率 <2 → 1 列；2~3 → 2 列；3~4 → 3 列；4~5 → 4 列；≥5 → 4 列（上限）。
        """
        if self._show_def:
            return 1
        width = self._list_host.width() or self.width() or 0
        if width <= 0:
            return 1
        ratio = width / self._forty_letter_width()
        cols = int(ratio)
        if cols < 1:
            cols = 1
        elif cols > 4:
            cols = 4
        return cols

    def _rebuild_list(self) -> None:
        self._clear_list()
        entries = [e for e in (self._card.get("entries") or []) if isinstance(e, dict)]
        # 不显示释义时按宽度自动算列数（1~4）；显示释义时强制单列。
        self._cols = self._compute_columns()

        def _make_row(e: Dict[str, Any]):
            lemma = self._entry_word(e)
            row = _TermRow(lemma, self._entry_meaning(e), term_fixed_width=self._term_fixed_width)
            row.selected.connect(self._on_row_selected)
            row.double_clicked.connect(self._on_row_double)
            row.delete_requested.connect(self._on_row_delete)
            row.detail_requested.connect(self._on_row_detail)
            row.set_meaning_visible(self._show_def)
            row.set_selected(lemma == self._selected_lemma)
            self._rows[lemma] = row
            return row

        per = self._cols
        if per > 1:
            # 多列：每 per 个单词一行（按列 stretch=1 均分，列宽 = 内部宽 / 列数，动态）。
            for i in range(0, len(entries), per):
                hb = QHBoxLayout()
                hb.setContentsMargins(0, 0, 0, 0)
                hb.setSpacing(8)
                for j in range(per):
                    if i + j < len(entries):
                        r = _make_row(entries[i + j])
                        hb.addWidget(r, 1)
                    else:
                        hb.addStretch(1)
                self._list_lay.addLayout(hb)
        else:
            for e in entries:
                self._list_lay.addWidget(_make_row(e))

        # 「添加」按钮已移出列表、放在右栏右下角（self._add_btn），列表里只放单词行。
        # 列表末尾加 stretch：卡片被拖高时剩余空间沉到底部，单词行始终贴顶、不被拉伸居中。
        self._list_lay.addStretch(1)
        self._apply_fixed_height()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        # 不显示释义时，卡片内容宽度跨列数阈值 → 重排单列/多列。
        # 延后到布局稳定后再评估，避免 resize 中途读到旧宽度导致误判与抖动。
        if not self._show_def:
            QTimer.singleShot(0, self._reeval_columns)

    def _reeval_columns(self) -> None:
        if self._show_def or self._editing:
            return
        want = self._compute_columns()
        if want != self._cols:
            self._rebuild_list()

    def _on_row_selected(self, lemma: str) -> None:
        # 单选：再次点击同一词 → 取消蓝色；点击别的词 → 改选；并抢焦点。
        if lemma == self._selected_lemma:
            self._selected_lemma = ""
            self.clearFocus()
        else:
            self._selected_lemma = lemma
            self.setFocus()
        self._highlight_selection()

    def _on_row_double(self, lemma: str) -> None:
        # 双击单词条：进入编辑模式（修改该单词 → 删除原词、替换为新词与新释义）。
        self._enter_edit_mode(lemma)

    def _on_row_delete(self, lemma: str) -> None:
        # 红色删除图标：从本卡移除该词条（不影响全局词库）。
        entries = [e for e in (self._card.get("entries") or []) if isinstance(e, dict)]
        self._card["entries"] = [
            e for e in entries
            if self._entry_word(e).strip().lower() != lemma.lower()
        ]
        if self._selected_lemma and self._selected_lemma.lower() == lemma.lower():
            self._selected_lemma = ""
        self._emit_change()
        self._rebuild_list()

    def _on_row_detail(self, lemma: str) -> None:
        # 白色详情图标：跳转「单词表」tab 查询该词（压栈返回由上层处理）。
        self.navigate_to_word.emit(lemma)

    def _apply_fixed_height(self) -> None:
        """卡片总高度由「内容自然高度」决定并钳定（min==max），不随窗口/布局拉伸。

        - 内容少 → 卡片矮，不空出大块空白；
        - 内容多 → 卡片增高，随内容自然变高；
        - 窗口变高/变矮卡片都不变（高度只取决于内容，与窗口无关）；
        - 主体（列表区）只设「最小高度」、放开上限，用 Expanding 填满卡片剩余空间：
          卡片被拖高时主体跟随增长、显示更多词；卡片矮时主体收缩；内容永远贴顶，
          **绝不**在卡片内居中悬空，也**绝不**因被封死成小高度而溢出出滚动条。
        """
        # 用户手动拖拽过高度：不再自动覆盖，保持用户设定的高度（主体已放开上限，
        # 会随卡片填满 —— 见 set_manual_height）。
        if getattr(self, "_manual_height", False):
            return
        entries = [e for e in (self._card.get("entries") or []) if isinstance(e, dict)]
        n = max(1, len(entries))
        # 多列时每行放 cols 个，行数 = ceil(n/cols)；按实际渲染行数估算主体高度。
        cols = max(1, getattr(self, "_cols", 1))
        lines = (n + cols - 1) // cols
        # 主体（列表）最小高度 = 词条行（约 40px/行）+ 底部「添加」行（约 46px）；
        # 仅作为下限，保证空卡/少词也有基本高度且整体贴顶。上限放开 → 跟随卡片填满。
        body_min = max(64, lines * 40 + 46)
        if self._body is not None:
            # 只设最小高度、放开上限、Expanding 填满：主体随卡片高矮自如伸缩，
            # 不再 min==max 封死成定值（那正是「卡片高、列表区却小且居中」的元凶）。
            self._body.setMinimumHeight(body_min)
            self._body.setMaximumHeight(16777215)  # QWIDGETSIZE_MAX：放开上限
            self._body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        # 卡片整体钳定为「内容自然高度」：先让主体的体积/策略生效，再重算 sizeHint，
        # 最后 min==max 同时钳定，布局无法再把它拉伸（只取决于内容，与窗口无关）。
        self.updateGeometry()
        total = self.sizeHint().height()
        if total < body_min + 90:  # 兜底：顶部X+竖排标题+底部释义开关+内边距约 90
            total = body_min + 90
        self.setFixedHeight(total)

    def set_manual_height(self, h: int) -> None:
        """用户拖动手柄时调用：把卡片高度设为指定值（可拉高/拉低）。

        主体（列表区）完全放开上限、保持 Expanding → 填满卡片剩余空间、显示更多词条，
        绝不把列表封死成定值导致「内容在卡片内居中悬空 / 溢出出滚动条」。并标记
        _manual_height，使后续内容增删不再自动覆盖用户设定。
        """
        h = max(120, int(h))
        self._manual_height = True
        if self._body is not None:
            # 完全放开主体上限：填满卡片剩余空间，显示更多词条，不居中悬空。
            # 下限保持内容最小高度，避免被压成一条。
            self._body.setMaximumHeight(16777215)  # QWIDGETSIZE_MAX：放开上限
            self._body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            if self._body.minimumHeight() < 64:
                self._body.setMinimumHeight(64)
        self.updateGeometry()
        self.setFixedHeight(h)

    def _highlight_selection(self) -> None:
        for lem, row in self._rows.items():
            row.set_selected(lem == self._selected_lemma)

    def _clear_selection(self) -> None:
        if self._selected_lemma:
            self._selected_lemma = ""
            self._highlight_selection()

    def focusOutEvent(self, event) -> None:  # noqa: N802
        # 焦点移出卡片（点到其它卡片 / 其它控件 / 其它窗口）→ 取消蓝色高亮。
        # 焦点只是移到卡片内部子控件（如删除/详情图标）时不取消。
        fw = QApplication.focusWidget()
        if fw is not None and (fw is self or self.isAncestorOf(fw)):
            super().focusOutEvent(event)
            return
        self._clear_selection()
        super().focusOutEvent(event)

    # ── 添加（双击「添加」行）──
    def _enter_add_mode(self) -> None:
        if self._editing or self._awaiting:
            return
        self._editing = True
        placeholder = "输入后移开焦点即搜索" if self._kind == "word" else "输入短语 / 句子后移开焦点即搜索"
        edit = _EditRow(placeholder, commit_on_blur=True)
        edit.committed.connect(self._on_add_return)
        edit.cancelled.connect(self._on_add_cancel)
        idx = self._list_lay.count() - 1
        if idx < 0:
            idx = 0
        self._list_lay.insertWidget(idx, edit)
        self._edit_row = edit
        edit.take_focus()

    def _remove_edit_row(self) -> None:
        if self._edit_row is not None:
            self._list_lay.removeWidget(self._edit_row)
            self._edit_row.deleteLater()
            self._edit_row = None

    def _on_add_return(self, text: str) -> None:
        if not self._editing:
            return
        text = (text or "").strip()
        self._editing = False
        if not text:
            self._remove_edit_row()
            return
        ok, _msg = self._validate_new(text, allow_same_as=None)
        if not ok:
            self._remove_edit_row()
            return
        self._awaiting = True
        self._start_add_fetch(text)

    def _on_add_cancel(self) -> None:
        if not self._editing:
            return
        self._editing = False
        self._remove_edit_row()

    def _enter_edit_mode(self, lemma: str) -> None:
        """双击单词条进入编辑模式：顶部插入编辑行（预填原词），回车提交、失焦取消。"""
        if self._editing:
            return
        self._editing = True
        self._editing_lemma = lemma
        # 隐藏被编辑的行，顶部插入编辑行（预填原词）。
        row = self._rows.get(lemma)
        if row is not None:
            row.hide()
        placeholder = "修改单词后回车（失焦取消）…" if self._kind == "word" \
            else "修改短语 / 句子后回车（失焦取消）…"
        edit = _EditRow(placeholder, text=lemma)
        edit.committed.connect(self._on_edit_return)
        edit.cancelled.connect(self._on_edit_cancel)
        self._list_lay.insertWidget(0, edit)
        self._edit_row = edit
        edit.take_focus()

    def _on_edit_return(self, text: str) -> None:
        if not self._editing:
            return
        text = (text or "").strip()
        # 未改动 → 等同取消（恢复被隐藏的原行）。
        if text.lower() == (self._editing_lemma or "").lower():
            self._on_edit_cancel()
            return
        ok, msg = self._validate_new(text, allow_same_as=self._editing_lemma)
        if not ok:
            QMessageBox.warning(self, "无法修改", msg)
            if self._edit_row is not None:
                self._edit_row.take_focus()
            return
        self._editing = False
        self._remove_edit_row()
        self._start_edit_fetch(text)

    def _on_edit_cancel(self) -> None:
        if not self._editing:
            return
        self._editing = False
        self._remove_edit_row()
        row = self._rows.get(self._editing_lemma)
        if row is not None:
            row.show()
        self._editing_lemma = None

    def _validate_new(self, text: str, allow_same_as: Optional[str] = None) -> "tuple[bool, str]":
        text = (text or "").strip()
        if not text:
            return False, "请输入内容"
        kind = classify_query(text)
        if self._kind == "word":
            if kind != QueryKind.WORD:
                return False, "单词卡只能添加「单词」（不支持短语 / 句子）。"
        else:  # sentence
            if kind == QueryKind.WORD:
                return False, "句子卡只能添加「短语 / 句子」（不支持单个单词）。"
        # 本卡内重复性校验（编辑自身时允许与原词相同）
        for e in (self._card.get("entries") or []):
            if not isinstance(e, dict):
                continue
            w = self._entry_word(e).strip().lower()
            if w == text.lower() and (allow_same_as is None or w != allow_same_as.lower()):
                return False, f"「{text}」已在本卡中，无需重复添加。"
        return True, ""

    def _start_add_fetch(self, lemma: str) -> None:
        self._pending = {"purpose": "add", "lemma": lemma}
        self._launch_fetch(lemma)

    def _start_edit_fetch(self, lemma: str) -> None:
        self._pending = {"purpose": "edit", "lemma": lemma}
        self._launch_fetch(lemma)

    def _launch_fetch(self, lemma: str) -> None:
        if self._thread and self._thread.isRunning():
            self._thread.quit()
        self._thread = _CardFetchThread(self._ws, self._kind, lemma, self)
        self._thread.result_ready.connect(self._on_fetch_done)
        self._thread.start()

    def _on_fetch_done(self, lemma: str, data: Any) -> None:
        if not self._pending or self._pending.get("lemma") != lemma:
            return
        purpose = self._pending["purpose"]
        self._pending = None
        if purpose == "add":
            self._awaiting = False
            if not self._fetch_ok(data):
                self._remove_edit_row()
                return
            self._edit_row = None
            self._commit_add_entry(lemma, data)
        elif purpose == "edit":
            self._commit_edit_entry(lemma, data)

    def _fetch_ok(self, data: Any) -> bool:
        if not isinstance(data, dict) or data.get("error"):
            return False
        if self._kind == "sentence":
            return bool(str(data.get("translation") or "").strip())
        definition, meanings, uk, us = self._extract_word_data(data, None, "")
        return bool(definition or meanings or uk or us)

    def _extract_word_data(self, data: Any, local: Optional[Dict[str, Any]], lemma: str):
        """从爬虫/本地结果提取：完整释义（含词性 + 全部义项）、义项列表、音标。"""
        data = data if isinstance(data, dict) else {}
        meanings = data.get("meanings") or (local or {}).get("meanings") or []
        parts = []
        for m in meanings:
            if isinstance(m, dict):
                pos = str(m.get("pos", "") or "").strip()
                dfn = str(m.get("definition", "") or "").strip()
                if pos and dfn:
                    parts.append(f"{pos} {dfn}")
                elif dfn:
                    parts.append(dfn)
        definition = "; ".join(parts) if parts else ""
        if not definition and meanings and isinstance(meanings[0], dict):
            definition = str(meanings[0].get("definition", "") or "").strip()
        uk = str(data.get("phonetic_uk", "") or (local or {}).get("phonetic_uk", "") or "").strip()
        us = str(data.get("phonetic_us", "") or (local or {}).get("phonetic_us", "") or "").strip()
        return definition, meanings, uk, us

    def _commit_add_entry(self, lemma: str, data: Any) -> None:
        """添加单词并存储完整信息（含词性 + 全部义项，不触发全局收藏）。"""
        local = None
        if self._kind == "word":
            local = elm.find_word_by_lemma(self._ws.get("words") or [], lemma)
        definition, meanings, uk, us = self._extract_word_data(data, local, lemma)
        if self._kind == "sentence":
            definition = str((data if isinstance(data, dict) else {}).get("translation", "") or "").strip()
        entry: Dict[str, Any] = {
            "id": elm._card_entry_id(),
            "word": lemma,
            "definition": definition,
        }
        if self._kind == "word":
            entry["phonetic_uk"] = uk
            entry["phonetic_us"] = us
            entry["meanings"] = meanings
        self._card.setdefault("entries", []).append(entry)
        self._emit_change()
        self._rebuild_list()

    def _commit_edit_entry(self, lemma: str, data: Any) -> None:
        """编辑单词：删除原词条，替换为新词 + 新完整释义（含词性 + 全部义项）。"""
        old = self._editing_lemma or ""
        entries = [e for e in (self._card.get("entries") or []) if isinstance(e, dict)]
        entries = [e for e in entries if self._entry_word(e).strip().lower() != old.lower()]
        local = None
        if self._kind == "word":
            local = elm.find_word_by_lemma(self._ws.get("words") or [], lemma)
        definition, meanings, uk, us = self._extract_word_data(data, local, lemma)
        if self._kind == "sentence":
            definition = str((data if isinstance(data, dict) else {}).get("translation", "") or "").strip()
        entry: Dict[str, Any] = {
            "id": elm._card_entry_id(),
            "word": lemma,
            "definition": definition,
        }
        if self._kind == "word":
            entry["phonetic_uk"] = uk
            entry["phonetic_us"] = us
            entry["meanings"] = meanings
        entries.append(entry)
        self._card["entries"] = entries
        self._selected_lemma = lemma
        self._editing_lemma = None
        self._emit_change()
        self._rebuild_list()

    # ── 持久化 ──
    def _emit_change(self) -> None:
        if callable(self._on_change):
            self._on_change()
        self.changed.emit()

    def flush(self) -> None:
        """entries 已就地写入 self._card，无需额外 flush。"""
        pass


# ─────────────────────────────────────────────────────────────────────────────
# 单词卡
# ─────────────────────────────────────────────────────────────────────────────

class WordCardWidget(_ListCardWidget):
    def __init__(self, card: Dict[str, Any], workspace: Dict[str, Any],
                 on_change: Optional[Callable[[], None]] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(
            card, workspace, on_change, parent,
            kind="word", add_label="添加单词+", term_fixed_width=248, left_width=340,
        )


# ─────────────────────────────────────────────────────────────────────────────
# 句子卡
# ─────────────────────────────────────────────────────────────────────────────

class SentenceCardWidget(_ListCardWidget):
    def __init__(self, card: Dict[str, Any], workspace: Dict[str, Any],
                 on_change: Optional[Callable[[], None]] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(
            card, workspace, on_change, parent,
            kind="sentence", add_label="添加句子+", term_fixed_width=0, left_width=420,
        )


# ─────────────────────────────────────────────────────────────────────────────
# 知识卡
# ─────────────────────────────────────────────────────────────────────────────

_QA_BODY_DEFAULT = 240
_QA_BODY_MIN = 160
_QA_BODY_MAX = 640


def _qa_tag(text: str, color: str) -> QLabel:
    lab = QLabel(text)
    lab.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
    lab.setFixedWidth(40)
    lab.setMinimumHeight(int(FONT_BODY * 1.6))
    lab.setStyleSheet(label_css(FONT_BODY, color, weight=700))
    return lab


def _qa_rule() -> QFrame:
    line = QFrame()
    line.setObjectName("KnowledgeQaRule")
    line.setFixedHeight(1)
    line.setStyleSheet("#KnowledgeQaRule { background:#64748b; border:none; }")
    return line


class _QaHeightGrip(QWidget):
    """卡片底部的拉手：上下拖动改变问答区高度。"""

    dragged = Signal(int)
    released = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(14)
        self.setCursor(Qt.SizeVerCursor)
        self._y = 0
        self._origin = 0
        self._base = 0
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 5, 0, 5)
        bar = QFrame()
        bar.setObjectName("KnowledgeQaGrip")
        bar.setFixedSize(36, 3)
        bar.setStyleSheet("#KnowledgeQaGrip { background:#64748b; border:none; border-radius:1px; }")
        lay.addWidget(bar, 0, Qt.AlignCenter)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._y = event.globalPos().y()
            self._base = self._origin
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.LeftButton:
            self.dragged.emit(self._base + event.globalPos().y() - self._y)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self.released.emit()
        super().mouseReleaseEvent(event)

    def set_origin(self, height: int) -> None:
        self._origin = height


class KnowledgeReadSurface(QWidget):
    """知识卡全屏：铺在当前窗口里，不另开窗口，并能新增问答。"""

    exit_requested = Signal()

    def __init__(self, card: Dict[str, Any], on_change: Optional[Callable] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._card = card
        self._on_change = on_change
        self._editors: Dict[str, Dict[str, _QaText]] = {}
        self._timer: Optional[QTimer] = None
        title = str(card.get("title") or "知识")
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)
        head = QHBoxLayout()
        name = QLabel(title)
        name.setWordWrap(True)
        name.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        name.setFont(font(FONT_H3))
        name.setStyleSheet(label_css(FONT_H3, "#f8fafc", weight=800))
        head.addWidget(name, 1)
        add = QPushButton("添加问答")
        add.setCursor(Qt.PointingHandCursor)
        add.setMinimumHeight(int(FONT_BODY * 1.6 + 8))
        add.setStyleSheet(_BTN_GHOST)
        add.clicked.connect(self._add_qa)
        head.addWidget(add, 0)
        close = QPushButton("退出全屏")
        close.setCursor(Qt.PointingHandCursor)
        close.setMinimumHeight(int(FONT_BODY * 1.6 + 8))
        close.setStyleSheet(_BTN_GHOST)
        close.clicked.connect(self._exit)
        head.addWidget(close, 0)
        root.addLayout(head)
        scroll = QScrollArea()
        scroll.setObjectName("KnowledgeReadScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("#KnowledgeReadScroll { background:transparent; border:none; }")
        host_w = QWidget()
        self._lay = QVBoxLayout(host_w)
        self._lay.setContentsMargins(0, 0, 8, 0)
        self._lay.setSpacing(12)
        scroll.setWidget(host_w)
        root.addWidget(scroll, 1)
        self._seed = {
            str(qa.get("id") or "")
            for qa in (card.get("qa") or [])
            if isinstance(qa, dict) and (
                str(qa.get("question") or "").strip() or str(qa.get("answer") or "").strip()
            )
        }
        self._rebuild()

    def _clear(self) -> None:
        while self._lay.count():
            item = self._lay.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._editors = {}

    def _rebuild(self) -> None:
        self._clear()
        shown = 0
        for qa in self._card.get("qa") or []:
            if not isinstance(qa, dict):
                continue
            if not qa.get("id"):
                qa["id"] = elm._card_qa_id()
            qid = str(qa.get("id") or "")
            question = str(qa.get("question") or "").strip()
            answer = str(qa.get("answer") or "").strip()
            editing = qid not in self._seed or not (question or answer)
            if not editing and not question and not answer:
                continue
            if shown:
                self._lay.addWidget(_qa_rule())
            if editing:
                self._lay.addWidget(self._edit_block(qa))
            else:
                self._lay.addWidget(_qa_read_block(question, answer))
            shown += 1
        if not shown:
            empty = QLabel("没有问答")
            empty.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
            self._lay.addWidget(empty)
        self._lay.addStretch(1)

    def _edit_block(self, qa: Dict[str, Any]) -> QWidget:
        block = QWidget()
        lay = QVBoxLayout(block)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        question = _QaText("问题", str(qa.get("question") or ""))
        answer = _QaText("回答", str(qa.get("answer") or ""))
        question.textChanged.connect(self._schedule_save)
        answer.textChanged.connect(self._schedule_save)
        q_line = QHBoxLayout()
        q_line.setSpacing(8)
        q_line.addWidget(_qa_tag("问", "#c4b5fd"), 0, Qt.AlignTop)
        q_line.addWidget(question, 1)
        a_line = QHBoxLayout()
        a_line.setSpacing(8)
        a_line.addWidget(_qa_tag("答", "#94a3b8"), 0, Qt.AlignTop)
        a_line.addWidget(answer, 1)
        lay.addLayout(q_line)
        lay.addLayout(a_line)
        self._editors[str(qa.get("id") or "")] = {"q": question, "a": answer, "qa": qa}
        return block

    def _add_qa(self) -> None:
        self._flush()
        self._card.setdefault("qa", []).append(
            {"id": elm._card_qa_id(), "question": "", "answer": ""}
        )
        self._rebuild()
        self._emit()

    def _schedule_save(self) -> None:
        if self._timer is None:
            self._timer = QTimer(self)
            self._timer.setSingleShot(True)
            self._timer.timeout.connect(self._flush)
        self._timer.start(400)

    def _flush(self) -> None:
        for row in self._editors.values():
            qa = row["qa"]
            qa["question"] = row["q"].toPlainText()
            qa["answer"] = row["a"].toPlainText()
        self._emit()

    def _emit(self) -> None:
        if callable(self._on_change):
            self._on_change()

    def _exit(self) -> None:
        if self._timer is not None:
            self._timer.stop()
        self._flush()
        self.exit_requested.emit()

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        if watched is self.parentWidget() and event.type() == QEvent.Resize:
            self.setGeometry(self.parentWidget().rect())
        return super().eventFilter(watched, event)


def _qa_read_block(question: str, answer: str) -> QWidget:
    block = QWidget()
    lay = QVBoxLayout(block)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    if question:
        lay.addLayout(_qa_read_line("问", "#c4b5fd", question))
    if answer:
        lay.addLayout(_qa_read_line("答", "#94a3b8", answer))
    return block


def _qa_read_line(tag: str, color: str, text: str) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(8)
    row.addWidget(_qa_tag(tag, color), 0, Qt.AlignTop)
    body = QLabel(text)
    body.setWordWrap(True)
    body.setAlignment(Qt.AlignLeft | Qt.AlignTop)
    body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    body.setStyleSheet(label_css(FONT_H3, "#f8fafc"))
    row.addWidget(body, 1)
    return row


class _QaText(QTextEdit):
    """问答文字：无边框、自动换行，高度跟着内容走，单行不能再上下滚动。"""

    def __init__(self, placeholder: str, text: str = "", parent: Optional[QWidget] = None,
                 reading: bool = False) -> None:
        super().__init__(parent)
        self._placeholder = placeholder
        self._fitting = False
        self.setFrameShape(QFrame.NoFrame)
        self.setStyleSheet(
            "QTextEdit { background:transparent; border:none; color:#f8fafc; "
            "font-size:" + str(FONT_H3) + "px; padding:0; }"
        )
        self.setLineWrapMode(QTextEdit.WidgetWidth)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(0)
        self.setPlainText(text)
        self.set_reading(reading)
        self.textChanged.connect(self._grow)
        self._grow()

    def set_reading(self, reading: bool) -> None:
        self.setReadOnly(reading)
        self.setPlaceholderText("" if reading else self._placeholder)
        if reading:
            self.setTextInteractionFlags(Qt.TextSelectableByMouse)

    def _grow(self) -> None:
        if self._fitting:
            return
        self._fitting = True
        try:
            self.document().setDocumentMargin(0)
            doc_h = int(self.document().size().height())
            floor = int(FONT_H3 * 1.6)
            height = max(floor, doc_h + 8)
            if self.height() != height:
                self.setFixedHeight(height)
        finally:
            self._fitting = False

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._grow()

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.ignore()


class KnowledgeCardWidget(QFrame):
    """知识卡：与单词卡、句子卡同一套卡片外框。阅读模式只展示已有问答。"""

    changed = Signal()
    delete_requested = Signal()

    def __init__(self, card: Dict[str, Any], on_change: Optional[Callable[[], None]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._card = card
        self._on_change = on_change
        self._rows: List[Dict[str, Any]] = []
        if not self._card.get("qa_mode"):
            qa = self._card.get("qa") or []
            self._card["qa_mode"] = "edit" if not qa else "read"
        self.setObjectName("_Card")
        self.setStyleSheet(_card_border(_ACCENT_KNOWLEDGE))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        root = QHBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(6)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(6)
        remove = QPushButton("✕")
        remove.setAutoDefault(False)
        remove.setFixedSize(30, 30)
        remove.setCursor(Qt.PointingHandCursor)
        remove.setToolTip("删除此卡片")
        remove.setStyleSheet(
            "QPushButton { background:transparent; color:#64748b; border:none; "
            "font-size:" + str(FONT_XS) + "px; }"
            "QPushButton:hover { color:#ef4444; }"
        )
        remove.clicked.connect(lambda _=False: self.delete_requested.emit())
        left.addWidget(remove, 0, Qt.AlignTop)
        self._title_lab = QLabel(_vtext(str(self._card.get("title") or "知识")))
        self._title_lab.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self._title_lab.setStyleSheet(_CSS_TITLE_SIDE)
        self._title_lab.setCursor(Qt.PointingHandCursor)
        self._title_lab.mouseDoubleClickEvent = self._on_title_double_click  # type: ignore[assignment]
        left.addWidget(self._title_lab, 1)
        self._mode_btn = QPushButton("阅读")
        self._mode_btn.setAutoDefault(False)
        self._mode_btn.setCursor(Qt.PointingHandCursor)
        self._mode_btn.setStyleSheet(_CSS_SIDE_BTN)
        self._mode_btn.setMinimumHeight(64)
        self._mode_btn.clicked.connect(self._toggle_mode)
        left.addWidget(self._mode_btn, 0, Qt.AlignBottom)
        left_bar = QWidget()
        left_bar.setLayout(left)
        left_bar.setFixedWidth(46)
        left_bar.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        root.addWidget(left_bar, 0)

        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(8)
        tools = QHBoxLayout()
        tools.setSpacing(8)
        self._add_btn = QPushButton("添加问答")
        self._add_btn.setAutoDefault(False)
        self._add_btn.setCursor(Qt.PointingHandCursor)
        self._add_btn.setStyleSheet(_BTN_GHOST)
        self._add_btn.setMinimumHeight(int(FONT_BODY * 1.6 + 8))
        self._add_btn.clicked.connect(self._add_qa)
        tools.addWidget(self._add_btn, 0)
        self._read_btn = QPushButton("全屏阅读")
        self._read_btn.setAutoDefault(False)
        self._read_btn.setCursor(Qt.PointingHandCursor)
        self._read_btn.setStyleSheet(_BTN_GHOST)
        self._read_btn.setMinimumHeight(int(FONT_BODY * 1.6 + 8))
        self._read_btn.clicked.connect(self._open_read)
        tools.addWidget(self._read_btn, 0)
        tools.addStretch(1)
        body.addLayout(tools)
        self._host = QWidget()
        self._qa_lay = QVBoxLayout(self._host)
        self._qa_lay.setContentsMargins(0, 0, 0, 0)
        self._qa_lay.setSpacing(10)
        self._scroll = QScrollArea()
        self._scroll.setObjectName("KnowledgeQaScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("#KnowledgeQaScroll { background:transparent; border:none; }")
        self._scroll.setWidget(self._host)
        body.addWidget(self._scroll, 0)
        self._grip = _QaHeightGrip()
        self._grip.dragged.connect(self._on_grip)
        self._grip.released.connect(self._commit_height)
        body.addWidget(self._grip, 0)
        root.addLayout(body, 1)
        saved = int(self._card.get("body_height") or 0)
        self._set_body_height(saved or _QA_BODY_DEFAULT)
        self._rebuild()

    def _on_title_double_click(self, _event) -> None:
        cur = str(self._card.get("title") or "")
        text, ok = QInputDialog.getText(self, "卡片标题", "输入卡片标题：", text=cur)
        if ok:
            self._card["title"] = text.strip()
            self._title_lab.setText(_vtext(text.strip() or "知识"))
            self._emit_change()

    def _is_edit(self) -> bool:
        return self._card.get("qa_mode") != "read"

    def _toggle_mode(self) -> None:
        self._card["qa_mode"] = "read" if self._is_edit() else "edit"
        self._rebuild()
        self._emit_change()

    def _rebuild(self) -> None:
        while self._qa_lay.count():
            item = self._qa_lay.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._rows = []
        editing = self._is_edit()
        self._add_btn.setVisible(editing)
        self._mode_btn.setText(_vtext("阅读" if editing else "编辑"))
        shown = False
        for qa in (self._card.get("qa") or []):
            if not isinstance(qa, dict):
                continue
            if shown:
                self._qa_lay.addWidget(_qa_rule())
            if self._qa_lay_add(qa, editing):
                shown = True
            elif self._qa_lay.count():
                leftover = self._qa_lay.takeAt(self._qa_lay.count() - 1)
                widget = leftover.widget()
                if widget is not None:
                    widget.deleteLater()
        if not shown and not editing:
            empty = QLabel("没有问答")
            empty.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
            self._qa_lay.addWidget(empty)

    def _qa_lay_add(self, qa: Dict[str, Any], editing: bool) -> bool:
        question_text = str(qa.get("question") or "")
        answer_text = str(qa.get("answer") or "")
        if not editing and not question_text.strip() and not answer_text.strip():
            return False
        self._qa_lay.addWidget(self._make_row(qa, editing, question_text, answer_text))
        return True

    def _make_row(self, qa: Dict[str, Any], editing: bool, question_text: str, answer_text: str) -> QWidget:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        text_col = QVBoxLayout()
        text_col.setSpacing(6)
        if not qa.get("id"):
            qa["id"] = elm._card_qa_id()
        question = _QaText("问题", question_text, reading=not editing)
        answer = _QaText("回答", answer_text, reading=not editing)
        q_tag = _qa_tag("问", "#c4b5fd")
        a_tag = _qa_tag("答", "#94a3b8")
        if not editing and not question_text.strip():
            question.hide()
            q_tag.hide()
        if not editing and not answer_text.strip():
            answer.hide()
            a_tag.hide()
        question.textChanged.connect(self._sync)
        answer.textChanged.connect(self._sync)
        q_line = QHBoxLayout()
        q_line.setSpacing(8)
        q_line.addWidget(q_tag, 0, Qt.AlignTop)
        q_line.addWidget(question, 1)
        a_line = QHBoxLayout()
        a_line.setSpacing(8)
        a_line.addWidget(a_tag, 0, Qt.AlignTop)
        a_line.addWidget(answer, 1)
        text_col.addLayout(q_line)
        text_col.addLayout(a_line)
        lay.addLayout(text_col, 1)
        delete = QPushButton("✕")
        delete.setAutoDefault(False)
        delete.setFixedSize(24, 24)
        delete.setCursor(Qt.PointingHandCursor)
        delete.setVisible(editing)
        delete.setStyleSheet(
            "QPushButton { background:transparent; color:#64748b; border:none; }"
            "QPushButton:hover { color:#ef4444; }"
        )
        delete.clicked.connect(lambda _=False, item=qa: self._remove_qa(item))
        lay.addWidget(delete, 0, Qt.AlignTop)
        self._rows.append({"qa": qa, "q": question, "a": answer})
        return row

    def _add_qa(self) -> None:
        if not self._is_edit():
            return
        self._card.setdefault("qa", []).append(
            {"id": elm._card_qa_id(), "question": "", "answer": ""}
        )
        self._rebuild()
        self._emit_change()

    def _remove_qa(self, qa: Dict[str, Any]) -> None:
        if not self._is_edit():
            return
        qid = str(qa.get("id") or "")
        self._card["qa"] = [
            item for item in (self._card.get("qa") or [])
            if str(item.get("id") or "") != qid
        ]
        self._rebuild()
        self._emit_change()

    def _open_read(self) -> None:
        self._sync()
        host = self.parentWidget()
        while host is not None:
            opener = getattr(host, "open_knowledge_fill", None)
            if callable(opener):
                opener(self._card, on_done=self._rebuild, on_change=self._emit_change)
                return
            host = host.parentWidget()
        window = self.window()
        page = KnowledgeReadSurface(self._card, on_change=self._emit_change, parent=window)
        page.setGeometry(window.rect())
        window.installEventFilter(page)

        def _leave() -> None:
            window.removeEventFilter(page)
            page.deleteLater()
            self._rebuild()

        page.exit_requested.connect(_leave)
        page.show()
        page.raise_()

    def _set_body_height(self, height: int) -> None:
        height = max(_QA_BODY_MIN, min(_QA_BODY_MAX, int(height)))
        self._scroll.setFixedHeight(height)
        self._grip.set_origin(height)
        self.updateGeometry()
        parent = self.parentWidget()
        if parent is not None:
            parent.updateGeometry()

    def _on_grip(self, height: int) -> None:
        self._set_body_height(height)

    def _commit_height(self) -> None:
        self._card["body_height"] = self._scroll.height()
        self._emit_change()

    def _sync(self) -> None:
        for row in self._rows:
            row["qa"]["question"] = row["q"].toPlainText()
            row["qa"]["answer"] = row["a"].toPlainText()
        self._emit_change()
        self.updateGeometry()
        parent = self.parentWidget()
        if parent is not None:
            parent.updateGeometry()

    def _emit_change(self) -> None:
        if callable(self._on_change):
            self._on_change()
        self.changed.emit()


# ─────────────────────────────────────────────────────────────────────────────
# 卡片容器（block）
# ─────────────────────────────────────────────────────────────────────────────

_LAYOUTS = ("default", "space-between", "center")


class CardBlock(QFrame):
    """卡片容器：横向排列子卡片；底部常驻工具条（不再悬浮显隐）。

    - 无样式（除细分隔）；内部横向排列。
    - 工具条（布局：默认 / 两端 / 居中 + 加词 / 加句 / 加知）常驻底部，始终可见可预期。
    - 文字不可输入在 block 中。
    """

    changed = Signal()
    add_card_requested = Signal(str)  # card type: word | sentence | knowledge
    navigate_to_word = Signal(str)
    navigate_to_sentence = Signal(str)
    delete_requested = Signal()

    def __init__(self, block: Dict[str, Any], workspace: Dict[str, Any],
                 on_change: Optional[Callable[[], None]] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._block = block
        self._ws = workspace
        self._on_change = on_change
        self._layout_mode = str(block.get("layout", "default") or "default")
        if self._layout_mode not in _LAYOUTS:
            self._layout_mode = "default"
        self.setFrameShape(QFrame.NoFrame)
        self.setStyleSheet("CardBlock { background:transparent; border:none; }")
        # 卡片容器本身也用「确定的高度」：高度由内部子卡片决定，不随窗口纵向拉伸。
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 14, 0, 0)
        root.setSpacing(6)

        # 右上角删除按钮（卡片容器）
        head = QHBoxLayout()
        head.addStretch(1)
        self._del_btn = QPushButton("✕")
        self._del_btn.setFixedSize(30, 30)
        self._del_btn.setCursor(Qt.PointingHandCursor)
        self._del_btn.setToolTip("删除此卡片容器")
        self._del_btn.setStyleSheet(
            "QPushButton { background:transparent; color:#64748b; border:none; font-size:" + str(FONT_XS) + "px; }"
            "QPushButton:hover { color:#ef4444; }"
        )
        self._del_btn.clicked.connect(lambda _=False: self.delete_requested.emit())
        head.addWidget(self._del_btn)
        root.addLayout(head)

        self._host = QWidget()
        self._host_lay = QHBoxLayout(self._host)
        self._host_lay.setContentsMargins(0, 0, 0, 0)
        self._host_lay.setSpacing(12)
        root.addWidget(self._host, 0)

        # 常驻工具条（不再悬浮出现，避免“悬浮之后莫名其妙多出来按钮”）
        self._tools = QWidget()
        tl = _FlowLayout(self._tools)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(4)
        for label, mode in (("默认", "default"), ("两端", "space-between"), ("居中", "center")):
            b = QPushButton(label)
            b.setFixedHeight(36)
            b.setStyleSheet(_CSS_BTN_GHOST if mode != self._layout_mode else _CSS_BTN)
            b.clicked.connect(lambda _=False, m=mode: self._set_layout(m))
            tl.addWidget(b)
        for label, ctype in (("+词", "word"), ("+句", "sentence"), ("+知", "knowledge")):
            b = QPushButton(label)
            b.setFixedHeight(36)
            b.setStyleSheet(_CSS_BTN)
            b.clicked.connect(lambda _=False, t=ctype: self.add_card_requested.emit(t))
            tl.addWidget(b)
        root.addWidget(self._tools)

        self._rebuild()

    def _set_layout(self, mode: str) -> None:
        self._layout_mode = mode
        self._block["layout"] = mode
        for b in self._tools.findChildren(QPushButton):
            if b.text() in ("默认", "两端", "居中"):
                m = {"默认": "default", "两端": "space-between", "居中": "center"}[b.text()]
                b.setStyleSheet(_CSS_BTN_GHOST if m != mode else _CSS_BTN)
        self._apply_layout()
        self._emit_change()

    def _apply_layout(self) -> None:
        lay = self._host_lay
        while lay.count():
            lay.takeAt(0)
        cards = [c for c in (self._block.get("cards") or []) if isinstance(c, dict)]
        if self._layout_mode == "center":
            lay.addStretch(1)
        elif self._layout_mode == "space-between":
            lay.addStretch(1)
        for i, c in enumerate(cards):
            w = self._build_card(c)
            if self._layout_mode == "space-between" and i > 0:
                lay.addStretch(1)
            lay.addWidget(w, 1)
        if self._layout_mode in ("center", "space-between"):
            lay.addStretch(1)
        if not cards:
            empty = QLabel("（空容器：悬浮此处 → 点 +词 / +句 / +知 添加卡片）")
            empty.setStyleSheet("color:#64748b; padding:16px;")
            lay.addWidget(empty)

    def _build_card(self, card: Dict[str, Any]) -> QWidget:
        ctype = card.get("type")
        if ctype == "word":
            w = WordCardWidget(card, self._ws, self._on_child_change, self._host)
        elif ctype == "sentence":
            w = SentenceCardWidget(card, self._ws, self._on_child_change, self._host)
        elif ctype == "knowledge":
            w = KnowledgeCardWidget(card, self._on_child_change, self._host)
        else:
            w = QLabel(f"未知卡片类型：{ctype}")
        # 卡片宽度拉伸到 100%（容器内横向分配）；高度用「确定的高度」，不随窗口变化。
        # WordCardWidget/SentenceCardWidget/KnowledgeCardWidget 自身已 setFixedHeight，
        # 这里再显式固定垂直策略，确保容器内也不被纵向拉伸。
        w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if hasattr(w, "navigate_to_word"):
            w.navigate_to_word.connect(self.navigate_to_word.emit)
        if hasattr(w, "navigate_to_sentence"):
            w.navigate_to_sentence.connect(self.navigate_to_sentence.emit)
        w.installEventFilter(self)
        return w

    def _rebuild(self) -> None:
        self._apply_layout()
        self._apply_fixed_height()

    def _apply_fixed_height(self) -> None:
        """卡片容器高度由「内容（子卡片）自然高度」决定，不随窗口高度变化。

        子卡片横向排列，容器高度取子卡片最高者 + 工具条；设上下限，超上限滚动。
        """
        self.setMinimumHeight(120)
        self.setMaximumHeight(560)

    def add_card(self, ctype: str) -> None:
        card = {
            "word": elm.default_word_card,
            "sentence": elm.default_sentence_card,
            "knowledge": elm.default_knowledge_card,
        }.get(ctype, elm.default_word_card)()
        self._block.setdefault("cards", []).append(card)
        self._apply_layout()
        self._emit_change()

    def _on_child_change(self) -> None:
        # 子卡片内容变化可能改变其固定高度，需同步刷新容器自身固定高度。
        self._apply_fixed_height()
        self._emit_change()

    def _emit_change(self) -> None:
        if callable(self._on_change):
            self._on_change()
        self.changed.emit()


# ═══════════════════════════════════════════════════════════════════════════
# 文章卡片（写作）：左=正文编辑（题目 + 作文），右=AI 对话 + 雅思批改区
# ═══════════════════════════════════════════════════════════════════════════
def essay_word_count(text: str) -> int:
    """英文按词计，汉字按字计，混排时加在一起。"""
    words = re.findall(r"[A-Za-z0-9]+(?:['’][A-Za-z]+)?", text or "")
    cjk = re.findall(r"[\u4e00-\u9fff]", text or "")
    return len(words) + len(cjk)


class _EssayEdit(QTextEdit):
    """作文正文。回车后的段尾空隙是字号的一半。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._gap = FONT_H3 / 2.0
        self._fitting_gap = False

    def setPlainText(self, text: str) -> None:  # type: ignore[override]
        super().setPlainText(text)
        self.apply_paragraph_gap()

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        super().keyPressEvent(event)
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.apply_paragraph_gap()

    def insertFromMimeData(self, source) -> None:  # type: ignore[override]
        super().insertFromMimeData(source)
        self.apply_paragraph_gap()

    def apply_paragraph_gap(self) -> None:
        if self._fitting_gap:
            return
        self._fitting_gap = True
        cursor = QTextCursor(self.document())
        cursor.beginEditBlock()
        try:
            block = self.document().begin()
            while block.isValid():
                fmt = block.blockFormat()
                if fmt.topMargin() != 0 or abs(fmt.bottomMargin() - self._gap) > 0.1:
                    fmt.setTopMargin(0)
                    fmt.setBottomMargin(self._gap)
                    fmt.setLineHeight(100, QTextBlockFormat.ProportionalHeight)
                    mark = QTextCursor(block)
                    mark.setBlockFormat(fmt)
                block = block.next()
        finally:
            cursor.endEditBlock()
            self._fitting_gap = False


class ArticleCardWidget(QFrame):
    """写作文章卡片：左右布局（类单词卡）。

    左侧：题目 + 可编辑正文（创建后直接输入正常文字）。
    右侧：AI 写作助手（多轮对话，上下文含题目与全文；发送按钮旁有「提交文章」）。
    提交后按雅思标准严格批改：评分 / 每段评论 / 逐句优化（diff，标红+悬浮 tooltip），
    状态变为「已提交」并有样式体现；可切换「修改后模式」展示改后全文（标绿）。
    """

    changed = Signal()
    delete_requested = Signal()
    chat_ready = Signal(str)
    grade_ready = Signal(object)

    def __init__(self, card: Dict[str, Any], on_change: Optional[Callable[[], None]] = None,
                 ctx: Optional[Dict[str, Any]] = None) -> None:
        super().__init__()
        self._card = card
        self._on_change = on_change
        self._ctx = ctx or {}
        node = self._ctx.get("node") or {}
        self._topic = str(node.get("title", "") or "（未命名题目）")
        self._diff_on = True
        self._loading = True
        self._essay_timer: Optional[QTimer] = None
        if not self._card.get("id"):
            self._card["id"] = elm.new_id("ac")
        self._card.setdefault("submissions", [])
        self._build_ui()
        self._load_from_card()
        self._loading = False
        # 水平撑满块容器（100% 宽），垂直按内容自然高度（不随窗口拉伸）。
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._apply_status_style(self._card.get("status") == "submitted")

    # ── UI ──
    def _build_ui(self) -> None:
        self.setFrameStyle(QFrame.StyledPanel)
        # 仅卡片外框保留细边框（提交态变绿）；内部子块一律无边框，避免「每个 block 都有框」。
        self.setStyleSheet(
            "QFrame { background:#0f172a; border:1px solid #334155; "
            "border-radius:14px; }"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        content = QHBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(10)

        # 左侧竖向 header 栏（学习单词卡）：顶部 ✕ 删除，中部竖排标题（双击编辑）。
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(6)

        self._del_btn = QPushButton("✕")
        self._del_btn.setFixedSize(30, 30)
        self._del_btn.setCursor(Qt.PointingHandCursor)
        self._del_btn.setToolTip("删除此卡片")
        self._del_btn.setStyleSheet(
            "QPushButton { background:transparent; color:#64748b; border:none; "
            "font-size:" + str(FONT_XS) + "px; }"
            "QPushButton:hover { color:#ef4444; }"
        )
        self._del_btn.clicked.connect(lambda _=False: self.delete_requested.emit())
        left.addWidget(self._del_btn, 0, Qt.AlignTop)

        self._title_lab = QLabel(_vtext(str(self._card.get("title", "") or "作文")))
        self._title_lab.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self._title_lab.setStyleSheet(_CSS_TITLE_SIDE)
        self._title_lab.setCursor(Qt.PointingHandCursor)
        self._title_lab.mouseDoubleClickEvent = self._on_title_double_click  # type: ignore[assignment]
        left.addWidget(self._title_lab, 1)

        # 右侧 AI 显隐切换（放在左栏底部）
        self._ai_toggle = QPushButton("AI")
        self._ai_toggle.setFixedSize(30, 30)
        self._ai_toggle.setCursor(Qt.PointingHandCursor)
        self._ai_toggle.setToolTip("显示/隐藏 AI 写作助手")
        self._ai_toggle.setStyleSheet(
            "QPushButton { background:transparent; color:#64748b; border:none; "
            "font-size:" + str(FONT_XS) + "px; font-weight:700; }"
            "QPushButton:hover { color:#3b82f6; }"
        )
        self._ai_toggle.clicked.connect(self._toggle_ai)
        left.addWidget(self._ai_toggle, 0, Qt.AlignBottom)

        # 左下角：进入全屏撰写
        self._fs_btn = QPushButton("⛶")
        self._fs_btn.setFixedSize(30, 30)
        self._fs_btn.setCursor(Qt.PointingHandCursor)
        self._fs_btn.setToolTip("全屏撰写")
        self._fs_btn.setStyleSheet(
            "QPushButton { background:transparent; color:#64748b; border:none; "
            "font-size:" + str(FONT_XS) + "px; }"
            "QPushButton:hover { color:#3b82f6; }"
        )
        self._fs_btn.clicked.connect(self._open_fullscreen)
        left.addWidget(self._fs_btn, 0, Qt.AlignBottom)

        left_bar = QWidget()
        left_bar.setLayout(left)
        left_bar.setFixedWidth(46)
        # 左侧栏纵向填满卡片高度：否则主体变高后 header 因默认 Preferred 在卡片内居中。
        left_bar.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        content.addWidget(left_bar, 0)

        # 左栏与主体之间的竖向分割线（用分割线而非边框）
        vdiv = QFrame()
        vdiv.setFixedWidth(1)
        vdiv.setStyleSheet("QFrame { background:#334155; border:none; }")
        vdiv.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        content.addWidget(vdiv, 0)

        # 右侧主体
        main = QVBoxLayout()
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(8)

        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(10)

        # 左：可编辑正文，或某次提交的对照/修改后全文（评语跟在正文后面，不固定在底部）。
        left_p = QWidget()
        lv = QVBoxLayout(left_p)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(0)
        self._left_stack = QStackedWidget()
        self._essay = _EssayEdit()
        self._essay.setPlaceholderText("在此直接撰写作文……")
        self._essay.setStyleSheet(
            "QTextEdit { background:transparent; border:none; color:#e2e8f0; "
            "font-size:" + str(FONT_H3) + "px; padding:10px; }"
        )
        self._essay.setLineWrapMode(QTextEdit.WidgetWidth)
        self._essay.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._essay.textChanged.connect(self._on_essay_changed)
        self._ctx["cursor"] = lambda: writing_snapshot(self._essay)
        self._left_stack.addWidget(self._essay)
        self._left_stack.addWidget(self._build_record_view())
        lv.addWidget(self._left_stack, 1)

        self._assist = EssayAssistPanel(self._card, self._topic, context=self._ctx)
        self._assist.setMinimumWidth(220)
        self._assist.changed.connect(self._emit_change)
        self._assist.changed.connect(lambda: self._apply_status_style(self._card.get("status") == "submitted"))
        self._assist.view_changed.connect(self._on_assist_view)
        self._assist.fill_toggled.connect(self._set_essay_pane)

        split.addWidget(left_p)
        split.addWidget(self._assist)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setChildrenCollapsible(True)
        split.setOpaqueResize(True)
        self._split = split
        self._ai_width = 320
        QTimer.singleShot(0, self._fit_assist)

        main.addWidget(split, 1)
        content.addLayout(main, 1)
        root.addLayout(content, 1)

        grip = QFrame()
        grip.setFixedHeight(8)
        grip.setCursor(Qt.SplitVCursor)
        grip.setStyleSheet("QFrame { background:transparent; border:none; }")
        self._grip_start_y: Optional[int] = None
        self._grip_start_h: Optional[int] = None
        grip.mousePressEvent = lambda e: self._grip_press(e)
        grip.mouseMoveEvent = lambda e: self._grip_move(e)
        grip.mouseReleaseEvent = lambda e: self._grip_release(e)
        root.addWidget(grip)
        self._lock_height(460)

    def _build_record_view(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        inner = QWidget()
        inner_lay = QVBoxLayout(inner)
        inner_lay.setContentsMargins(8, 8, 8, 12)
        inner_lay.setSpacing(10)
        bar = QHBoxLayout()
        self._btn_diff = QPushButton("差异对照")
        self._btn_clean = QPushButton("修改后全文")
        for btn in (self._btn_diff, self._btn_clean):
            btn.setAutoDefault(False)
            btn.setStyleSheet(_BTN_GHOST)
        self._btn_diff.clicked.connect(lambda: self._set_diff(True))
        self._btn_clean.clicked.connect(lambda: self._set_diff(False))
        bar.addWidget(self._btn_diff)
        bar.addWidget(self._btn_clean)
        bar.addStretch(1)
        inner_lay.addLayout(bar)
        self._comment = QLabel()
        self._comment.setWordWrap(True)
        self._comment.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._comment.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._comment.setFont(font(FONT_BODY))
        self._comment.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        inner_lay.addWidget(self._comment)
        from app.apps.english_learning.widgets.essay_diff import DiffText
        self._diff_view = DiffText()
        inner_lay.addWidget(self._diff_view)
        inner_lay.addStretch(1)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)
        return page

    def _lock_height(self, height: int) -> None:
        height = max(320, int(height))
        self.setMinimumHeight(height)
        self.setMaximumHeight(height)

    # ── 高度拖拽 ──
    def _grip_press(self, ev) -> None:
        self._grip_start_y = ev.globalY()
        self._grip_start_h = self.height()

    def _grip_move(self, ev) -> None:
        if self._grip_start_y is None or self._grip_start_h is None:
            return
        dy = self._grip_start_y - ev.globalY()
        self._lock_height(self._grip_start_h + dy)

    def _grip_release(self, _ev) -> None:
        self._grip_start_y = None
        self._grip_start_h = None

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        QTimer.singleShot(0, self._fit_assist)

    def _fit_assist(self) -> None:
        width = self._split.width()
        if width < 80:
            return
        assist = min(max(280, self._ai_width), max(220, width // 2))
        self._split.setSizes([max(0, width - assist), assist])
        self._assist.reflow()

    def _set_essay_pane(self, expanded: bool) -> None:
        left = self._split.widget(0)
        if left is None:
            return
        if expanded:
            left.hide()
            return
        left.show()
        self._split.setSizes([
            max(200, self.width() - self._ai_width),
            self._ai_width,
        ])
        self._assist.reflow()

    def _toggle_ai(self) -> None:
        w = self._split.widget(1)
        height = self.height()
        if w.isVisible():
            self._ai_width = max(220, w.width())
            w.hide()
        else:
            w.show()
            self._split.setSizes([max(200, self.width() - self._ai_width), self._ai_width])
        self._lock_height(height)

    # ── 标题编辑（双击，仿单词卡）──
    def _on_title_double_click(self, _event) -> None:
        cur = str(self._card.get("title", "") or "")
        text, ok = QInputDialog.getText(self, "卡片标题", "输入卡片标题：", text=cur)
        if ok:
            self._card["title"] = text.strip()
            self._title_lab.setText(_vtext(text.strip() or "作文"))
            self._emit_change()

    # ── 加载 ──
    def _load_from_card(self) -> None:
        self._essay.setPlainText(self._card.get("essay", "") or "")
        self._assist.reload()
        self._left_stack.setCurrentIndex(0)

    def _on_assist_view(self, mode: str) -> None:
        if mode == "record" and self._assist.viewing():
            self._left_stack.setCurrentIndex(1)
            QTimer.singleShot(0, self._show_record)
        else:
            self._left_stack.setCurrentIndex(0)

    def _set_diff(self, on: bool) -> None:
        self._diff_on = on
        self._show_record()

    def _show_record(self) -> None:
        sub = self._assist.viewing()
        if not isinstance(sub, dict):
            return
        original = str(sub.get("essay") or "")
        revised = str(sub.get("revised") or original)
        if self._diff_on:
            fill_diff(self._diff_view, original, revised)
        else:
            fill_plain(self._diff_view, revised)
        height = int(self._diff_view.document().size().height()) + 16
        self._diff_view.setFixedHeight(max(80, height))
        self._comment.setText(comment_plain(sub.get("grade") or {}))

    # ── 全屏撰写 ──
    def _open_fullscreen(self) -> None:
        host = self.parentWidget()
        while host is not None:
            opener = getattr(host, "open_article_fill", None)
            if callable(opener):
                opener(
                    self._card, self._topic, self._reload_after_fullscreen,
                    on_change=self._emit_change, context=self._ctx,
                )
                return
            host = host.parentWidget()
        dlg = ArticleFullscreenDialog(
            self._card, self._topic, self, on_change=self._emit_change, context=self._ctx,
        )
        dlg.finished.connect(lambda _=0: self._reload_after_fullscreen())
        dlg.exec_()

    def _reload_after_fullscreen(self) -> None:
        # 全屏编辑后，把正文 / 对话 / 批改同步回卡片。
        self._ctx["cursor"] = lambda: writing_snapshot(self._essay)
        self._load_from_card()

    # ── 正文 ──
    def _on_essay_changed(self) -> None:
        if self._loading:
            return
        previous = str(self._card.get("essay") or "")
        current = self._essay.toPlainText()
        self._card["essay"] = current
        from app.apps.english_learning.widgets.my_essays import note_essay_change
        note_essay_change(self._card, previous, current)
        if self._essay_timer is None:
            self._essay_timer = QTimer(self)
            self._essay_timer.setSingleShot(True)
            self._essay_timer.timeout.connect(self._flush_essay)
        self._essay_timer.start(400)

    def _flush_essay(self) -> None:
        self._emit_change()

    # ── 对话 ──
    def _append_chat(self, role: str, content: str) -> None:
        prefix = "你：" if role == "user" else "AI："
        self._chat.append(prefix + content)

    def _busy(self, on: bool) -> None:
        self._running = on
        self._send_btn.setEnabled(not on)
        self._submit_btn.setEnabled(not on)
        self._input.setEnabled(not on)

    def _on_send(self) -> None:
        if self._running:
            return
        text = self._input.text().strip()
        if not text:
            return
        self._input.clear()
        self._card.setdefault("history", []).append(
            {"role": "user", "content": text})
        self._append_chat("user", text)
        self._busy(True)
        threading.Thread(target=self._run_chat, daemon=True).start()

    def _run_chat(self) -> None:
        try:
            from app.apps.english_learning.ai_analyzer import chat_essay
            reply = chat_essay(self._card.get("history", []),
                               self._topic, self._card.get("essay", ""))
        except Exception as e:  # noqa: BLE001
            reply = f"[调用失败] {e}"
        self.chat_ready.emit(reply)

    def _on_chat_ready(self, reply: str) -> None:
        self._card.setdefault("history", []).append(
            {"role": "assistant", "content": reply})
        self._append_chat("assistant", reply)
        self._busy(False)
        self._emit_change()

    # ── 提交批改 ──
    def _on_submit(self) -> None:
        if self._running:
            return
        essay = (self._card.get("essay", "") or "").strip()
        if not essay:
            QMessageBox.information(self, "提示", "请先输入作文内容再提交。")
            return
        self._busy(True)
        self._chat.append("<p style='color:#94a3b8'>AI：正在批改中…</p>")
        threading.Thread(target=self._run_grade, daemon=True).start()

    def _run_grade(self) -> None:
        from app.apps.english_learning.ai_analyzer import safe_grade_essay

        res = safe_grade_essay(self._card.get("essay", ""), self._topic)
        self.grade_ready.emit(res)

    def _on_graded(self, res: Dict[str, Any]) -> None:
        self._busy(False)
        if res.get("error"):
            err = html.escape(str(res["error"]))
            self._grade.setHtml(f"<p style='color:#ef4444'>批改失败：{err}</p>")
            QMessageBox.warning(self, "作文批改", f"批改失败：{res['error']}")
            return
        self._card["grade"] = res
        self._card["status"] = "submitted"
        self._card["content_cleared"] = False
        from app.apps.english_learning.widgets.my_essays import _stamp_now
        self._card["updated_at"] = _stamp_now()
        band = res.get("band", "")
        self._chat.append(
            f"<p style='color:#22c55e'>AI：已提交，评分 {band}</p>")
        self._apply_status_style(True)
        self._render_grade()
        self._emit_change()

    def _on_toggle_mode(self) -> None:
        self._revised_mode = not self._revised_mode
        self._mode_btn.setText("原文差异" if self._revised_mode else "修改后模式")
        self._render_grade()

    # ── 渲染 ──
    def _render_grade(self) -> None:
        res = self._card.get("grade")
        if not res or res.get("error"):
            return
        parts: List[str] = []
        band = res.get("band", "")
        summary = res.get("summary", "")
        parts.append(f"<p><b>雅思评分：{html.escape(str(band))}</b></p>")
        if summary:
            parts.append(f"<p>{html.escape(summary)}</p>")
        for p in (res.get("paragraphs") or []):
            idx = html.escape(str(p.get("index", "")))
            comment = html.escape(p.get("comment", ""))
            parts.append(f"<p><b>第 {idx} 段：</b>{comment}</p>")
        parts.append("<hr/>")
        mode_label = "修改后全文（绿色为改动）" if self._revised_mode \
            else "原文差异（红色删除线为被修改，悬浮看改后内容）"
        parts.append(f"<p><b>逐句优化（{mode_label}）：</b></p>")
        for s in (res.get("sentences") or []):
            parts.append(self._sentence_html(s.get("original", ""),
                                             s.get("revised", "")))
        self._grade.setHtml("".join(parts))

    def _sentence_html(self, original: str, revised: str) -> str:
        ot = re.findall(r"\S+|\s+", original or "")
        rt = re.findall(r"\S+|\s+", revised or "")
        sm = difflib.SequenceMatcher(None, ot, rt, autojunk=False)
        tip = html.escape((revised or "").strip())
        out: List[str] = []
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                out.append(html.escape("".join(ot[i1:i2])))
            elif tag == "replace":
                if self._revised_mode:
                    out.append("<span style='color:#22c55e'>"
                               + html.escape("".join(rt[j1:j2])) + "</span>")
                else:
                    out.append("<span style='color:#ef4444;text-decoration:"
                               "line-through' title='" + tip + "'>"
                               + html.escape("".join(ot[i1:i2])) + "</span>")
            elif tag == "delete":
                if not self._revised_mode:
                    out.append("<span style='color:#ef4444;text-decoration:"
                               "line-through' title='" + tip + "'>"
                               + html.escape("".join(ot[i1:i2])) + "</span>")
            elif tag == "insert":
                if self._revised_mode:
                    out.append("<span style='color:#22c55e'>"
                               + html.escape("".join(rt[j1:j2])) + "</span>")
        return "<p>" + "".join(out) + "</p>"

    def _apply_status_style(self, submitted: bool) -> None:
        border = "#22c55e" if submitted else "#334155"
        self.setStyleSheet(
            "QFrame { background:#0f172a; border:1px solid " + border +
            "; border-radius:14px; }"
        )

    def _emit_change(self) -> None:
        if callable(self._on_change):
            self._on_change()
        self.changed.emit()


# ─────────────────────────────────────────────────────────────────────────────
# ─────────────────────────────────────────────────────────────────────────────
# 全屏撰写：铺满当前窗口（小窗里就是小窗全屏），右侧与卡片同一套助手。
# ─────────────────────────────────────────────────────────────────────────────
class ArticleWriteSurface(QWidget):
    """文章撰写面：占满宿主，不另开窗口。标题可收起。"""

    exit_requested = Signal()

    def __init__(self, card: Dict[str, Any], topic: str,
                 parent: Optional[QWidget] = None,
                 on_change: Optional[Callable] = None,
                 context: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(parent)
        self._card = card
        self._topic = topic or ""
        self._on_change = on_change
        self._context = context or {}
        self._diff_on = True
        self._loading = True
        self._title_open = True
        self._ai_open = True
        self._ai_width = 320
        self._essay_timer: Optional[QTimer] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        exit_btn = QPushButton("退出全屏")
        exit_btn.setAutoDefault(False)
        exit_btn.setStyleSheet(_BTN_GHOST)
        exit_btn.setMinimumHeight(40)
        exit_btn.clicked.connect(self._request_exit)
        bar.addWidget(exit_btn, 0)
        self._title_btn = QPushButton("收起标题")
        self._title_btn.setAutoDefault(False)
        self._title_btn.setStyleSheet(_BTN_GHOST)
        self._title_btn.setMinimumHeight(40)
        self._title_btn.clicked.connect(self._toggle_title)
        bar.addWidget(self._title_btn, 0)
        self._ai_btn = QPushButton("隐藏 AI")
        self._ai_btn.setAutoDefault(False)
        self._ai_btn.setStyleSheet(_BTN_GHOST)
        self._ai_btn.setMinimumHeight(40)
        self._ai_btn.clicked.connect(self._toggle_ai)
        bar.addWidget(self._ai_btn, 0)
        bar.addStretch(1)
        root.addLayout(bar)

        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(8)
        split.setChildrenCollapsible(True)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(8)
        self._title = QLabel(self._topic or "未命名题目")
        self._title.setWordWrap(True)
        self._title.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._title.setFont(font(FONT_H3))
        self._title.setStyleSheet(label_css(FONT_H3, "#f8fafc", weight=700))
        lv.addWidget(self._title, 0)
        self._left_stack = QStackedWidget()
        self._essay = _EssayEdit()
        self._essay.setPlainText(card.get("essay", "") or "")
        self._essay.setStyleSheet(
            "QTextEdit { background:transparent; border:none; color:#e2e8f0; "
            "font-size:" + str(FONT_H3) + "px; padding:12px; }"
        )
        self._essay.setLineWrapMode(QTextEdit.WidgetWidth)
        self._essay.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._essay.textChanged.connect(self._on_text)
        self._context["cursor"] = lambda: writing_snapshot(self._essay)
        self._left_stack.addWidget(self._essay)
        self._left_stack.addWidget(self._build_record_view())
        lv.addWidget(self._left_stack, 1)
        split.addWidget(left)

        self._assist = EssayAssistPanel(self._card, self._topic, context=self._context)
        self._assist.view_changed.connect(self._on_assist_view)
        self._assist.fill_toggled.connect(self._set_essay_pane)
        split.addWidget(self._assist)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        self._split = split
        root.addWidget(split, 1)
        QTimer.singleShot(0, self._fit_assist)

        self._count = QLabel()
        self._count.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._count.setFont(font(FONT_XS))
        self._count.setStyleSheet(label_css(FONT_XS, "#cbd5e1"))
        self._count.setMinimumHeight(int(FONT_XS * 1.6) + 4)
        root.addWidget(self._count, 0)
        self._refresh_count()

        self._loading = False

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        QTimer.singleShot(0, self._fit_assist)

    def _fit_assist(self) -> None:
        width = self._split.width()
        if width < 80:
            return
        assist = min(max(280, self._ai_width), max(220, width // 2))
        self._split.setSizes([max(0, width - assist), assist])
        self._assist.reflow()

    def _set_essay_pane(self, expanded: bool) -> None:
        left = self._split.widget(0)
        if left is None:
            return
        if expanded:
            self._title.hide()
            left.hide()
            return
        self._title.setVisible(self._title_open)
        left.show()
        self._split.setSizes([
            max(200, self.width() - self._ai_width),
            self._ai_width,
        ])
        self._assist.reflow()

    def _toggle_title(self) -> None:
        self._title_open = not self._title_open
        self._title.setVisible(self._title_open)
        self._title_btn.setText("展开标题" if not self._title_open else "收起标题")

    def _toggle_ai(self) -> None:
        if self._ai_open:
            self._ai_width = max(240, self._assist.width())
            self._assist.hide()
            self._ai_open = False
            self._ai_btn.setText("显示 AI")
            return
        self._assist.show()
        self._ai_open = True
        self._ai_btn.setText("隐藏 AI")
        self._split.setSizes([
            max(200, self.width() - self._ai_width),
            self._ai_width,
        ])

    def _request_exit(self) -> None:
        if self._essay_timer is not None:
            self._essay_timer.stop()
        self._flush_essay()
        self.exit_requested.emit()

    def _build_record_view(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        inner_lay = QVBoxLayout(inner)
        bar = QHBoxLayout()
        diff_btn = QPushButton("差异对照")
        clean_btn = QPushButton("修改后全文")
        for btn in (diff_btn, clean_btn):
            btn.setAutoDefault(False)
            btn.setStyleSheet(_BTN_GHOST)
        diff_btn.clicked.connect(lambda: self._set_diff(True))
        clean_btn.clicked.connect(lambda: self._set_diff(False))
        bar.addWidget(diff_btn)
        bar.addWidget(clean_btn)
        bar.addStretch(1)
        inner_lay.addLayout(bar)
        self._comment = QLabel()
        self._comment.setWordWrap(True)
        self._comment.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._comment.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._comment.setFont(font(FONT_BODY))
        self._comment.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        inner_lay.addWidget(self._comment)
        from app.apps.english_learning.widgets.essay_diff import DiffText
        self._diff_view = DiffText()
        inner_lay.addWidget(self._diff_view)
        inner_lay.addStretch(1)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)
        return page

    def _refresh_count(self) -> None:
        n = essay_word_count(self._essay.toPlainText())
        self._count.setText(f"全文 {n} 词")

    def _on_text(self) -> None:
        self._refresh_count()
        if self._loading:
            return
        previous = str(self._card.get("essay") or "")
        current = self._essay.toPlainText()
        self._card["essay"] = current
        from app.apps.english_learning.widgets.my_essays import note_essay_change
        note_essay_change(self._card, previous, current)
        if self._essay_timer is None:
            self._essay_timer = QTimer(self)
            self._essay_timer.setSingleShot(True)
            self._essay_timer.timeout.connect(self._flush_essay)
        self._essay_timer.start(400)

    def _flush_essay(self) -> None:
        if callable(self._on_change):
            self._on_change()

    def _on_assist_view(self, mode: str) -> None:
        if mode == "record" and self._assist.viewing():
            self._left_stack.setCurrentIndex(1)
            QTimer.singleShot(0, self._show_record)
        else:
            self._left_stack.setCurrentIndex(0)

    def _set_diff(self, on: bool) -> None:
        self._diff_on = on
        self._show_record()

    def _show_record(self) -> None:
        sub = self._assist.viewing()
        if not isinstance(sub, dict):
            return
        original = str(sub.get("essay") or "")
        revised = str(sub.get("revised") or original)
        if self._diff_on:
            fill_diff(self._diff_view, original, revised)
        else:
            fill_plain(self._diff_view, revised)
        height = int(self._diff_view.document().size().height()) + 16
        self._diff_view.setFixedHeight(max(80, height))
        self._comment.setText(comment_plain(sub.get("grade") or {}))


class ArticleFullscreenDialog(QDialog):
    """主窗口里的文章全屏。小窗不走这里，改为占满小窗自身。"""

    def __init__(self, card: Dict[str, Any], topic: str,
                 parent: Optional[QWidget] = None,
                 on_change: Optional[Callable] = None,
                 context: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("写作")
        self.setWindowModality(Qt.WindowModal)
        self.setWindowFlags(Qt.Dialog | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self._surface = ArticleWriteSurface(
            card, topic, self, on_change=on_change, context=context,
        )
        self._surface.exit_requested.connect(self.accept)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._surface, 1)

    def closeEvent(self, ev) -> None:  # noqa: N802
        timer = self._surface._essay_timer
        if timer is not None:
            timer.stop()
        self._surface._flush_essay()
        super().closeEvent(ev)

    def showEvent(self, ev) -> None:  # noqa: N802
        super().showEvent(ev)
        host = self.parent().window() if self.parent() is not None else None
        if host is not None and host is not self:
            self.setGeometry(host.frameGeometry())
