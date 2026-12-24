"""写作练习面板。

显示写作题 → 用户写作 → AI 评分（词汇/语法/逻辑/内容 + idea 转文字能力）。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Optional

from PySide2.QtCore import Signal
from PySide2.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..learning_events import record, WRITING_SUBMITTED


class WritingPanel(QWidget):
    """写作练习：写作题 → 写作 → 评分。"""

    practice_done = Signal(str, float)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._topic = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)

        title = QLabel("写作练习")
        title.setStyleSheet(label_css(FONT_BODY, "#60a5fa"))
        root.addWidget(title)

        self._topic_label = QLabel("今日写作题：未生成")
        self._topic_label.setStyleSheet(label_css(FONT_XS, "#e2e8f0", extra="padding:8px background:#0f172a border-radius:6px"))
        self._topic_label.setWordWrap(True)
        root.addWidget(self._topic_label)

        self._editor = QTextEdit()
        self._editor.setPlaceholderText("在此写作…")
        self._editor.setStyleSheet(label_css(FONT_XS, "#e2e8f0", extra="padding:8px background:#0f172a border-radius:6px"))
        root.addWidget(self._editor, 2)

        btn_row = QHBoxLayout()
        self._btn_submit = QPushButton("提交评分")
        self._btn_submit.setStyleSheet("QPushButton { background:#2563eb; color:white; border:none; border-radius:5px; padding:8px 20px; }")
        btn_row.addStretch()
        btn_row.addWidget(self._btn_submit)
        root.addLayout(btn_row)

        self._feedback = QTextBrowser()
        self._feedback.setStyleSheet("QTextBrowser { background:#0b1220; color:#e2e8f0; border:1px solid #334155; border-radius:6px; }")
        root.addWidget(self._feedback, 1)

        self._btn_submit.clicked.connect(self._evaluate)

    def set_topic(self, topic: str) -> None:
        self._topic = topic
        self._topic_label.setText(f"今日写作题：\n{topic}" if topic else "今日写作题：未生成")

    def _evaluate(self) -> None:
        essay = self._editor.toPlainText().strip()
        if not essay:
            return
        self._feedback.setPlainText("正在评分…")
        from app.apps.english_learning.ai_analyzer import (
            format_writing_grade_html,
            safe_evaluate_writing,
        )
        from PySide2.QtWidgets import QMessageBox

        result = safe_evaluate_writing(essay, self._topic)
        html = format_writing_grade_html(result)
        self._feedback.setHtml(html)
        if result.get("error"):
            QMessageBox.warning(self, "写作评分", f"评分失败：{result['error']}")
            return
        overall = float(result.get("overall", 0) or 0)
        self.practice_done.emit("writing", overall * 10)
        record(WRITING_SUBMITTED)
