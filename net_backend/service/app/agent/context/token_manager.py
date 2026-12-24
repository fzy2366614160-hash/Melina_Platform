"""Token 预算管理。"""

from __future__ import annotations

from typing import Any, Dict


class TokenManager:
    DEFAULT_OUTPUT_CAP = 2000
    MAX_OUTPUT_CAP = 32000

    def clamp_output_limit(self, cap: Any) -> int:
        try:
            n = int(cap or self.DEFAULT_OUTPUT_CAP)
        except (TypeError, ValueError):
            n = self.DEFAULT_OUTPUT_CAP
        return max(16, min(self.MAX_OUTPUT_CAP, n))

    def max_tool_rounds(self, app_cfg: Dict[str, Any]) -> int:
        try:
            n = int(app_cfg.get("max_tool_rounds") or 6)
        except (TypeError, ValueError):
            n = 6
        return max(1, min(12, n))

    def should_stop(self, usage_total: Dict[str, int], budget: int) -> bool:
        return int(usage_total.get("total_tokens", 0) or 0) >= max(1000, budget)

    @staticmethod
    def normalize_usage(raw: Any) -> Dict[str, int]:
        if raw is None:
            return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        return {
            "prompt_tokens": int(getattr(raw, "prompt_tokens", 0) or 0),
            "completion_tokens": int(getattr(raw, "completion_tokens", 0) or 0),
            "total_tokens": int(getattr(raw, "total_tokens", 0) or 0),
        }

    @staticmethod
    def accumulate_stats(stats: Dict[str, Any], usage: Dict[str, int]) -> Dict[str, Any]:
        total = stats.setdefault("total", {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0})
        for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
            total[k] = int(total.get(k, 0) or 0) + int(usage.get(k, 0) or 0)
        stats["last_turn"] = dict(usage)
        return stats
