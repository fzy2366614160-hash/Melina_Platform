# -*- coding: utf-8 -*-
"""
录入单词/短语对话框：手动批量录入 + Excel 智能录入。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
import os
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, Signal, QThread
from PySide2.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning import theme as el_theme


class _ExcelParseThread(QThread):
    """后台 Excel 解析线程。"""
    result_ready = Signal(list)  # [{"word": ..., "example": ...}, ...]
    error = Signal(str)

    def __init__(self, file_path: str, parent=None) -> None:
        super().__init__(parent)
        self._path = file_path

    def run(self) -> None:
        try:
            results = self._parse_excel(self._path)
            self.result_ready.emit(results)
        except Exception as e:
            self.error.emit(str(e))

    @staticmethod
    def _parse_excel(path: str) -> List[Dict[str, str]]:
        """解析 Excel 文件，提取单词和例句列。"""
        try:
            import openpyxl
        except ImportError:
            raise ImportError("需要安装 openpyxl：pip install openpyxl")

        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb.active
        if ws is None:
            return []

        rows: List[List[str]] = []
        for row in ws.iter_rows(max_row=6, values_only=True):
            rows.append([str(c) if c is not None else "" for c in row])
        wb.close()

        if not rows:
            return []

        # 简单启发式：找出最可能是单词的列和例句的列
        # 单词列：内容较短、纯英文
        # 例句列：内容较长
        results: List[Dict[str, str]] = []
        n_cols = max(len(r) for r in rows)

        word_col = -1
        example_col = -1

        for col in range(n_cols):
            values = [r[col] if col < len(r) else "" for r in rows]
            avg_len = sum(len(v) for v in values) / max(len(values), 1)
            is_english = all(
                all(c.isascii() or not c.isalpha() for c in v) for v in values if v
            )
            if is_english and avg_len < 30 and word_col < 0:
                word_col = col
            elif avg_len >= 30 and example_col < 0:
                example_col = col

        if word_col < 0:
            word_col = 0  # 默认第一列

        for row in rows:
            word = row[word_col].strip() if word_col < len(row) else ""
            example = row[example_col].strip() if 0 <= example_col < len(row) else ""
            if word:
                results.append({"word": word, "example": example})

        return results


class ImportWordsDialog(QDialog):
    """录入单词弹窗：手动批量录入 + Excel 智能录入。"""

    words_imported = Signal(list)  # [{"word": ..., "example": ...}]

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("录入单词")
        self.setMinimumSize(560, 480)
        self._parse_thread: Optional[_ExcelParseThread] = None

        root = QVBoxLayout(self)
        root.setSpacing(10)

        tabs = QTabWidget()
        tabs.setStyleSheet(
            "QTabWidget::pane { border:1px solid #334155; border-radius:8px; }"
            "QTabBar::tab { background:#1e293b; color:#94a3b8; padding:8px 16px; "
            "border-top-left-radius:6px; border-top-right-radius:6px; }"
            "QTabBar::tab:selected { background:#2563eb; color:white; }"
        )

        # ── Tab 1: 手动录入 ──
        manual_tab = QWidget()
        manual_lay = QVBoxLayout(manual_tab)
        manual_lay.setSpacing(8)

        tip = QLabel("每行一个单词，可选在单词后用「|」分隔添加例句。\n例如：\nprogress\nprogress|The project progressed well.")
        tip.setWordWrap(True)
        tip.setStyleSheet(el_theme.tip_label_css())
        manual_lay.addWidget(tip)

        self._manual_edit = QTextEdit()
        self._manual_edit.setPlaceholderText("每行一个单词…")
        self._manual_edit.setStyleSheet(
            "QTextEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; padding:8px; font-size:" + str(FONT_XS) + "px; }"
        )
        manual_lay.addWidget(self._manual_edit, 1)
        tabs.addTab(manual_tab, "手动录入")

        # ── Tab 2: Excel 智能录入 ──
        excel_tab = QWidget()
        excel_lay = QVBoxLayout(excel_tab)
        excel_lay.setSpacing(8)

        excel_tip = QLabel("选择 Excel 文件（.xlsx），系统会自动解析单词和例句列。")
        excel_tip.setWordWrap(True)
        excel_tip.setStyleSheet(el_theme.tip_label_css())
        excel_lay.addWidget(excel_tip)

        file_row = QHBoxLayout()
        self._file_path = QLineEdit()
        self._file_path.setPlaceholderText("选择 Excel 文件…")
        self._file_path.setStyleSheet(el_theme.dialog_input_qss())
        self._file_path.setReadOnly(True)
        file_row.addWidget(self._file_path, 1)
        btn_browse = QPushButton("浏览…")
        btn_browse.setStyleSheet(el_theme.btn_ghost_qss())
        btn_browse.clicked.connect(self._browse_excel)
        file_row.addWidget(btn_browse, 0)
        excel_lay.addLayout(file_row)

        self._excel_preview = QTextEdit()
        self._excel_preview.setReadOnly(True)
        self._excel_preview.setPlaceholderText("解析结果预览…")
        self._excel_preview.setStyleSheet(
            "QTextEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; padding:8px; font-size:" + str(FONT_XS) + "px; }"
        )
        excel_lay.addWidget(self._excel_preview, 1)

        self._excel_status = QLabel("")
        self._excel_status.setStyleSheet(el_theme.tip_label_css())
        excel_lay.addWidget(self._excel_status)

        tabs.addTab(excel_tab, "Excel 智能录入")
        root.addWidget(tabs, 1)

        # 按钮
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("导入选中")
        bb.accepted.connect(self._on_accept)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

        self._tabs = tabs

    def _browse_excel(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择 Excel 文件", "", "Excel 文件 (*.xlsx *.xls);;所有文件 (*.*)"
        )
        if not path:
            return
        self._file_path.setText(path)
        self._excel_status.setText("正在解析…")
        self._parse_thread = _ExcelParseThread(path, parent=self)
        self._parse_thread.result_ready.connect(self._on_excel_parsed)
        self._parse_thread.error.connect(self._on_excel_error)
        self._parse_thread.start()

    def _on_excel_parsed(self, results: List[Dict[str, str]]) -> None:
        lines = []
        for r in results:
            w = r.get("word", "")
            e = r.get("example", "")
            lines.append(f"{w}  |  {e}" if e else w)
        self._excel_preview.setPlainText("\n".join(lines))
        self._excel_status.setText(f"解析到 {len(results)} 条单词")

    def _on_excel_error(self, err: str) -> None:
        self._excel_status.setText(f"解析失败：{err}")

    def _on_accept(self) -> None:
        idx = self._tabs.currentIndex()
        results: List[Dict[str, str]] = []

        if idx == 0:
            # 手动录入
            text = self._manual_edit.toPlainText().strip()
            for line in text.splitlines():
                line = line.strip()
                if not line:
                    continue
                if "|" in line:
                    word, example = line.split("|", 1)
                    results.append({"word": word.strip(), "example": example.strip()})
                else:
                    results.append({"word": line, "example": ""})
        else:
            # Excel 录入 — 从预览中提取
            text = self._excel_preview.toPlainText().strip()
            for line in text.splitlines():
                line = line.strip()
                if not line:
                    continue
                if "|" in line:
                    word, example = line.split("|", 1)
                    results.append({"word": word.strip(), "example": example.strip()})
                else:
                    results.append({"word": line, "example": ""})

        if not results:
            QMessageBox.warning(self, "录入", "没有可导入的单词。")
            return

        self.words_imported.emit(results)
        self.accept()


class ImportPhrasesDialog(QDialog):
    """录入短语弹窗：需要填写短语和依赖词。"""

    phrases_imported = Signal(list)  # [{"text": ..., "dependency": ..., "meaning": ...}]

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("录入短语")
        self.setMinimumSize(560, 400)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        tip = QLabel("每行一个短语，用「|」分隔依赖词和释义。\n例如：\ngive up|give|放弃\ncome up with|come|提出")
        tip.setWordWrap(True)
        tip.setStyleSheet(el_theme.tip_label_css())
        root.addWidget(tip)

        self._edit = QTextEdit()
        self._edit.setPlaceholderText("短语|依赖词|释义（每行一条）…")
        self._edit.setStyleSheet(
            "QTextEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; padding:8px; font-size:" + str(FONT_XS) + "px; }"
        )
        root.addWidget(self._edit, 1)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._on_accept)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

    def _on_accept(self) -> None:
        text = self._edit.toPlainText().strip()
        results: List[Dict[str, str]] = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = [p.strip() for p in line.split("|")]
            entry = {
                "text": parts[0] if len(parts) > 0 else "",
                "dependency": parts[1] if len(parts) > 1 else "",
                "meaning": parts[2] if len(parts) > 2 else "",
            }
            if entry["text"]:
                results.append(entry)

        if not results:
            QMessageBox.warning(self, "录入", "没有可导入的短语。")
            return

        self.phrases_imported.emit(results)
        self.accept()


class ImportSentencesDialog(QDialog):
    """录入例句弹窗：需要填写例句和依赖词。"""

    sentences_imported = Signal(list)  # [{"en": ..., "dependency": ..., "zh": ...}]

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("录入例句")
        self.setMinimumSize(560, 400)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        tip = QLabel(
            "每行一个例句，用「|」分隔依赖词和中文翻译。\n"
            "例如：\n"
            "Yesterday, I came up with a wonderful idea.|come up with|昨天，我想出了一个好主意。"
        )
        tip.setWordWrap(True)
        tip.setStyleSheet(el_theme.tip_label_css())
        root.addWidget(tip)

        self._edit = QTextEdit()
        self._edit.setPlaceholderText("例句|依赖词|中文翻译（每行一条）…")
        self._edit.setStyleSheet(
            "QTextEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; padding:8px; font-size:" + str(FONT_XS) + "px; }"
        )
        root.addWidget(self._edit, 1)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._on_accept)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

    def _on_accept(self) -> None:
        text = self._edit.toPlainText().strip()
        results: List[Dict[str, str]] = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = [p.strip() for p in line.split("|")]
            entry = {
                "en": parts[0] if len(parts) > 0 else "",
                "dependency": parts[1] if len(parts) > 1 else "",
                "zh": parts[2] if len(parts) > 2 else "",
            }
            if entry["en"]:
                results.append(entry)

        if not results:
            QMessageBox.warning(self, "录入", "没有可导入的例句。")
            return

        self.sentences_imported.emit(results)
        self.accept()
