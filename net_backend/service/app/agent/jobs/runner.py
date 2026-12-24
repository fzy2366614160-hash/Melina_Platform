"""把「选模型 → 调网关 → 记用量」收成一次调用。

写作批改、代码查看、日报都走这里。各功能仍自己写提示词和结果展示。
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from app.agent.model_resolve import resolve_model_for_role
from app.agent.models.llm_gateway import LlmGateway

_ROLES = {"system", "user", "assistant"}


def run_job(
    llm_repo,
    *,
    messages: List[Dict[str, Any]],
    scene: str,
    temperature: float = 0.2,
    max_tokens: Optional[int] = None,
    expect_json: bool = False,
    role_id: str = "",
    timeout: Optional[float] = None,
    max_retries: int = 2,
    chat: Optional[Callable[..., Any]] = None,
    word_links: bool = False,
) -> Dict[str, Any]:
    """返回 ``{ok, text, data, usage, model, error}``。``chat`` 仅供测试注入。"""
    prepared = _prepare_messages(messages)
    if not prepared:
        return _fail("没有可发送的消息")

    payload = llm_repo.load() if llm_repo is not None else {}
    models = payload.get("models") if isinstance(payload, dict) else []
    config = payload.get("config") if isinstance(payload, dict) else {}
    if not isinstance(models, list):
        models = []
    if not isinstance(config, dict):
        config = {}
    model = resolve_model_for_role(
        _role_by_id(payload if isinstance(payload, dict) else {}, role_id),
        models,
        config,
        require_api_key=True,
    )
    if not model or not str(model.get("api_key", "") or "").strip():
        return _fail("未配置可用模型 API Key")

    model_name = str(model.get("model_name", "") or "qwen-plus")
    refresh_apps: List[str] = []
    try:
        if word_links:
            text, usage, refresh_apps = _complete_word_links(
                prepared,
                model=model,
                model_name=model_name,
                temperature=_clamp_temperature(temperature),
                max_retries=max(0, min(5, int(max_retries))),
                timeout=timeout,
                max_tokens=_clamp_tokens(max_tokens),
                chat=chat,
            )
        elif chat is None:
            gateway = LlmGateway(
                api_key=str(model.get("api_key") or ""),
                base_url=str(model.get("base_url") or ""),
                model=model_name,
                temperature=_clamp_temperature(temperature),
                max_retries=max(0, min(5, int(max_retries))),
                timeout=timeout,
            )
            resp = gateway.chat(prepared, max_tokens=_clamp_tokens(max_tokens))
            text = str(resp.choices[0].message.content or "").strip()
            usage = _usage_dict(getattr(resp, "usage", None))
        else:
            resp = chat(prepared, max_tokens=_clamp_tokens(max_tokens))
            text = str(resp.choices[0].message.content or "").strip()
            usage = _usage_dict(getattr(resp, "usage", None))
    except Exception as exc:
        return _fail(str(exc))

    _remember_usage(llm_repo, scene=scene, model=model_name, usage=usage)
    data: Any = None
    if expect_json:
        data = _extract_json(text)
        if data is None:
            return {
                "ok": False,
                "text": text,
                "data": None,
                "usage": usage,
                "model": model_name,
                "error": "模型没有返回可解析的 JSON",
            }
    return {
        "ok": True,
        "text": text,
        "data": data,
        "usage": usage,
        "model": model_name,
        "error": "",
        "refresh_apps": refresh_apps,
    }


def _complete_word_links(
    messages: List[Dict[str, Any]],
    *,
    model: Dict[str, Any],
    model_name: str,
    temperature: float,
    max_retries: int,
    timeout: Optional[float],
    max_tokens: Optional[int],
    chat: Optional[Callable[..., Any]],
) -> tuple[str, Dict[str, int], List[str]]:
    """写作助手等一次性对话也带着联系组工具。批改那种 JSON 作业不要走这里。"""
    from app.agent.config.config_loader import AgentConfigLoader
    from app.agent.tools.english_word_links import _repo, complete_with_tools

    skill = AgentConfigLoader().get_skill("english_word_links")
    prepared = list(messages)
    if skill is not None and skill.body.strip():
        prepared = [{"role": "system", "content": skill.body.strip()}] + prepared
    repo = _repo()
    ws = repo.load()

    def _chat(batch: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]]) -> Any:
        if chat is not None:
            return chat(batch, max_tokens=max_tokens, tools=tools)
        gateway = LlmGateway(
            api_key=str(model.get("api_key") or ""),
            base_url=str(model.get("base_url") or ""),
            model=model_name,
            temperature=temperature,
            max_retries=max_retries,
            timeout=timeout,
        )
        return gateway.chat(batch, tools=tools, max_tokens=max_tokens)

    text, changed, usage = complete_with_tools(prepared, _chat, ws)
    refresh: List[str] = []
    if changed:
        repo.save(ws)
        refresh.append("english_learning")
    return text, usage, refresh


def _role_by_id(payload: Dict[str, Any], role_id: str) -> Dict[str, Any]:
    wanted = str(role_id or "").strip()
    if not wanted:
        return {}
    for key in ("system_roles", "roles"):
        rows = payload.get(key)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if isinstance(row, dict) and str(row.get("id", "") or "") == wanted:
                return row
    return {}


def _fail(error: str) -> Dict[str, Any]:
    return {"ok": False, "text": "", "data": None, "usage": {}, "model": "", "error": error}


def _prepare_messages(messages: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    for item in messages or []:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role", "") or "").strip()
        content = str(item.get("content", "") or "").strip()
        if role not in _ROLES or not content:
            continue
        out.append({"role": role, "content": content[:24000]})
        if len(out) >= 30:
            break
    return out


def _clamp_temperature(value: float) -> float:
    try:
        temp = float(value)
    except (TypeError, ValueError):
        temp = 0.2
    return max(0.0, min(1.5, temp))


def _clamp_tokens(value: Optional[int]) -> Optional[int]:
    if value is None:
        return None
    try:
        return max(16, min(8000, int(value)))
    except (TypeError, ValueError):
        return None


def _usage_dict(usage: Any) -> Dict[str, int]:
    if usage is None:
        return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    if isinstance(usage, dict):
        prompt = int(usage.get("prompt_tokens", 0) or 0)
        completion = int(usage.get("completion_tokens", 0) or 0)
        total = int(usage.get("total_tokens", 0) or (prompt + completion))
    else:
        prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion = int(getattr(usage, "completion_tokens", 0) or 0)
        total = int(getattr(usage, "total_tokens", 0) or (prompt + completion))
    return {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": total}


def _extract_json(text: str) -> Any:
    raw = text.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", raw)
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return None


def _remember_usage(llm_repo, *, scene: str, model: str, usage: Dict[str, int]) -> None:
    if llm_repo is None or not hasattr(llm_repo, "append_log"):
        return
    try:
        llm_repo.append_log(
            {
                "event": "llm_usage",
                "scene": str(scene or "job")[:80],
                "model": model,
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "usage": usage,
            }
        )
    except Exception:
        return
