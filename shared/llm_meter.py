"""所有模型请求的 token 和费用只从这里入账。

网关每次拿到模型返回后调用 note。业务代码不要再各自 append 一条用量日志。
"""

from __future__ import annotations

from contextvars import ContextVar
from datetime import datetime
from typing import Any, Callable, Dict, Iterator, Optional, Tuple

_scene: ContextVar[str] = ContextVar("llm_meter_scene", default="")
_sink: Optional[Callable[[Dict[str, Any]], None]] = None


class using:
    """给这一段里的模型请求标上场景名，例如「英语学习」「对话」。"""

    def __init__(self, name: str) -> None:
        self._name = str(name or "").strip()
        self._token = None

    def __enter__(self) -> "using":
        self._token = _scene.set(self._name)
        return self

    def __exit__(self, *args: Any) -> None:
        if self._token is not None:
            _scene.reset(self._token)


def set_sink(sink: Optional[Callable[[Dict[str, Any]], None]]) -> None:
    global _sink
    _sink = sink


def normalize_usage(raw: Any) -> Dict[str, int]:
    if raw is None:
        return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    if isinstance(raw, dict):
        prompt = int(raw.get("prompt_tokens") or 0)
        completion = int(raw.get("completion_tokens") or 0)
        total = int(raw.get("total_tokens") or (prompt + completion))
    else:
        prompt = int(getattr(raw, "prompt_tokens", 0) or 0)
        completion = int(getattr(raw, "completion_tokens", 0) or 0)
        total = int(getattr(raw, "total_tokens", 0) or (prompt + completion))
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": total,
    }


def prices_for(models: Any, model_name: str) -> Tuple[float, float]:
    """模型上的 input_price_per_million / output_price_per_million，单位是元 / 百万 token。"""
    wanted = str(model_name or "").strip()
    if not wanted or not isinstance(models, list):
        return 0.0, 0.0
    for row in models:
        if not isinstance(row, dict):
            continue
        names = {str(row.get("model_name") or "").strip(), str(row.get("id") or "").strip()}
        if wanted not in names:
            continue
        try:
            pin = float(row.get("input_price_per_million") or 0)
        except (TypeError, ValueError):
            pin = 0.0
        try:
            pout = float(row.get("output_price_per_million") or 0)
        except (TypeError, ValueError):
            pout = 0.0
        return max(0.0, pin), max(0.0, pout)
    return 0.0, 0.0


def cost_yuan(usage: Dict[str, int], input_per_million: float, output_per_million: float) -> float:
    prompt = int(usage.get("prompt_tokens") or 0)
    completion = int(usage.get("completion_tokens") or 0)
    amount = prompt * float(input_per_million) / 1_000_000 + completion * float(output_per_million) / 1_000_000
    return round(max(0.0, amount), 6)


def fold(stats: Any, usage: Dict[str, int], *, model: str, scene: str, cost: float) -> Dict[str, Any]:
    book = stats if isinstance(stats, dict) else {}
    total = book.get("total") if isinstance(book.get("total"), dict) else {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        total[key] = int(total.get(key) or 0) + int(usage.get(key) or 0)
    total["calls"] = int(total.get("calls") or 0) + 1
    total["cost_yuan"] = round(float(total.get("cost_yuan") or 0) + float(cost), 6)
    book["total"] = total
    by_model = book.get("by_model") if isinstance(book.get("by_model"), dict) else {}
    bucket = by_model.get(model) if isinstance(by_model.get(model), dict) else {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        bucket[key] = int(bucket.get(key) or 0) + int(usage.get(key) or 0)
    bucket["calls"] = int(bucket.get("calls") or 0) + 1
    bucket["cost_yuan"] = round(float(bucket.get("cost_yuan") or 0) + float(cost), 6)
    if model:
        by_model[model] = bucket
    book["by_model"] = by_model
    book["last_turn"] = {
        "prompt_tokens": int(usage.get("prompt_tokens") or 0),
        "completion_tokens": int(usage.get("completion_tokens") or 0),
        "total_tokens": int(usage.get("total_tokens") or 0),
        "calls": 1,
        "cost_yuan": float(cost),
        "model": model,
        "scene": scene,
    }
    return book


def note(*, model: str, usage: Any, scene: str = "") -> Dict[str, Any]:
    counted = normalize_usage(usage)
    label = str(scene or _scene.get() or "模型").strip() or "模型"
    event = {
        "event": "llm_usage",
        "scene": label[:80],
        "model": str(model or ""),
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "usage": counted,
    }
    if _sink is not None:
        try:
            _sink(event)
        except Exception:
            return event
    return event


def watch(chunks: Any, model: str, scene: str = "") -> Iterator[Any]:
    """流式响应在结束时入账。中途断开也记这一次请求。"""
    found = None
    try:
        for chunk in chunks:
            usage = getattr(chunk, "usage", None)
            if usage is not None:
                found = usage
            yield chunk
    finally:
        note(model=model, usage=found, scene=scene)
