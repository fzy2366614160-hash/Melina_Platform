"""工作系统后端 API（parse-task / work-summary / periodic-report）。"""

from __future__ import annotations

from typing import Any, Dict

from app.common.http_client import BackendHttpClient


class WorkApiClient(BackendHttpClient):
    def parse_task(self, text: str, project_hint: str = "", *, timeout_sec: float = 60.0) -> Dict[str, Any]:
        fallback = {"title": text.strip()[:80], "project_name": project_hint or "未分类", "urgency": "一般"}
        data = self.request_json_safe(
            "POST",
            "/api/work/parse-task",
            {"text": text, "project_hint": project_hint},
            timeout_sec=timeout_sec,
        )
        return data if isinstance(data, dict) and data.get("title") else fallback

    def query_work_summary(self, question: str, range_days: int = 90, *, timeout_sec: float = 120.0) -> str:
        if not self.is_enabled():
            return "后端未连接，无法查询工作总结。"
        data = self.request_json_safe(
            "POST",
            "/api/work/work-summary",
            {"question": question, "range_days": range_days},
            timeout_sec=timeout_sec,
        )
        if not data:
            return "查询失败：后端不可用"
        return str(data.get("answer") or "")

    def query_periodic_report(
        self,
        period: str,
        user_hint: str = "",
        range_days: int = 0,
        *,
        timeout_sec: float = 120.0,
    ) -> str:
        if not self.is_enabled():
            return "后端未连接，无法生成报告。"
        data = self.request_json_safe(
            "POST",
            "/api/work/periodic-report",
            {"period": period, "user_hint": user_hint, "range_days": range_days},
            timeout_sec=timeout_sec,
        )
        if not data:
            return "生成失败：后端不可用"
        return str(data.get("answer") or "")
