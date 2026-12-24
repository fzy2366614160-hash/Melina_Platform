"""本机管理代理上的主页和客户端版本。"""

from __future__ import annotations

import os
import sys

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.common.project_paths import repo_root
from app.common.typography import FONT_BODY, FONT_H3, FONT_PAGE, FONT_XS, button_css, font
from app.apps.server_admin.workers import PublishThread, load_module
from app.common.workers import run_worker


def open_store():
    root = repo_root()
    module = load_module(os.path.join(root, "melina", "server_store.py"), "server_store")
    store = module.ServerStore(os.path.join(root, "data", "server.sqlite"))
    store.ensure_default(os.path.join(root, "melina", "site"))
    return store


class ServerAdminWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("ServerAdminRoot")
        self.setWindowTitle("服务器")
        self.resize(980, 680)
        self._store = open_store()
        self._workers: list = []
        self._build()

    def _build(self) -> None:
        self.setStyleSheet(
            "#ServerAdminRoot { background:#0b1020; }"
            "#ServerAdminRoot QLabel { color:#e2e8f0; }"
            "#ServerAdminRoot QListWidget { background:#111827; color:#e2e8f0; border:none; }"
            "#ServerAdminRoot QListWidget::item { min-height:36px; padding:4px 8px; }"
            "#ServerAdminRoot QLineEdit, #ServerAdminRoot QPlainTextEdit {"
            " background:transparent; color:#e2e8f0; border:none;"
            " border-bottom:1px solid #334155; padding:6px 2px; }"
        )
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QWidget()
        side.setMinimumWidth(168)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(16, 20, 16, 20)
        title = QLabel("服务器")
        title.setFont(font(FONT_H3))
        side_layout.addWidget(title)
        self._nav_home = self._nav_button("主页")
        self._nav_release = self._nav_button("版本")
        self._nav_home.clicked.connect(lambda: self._show(0))
        self._nav_release.clicked.connect(lambda: self._show(1))
        side_layout.addWidget(self._nav_home)
        side_layout.addWidget(self._nav_release)
        side_layout.addStretch(1)
        root.addWidget(side, 0)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_home())
        self._stack.addWidget(self._build_releases())
        root.addWidget(self._stack, 1)
        self._reload()
        self._show(0)

    def _nav_button(self, text: str) -> QPushButton:
        button = QPushButton(text)
        button.setFont(font(FONT_BODY))
        button.setMinimumHeight(int(FONT_BODY * 1.6 + 12))
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet(button_css(FONT_BODY, "#e2e8f0", bg="transparent", border="none"))
        return button

    def _build_home(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        heading = QLabel("主页")
        heading.setFont(font(FONT_PAGE))
        hint = QLabel("选一个带 index.html 的目录，作为网站现在对外的主页。")
        hint.setFont(font(FONT_XS))
        hint.setWordWrap(True)
        self._frontends = QListWidget()
        self._frontends.setFont(font(FONT_BODY))
        self._frontend_name = QLineEdit()
        self._frontend_name.setPlaceholderText("名称")
        self._frontend_name.setFont(font(FONT_BODY))
        self._frontend_name.setMinimumHeight(int(FONT_BODY * 1.6 + 12))
        self._frontend_path = QLineEdit()
        self._frontend_path.setPlaceholderText("目录")
        self._frontend_path.setFont(font(FONT_BODY))
        self._frontend_path.setMinimumHeight(int(FONT_BODY * 1.6 + 12))
        browse = QPushButton("选择目录")
        browse.setFont(font(FONT_BODY))
        browse.setMinimumHeight(int(FONT_BODY * 1.6 + 12))
        browse.setStyleSheet(button_css(FONT_BODY, "#93c5fd", bg="transparent", border="none"))
        browse.clicked.connect(self._browse_frontend)
        add = QPushButton("加入")
        add.setFont(font(FONT_BODY))
        add.setMinimumHeight(int(FONT_BODY * 1.6 + 12))
        add.setStyleSheet(button_css(FONT_BODY, "#e2e8f0", bg="transparent", border="none"))
        add.clicked.connect(self._add_frontend)
        use = QPushButton("设为当前主页")
        use.setFont(font(FONT_BODY))
        use.setMinimumHeight(int(FONT_BODY * 1.6 + 12))
        use.setStyleSheet(button_css(FONT_BODY, "#c4b5fd", bg="transparent", border="none"))
        use.clicked.connect(self._activate_frontend)
        self._home_status = QLabel("")
        self._home_status.setFont(font(FONT_XS))
        self._home_status.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(browse)
        row.addWidget(add)
        row.addWidget(use)
        layout.addWidget(heading)
        layout.addWidget(hint)
        layout.addWidget(self._frontends, 1)
        layout.addWidget(self._frontend_name)
        layout.addWidget(self._frontend_path)
        layout.addLayout(row)
        layout.addWidget(self._home_status)
        return page

    def _build_releases(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        heading = QLabel("版本")
        heading.setFont(font(FONT_PAGE))
        hint = QLabel("打包当前桌面程序并标成最新版本。已安装的客户端下次打开时会询问是否换上。")
        hint.setFont(font(FONT_XS))
        hint.setWordWrap(True)
        self._releases = QListWidget()
        self._releases.setFont(font(FONT_BODY))
        self._version = QLineEdit()
        self._version.setPlaceholderText("版本号，例如 0.3.1")
        self._version.setFont(font(FONT_BODY))
        self._version.setMinimumHeight(int(FONT_BODY * 1.6 + 12))
        self._notes = QPlainTextEdit()
        self._notes.setPlaceholderText("这次更新说明")
        self._notes.setFont(font(FONT_BODY))
        self._notes.setMinimumHeight(int(FONT_BODY * 1.6 + 48))
        self._publish = QPushButton("打包并发布")
        self._publish.setFont(font(FONT_BODY))
        self._publish.setMinimumHeight(int(FONT_BODY * 1.6 + 12))
        self._publish.setStyleSheet(button_css(FONT_BODY, "#86efac", bg="transparent", border="none"))
        self._publish.clicked.connect(self._publish_release)
        current = QPushButton("把所选标为当前版本")
        current.setFont(font(FONT_BODY))
        current.setMinimumHeight(int(FONT_BODY * 1.6 + 12))
        current.setStyleSheet(button_css(FONT_BODY, "#93c5fd", bg="transparent", border="none"))
        current.clicked.connect(self._mark_current)
        self._release_status = QLabel("笔记本和聊天仍在原来的文件里。这里只记版本和主页。")
        self._release_status.setFont(font(FONT_XS))
        self._release_status.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self._publish)
        row.addWidget(current)
        row.addStretch(1)
        layout.addWidget(heading)
        layout.addWidget(hint)
        layout.addWidget(self._releases, 1)
        layout.addWidget(self._version)
        layout.addWidget(self._notes)
        layout.addLayout(row)
        layout.addWidget(self._release_status)
        return page

    def _show(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        self._nav_home.setStyleSheet(self._nav_style(index == 0))
        self._nav_release.setStyleSheet(self._nav_style(index == 1))

    def _nav_style(self, active: bool) -> str:
        color = "#f8fafc" if active else "#94a3b8"
        return button_css(FONT_BODY, color, bg="transparent", border="none")

    def _reload(self) -> None:
        self._frontends.clear()
        for item in self._store.list_frontends():
            mark = "当前  " if item["active"] else "      "
            self._frontends.addItem(f"{mark}{item['name']}    {item['path']}")
            self._frontends.item(self._frontends.count() - 1).setData(Qt.UserRole, item["id"])
        self._releases.clear()
        for item in self._store.list_releases():
            mark = "当前  " if item["current"] else "      "
            self._releases.addItem(f"{mark}{item['version']}    {item['file']}")
            self._releases.item(self._releases.count() - 1).setData(Qt.UserRole, item["version"])

    def _selected_id(self, listing: QListWidget) -> str:
        item = listing.currentItem()
        if item is None:
            return ""
        return str(item.data(Qt.UserRole) or "")

    def _browse_frontend(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择主页目录", repo_root())
        if folder:
            self._frontend_path.setText(folder)
            if not self._frontend_name.text().strip():
                self._frontend_name.setText(os.path.basename(folder))

    def _add_frontend(self) -> None:
        try:
            self._store.add_frontend(self._frontend_name.text(), self._frontend_path.text())
        except Exception as exc:
            self._home_status.setText(str(exc))
            return
        self._frontend_name.clear()
        self._frontend_path.clear()
        self._home_status.setText("已加入。还没对外，需要再点「设为当前主页」。")
        self._reload()

    def _activate_frontend(self) -> None:
        frontend_id = self._selected_id(self._frontends)
        if not frontend_id:
            self._home_status.setText("先在列表里选一个主页。")
            return
        try:
            self._store.set_active_frontend(frontend_id)
            self._store.write_release_file(self._store.active_path())
        except Exception as exc:
            self._home_status.setText(str(exc))
            return
        self._home_status.setText("当前主页已换。重新打开网站就能看到。")
        self._reload()

    def _mark_current(self) -> None:
        version = self._selected_id(self._releases)
        if not version:
            self._release_status.setText("先在列表里选一个版本。")
            return
        try:
            self._store.set_current_release(version)
            self._store.write_release_file(self._store.active_path())
        except Exception as exc:
            self._release_status.setText(str(exc))
            return
        self._release_status.setText(f"{version} 已是客户端会看到的版本。")
        self._reload()

    def _publish_release(self) -> None:
        version = self._version.text().strip()
        if not version:
            self._release_status.setText("先写版本号。")
            return
        self._publish.setEnabled(False)
        self._release_status.setText("正在打包，这一步会复制桌面程序，需要等一会儿。")
        worker = PublishThread(version, self._notes.toPlainText().strip())
        worker.succeeded.connect(self._publish_ok)
        worker.failed.connect(self._publish_fail)
        run_worker(self._workers, worker)

    def _publish_ok(self, version: str) -> None:
        self._publish.setEnabled(True)
        self._release_status.setText(f"{version} 已发布。客户端下次打开会询问是否升级。")
        self._reload()

    def _publish_fail(self, message: str) -> None:
        self._publish.setEnabled(True)
        self._release_status.setText(message)


def main() -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    window = ServerAdminWindow()
    window.show()
    sys.exit(app.exec_())
