"""Scene Runtime：配置化任务流（≠ Chat）。"""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.agent.config.config_loader import AgentConfigLoader, SceneDef
from app.agent.context.layer_builder import LayerBuilder
from app.agent.context.token_manager import TokenManager
from app.agent.models.llm_gateway import LlmGateway
from app.agent.tools.scene_tools import SceneToolRuntime


class SceneRuntime:
    """按 scene JSON steps 执行：tool → llm → refresh。"""

    def __init__(
        self,
        *,
        llm_repo,
        tasks_repo,
        knowledge_repo,
        observatory_service,
        loader: Optional[AgentConfigLoader] = None,
        personal_repo=None,
    ) -> None:
        self._llm_repo = llm_repo
        self._tasks_repo = tasks_repo
        self._knowledge_repo = knowledge_repo
        self._observatory = observatory_service
        self._loader = loader or AgentConfigLoader()
        self._layers = LayerBuilder(self._loader)
        self._tokens = TokenManager()
        self._scene_tools = SceneToolRuntime(
            tasks_repo=tasks_repo,
            observatory_service=observatory_service,
            personal_repo=personal_repo,
        )

    def list_scenes(self) -> List[Dict[str, Any]]:
        return [
            {
                "id": s.id,
                "title": s.title,
                "description": s.description,
                "app_id": s.app_id,
                "role_id": s.role_id,
                "trigger": s.trigger,
                "refresh_apps": s.refresh_apps,
                "params_schema": dict(s.params_schema or {}),
                "schedule_interval_sec": int(s.schedule_interval_sec or 0),
                "steps": [dict(x) for x in s.steps],
            }
            for s in self._loader.list_scenes()
        ]

    def run(self, scene_id: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        sid = str(scene_id or "").strip()
        scene = self._loader.get_scene(sid)
        if scene is None:
            raise ValueError(f"未知 scene: {sid}")
        ctx: Dict[str, Any] = {"params": dict(params or {}), "scene_id": sid}
        trace: List[str] = []
        refresh_apps: List[str] = list(scene.refresh_apps)

        steps = scene.steps or self._default_steps(scene)
        for i, step in enumerate(steps, 1):
            stype = str(step.get("type", "") or "").strip().lower()
            step_id = str(step.get("id", f"step_{i}") or f"step_{i}")
            trace.append(f"[{i}] {step_id} ({stype})")
            if stype == "tool":
                tool_id = str(step.get("tool_id", "") or "").strip()
                result = self._scene_tools.execute(tool_id, ctx, dict(step.get("args") or {}))
                trace.append(f"    tool {tool_id}: ok={result.get('ok')}")
                if not result.get("ok"):
                    return {
                        "ok": False,
                        "scene_id": sid,
                        "error": str(result.get("error", "tool step failed")),
                        "step_trace": trace,
                        "refresh_apps": refresh_apps,
                    }
            elif stype == "llm":
                llm_result = self._run_llm_step(scene, step, ctx)
                trace.append(f"    llm: tokens={llm_result.get('usage', {})}")
                if not llm_result.get("ok"):
                    return {
                        "ok": False,
                        "scene_id": sid,
                        "error": str(llm_result.get("error", "llm step failed")),
                        "step_trace": trace,
                        "refresh_apps": refresh_apps,
                    }
                ctx["llm_content"] = llm_result.get("content", "")
            elif stype == "refresh":
                trace.append("    refresh_apps aggregated")
            else:
                trace.append(f"    skip unknown type: {stype}")

        content = str(ctx.get("llm_content") or ctx.get("content") or "")
        return {
            "ok": True,
            "scene_id": sid,
            "content": content,
            "refresh_apps": sorted(set(refresh_apps)),
            "step_trace": trace,
            "report_date": ctx.get("report_date"),
            "kind": ctx.get("kind"),
            "sources_count": len(ctx.get("sources") or []),
            "usage": ctx.get("usage"),
            "observatory_result": ctx.get("observatory_result"),
        }

    def _default_steps(self, scene: SceneDef) -> List[Dict[str, Any]]:
        if scene.id == "daily_report":
            return [
                {"id": "fetch_sources", "type": "tool", "tool_id": "scene_daily_report_collect"},
                {"id": "generate", "type": "llm", "prompt_template_id": scene.prompt_template_id or "daily_report_user"},
                {"id": "save", "type": "tool", "tool_id": "scene_daily_report_save"},
                {"id": "refresh", "type": "refresh"},
            ]
        if scene.id == "observatory_refresh":
            return [
                {"id": "refresh_data", "type": "tool", "tool_id": "scene_observatory_refresh"},
                {"id": "refresh", "type": "refresh"},
            ]
        return [{"id": "refresh", "type": "refresh"}]

    def _resolve_system_role(self, scene: SceneDef, step: Dict[str, Any]) -> Dict[str, Any]:
        data = self._llm_repo.load()
        roles = data.get("system_roles") if isinstance(data, dict) else []
        if not isinstance(roles, list):
            roles = []
        rid = str(step.get("role_id") or scene.role_id or "").strip()
        for r in roles:
            if isinstance(r, dict) and str(r.get("id", "")) == rid:
                return dict(r)
        return {"id": rid, "prompt_template": "你是严谨的中文项目日报助手。"}

    def _resolve_model(self, system_role: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        from app.agent.model_resolve import resolve_model_for_role

        data = self._llm_repo.load()
        cfg = data.get("config") if isinstance(data, dict) else {}
        models = data.get("models") if isinstance(data, dict) else []
        if not isinstance(models, list):
            models = []
        role = system_role if isinstance(system_role, dict) else {}
        found = resolve_model_for_role(role, models, cfg if isinstance(cfg, dict) else {}, require_api_key=True)
        return found or {}

    def _run_llm_step(self, scene: SceneDef, step: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
        template_id = str(step.get("prompt_template_id") or scene.prompt_template_id or "").strip()
        template = self._loader.load_prompt_template(template_id)
        if not template:
            return {"ok": False, "error": f"缺少 prompt 模板: {template_id}"}
        try:
            user_prompt = template.format(
                kind_label=ctx.get("kind_label", ""),
                report_day=ctx.get("report_date", ""),
                records=ctx.get("records_text", ""),
            )
        except KeyError as e:
            return {"ok": False, "error": f"prompt 模板变量缺失: {e}"}

        system_role = self._resolve_system_role(scene, step)
        model = self._resolve_model(system_role)
        api_key = str(model.get("api_key", "") or "").strip()
        if not api_key:
            return {"ok": False, "error": "未配置 API Key"}
        system_prompt = self._layers.build(
            system_role=system_role,
            app_id=scene.app_id,
            scene_hint=f"当前 Scene：{scene.title}（{scene.id}）",
            user_prefs={"temperature": 0.35, "output_token_limit": 4000},
        )
        llm = LlmGateway(
            api_key=api_key,
            base_url=str(model.get("base_url", "") or ""),
            model=str(model.get("model_name", "") or "qwen-plus"),
            temperature=0.35,
        )
        resp = llm.chat(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=4000,
        )
        usage = self._tokens.normalize_usage(getattr(resp, "usage", None))
        ctx["usage"] = usage
        content = (resp.choices[0].message.content or "").strip()
        if not content:
            return {"ok": False, "error": "模型未返回内容", "usage": usage}
        return {"ok": True, "content": content, "usage": usage}


class SceneScheduler:
    """定时 Scene：读取 trigger=schedule 的配置。"""

    def __init__(self, scene_runtime: SceneRuntime, loader: Optional[AgentConfigLoader] = None) -> None:
        self._runtime = scene_runtime
        self._loader = loader or AgentConfigLoader()
        self._threads: Dict[str, threading.Thread] = {}
        self._stop = threading.Event()

    def start_all(self, default_interval_sec: int = 1800) -> None:
        for scene in self._loader.list_scenes():
            if scene.trigger != "schedule":
                continue
            interval = scene.schedule_interval_sec or default_interval_sec
            self.start(scene.id, interval, dict(scene.params_schema or {}))

    def start(self, scene_id: str, interval_sec: int, default_params: Optional[Dict[str, Any]] = None) -> None:
        sid = str(scene_id or "").strip()
        if sid in self._threads and self._threads[sid].is_alive():
            return

        def loop() -> None:
            while not self._stop.is_set():
                try:
                    params = dict(default_params or {})
                    self._runtime.run(sid, params)
                except Exception as e:
                    print(f"[SceneScheduler] {sid} failed: {e}", flush=True)
                self._stop.wait(max(120, interval_sec))

        t = threading.Thread(target=loop, name=f"scene-{sid}", daemon=True)
        self._threads[sid] = t
        t.start()

    def stop_all(self) -> None:
        self._stop.set()
