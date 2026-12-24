# -*- coding: utf-8 -*-
"""
统一搜索栏：支持单词/短语/句子查询。

- 输入后点击查询才生效（不再实时联想）
- 根据输入自动判定类型，分流到对应 tab
- 特定 tab 的搜索栏会校验输入类型，不匹配时显示红色警告
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Any, Dict, Optional

from PySide2.QtCore import Qt, Signal, QThread
from PySide2.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning.unified_lookup import (
    QueryKind,
    UnifiedLookupService,
    classify_query,
)


class _LookupThread(QThread):
    """后台查询线程。"""

    result_ready = Signal(dict)

    def __init__(self, service: UnifiedLookupService, text: str, parent=None) -> None:
        super().__init__(parent)
        self._svc = service
        self._text = text

    def run(self) -> None:
        result = self._svc.lookup(self._text)
        self.result_ready.emit(result)


class UnifiedSearchBar(QWidget):
    """
    统一搜索栏。

    Signals:
        lookup_started: 查询开始
        lookup_finished(dict): 查询完成，result 包含 kind/word/translation/error 等
        kind_mismatch(str, str): 输入类型与当前 tab 不匹配 (expected_kind_label, actual_kind_label)
    """

    lookup_started = Signal()
    lookup_finished = Signal(dict)
    kind_mismatch = Signal(str, str)  # expected, actual

    def __init__(
        self,
        workspace: Dict[str, Any],
        expected_kind: Optional[QueryKind] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        """
        Args:
            workspace: 工作区数据
            expected_kind: 如果设置，则校验输入类型。
                          如单词tab的搜索栏只接受单词和短语，短语tab只接受短语。
                          None 表示接受所有类型（首页搜索栏）。
        """
        super().__init__(parent)
        self._ws = workspace
        self._expected_kind = expected_kind
        self._thread: Optional[_LookupThread] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(2)

        # 搜索输入行
        input_row = QHBoxLayout()
        input_row.setSpacing(4)

        self._input = QLineEdit()
        placeholder = "搜索单词 / 短语 / 句子…"
        if expected_kind == QueryKind.WORD:
            placeholder = "搜索单词…"
        elif expected_kind == QueryKind.PHRASE:
            placeholder = "搜索短语…"
        elif expected_kind == QueryKind.SENTENCE:
            placeholder = "搜索例句…"
        self._input.setPlaceholderText(placeholder)
        self._input.setFixedHeight(38)
        self._input.setStyleSheet(
            "QLineEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:8px; padding:6px 12px; font-size:" + str(FONT_BODY) + "px; height:38px; }"
            "QLineEdit:focus { border-color:#3b82f6; }"
        )
        self._input.returnPressed.connect(self._on_search)
        input_row.addWidget(self._input, 1)

        self._btn_search = QPushButton("查询")
        self._btn_search.setFixedHeight(38)
        self._btn_search.setStyleSheet(
            "QPushButton { background:#2563eb; color:white; border:none; border-radius:8px; "
            "padding:8px 18px; font-weight:700; font-size:" + str(FONT_BODY) + "px; height:38px; }"
            "QPushButton:hover { background:#1d4ed8; }"
            "QPushButton:disabled { background:#475569; }"
        )
        self._btn_search.clicked.connect(self._on_search)
        input_row.addWidget(self._btn_search, 0)
        root.addLayout(input_row)

        # 类型警告标签
        self._warn_label = QLabel("")
        self._warn_label.setStyleSheet(
            "QLabel { color:#ef4444; font-size:" + str(FONT_XS) + "px; background:transparent; border:none; }"
        )
        self._warn_label.setVisible(False)
        root.addWidget(self._warn_label)

        # 状态标签
        self._status_label = QLabel("")
        self._status_label.setStyleSheet(
            "QLabel { color:#64748b; font-size:" + str(FONT_XS) + "px; background:transparent; border:none; }"
        )
        self._status_label.setVisible(False)
        root.addWidget(self._status_label)

    def _on_search(self) -> None:
        text = self._input.text().strip()
        if not text:
            return

        # 类型判定
        actual_kind = classify_query(text)

        # 校验类型匹配
        if self._expected_kind is not None:
            if not self._kind_compatible(actual_kind):
                self._warn_label.setText(
                    f"⚠ 当前搜索栏仅支持{self._expected_kind.label}，"
                    f"您输入的是{actual_kind.label}"
                )
                self._warn_label.setVisible(True)
                self.kind_mismatch.emit(self._expected_kind.label, actual_kind.label)
                return
            else:
                self._warn_label.setVisible(False)

        # 禁用按钮，显示加载状态
        self._btn_search.setEnabled(False)
        self._status_label.setText("正在查询…")
        self._status_label.setVisible(True)
        self.lookup_started.emit()

        # 后台查询
        svc = UnifiedLookupService(self._ws)
        self._thread = _LookupThread(svc, text, parent=self)
        self._thread.result_ready.connect(self._on_result)
        self._thread.finished.connect(self._on_thread_finished)
        self._thread.start()

    def _kind_compatible(self, actual: QueryKind) -> bool:
        """检查输入类型是否与搜索栏预期类型兼容。"""
        if self._expected_kind is None:
            return True
        if self._expected_kind == QueryKind.WORD:
            # 单词搜索栏：接受单词
            return actual == QueryKind.WORD
        elif self._expected_kind == QueryKind.PHRASE:
            # 短语搜索栏：接受短语
            return actual == QueryKind.PHRASE
        elif self._expected_kind == QueryKind.SENTENCE:
            # 例句搜索栏：接受句子
            return actual == QueryKind.SENTENCE
        return True

    def _on_result(self, result: Dict[str, Any]) -> None:
        self._status_label.setVisible(False)
        self.lookup_finished.emit(result)

    def _on_thread_finished(self) -> None:
        self._btn_search.setEnabled(True)
        self._thread = None

    def set_text(self, text: str) -> None:
        self._input.setText(text)

    def search(self, text: Optional[str] = None) -> None:
        """编程触发一次查询（例如卡片内双击单词跳转查询该词）。"""
        if text is not None:
            self._input.setText(text)
        self._on_search()

    def get_text(self) -> str:
        return self._input.text().strip()

    def clear_warning(self) -> None:
        self._warn_label.setVisible(False)
