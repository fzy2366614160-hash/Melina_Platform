from typing import Dict


def normalize_usage(usage_obj) -> Dict[str, int]:
    if usage_obj is None:
        return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    prompt_tokens = int(getattr(usage_obj, "prompt_tokens", 0) or 0)
    completion_tokens = int(getattr(usage_obj, "completion_tokens", 0) or 0)
    total_tokens = int(getattr(usage_obj, "total_tokens", prompt_tokens + completion_tokens) or 0)
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
    }


def accumulate_stats(current_stats: Dict[str, Dict[str, int]], turn_usage: Dict[str, int]) -> Dict[str, Dict[str, int]]:
    total = current_stats.get("total", {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0})
    total["prompt_tokens"] += turn_usage["prompt_tokens"]
    total["completion_tokens"] += turn_usage["completion_tokens"]
    total["total_tokens"] += turn_usage["total_tokens"]
    return {"total": total, "last_turn": dict(turn_usage)}
