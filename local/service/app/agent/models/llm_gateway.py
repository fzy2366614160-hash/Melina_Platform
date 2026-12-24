"""LLM 网关：统一模型调用、重试与 token 控制。"""

from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional

try:
    from openai import OpenAI
except Exception:  # pragma: no cover
    OpenAI = None  # type: ignore[assignment,misc]


class LlmGateway:
    """禁止业务层直接调用 SDK；所有 Chat/Scene LLM 步骤经此网关。"""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        temperature: float = 0.7,
        max_retries: int = 2,
        timeout: Optional[float] = None,
    ) -> None:
        self.model = model
        self.temperature = temperature
        self.max_retries = max(0, min(5, max_retries))
        if OpenAI is None:
            raise RuntimeError("openai 包未安装")
        kwargs: Dict[str, Any] = {"api_key": api_key, "base_url": base_url or None}
        if timeout is not None:
            kwargs["timeout"] = float(timeout)
        self._client = OpenAI(**kwargs)

    def chat(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        max_tokens: Optional[int] = None,
    ) -> Any:
        kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
        }
        if tools:
            kwargs["tools"] = tools
        if max_tokens is not None:
            kwargs["max_tokens"] = max(16, int(max_tokens))

        last_err: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                return self._client.chat.completions.create(**kwargs)
            except Exception as e:
                last_err = e
                if attempt >= self.max_retries:
                    raise
                time.sleep(0.4 * (attempt + 1))
        if last_err:
            raise last_err
        raise RuntimeError("LLM 调用失败")

    def complete(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        max_tokens: Optional[int] = None,
        on_delta: Optional[Callable[[str, str], None]] = None,
    ) -> "RoundResult":
        emitted = False

        def _delta(kind: str, text: str) -> None:
            nonlocal emitted
            if text:
                emitted = True
            if on_delta is not None:
                on_delta(kind, text)

        try:
            kwargs: Dict[str, Any] = {
                "model": self.model,
                "messages": messages,
                "temperature": self.temperature,
                "stream": True,
            }
            if tools:
                kwargs["tools"] = tools
            if max_tokens is not None:
                kwargs["max_tokens"] = max(16, int(max_tokens))
            chunks = self._client.chat.completions.create(**kwargs)
            from app.agent import shared_modules

            done: Dict[str, Any] = {"content": "", "calls": [], "usage": None}
            for kind, payload in shared_modules.load("llm_stream").iter_stream_events(chunks):
                if kind == "text":
                    _delta("text", str(payload or ""))
                elif kind == "tool":
                    _delta("tool", str(payload or ""))
                elif kind == "done" and isinstance(payload, dict):
                    done = payload
            return RoundResult(
                str(done.get("content") or ""),
                [_ToolCall(item) for item in (done.get("calls") or []) if isinstance(item, dict)],
                done.get("usage"),
            )
        except Exception:
            if emitted:
                raise
            resp = self.chat(messages=messages, tools=tools, max_tokens=max_tokens)
            msg = resp.choices[0].message
            text = str(msg.content or "")
            if text:
                _delta("text", text)
            calls = getattr(msg, "tool_calls", None) or []
            for call in calls:
                fn = getattr(call, "function", None)
                name = str(getattr(fn, "name", "") or "")
                if name:
                    _delta("tool", name)
            return RoundResult(text, list(calls), getattr(resp, "usage", None))


class _Fn:
    def __init__(self, name: str, arguments: str) -> None:
        self.name = name
        self.arguments = arguments or "{}"


class _ToolCall:
    def __init__(self, item: Dict[str, Any]) -> None:
        self.id = str(item.get("id") or "") or f"call_{item.get('name') or 'tool'}"
        self.function = _Fn(str(item.get("name") or ""), str(item.get("arguments") or "{}"))


class RoundResult:
    def __init__(self, content: str, tool_calls: List[Any], usage: Any) -> None:
        self.content = content
        self.tool_calls = tool_calls or None
        self.usage = usage


# 向后兼容别名
AgentLlmClient = LlmGateway
