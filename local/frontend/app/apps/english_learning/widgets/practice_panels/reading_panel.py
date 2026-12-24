"""阅读练习面板。

显示文章 → 单词考察 → 句意分解 → 文章摘要。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
import re
from typing import Optional

from PySide2.QtCore import Signal
from PySide2.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..learning_events import record, READING_DONE


class ReadingPanel(QWidget):
    """阅读练习：阅读文章 → 考察 → 摘要。"""

    practice_done = Signal(str, float)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._word_limit = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)

        title = QLabel("阅读练习")
        title.setStyleSheet(label_css(FONT_BODY, "#60a5fa"))
        root.addWidget(title)

        self._meta = QLabel("")
        self._meta.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        root.addWidget(self._meta)

        self._article_view = QTextBrowser()
        self._article_view.setStyleSheet(
            "QTextBrowser { background:#0b1220; color:#e2e8f0; border:1px solid #334155; border-radius:6px; }"
        )
        root.addWidget(self._article_view, 2)

        btn_row = QHBoxLayout()
        self._btn_vocab = QPushButton("单词考察")
        self._btn_breakdown = QPushButton("句意分解")
        self._btn_summary = QPushButton("生成摘要")
        self._btn_analyze = QPushButton("AI 解析选词")
        self._btn_done = QPushButton("完成本次阅读")
        for btn in (self._btn_vocab, self._btn_breakdown, self._btn_summary, self._btn_analyze, self._btn_done):
            btn.setStyleSheet(
                "QPushButton { background:#2563eb; color:white; border:none; border-radius:5px; padding:6px; }"
            )
        btn_row.addWidget(self._btn_vocab)
        btn_row.addWidget(self._btn_breakdown)
        btn_row.addWidget(self._btn_summary)
        btn_row.addWidget(self._btn_analyze)
        btn_row.addWidget(self._btn_done)
        root.addLayout(btn_row)

        self._result = QTextBrowser()
        self._result.setStyleSheet(
            "QTextBrowser { background:#0f172a; color:#e2e8f0; border:1px solid #334155; border-radius:6px; }"
        )
        root.addWidget(self._result, 1)

        self._btn_vocab.clicked.connect(self._check_vocab)
        self._btn_breakdown.clicked.connect(self._breakdown)
        self._btn_summary.clicked.connect(self._summarize)
        self._btn_analyze.clicked.connect(self._analyze_word)
        self._btn_done.clicked.connect(self._mark_done)

    def load_article(self, text: str) -> None:
        self._article_view.setPlainText(text or "")
        words = re.findall(r"[A-Za-z']+", text or "")
        self._word_limit = len(words)
        # 按词数估算限时（约 200 wpm 的 1.5 倍阅读理解时间）
        minutes = max(3, int(self._word_limit / 120) or 3)
        self._meta.setText(f"词数约 {self._word_limit} · 建议限时 {minutes} 分钟")

    def _check_vocab(self) -> None:
        text = self._article_view.toPlainText()
        tokens = sorted(set(re.findall(r"[A-Za-z']{4,}", text)), key=str.lower)[:12]
        if not tokens:
            self._result.append("文章中未提取到关键词。")
            return
        html = "<b>单词考察</b><ul>"
        for t in tokens:
            html += f"<li>用自己的话解释：<b>{t}</b></li>"
        html += "</ul><p style='color:#94a3b8'>可对照本地词库 / 有道搜索核对。</p>"
        self._result.setHtml(html)

    def _breakdown(self) -> None:
        selected = self._article_view.textCursor().selectedText().strip()
        text = selected or self._article_view.toPlainText().strip().split(".")[0]
        if not text:
            return
        try:
            from app.apps.english_learning.ai_analyzer import explain_meaning

            result = explain_meaning(text[:80], text)
            self._result.setHtml(
                f"<b>句意分解</b><p>{text}</p><pre>{result}</pre>"
                if not isinstance(result, dict)
                else f"<b>句意分解</b><p>{text}</p><pre>{result}</pre>"
            )
            if isinstance(result, dict):
                self._result.setHtml(
                    "<b>句意分解</b><ul>"
                    + "".join(f"<li>{k}: {v}</li>" for k, v in result.items())
                    + "</ul>"
                )
        except Exception as e:  # noqa: BLE001
            # 无 LLM 时本地粗分
            parts = [p.strip() for p in re.split(r"[,;]", text) if p.strip()]
            html = "<b>句意分解（本地粗分）</b><ul>" + "".join(f"<li>{p}</li>" for p in parts) + f"</ul><p style='color:#64748b'>{e}</p>"
            self._result.setHtml(html)

    def _summarize(self) -> None:
        text = self._article_view.toPlainText().strip()
        if not text:
            return
        self._result.append("正在生成摘要…")
        try:
            from app.apps.english_learning.ai_analyzer import safe_evaluate_writing

            result = safe_evaluate_writing(
                text[:1500], "Summarize this reading passage in 3 sentences.",
            )
            if result.get("error"):
                raise RuntimeError(str(result["error"]))
            fb = result.get("feedback") or result.get("summary") or str(result)[:800]
            self._result.setHtml(f"<b>摘要</b><p>{fb}</p>")
            overall = float(result.get("overall", 6) or 6)
            self.practice_done.emit("reading", overall * 10)
        except Exception as e:  # noqa: BLE001
            # 本地截断摘要
            first = ". ".join(text.split(".")[:3]).strip()
            self._result.setHtml(f"<b>摘要（本地摘取）</b><p>{first}.</p><p style='color:#64748b'>{e}</p>")

    def _analyze_word(self) -> None:
        selected = self._article_view.textCursor().selectedText().strip()
        if not selected:
            self._result.append("<span style='color:#ef4444'>请先选中一个单词</span>")
            return
        self._result.append(f"正在解析: {selected}…")
        try:
            from app.apps.english_learning.ai_analyzer import explain_meaning

            ctx = self._article_view.toPlainText()[:400]
            result = explain_meaning(selected, ctx)
            self._result.append(str(result))
        except Exception as e:  # noqa: BLE001
            self._result.append(f"解析失败：{e}；可用顶栏搜索该词。")

    def _mark_done(self) -> None:
        # 词数限时完成：按读完给基础分
        score = 70.0 if self._word_limit else 50.0
        self.practice_done.emit("reading", score)
        # 埋点：阅读完成（来源 source 由具体阅读场景决定，目前默认新闻）
        record(READING_DONE, meta={"source": getattr(self, "_source", "news")})
        self._result.append("<b>已记录本次阅读完成。</b>")
