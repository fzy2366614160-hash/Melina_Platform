"""本地后端的数据目录，以及按指纹上传、下载。"""

from __future__ import annotations

from PySide2.QtCore import Qt, QThread, Signal
from PySide2.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from app.common.shared_modules import load
from app.common.typography import FONT_BODY, FONT_H3, button_css, font, input_css, label_css


class _SyncThread(QThread):
    succeeded = Signal(str)
    failed = Signal(str)

    def __init__(self, mode: str, root: str, parent=None) -> None:
        super().__init__(parent)
        self._mode = mode
        self._root = root

    def run(self) -> None:
        from app.common.data_sync_client import download_data, upload_data

        try:
            if self._mode == "upload":
                text = upload_data(self._root)
            else:
                text = download_data(self._root)
        except Exception as exc:
            self.failed.emit(str(exc))
            return
        self.succeeded.emit(text)


class LocalDataDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("LocalDataRoot")
        self.setWindowTitle("数据")
        self.setMinimumWidth(560)
        self._thread = None
        pref = load("local_data_pref")
        current = pref.load_preferred_dir() or pref.resolve_user_data_dir()

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)
        title = QLabel("本地数据位置")
        title.setStyleSheet(label_css(FONT_H3, "#e2e8f0", weight=700))
        root.addWidget(title)
        note = QLabel(
            "只能选文件夹。空文件夹，或一个还不存在的新路径，可以创建空数据。"
            "里面已经有别的文件时不会往里写。数据包会记下当前登录的账号，别的账号不能拿来当数据源。"
            "改完要重新打开程序。模型权重和浏览器缓存不会同步。"
            "点上传时，家里的后端不在线，文件就留在 Melina；它上线接走之后，Melina 才删文件。"
        )
        note.setWordWrap(True)
        note.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
        root.addWidget(note)

        row = QHBoxLayout()
        self._path = QLineEdit(current)
        self._path.setFont(font(FONT_BODY))
        self._path.setMinimumHeight(int(FONT_BODY * 1.6 + 8))
        self._path.setStyleSheet(input_css(FONT_BODY, "#e2e8f0", "#0f172a", "#334155"))
        row.addWidget(self._path, 1)
        browse = QPushButton("选择")
        browse.setMinimumHeight(int(FONT_BODY * 1.6 + 8))
        browse.setStyleSheet(button_css(FONT_BODY, "#e2e8f0", border="1px solid #334155"))
        browse.clicked.connect(self._browse)
        row.addWidget(browse)
        root.addLayout(row)

        actions_save = QHBoxLayout()
        save = QPushButton("保存位置")
        create = QPushButton("在此创建空数据")
        for btn, slot in ((save, self._save), (create, self._create)):
            btn.setMinimumHeight(int(FONT_BODY * 1.6 + 8))
            btn.setStyleSheet(button_css(FONT_BODY, "#0f172a", bg="#d6ff3f"))
            btn.clicked.connect(slot)
            actions_save.addWidget(btn, 1)
        root.addLayout(actions_save)

        actions = QHBoxLayout()
        upload = QPushButton("上传到 Melina")
        download = QPushButton("下载数据包")
        for btn, slot in ((upload, self._upload), (download, self._download)):
            btn.setMinimumHeight(int(FONT_BODY * 1.6 + 8))
            btn.setStyleSheet(button_css(FONT_BODY, "#e2e8f0", border="1px solid #334155"))
            btn.clicked.connect(slot)
            actions.addWidget(btn, 1)
        root.addLayout(actions)

        self._status = QLabel("")
        self._status.setWordWrap(True)
        self._status.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
        root.addWidget(self._status)
        self.setStyleSheet("#LocalDataRoot { background:#0b1220; }")
        self._show_kind()

    def _kind(self) -> str:
        return load("local_data_pref").classify_data_dir(self._path.text())

    def _show_kind(self) -> None:
        pref = load("local_data_pref")
        kind = self._kind()
        if kind == "ours":
            owner = pref.package_account(self._path.text())
            me = pref.current_account()
            if owner and me and owner != me:
                self._status.setText(f"这个数据包属于账号 {owner}，当前登录的是 {me}，不能使用。")
                return
            if owner and me and owner == me:
                self._status.setText("这是本程序的数据包，属于当前账号。保存后重新打开程序就会改用它。")
                return
            if me and not owner:
                self._status.setText("这是本程序的数据包，还没绑定账号。保存位置后，就只有当前账号能再选它。")
                return
            self._status.setText("这是本程序的数据包。保存后重新打开程序就会改用它。")
        elif kind == "empty":
            self._status.setText("这是空文件夹，不能直接当数据源。可以在这里创建一份空数据。")
        elif kind == "missing":
            self._status.setText("这个位置还没有文件夹。可以在这里创建一份空数据。")
        else:
            names = pref.foreign_names(self._path.text())
            listed = "、".join(names)
            if listed:
                self._status.setText(
                    f"这个文件夹里已经有别的内容（{listed}），不是空目录，也不是本程序的数据包，所以不能在这里创建。"
                    "请换成一个空文件夹，或在路径里写一个还不存在的新文件夹。"
                )
            else:
                self._status.setText("这个位置不能当数据包。请换成一个空文件夹，或写一个还不存在的新文件夹。")

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "数据目录", self._path.text())
        if folder:
            self._path.setText(folder)
            self._show_kind()

    def _save(self) -> None:
        if self._kind() != "ours":
            self._show_kind()
            return
        try:
            folder = load("local_data_pref").save_preferred_dir(self._path.text())
        except Exception as exc:
            self._status.setText(str(exc))
            return
        self._path.setText(folder)
        self._status.setText("已记下这个数据包。重新打开程序后，本地后端会改用它。")

    def _create(self) -> None:
        pref = load("local_data_pref")
        kind = self._kind()
        if kind == "foreign":
            self._show_kind()
            return
        try:
            folder = pref.create_empty_data_dir(self._path.text())
            folder = pref.save_preferred_dir(folder)
        except Exception as exc:
            self._status.setText(str(exc))
            return
        self._path.setText(folder)
        if kind == "ours":
            self._status.setText("这里已经是数据包，已记下这个位置。重新打开程序后，本地后端会改用它。")
        else:
            self._status.setText("空数据包已放在这里。重新打开程序后，本地后端会改用它。里面还没有笔记和单词。")

    def _upload(self) -> None:
        self._start("upload")

    def _download(self) -> None:
        self._start("download")

    def _start(self, mode: str) -> None:
        if self._kind() != "ours":
            self._show_kind()
            return
        if self._thread is not None and self._thread.isRunning():
            return
        self._status.setText("正在同步…")
        self._thread = _SyncThread(mode, self._path.text().strip(), self)
        self._thread.succeeded.connect(self._status.setText)
        self._thread.failed.connect(self._status.setText)
        self._thread.start()
