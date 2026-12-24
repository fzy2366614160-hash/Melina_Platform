"""工作系统的轻量整理：走统一 Scene，不在窗口里调模型。"""

from __future__ import annotations

from PySide2.QtCore import QThread, Signal

ASSISTANTS = (
    ("work_task_tidy", "归哪条"),
    ("work_task_progress", "进度"),
    ("work_task_overdue", "延期"),
)


class WorkAssistThread(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, scene_id: str) -> None:
        super().__init__()
        self._scene_id = scene_id

    def run(self) -> None:
        try:
            from app.common.agent.client import AgentClient

            client = AgentClient()
            if not client.is_enabled():
                raise RuntimeError("后端还没连上，整理助手暂时不能用。")
            result = client.run_scene(self._scene_id, {}, app_id="work_system")
            if not result.ok:
                raise RuntimeError(result.error or "整理没有完成")
            text = str(result.content or "").strip()
            if not text:
                raise RuntimeError("助手没有返回内容")
            self.done.emit({"scene_id": self._scene_id, "content": text})
        except Exception as exc:  # noqa: BLE001 — 失败要回到界面，台账不能被这次调用改掉
            self.failed.emit(str(exc) or "整理没有完成")
