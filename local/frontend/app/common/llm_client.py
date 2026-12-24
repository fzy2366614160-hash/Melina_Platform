from typing import Any, Callable, Dict, Iterator, List, Optional

from openai import OpenAI


class LlmClient:
    def __init__(self, api_key: str, base_url: str, model: str, temperature: float = 0.7) -> None:
        self.model = model
        self.temperature = temperature
        self.client = OpenAI(api_key=api_key, base_url=base_url)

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
            mt = max(16, int(max_tokens))
            kwargs["max_tokens"] = mt
        return self.client.chat.completions.create(**kwargs)

    def complete(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        max_tokens: Optional[int] = None,
        on_delta: Optional[Callable[[str, str], None]] = None,
    ) -> Any:
        from app.common import shared_modules

        emitted = False

        def _delta(kind: str, text: str) -> None:
            nonlocal emitted
            if text:
                emitted = True
            if on_delta is not None and text:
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
            chunks = self.client.chat.completions.create(**kwargs)
            done: Dict[str, Any] = {"content": "", "calls": [], "usage": None}
            for kind, payload in shared_modules.load("llm_stream").iter_stream_events(chunks):
                if kind == "text":
                    _delta("text", str(payload or ""))
                elif kind == "tool":
                    _delta("tool", str(payload or ""))
                elif kind == "done" and isinstance(payload, dict):
                    done = payload
            return _LocalRound(done)
        except Exception:
            if emitted:
                raise
            resp = self.chat(messages=messages, tools=tools, max_tokens=max_tokens)
            msg = resp.choices[0].message
            text = str(getattr(msg, "content", None) or "")
            if text:
                _delta("text", text)
            for call in getattr(msg, "tool_calls", None) or []:
                fn = getattr(call, "function", None)
                name = str(getattr(fn, "name", "") or "")
                if name:
                    _delta("tool", name)
            return resp

    def chat_stream(
        self,
        messages: List[Dict[str, Any]],
        *,
        tools: Optional[List[Dict[str, Any]]] = None,
        max_tokens: Optional[int] = None,
    ) -> Iterator[str]:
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
        stream = self.client.chat.completions.create(**kwargs)
        for chunk in stream:
            choice = chunk.choices[0] if chunk.choices else None
            if choice is None:
                continue
            delta = getattr(choice, "delta", None)
            piece = str(getattr(delta, "content", None) or "")
            if piece:
                yield piece


class _LocalFn:
    def __init__(self, name: str, arguments: str) -> None:
        self.name = name
        self.arguments = arguments or "{}"


class _LocalCall:
    def __init__(self, item: Dict[str, Any]) -> None:
        self.id = str(item.get("id") or "") or f"call_{item.get('name') or 'tool'}"
        self.function = _LocalFn(str(item.get("name") or ""), str(item.get("arguments") or "{}"))


class _LocalMessage:
    def __init__(self, done: Dict[str, Any]) -> None:
        self.content = str(done.get("content") or "")
        calls = [_LocalCall(item) for item in (done.get("calls") or []) if isinstance(item, dict)]
        self.tool_calls = calls or None


class _LocalRound:
    def __init__(self, done: Dict[str, Any]) -> None:
        self.usage = done.get("usage")
        self.choices = [type("Choice", (), {"message": _LocalMessage(done)})()]
