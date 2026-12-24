"""Models — 推理后端配置。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Optional

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.apps.llm.studio.context import StudioContext
from app.apps.llm.studio.workers import ModelTestThread
from app.common.model_resolve import bind_model_after_save


class ModelsPage(QWidget):
    def __init__(self, ctx: StudioContext, parent=None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._current_id = ""
        self._syncing = False
        self._test_passed_signature = ""
        self._test_thread: Optional[ModelTestThread] = None

        lay = QHBoxLayout(self)
        left = QVBoxLayout()
        left.addWidget(QLabel("模型列表"))
        self._list = QListWidget()
        self._list.itemClicked.connect(self._on_select)
        left.addWidget(self._list, 1)
        btn_row = QHBoxLayout()
        btn_add = QPushButton("新建")
        btn_add.setObjectName("StudioGhostBtn")
        btn_add.clicked.connect(self._add)
        btn_del = QPushButton("删除")
        btn_del.setObjectName("StudioGhostBtn")
        btn_del.clicked.connect(self._delete)
        btn_row.addWidget(btn_add)
        btn_row.addWidget(btn_del)
        left.addLayout(btn_row)
        lay.addLayout(left, 1)

        right = QVBoxLayout()
        right.addWidget(QLabel("推理后端（在角色工作台中绑定到具体角色）"))
        tip_asr = QLabel("这里只登记对话用的大模型。语音识别在旁边的「多模态」里配置，可选前端本地或远端 API。")
        tip_asr.setWordWrap(True)
        tip_asr.setStyleSheet("color:#64748b;")
        right.addWidget(tip_asr)
        form = QFormLayout()
        self._display = self._single_line("例如：通义千问")
        self._model_name = self._single_line("例如：qwen-max")
        self._url = self._single_line("https://dashscope.aliyuncs.com/compatible-mode/v1")
        self._key = self._single_line("粘贴 API 密钥，明文显示，不会打成圆点")
        self._key.setEchoMode(QLineEdit.Normal)
        form.addRow("显示名称", self._display)
        form.addRow("模型 ID", self._model_name)
        form.addRow("接口地址", self._url)
        form.addRow("API 密钥", self._key)
        right.addLayout(form)

        self._test_prompt = self._single_line("你好")
        self._test_prompt.setText("你好")
        test_row = QHBoxLayout()
        test_row.addWidget(QLabel("调试输入"))
        test_row.addWidget(self._test_prompt, 1)
        self._btn_test = QPushButton("调试模型")
        self._btn_test.setObjectName("StudioGhostBtn")
        self._btn_test.clicked.connect(self._run_test)
        test_row.addWidget(self._btn_test)
        right.addLayout(test_row)

        self._test_status = QLabel("修改配置后请先通过模型调试，再保存。")
        self._test_status.setWordWrap(True)
        self._test_status.setStyleSheet("color:#94a3b8;")
        right.addWidget(self._test_status)

        self._bindings = QLabel("")
        self._bindings.setWordWrap(True)
        right.addWidget(self._bindings)

        self._btn_save = QPushButton("保存模型")
        self._btn_save.setObjectName("StudioPrimaryBtn")
        self._btn_save.clicked.connect(self._save)
        self._btn_save.setEnabled(False)
        right.addWidget(self._btn_save)
        right.addStretch(1)
        lay.addLayout(right, 2)

        for w in (self._display, self._model_name, self._url, self._key):
            w.textChanged.connect(self._on_form_edited)
        self._test_prompt.textChanged.connect(self._on_form_edited)

        ctx.roles.changed.connect(self._on_roles_changed)
        self._refresh_list()
        if self._ctx.roles.models and not self._current_id:
            first_id = str(self._ctx.roles.models[0].get("id", "") or "")
            if first_id:
                self._select_model(first_id)

    def _single_line(self, placeholder: str) -> QLineEdit:
        w = QLineEdit()
        w.setPlaceholderText(placeholder)
        w.setMinimumHeight(46)
        w.setClearButtonEnabled(True)
        return w

    def _form_signature(self) -> str:
        payload = {
            "id": self._current_id,
            **self._collect_form(),
        }
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _required_ok(self) -> bool:
        data = self._collect_form()
        return bool(data["display_name"] and data["model_name"] and data["base_url"])

    def _on_form_edited(self) -> None:
        if self._syncing:
            return
        self._test_passed_signature = ""
        self._test_status.setText("配置已变更，请重新调试模型后再保存。")
        self._test_status.setStyleSheet("color:#fbbf24;")
        self._update_save_btn()

    def _update_save_btn(self) -> None:
        sig = self._form_signature()
        ok = self._required_ok() and sig == self._test_passed_signature and bool(sig)
        self._btn_save.setEnabled(ok)

    def _on_roles_changed(self) -> None:
        if self._syncing:
            return
        self._refresh_list()

    def _refresh_list(self) -> None:
        cur = self._current_id
        self._list.blockSignals(True)
        self._list.clear()
        for m in self._ctx.roles.models:
            item = QListWidgetItem(str(m.get("display_name", m.get("id", ""))))
            item.setData(Qt.UserRole, str(m.get("id", "")))
            self._list.addItem(item)
        if cur:
            for i in range(self._list.count()):
                if str(self._list.item(i).data(Qt.UserRole)) == cur:
                    self._list.setCurrentRow(i)
                    break
        self._list.blockSignals(False)

    def _on_select(self, item: QListWidgetItem) -> None:
        mid = str(item.data(Qt.UserRole) or "")
        self._select_model(mid)
        self._ctx.selection.select("model", mid)

    def _select_model(self, model_id: str) -> None:
        m = self._ctx.roles.find_model(model_id)
        if not m:
            return
        self._current_id = model_id
        self._syncing = True
        self._display.setText(str(m.get("display_name", "")))
        self._model_name.setText(str(m.get("model_name", "")))
        self._url.setText(str(m.get("base_url", "")))
        self._key.setText(str(m.get("api_key", "")))
        self._syncing = False
        self._test_passed_signature = ""
        self._test_status.setText("修改配置后请先通过模型调试，再保存。")
        self._test_status.setStyleSheet("color:#94a3b8;")
        self._update_save_btn()
        bound = [str(r.get("name", "")) for r in self._ctx.roles.roles if str(r.get("model_id", "")) == model_id]
        self._bindings.setText(f"已绑定角色：{', '.join(bound) or '无'}")

    def _collect_form(self) -> dict:
        return {
            "display_name": self._display.text().strip(),
            "model_name": self._model_name.text().strip(),
            "base_url": self._url.text().strip(),
            "api_key": self._key.text().strip(),
        }

    def _run_test(self) -> None:
        data = self._collect_form()
        if not data["display_name"] or not data["model_name"] or not data["base_url"]:
            QMessageBox.warning(self, "提示", "请填写显示名称、模型 ID 和接口地址。")
            return
        if not data["api_key"]:
            QMessageBox.warning(self, "提示", "调试前请填写 API 密钥。")
            return
        if self._test_thread is not None and self._test_thread.isRunning():
            return

        prompt = self._test_prompt.text().strip() or "你好"
        self._btn_test.setEnabled(False)
        self._btn_save.setEnabled(False)
        self._test_status.setText("正在调试模型…")
        self._test_status.setStyleSheet("color:#93c5fd;")

        self._test_thread = ModelTestThread(
            api_key=data["api_key"],
            base_url=data["base_url"],
            model_name=data["model_name"],
            prompt=prompt,
        )
        self._test_thread.success.connect(self._on_test_success)
        self._test_thread.error.connect(self._on_test_error)
        self._test_thread.finished.connect(lambda: self._btn_test.setEnabled(True))
        self._test_thread.start()

    def _on_test_success(self, content: str, usage: object) -> None:
        self._test_passed_signature = self._form_signature()
        preview = str(content or "").strip().replace("\n", " ")
        if len(preview) > 120:
            preview = preview[:120] + "…"
        tokens = ""
        if isinstance(usage, dict):
            total = usage.get("total_tokens") or usage.get("total")
            if total:
                tokens = f"（约 {total} tokens）"
        self._test_status.setText(f"调试通过{tokens}：{preview or '(空回复)'}")
        self._test_status.setStyleSheet("color:#4ade80;")
        self._update_save_btn()

    def _on_test_error(self, message: str) -> None:
        self._test_passed_signature = ""
        self._test_status.setText(f"调试失败：{message}")
        self._test_status.setStyleSheet("color:#f87171;")
        self._update_save_btn()

    def _notify_shell_reload(self) -> None:
        shell = self._ctx.agent_shell
        if shell is not None and hasattr(shell, "reload_agent_runtime_data"):
            shell.reload_agent_runtime_data()

    def _save(self) -> None:
        sig = self._form_signature()
        if sig != self._test_passed_signature:
            QMessageBox.warning(self, "提示", "请先通过模型调试，再保存。")
            return

        data = self._collect_form()
        if not data["display_name"] or not data["model_name"] or not data["base_url"]:
            QMessageBox.warning(self, "提示", "请填写显示名称、模型 ID 和接口地址。")
            return

        if not self._current_id:
            self._current_id = f"model_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        payload = {"id": self._current_id, **data}
        self._syncing = True
        try:
            self._ctx.roles.upsert_model(payload)
            bind_result = bind_model_after_save(self._ctx.storage, self._current_id)
            self._ctx.roles.reload()
        finally:
            self._syncing = False

        self._refresh_list()
        for i in range(self._list.count()):
            if str(self._list.item(i).data(Qt.UserRole)) == self._current_id:
                self._list.setCurrentRow(i)
                break
        self._select_model(self._current_id)
        self._test_passed_signature = self._form_signature()
        self._update_save_btn()
        self._ctx.selection.select("model", self._current_id, payload)
        self._notify_shell_reload()

        bound = bind_result.get("bound_roles") or []
        extra = ""
        if bound:
            extra = f"\n已自动绑定到角色：{', '.join(bound)}"
        QMessageBox.information(self, "已保存", f"模型配置已保存。{extra}")

    def _add(self) -> None:
        mid = f"model_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        self._current_id = mid
        self._syncing = True
        self._display.setText("新模型")
        self._model_name.setText("qwen-plus")
        self._url.setText("https://dashscope.aliyuncs.com/compatible-mode/v1")
        self._key.setText("")
        self._test_prompt.setText("你好")
        self._bindings.setText("已绑定角色：无")
        self._syncing = False
        self._test_passed_signature = ""
        self._test_status.setText("新建模型：填写配置并通过调试后再保存。")
        self._test_status.setStyleSheet("color:#94a3b8;")
        self._update_save_btn()
        self._refresh_list()
        for i in range(self._list.count()):
            if str(self._list.item(i).data(Qt.UserRole)) == mid:
                self._list.setCurrentRow(i)
                break

    def _delete(self) -> None:
        if not self._current_id:
            QMessageBox.information(self, "提示", "请先选择要删除的模型。")
            return
        if QMessageBox.question(self, "确认删除", "确定删除该模型？", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        deleted = self._current_id
        self._syncing = True
        try:
            self._ctx.roles.delete_model(deleted)
        finally:
            self._syncing = False
        self._current_id = ""
        self._display.clear()
        self._model_name.clear()
        self._url.clear()
        self._key.clear()
        self._bindings.setText("已绑定角色：无")
        self._test_passed_signature = ""
        self._test_status.setText("修改配置后请先通过模型调试，再保存。")
        self._update_save_btn()
        self._refresh_list()
        self._notify_shell_reload()
        if self._ctx.roles.models:
            self._select_model(str(self._ctx.roles.models[0].get("id", "")))
