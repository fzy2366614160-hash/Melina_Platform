"""Workflow Runtime 骨架：稳定流程执行（Chat 不直接接入）。"""

from __future__ import annotations

from typing import Any, Dict, Optional

from app.agent.runtime.scene_runtime import SceneRuntime


class WorkflowRuntime:
    """当前 Workflow 复用 Scene step 引擎；独立 workflow JSON 后续扩展。"""

    def __init__(self, scene_runtime: SceneRuntime) -> None:
        self._scene_runtime = scene_runtime

    def run(self, workflow_id: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """workflow_id 暂映射到同名 scene（P2 将支持 workflows/ 目录）。"""
        return self._scene_runtime.run(workflow_id, params)
