"""Scene Studio — Pipeline + Run。"""

from __future__ import annotations

import json

from PySide2.QtCore import QThread, Signal
from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app.apps.llm.studio.context import StudioContext
from app.apps.llm.studio.widgets.cards import PipelineWidget


class _SceneRunThread(QThread):
    done = Signal(object)

    def __init__(self, ctx, scene_id: str, params: dict) -> None:
        super().__init__()
        self._ctx = ctx
        self._scene_id = scene_id
        self._params = dict(params or {})

    def run(self) -> None:
        try:
            app_id = ""
            for sc in self._ctx.catalog.scenes:
                if str(sc.get("id", "")) == self._scene_id:
                    app_id = str(sc.get("app_id", "") or "")
                    break
            result = self._ctx.agent.run_scene(self._scene_id, self._params, app_id=app_id)
            self.done.emit(result)
        except Exception as e:
            self.done.emit({"ok": False, "error": str(e), "scene_id": self._scene_id})


class SceneStudioPage(QWidget):
    def __init__(self, ctx: StudioContext, parent=None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._current_id = ""
        self._thread = None
        self._param_inputs: dict = {}

        split = QSplitter(Qt.Horizontal)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(split)

        left = QWidget()
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(12, 12, 8, 12)
        left_lay.addWidget(QLabel("Scenes"))
        self._list = QListWidget()
        self._list.itemClicked.connect(self._on_select)
        left_lay.addWidget(self._list, 1)
        split.addWidget(left)

        right = QWidget()
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(16, 12, 16, 12)
        self._title = QLabel("Scene Studio")
        self._title.setStyleSheet("font-size:18px;font-weight:700;")
        right_lay.addWidget(self._title)
        self._desc = QLabel("")
        self._desc.setWordWrap(True)
        right_lay.addWidget(self._desc)
        self._pipeline_host = QVBoxLayout()
        right_lay.addLayout(self._pipeline_host)
        right_lay.addWidget(QLabel("Params"))
        self._params_form = QFormLayout()
        right_lay.addLayout(self._params_form)
        self._btn_run = QPushButton("Run Scene")
        self._btn_run.setObjectName("StudioPrimaryBtn")
        self._btn_run.clicked.connect(self._run_scene)
        right_lay.addWidget(self._btn_run)
        self._output = QPlainTextEdit()
        self._output.setReadOnly(True)
        self._output.setMinimumHeight(160)
        right_lay.addWidget(self._output, 1)
        split.addWidget(right)
        split.setSizes([240, 760])

        ctx.catalog.loaded.connect(self._reload_list)
        self._reload_list()

    def _reload_list(self) -> None:
        cur = self._current_id
        self._list.clear()
        for sc in self._ctx.catalog.scenes:
            if not isinstance(sc, dict):
                continue
            sid = str(sc.get("id", ""))
            item = QListWidgetItem(str(sc.get("title", sid)))
            item.setData(Qt.UserRole, sid)
            self._list.addItem(item)
        if cur:
            for i in range(self._list.count()):
                if str(self._list.item(i).data(Qt.UserRole)) == cur:
                    self._list.setCurrentRow(i)
                    self._load_scene(cur)
                    return
        if self._list.count():
            self._list.setCurrentRow(0)
            self._load_scene(str(self._list.item(0).data(Qt.UserRole)))

    def _on_select(self, item: QListWidgetItem) -> None:
        self._load_scene(str(item.data(Qt.UserRole) or ""))

    def _load_scene(self, scene_id: str) -> None:
        scene = next((s for s in self._ctx.catalog.scenes if str(s.get("id")) == scene_id), None)
        if not scene:
            return
        self._current_id = scene_id
        self._ctx.selection.select("scene", scene_id, scene)
        self._title.setText(str(scene.get("title", scene_id)))
        self._desc.setText(str(scene.get("description", "")))

        while self._pipeline_host.count():
            item = self._pipeline_host.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        steps = scene.get("steps") or []
        labels = []
        for st in steps:
            if isinstance(st, dict):
                labels.append(str(st.get("id", st.get("type", "step"))))
        if labels:
            self._pipeline_host.addWidget(PipelineWidget(labels))

        while self._params_form.rowCount():
            self._params_form.removeRow(0)
        self._param_inputs.clear()
        schema = scene.get("params_schema") if isinstance(scene.get("params_schema"), dict) else {}
        for key, spec in schema.items():
            if not isinstance(spec, dict):
                continue
            default = spec.get("default", "")
            edit = QLineEdit(str(default) if default is not None else "")
            self._param_inputs[str(key)] = edit
            self._params_form.addRow(str(key), edit)

    def _run_scene(self) -> None:
        if not self._current_id:
            return
        if self._thread and self._thread.isRunning():
            return
        params = {k: w.text().strip() for k, w in self._param_inputs.items()}
        self._btn_run.setEnabled(False)
        self._thread = _SceneRunThread(self._ctx, self._current_id, params)
        self._thread.done.connect(self._on_done)
        self._thread.finished.connect(lambda: self._btn_run.setEnabled(True))
        self._thread.start()

    def _on_done(self, result) -> None:
        ok = bool(getattr(result, "ok", False) if hasattr(result, "ok") else (result or {}).get("ok"))
        if hasattr(result, "content"):
            content = str(result.content or "")
            error = str(result.error or "")
            refresh = list(result.refresh_apps or [])
            scene_id = str(result.scene_id or self._current_id)
            extra = dict(result.extra or {})
        else:
            r = result if isinstance(result, dict) else {}
            content = str(r.get("content", "") or "")
            error = str(r.get("error", "") or "")
            refresh = list(r.get("refresh_apps") or [])
            scene_id = str(r.get("scene_id", self._current_id))
            extra = dict(r)
        text = content if ok else error
        self._output.setPlainText(text)
        meta = {"execution_trace": extra.get("execution_trace", ""), "refresh_apps": refresh}
        tid = self._ctx.trace.add(
            mode="scene_runtime",
            title=f"Scene {scene_id}",
            status="ok" if ok else "error",
            detail=text[:500],
            meta=meta,
        )
        self._ctx.events.emit_scene_run({"scene_id": scene_id, "ok": ok})
        self._ctx.events.emit_trace({"id": tid, "title": f"Scene {scene_id}", "status": "ok" if ok else "error"})
        if refresh:
            self._ctx.events.emit_refresh_apps(refresh)
            if self._ctx.agent_shell:
                from app.common.agent.refresh_dispatch import dispatch_desktop_refresh

                dispatch_desktop_refresh(self._ctx.agent_shell, refresh)
        if not ok and error:
            self._ctx.events.emit_error(error)
            QMessageBox.warning(self, "Scene failed", error)
