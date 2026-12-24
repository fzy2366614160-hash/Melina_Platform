"""后台 QThread 持有模式 — 避免 Windows 下线程被 GC 导致崩溃。"""

from __future__ import annotations

from typing import Any, Callable, Optional, Sequence

from PySide2.QtCore import QThread, Signal


def _is_alive(t: QThread) -> bool:
    if t is None:
        return False
    try:
        return t.isRunning()
    except RuntimeError:
        return False


def run_worker(holder: list, worker: QThread) -> None:
    """启动 worker 并由 holder 列表持有，结束后自动 deleteLater。"""
    holder[:] = [t for t in holder if _is_alive(t)]
    worker.finished.connect(worker.deleteLater)
    holder.append(worker)
    worker.start()


def is_any_running(holder: list) -> bool:
    return any(_is_alive(t) for t in holder)


class CallThread(QThread):
    """在后台调用一个普通函数，把返回值或错误送回界面。"""

    ok = Signal(object)
    fail = Signal(str)

    def __init__(self, func: Callable[..., Any], args: Sequence[Any] = ()) -> None:
        super().__init__()
        self._func = func
        self._args = tuple(args)

    def run(self) -> None:  # noqa: N802
        try:
            self.ok.emit(self._func(*self._args))
        except Exception as exc:  # noqa: BLE001
            self.fail.emit(str(exc))
