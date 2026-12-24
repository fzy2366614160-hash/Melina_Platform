"""中间区内容编辑面板：句子 / 音频 / 写作文稿 / 口语用法（非弹窗）。"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Any, Callable, Dict, Optional

from PySide2.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


def _field_css() -> str:
    return (
        "QTextEdit, QLineEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
        "border-radius:8px; padding:8px; font-size:" + str(FONT_XS) + "px; }"
    )


def _btn_primary() -> str:
    return (
        "QPushButton { background:#2563eb; color:white; border:none; border-radius:8px; "
        "padding:8px 14px; font-weight:700; }"
        "QPushButton:hover { background:#1d4ed8; }"
    )


def _btn_dark() -> str:
    return (
        "QPushButton { background:#334155; color:#e2e8f0; border:1px solid #475569; "
        "border-radius:8px; padding:8px 14px; font-weight:700; }"
        "QPushButton:hover { background:#475569; }"
    )


class _BaseEditor(QWidget):
    def __init__(self, title: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._item: Optional[Dict[str, Any]] = None
        self._on_save: Optional[Callable[[Dict[str, Any]], None]] = None
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(8, 8, 8, 8)
        self._root.setSpacing(8)
        self._title = QLabel(title)
        self._title.setStyleSheet(label_css(FONT_BODY, "#F8FAFC", weight=800))
        self._root.addWidget(self._title)
        self._hint = QLabel("从左侧列表选择条目，或点击添加。")
        self._hint.setStyleSheet(label_css(FONT_XS, "#64748B"))
        self._hint.setWordWrap(True)
        self._root.addWidget(self._hint)

    def set_save_handler(self, handler: Callable[[Dict[str, Any]], None]) -> None:
        self._on_save = handler

    def clear_editor(self) -> None:
        self._item = None
        self._hint.setText("从左侧列表选择条目，或点击添加。")
        self._hint.show()

    def _show_form(self) -> None:
        self._hint.hide()


class SentenceEditor(_BaseEditor):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("句子详情", parent)
        self._en = QTextEdit()
        self._en.setPlaceholderText("英文句子")
        self._en.setStyleSheet(_field_css())
        self._zh = QTextEdit()
        self._zh.setPlaceholderText("中文翻译")
        self._zh.setStyleSheet(_field_css())
        self._note = QTextEdit()
        self._note.setPlaceholderText("笔记 / 相关知识点")
        self._note.setStyleSheet(_field_css())
        self._note.setMaximumHeight(120)
        for lab, w in (("英文", self._en), ("中文", self._zh), ("笔记", self._note)):
            self._root.addWidget(QLabel(lab))
            self._root.addWidget(w, 1 if w is not self._note else 0)
        self._root.addLayout(self._action_row())
        self._set_enabled(False)

    def _action_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addStretch(1)
        self._btn_save = QPushButton("保存")
        self._btn_save.setStyleSheet(_btn_primary())
        self._btn_save.clicked.connect(self._save)
        row.addWidget(self._btn_save)
        return row

    def _set_enabled(self, on: bool) -> None:
        for w in (self._en, self._zh, self._note, self._btn_save):
            w.setEnabled(on)

    def load_item(self, item: Dict[str, Any]) -> None:
        self._item = item
        self._show_form()
        self._set_enabled(True)
        self._en.setPlainText(str(item.get("en", "") or ""))
        self._zh.setPlainText(str(item.get("zh", "") or ""))
        self._note.setPlainText(str(item.get("note", "") or ""))

    def clear_editor(self) -> None:
        super().clear_editor()
        self._en.clear()
        self._zh.clear()
        self._note.clear()
        self._set_enabled(False)

    def _save(self) -> None:
        if not self._item:
            return
        en = self._en.toPlainText().strip()
        if not en:
            QMessageBox.warning(self, "句子", "英文句子不能为空。")
            return
        self._item["en"] = en
        self._item["zh"] = self._zh.toPlainText().strip()
        self._item["note"] = self._note.toPlainText().strip()
        if self._on_save:
            self._on_save(self._item)


class AudioEditor(_BaseEditor):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("音频详情", parent)
        self._title_edit = QLineEdit()
        self._title_edit.setStyleSheet(_field_css())
        self._path = QLineEdit()
        self._path.setPlaceholderText("相对 data 目录的路径，或 URL")
        self._path.setStyleSheet(_field_css())
        self._note = QTextEdit()
        self._note.setStyleSheet(_field_css())
        self._note.setMaximumHeight(100)
        self._root.addWidget(QLabel("标题"))
        self._root.addWidget(self._title_edit)
        self._root.addWidget(QLabel("路径"))
        self._root.addWidget(self._path)
        self._root.addWidget(QLabel("备注"))
        self._root.addWidget(self._note)
        row = QHBoxLayout()
        row.addStretch(1)
        self._btn_save = QPushButton("保存")
        self._btn_save.setStyleSheet(_btn_primary())
        self._btn_save.clicked.connect(self._save)
        row.addWidget(self._btn_save)
        self._root.addLayout(row)
        self._root.addStretch(1)
        self._set_enabled(False)

    def _set_enabled(self, on: bool) -> None:
        for w in (self._title_edit, self._path, self._note, self._btn_save):
            w.setEnabled(on)

    def load_item(self, item: Dict[str, Any]) -> None:
        self._item = item
        self._show_form()
        self._set_enabled(True)
        self._title_edit.setText(str(item.get("title", "") or ""))
        self._path.setText(str(item.get("path", "") or item.get("audio_path", "") or ""))
        self._note.setPlainText(str(item.get("note", "") or ""))

    def clear_editor(self) -> None:
        super().clear_editor()
        self._title_edit.clear()
        self._path.clear()
        self._note.clear()
        self._set_enabled(False)

    def _save(self) -> None:
        if not self._item:
            return
        title = self._title_edit.text().strip()
        if not title:
            QMessageBox.warning(self, "音频", "标题不能为空。")
            return
        self._item["title"] = title
        self._item["path"] = self._path.text().strip()
        self._item["audio_path"] = self._item["path"]
        self._item["note"] = self._note.toPlainText().strip()
        if self._on_save:
            self._on_save(self._item)


# 写作 canonical：WritingApp（english_learning_window 栈页）；口语：SpokenEditor
from app.apps.english_learning.widgets.spoken_studio import SpokenEditor, SpokenSceneTree  # noqa: E402
