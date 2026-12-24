"""个人系统后台读写。界面上的每次修改都是：读最新 → 改 → 存，避免覆盖 AI 刚写入的内容。"""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from PySide2.QtCore import QThread, Signal

from app.common.personal_client import load_personal, save_personal

Mutation = Callable[[Dict[str, Any]], Optional[str]]


class PersonalLoadThread(QThread):
    loaded = Signal(object, object)
    failed = Signal(str)

    def __init__(self, data_dir: str, extra: Optional[Callable[[Dict[str, Any]], Any]] = None) -> None:
        super().__init__()
        self._data_dir = data_dir
        self._extra = extra

    def run(self) -> None:
        try:
            data, _src = load_personal(self._data_dir)
            extra = self._extra(data) if self._extra is not None else None
            self.loaded.emit(data, extra)
        except Exception as exc:  # noqa: BLE001 — 读取失败要回到界面提示
            self.failed.emit(str(exc) or "个人系统读取失败")


class CallThread(QThread):
    """在后台跑一个普通函数（例如建任务），结果回到界面线程。"""

    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[[], Any]) -> None:
        super().__init__()
        self._fn = fn

    def run(self) -> None:
        try:
            self.done.emit(self._fn())
        except Exception as exc:  # noqa: BLE001 — 失败要回到界面提示
            self.failed.emit(str(exc) or "操作失败")


class PersonalMutateThread(QThread):
    done = Signal(object, str)
    failed = Signal(str)

    def __init__(self, data_dir: str, mutate: Mutation) -> None:
        super().__init__()
        self._data_dir = data_dir
        self._mutate = mutate

    def run(self) -> None:
        try:
            data, _src = load_personal(self._data_dir)
            message = self._mutate(data) or ""
            _ok, where = save_personal(self._data_dir, data)
            if where == "local" and message:
                message += "（后端未连接，已存到本地）"
            self.done.emit(data, message)
        except Exception as exc:  # noqa: BLE001 — 保存失败要回到界面提示
            self.failed.emit(str(exc) or "个人系统保存失败")
