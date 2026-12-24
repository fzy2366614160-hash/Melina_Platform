"""有道式单词搜索栏组件。

功能：
- 实时联想（本地词库前缀匹配）
- 回车触发完整查询（本地→爬虫→AI）
- 查询结果浮层展示
- 一键加入词库
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Any, Dict, List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtGui import QColor
from PySide2.QtWidgets import (
    QCompleter,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class WordSearchBar(QWidget):
    """有道式搜索栏 + 联想下拉。"""

    word_searched = Signal(str)       # 用户选择/回车单词
    word_added = Signal(dict)          # 新词条已生成（待入库）
    lookup_result = Signal(dict)      # 查询结果 {found, source, word, error}

    def __init__(self, workspace: Dict[str, Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._suggestions: List[Dict[str, str]] = []

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        self._input = QLineEdit()
        self._input.setPlaceholderText("搜索单词（本地词库 / 有道爬取）…")
        self._input.setStyleSheet(
            "QLineEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:8px; padding:6px 10px; font-size:" + str(FONT_XS) + "px; }"
            "QLineEdit:focus { border-color:#3b82f6; }"
        )
        self._input.textChanged.connect(self._on_text_changed)
        self._input.returnPressed.connect(self._on_return)
        root.addWidget(self._input, 1)

        self._btn_search = QPushButton("查询")
        self._btn_search.setStyleSheet(
            "QPushButton { background:#2563eb; color:white; border:none; border-radius:6px; padding:6px 14px; }"
            "QPushButton:hover { background:#1d4ed8; }"
        )
        self._btn_search.clicked.connect(self._on_return)
        root.addWidget(self._btn_search, 0)

        # 联想下拉
        self._suggest_list = QListWidget()
        self._suggest_list.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint)
        self._suggest_list.setStyleSheet(
            "QListWidget { background:#0f172a; color:#e2e8f0; border:1px solid #334155; border-radius:6px; }"
            "QListWidget::item { padding:6px 10px; }"
            "QListWidget::item:selected { background:#1e3a5f; }"
        )
        self._suggest_list.itemClicked.connect(self._on_suggest_clicked)
        self._suggest_list.hide()

    def _on_text_changed(self, text: str) -> None:
        from app.apps.english_learning.dict_lookup import DictLookupService

        svc = DictLookupService(self._ws)
        self._suggestions = svc.suggest(text, limit=8)

        self._suggest_list.clear()
        if not self._suggestions:
            self._suggest_list.hide()
            return

        for s in self._suggestions:
            lemma = s.get("lemma", "")
            preview = s.get("definition_preview", "")
            pos = s.get("pos_summary", "")
            label = f"{lemma}" + (f"  [{pos}]" if pos else "") + (f"  {preview}" if preview else "")
            item = QListWidgetItem(label)
            self._suggest_list.addItem(item)

        # 定位下拉
        pos = self._input.mapToGlobal(self._input.rect().bottomLeft())
        self._suggest_list.move(pos)
        self._suggest_list.setMinimumWidth(self._input.width())
        self._suggest_list.setFixedHeight(min(len(self._suggestions) * 36 + 4, 200))
        self._suggest_list.show()

    def _on_suggest_clicked(self, item: QListWidget) -> None:
        idx = self._suggest_list.row(item)
        if 0 <= idx < len(self._suggestions):
            lemma = self._suggestions[idx].get("lemma", "")
            self._input.setText(lemma)
            self._suggest_list.hide()
            self.word_searched.emit(lemma)

    def _on_return(self) -> None:
        text = self._input.text().strip()
        if not text:
            return
        self._suggest_list.hide()
        self.word_searched.emit(text)
        self._do_lookup(text)

    def _do_lookup(self, lemma: str) -> None:
        """执行查询（本地 → 爬虫缓存/有道）。不再走 AI 生成。"""
        from app.apps.english_learning.dict_lookup import DictLookupService

        svc = DictLookupService(self._ws)
        result = svc.lookup(lemma, prefer_source="auto")

        # 旧逻辑可能返回 ai_needed：改为直接调爬虫
        if not result.get("found") or result.get("source") == "ai_needed":
            try:
                from app.apps.english_learning.vocab_crawler import CrawlerClient, apply_crawler_data
                from app.apps.english_learning.model import default_word_shell

                data = CrawlerClient().crawl_word(lemma)
                if data and not data.get("error") and (
                    data.get("meanings") or data.get("examples") or data.get("phonetic_us") or data.get("phonetic_uk")
                ):
                    word = default_word_shell(lemma)
                    apply_crawler_data(word, data, replace_lists=True)
                    result = {"found": True, "source": "crawler", "word": word, "error": ""}
                else:
                    result = {
                        "found": False,
                        "source": "crawler",
                        "word": None,
                        "error": str((data or {}).get("error", "") or f"未找到「{lemma}」"),
                    }
            except Exception as e:  # noqa: BLE001
                result = {"found": False, "source": "crawler", "word": None, "error": str(e)}

        self.lookup_result.emit(result)
