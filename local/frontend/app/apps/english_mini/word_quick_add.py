"""快速加词模块。

输入单词 → 查词（本地→爬虫→AI）→ 预览 → 一键入库。
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from PySide2.QtCore import Signal
from PySide2.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)


class WordQuickAdd(QWidget):
    """快速加词面板。"""

    word_added = Signal(dict)  # 新词条

    def __init__(self, workspace: Dict[str, Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ws = workspace
        self.setStyleSheet("background:#0b1220; color:#e2e8f0;")

        layout = QVBoxLayout(self)

        title = QLabel("快速加词")
        title.setStyleSheet("font-size:15px; font-weight:bold; color:#60a5fa;")
        layout.addWidget(title)

        input_row = QHBoxLayout()
        self._input = QLineEdit()
        self._input.setPlaceholderText("输入单词…")
        self._input.setStyleSheet("QLineEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; border-radius:6px; padding:6px; }")
        self._input.returnPressed.connect(self._lookup)
        self._btn = QPushButton("查询")
        self._btn.setStyleSheet("QPushButton { background:#2563eb; color:white; border:none; border-radius:6px; padding:6px 14px; }")
        self._btn.clicked.connect(self._lookup)
        input_row.addWidget(self._input, 1)
        input_row.addWidget(self._btn)
        layout.addLayout(input_row)

        self._preview = QTextBrowser()
        self._preview.setStyleSheet("QTextBrowser { background:#0f172a; color:#e2e8f0; border:1px solid #334155; border-radius:6px; }")
        layout.addWidget(self._preview, 1)

        self._btn_add = QPushButton("加入词库")
        self._btn_add.setEnabled(False)
        self._btn_add.setStyleSheet(
            "QPushButton { background:#16a34a; color:white; border:none; border-radius:6px; padding:8px; }"
            "QPushButton:disabled { background:#334155; }"
        )
        self._btn_add.clicked.connect(self._add_to_vocab)
        layout.addWidget(self._btn_add)

        self._current_word: Optional[Dict[str, Any]] = None

    def _lookup(self) -> None:
        lemma = self._input.text().strip()
        if not lemma:
            return
        self._preview.setPlainText("正在查询…")
        self._btn_add.setEnabled(False)

        from app.apps.english_learning.dict_lookup import DictLookupService

        svc = DictLookupService(self._ws)
        result = svc.lookup(lemma, prefer_source="auto")

        if result.get("found"):
            self._current_word = result.get("word")
            self._show_preview(self._current_word)
            self._btn_add.setEnabled(True)
        elif result.get("source") == "ai_needed":
            self._preview.setPlainText("本地和爬虫均无结果，尝试 AI 生成…")
            self._try_ai(lemma)
        else:
            self._preview.setHtml(f"<p style='color:#ef4444'>{result.get('error', '查询失败')}</p>")

    def _try_ai(self, lemma: str) -> None:
        try:
            from app.apps.english_learning.vocab_llm import fetch_vocab_json_for_lemma, apply_llm_vocab_json
            from app.apps.english_learning.config import get_llm_config
            from app.apps.english_learning.model import default_word_shell

            cfg = get_llm_config()
            if not cfg.get("api_key"):
                self._preview.setHtml(
                    "<p style='color:#f59e0b'>AI 未配置。请在 config.json 填写 llm.api_key</p>"
                )
                return
            data = fetch_vocab_json_for_lemma(
                lemma,
                api_key=cfg.get("api_key", ""),
                base_url=cfg.get("base_url", ""),
                model=cfg.get("model", "gpt-4o-mini"),
                temperature=cfg.get("temperature", 0.35),
            )
            word = default_word_shell(lemma)
            word["source"] = "ai"
            apply_llm_vocab_json(word, data)
            self._current_word = word
            self._show_preview(word)
            self._btn_add.setEnabled(True)
        except Exception as e:
            self._preview.setHtml(f"<p style='color:#ef4444'>AI 生成失败: {e}</p>")

    def _show_preview(self, word: Dict[str, Any]) -> None:
        lemma = word.get("lemma", "")
        phon = word.get("phonetic_us", "") or word.get("phonetic_uk", "")
        source = word.get("source", "")
        html = f"<h2 style='color:#60a5fa'>{lemma}</h2>"
        if phon:
            html += f"<p style='color:#94a3b8'>/{phon}/  <small>[{source}]</small></p>"
        for m in (word.get("meanings") or [])[:3]:
            if isinstance(m, dict):
                html += f"<p><b style='color:#60a5fa'>{m.get('pos','')}</b> {m.get('definition','')}</p>"
                for ex in (m.get("examples") or [])[:2]:
                    if isinstance(ex, dict) and ex.get("en"):
                        html += f"<p style='color:#94a3b8; font-size:12px;'>{ex.get('en','')}<br><span style='color:#64748b'>{ex.get('zh','')}</span></p>"
        self._preview.setHtml(html)

    def _add_to_vocab(self) -> None:
        if not self._current_word:
            return
        self.word_added.emit(self._current_word)
        QMessageBox.information(self, "添加成功", f"已加入词库: {self._current_word.get('lemma','')}")
        self._input.clear()
        self._preview.clear()
        self._btn_add.setEnabled(False)
        self._current_word = None
