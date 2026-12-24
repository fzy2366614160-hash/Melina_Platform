#!/usr/bin/env python3
"""Agent Runtime import / config smoke test。"""

from __future__ import annotations

import os
import sys

_HERE = os.path.abspath(os.path.dirname(__file__))
_BACKEND = os.path.abspath(os.path.join(_HERE, ".."))
if _BACKEND not in sys.path:
    sys.path.insert(0, _BACKEND)


def main() -> int:
    try:
        from app.agent import ChatRuntime, SceneRuntime, SceneScheduler, WorkflowRuntime, LayerBuilder
        from app.agent.config.config_loader import AgentConfigLoader
        from app.agent.tools.tool_registry import ToolRegistry

        loader = AgentConfigLoader()
        scenes = loader.list_scenes()
        skills = loader.list_skills()
        layers = loader.app_layers()
        registry = ToolRegistry(loader)

        assert isinstance(scenes, list) and len(scenes) >= 2, "scenes 配置缺失"
        assert any(s.id == "daily_report" for s in scenes), "daily_report scene 缺失"
        assert any(s.id == "observatory_refresh" for s in scenes), "observatory_refresh scene 缺失"
        assert registry.get("mcp_tasks_create") is not None, "tool registry 未加载"

        print("ok: Agent Runtime smoke test passed")
        print(f"  scenes={len(scenes)} skills={len(skills)} apps={len(layers)}")
        return 0
    except Exception as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
