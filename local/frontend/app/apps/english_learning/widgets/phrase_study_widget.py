"""短语复习（短语学习）界面。

借鉴「单词书」过滤模式，一个依赖词一组，逐个复习：
  - 上半区（约 80% 高度）以 flex 网格展示该依赖词下的所有短语（每个短语占 1 格）；
  - 每个短语格内有自己的「显示释义」按钮，点击才显示隐藏的释义；
  - 下半区（约 20% 高度）两个按钮：『暂未记住』『已记住』；
      · 暂未记住：整组重新打入后续随机队列；
      · 已记住：本组所有短语更新遗忘曲线（SM-2），进入下一组；
  - 队列空时显示完成页。

复习对象为 ws["phrases"] 中所有短语，按依赖词分组。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide2.QtCore import Signal
from PySide2.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .learning_events import record, PHRASE_STUDIED

from app.apps.english_learning import review_scheduler as rs
from app.apps.english_learning import tts_service as tts


class PhraseStudyWidget(QWidget):
    finished = Signal()

    def __init__(
        self,
        ws: Dict[str, Any],
        on_save: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._ws = ws
        self._on_save = on_save
        self._queue: List[Tuple[str, List[Dict[str, Any]]]] = self._build_queue()
        self._current: Optional[Tuple[str, List[Dict[str, Any]]]] = None
        self._build_ui()
        self._next_group()

    # ── 数据 ──
    def _build_queue(self) -> List[Tuple[str, List[Dict[str, Any]]]]:
        groups: Dict[str, List[Dict[str, Any]]] = {}
        for p in self._ws.get("phrases") or []:
            text = (p.get("phrase") or "").strip()
            if not text:
                continue
            dep = (p.get("dependency_word") or "").strip() or "（无依赖词）"
            groups.setdefault(dep, []).append(p)
        # 保留插入顺序
        return list(groups.items())

    # ── UI ──
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 顶部标题栏（返回 + 进度 + 依赖词）
        top = QWidget()
        top.setStyleSheet("background:#0f172a; border-bottom:1px solid #334155;")
        th = QHBoxLayout(top)
        th.setContentsMargins(12, 8, 12, 8)
        back = QPushButton("← 返回")
        back.setCursor(__import__("PySide2.QtCore").Qt.PointingHandCursor)
        back.setStyleSheet(
            "QPushButton { background:#1e293b; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:8px; padding:4px 14px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
            "QPushButton:hover { border-color:#3b82f6; }"
        )
        back.clicked.connect(self.finished.emit)
        self._progress = QLabel("")
        self._progress.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        self._dep_label = QLabel("")
        self._dep_label.setStyleSheet(label_css(FONT_BODY, "#e2e8f0", weight=800))
        self._dep_label.setAlignment(__import__("PySide2.QtCore").Qt.AlignCenter)
        th.addWidget(back)
        th.addStretch(1)
        th.addWidget(self._dep_label)
        th.addStretch(1)
        th.addWidget(self._progress)
        root.addWidget(top, 0)

        # 短语区（80%）
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet("QScrollArea { background:#0b1220; border:none; }")
        self._phase_area = QWidget()
        self._phase_area.setStyleSheet("background:#0b1220;")
        self._scroll.setWidget(self._phase_area)
        root.addWidget(self._scroll, 4)

        # 底部按钮（20%）
        bottom = QWidget()
        bottom.setStyleSheet("background:#0f172a; border-top:1px solid #334155;")
        bh = QHBoxLayout(bottom)
        bh.setContentsMargins(16, 12, 16, 12)
        bh.setSpacing(16)
        self._btn_not = QPushButton("暂未记住")
        self._btn_ok = QPushButton("已记住")
        for b, color in ((self._btn_not, "#f59e0b"), (self._btn_ok, "#22c55e")):
            b.setMinimumHeight(54)
            b.setCursor(__import__("PySide2.QtCore").Qt.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton {{ background:{color}; color:#0b1220; border:none;"
                f" border-radius:12px; font-size:" + str(FONT_BODY) + "px; font-weight:800; }}"
                f"QPushButton:hover {{ background:{color}; opacity:0.9; }}"
            )
        self._btn_not.clicked.connect(self._on_not_remembered)
        self._btn_ok.clicked.connect(self._on_remembered)
        bh.addStretch(1)
        bh.addWidget(self._btn_not)
        bh.addWidget(self._btn_ok)
        bh.addStretch(1)
        root.addWidget(bottom, 1)

    # ── 流程 ──
    def _next_group(self) -> None:
        if not self._queue:
            self._show_done()
            return
        self._current = self._queue.pop(0)
        self._render_group()

    def _render_group(self) -> None:
        dep, phrases = self._current
        total = len(self._queue) + 1
        self._dep_label.setText(f"依赖词：{dep}")
        self._progress.setText(f"第 {total - len(self._queue)} / {total} 组")

        # 清空旧内容
        old = self._phase_area.layout()
        if old is not None:
            QWidget().setLayout(old)
        area_lay = QVBoxLayout(self._phase_area)
        area_lay.setContentsMargins(16, 16, 16, 16)
        area_lay.setSpacing(14)

        grid = QGridLayout()
        grid.setSpacing(14)
        cols = 2 if len(phrases) > 1 else 1
        for idx, ph in enumerate(phrases):
            r, c = divmod(idx, cols)
            grid.addWidget(self._make_card(ph), r, c)
        area_lay.addLayout(grid)
        area_lay.addStretch(1)

    def _make_card(self, ph: Dict[str, Any]) -> QFrame:
        card = QFrame()
        card.setStyleSheet(
            "QFrame { background:#111c33; border:1px solid #334155; border-radius:12px; }"
        )
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(8)

        phrase = (ph.get("phrase") or "").strip()
        text = QLabel(phrase)
        text.setWordWrap(True)
        text.setStyleSheet(label_css(FONT_XS, "#f8fafc", weight=800))
        cl.addWidget(text)

        # 朗读
        speak = QPushButton("🔊 朗读")
        speak.setCursor(__import__("PySide2.QtCore").Qt.PointingHandCursor)
        speak.setStyleSheet(
            "QPushButton { background:#1e293b; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:8px; padding:4px 12px; font-size:" + str(FONT_XS) + "px; }"
            "QPushButton:hover { border-color:#3b82f6; }"
        )
        speak.clicked.connect(lambda _=False, t=phrase: tts.speak(t, blocking=False))
        cl.addWidget(speak)

        meaning = QLabel("")
        meaning.setWordWrap(True)
        meaning.hide()
        meaning.setStyleSheet(label_css(FONT_XS, "#cbd5e1"))
        cl.addWidget(meaning)

        reveal = QPushButton("显示释义")
        reveal.setCursor(__import__("PySide2.QtCore").Qt.PointingHandCursor)
        reveal.setStyleSheet(
            "QPushButton { background:#1e293b; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:8px; padding:6px 12px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
            "QPushButton:hover { border-color:#3b82f6; }"
        )

        def _reveal() -> None:
            meaning.setText((ph.get("meaning") or "").strip() or "（无释义）")
            meaning.show()
            reveal.hide()

        reveal.clicked.connect(_reveal)
        cl.addWidget(reveal)
        cl.addStretch(1)
        return card

    def _on_not_remembered(self) -> None:
        # 本组重新打入队尾，进入下一组
        if self._current:
            self._queue.append(self._current)
        self._next_group()

    def _on_remembered(self) -> None:
        if self._current:
            _, phrases = self._current
            for ph in phrases:
                rs.ensure_review(ph)
                rs.update_review(ph, 5)  # 已记住 → 高质量，推进遗忘曲线
            if self._on_save:
                self._on_save()
            # 埋点：整组短语学习完成
            record(PHRASE_STUDIED, ref_ids=[ph.get("ref_id") for ph in phrases if ph.get("ref_id")])
        self._next_group()

    def _show_done(self) -> None:
        self._dep_label.setText("🎉 本次复习完成")
        self._progress.setText("")
        old = self._phase_area.layout()
        if old is not None:
            QWidget().setLayout(old)
        lay = QVBoxLayout(self._phase_area)
        lay.setContentsMargins(16, 16, 16, 16)
        msg = QLabel("所有短语组已复习完毕。\n点击左上角「← 返回」回到短语表。")
        msg.setWordWrap(True)
        msg.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        msg.setAlignment(__import__("PySide2.QtCore").Qt.AlignCenter)
        lay.addStretch(1)
        lay.addWidget(msg)
        lay.addStretch(1)
        self._btn_not.setEnabled(False)
        self._btn_ok.setEnabled(False)
