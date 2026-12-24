"""后台线程工具：必须持有 QThread 引用，否则 Windows 下易触发 0xC0000409 崩溃。"""

from __future__ import annotations

from typing import Optional

from PySide2.QtCore import QThread


def _is_alive(t: QThread) -> bool:
    """检查 worker 是否仍然存活（C++ 对象可能已被 deleteLater 删除）。"""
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
