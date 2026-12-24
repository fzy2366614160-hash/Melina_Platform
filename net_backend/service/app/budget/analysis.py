"""预算比对与日分析（Phase 0 规则引擎，Phase 2 接入 AI）。"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from app.budget.constants import ANALYSIS_DAILY, CATEGORIES
from app.budget.repository import BudgetRepository


def _fen_to_yuan(fen: int) -> str:
    return f"{fen / 100:.2f}"


def build_daily_analysis(
    date_str: str,
    budget_map: Dict[str, Dict[str, Any]],
    spent_map: Dict[str, int],
    total_budget: int,
    total_spent: int,
) -> str:
    rate = (total_spent / total_budget * 100) if total_budget > 0 else 0.0
    lines: List[str] = []
    lines.append(
        f"今日预算 {_fen_to_yuan(total_budget)} 元，实际消费 {_fen_to_yuan(total_spent)} 元，"
        f"预算执行率 {rate:.1f}%。"
    )
    over_items: List[str] = []
    under_items: List[str] = []
    for cat in CATEGORIES:
        b = int(budget_map.get(cat, {}).get("amount", 0) or 0)
        s = int(spent_map.get(cat, 0) or 0)
        if b <= 0 and s <= 0:
            continue
        if s > b and b > 0:
            over_items.append(f"{cat}超预算 {_fen_to_yuan(s - b)} 元")
        elif s < b and b > 0:
            under_items.append(f"{cat}低于预算")
    if over_items:
        lines.append("超支项：" + "；".join(over_items) + "。")
    if rate <= 100:
        lines.append("总体预算执行良好。")
    else:
        lines.append("今日已超总预算，建议控制非必要消费。")
    if under_items and len(under_items) <= 2:
        lines.append("部分类别支出控制较好。")
    # 简单建议
    snack = int(spent_map.get("零食", 0) or 0)
    snack_b = int(budget_map.get("零食", {}).get("amount", 0) or 0)
    if snack_b > 0 and snack > snack_b:
        lines.append("建议明天减少零食消费。")
    return "\n".join(lines[:5])


def generate_default_budget(repo: BudgetRepository) -> Dict[str, int]:
    """从默认预算模板读取；若无则给基础值。"""
    defaults = repo.list_budgets(None)
    if defaults:
        return {b["category"]: int(b["amount"]) for b in defaults}
    return {c: 0 for c in CATEGORIES}


def generate_daily_budget(
    repo: BudgetRepository,
    target: date,
    user_hint: str = "",
) -> Dict[str, int]:
    """
    Phase 0：基于默认预算 + 星期规则 + 用户提示关键词调整。
    Phase 2 将替换为 AI 生成。
    """
    base = generate_default_budget(repo)
    weekday = target.weekday()
    out = dict(base)
    # 周末消费上浮
    if weekday >= 5:
        for c in ("餐饮", "娱乐", "购物"):
            out[c] = int(out.get(c, 0) * 1.2)
    hint = (user_hint or "").lower()
    hint_map = {
        "肯德基": ("餐饮", 6000),
        "kfc": ("餐饮", 6000),
        "奶茶": ("零食", 1800),
        "椅子": ("购物", 35000),
        "办公椅": ("购物", 35000),
        "淘宝": ("购物", 20000),
    }
    for key, (cat, add_fen) in hint_map.items():
        if key in hint or key in user_hint:
            out[cat] = max(out.get(cat, 0), add_fen)
    return out


class BudgetAnalysisService:
    def __init__(self, repo: Optional[BudgetRepository] = None) -> None:
        self.repo = repo or BudgetRepository()

    def dashboard(self, date_str: str) -> Dict[str, Any]:
        budget_map = self.repo.budget_map_for_date(date_str)
        spent_map = self.repo.sum_expense_by_category(date_str)
        categories: List[Dict[str, Any]] = []
        total_budget = 0
        total_spent = 0
        for cat in CATEGORIES:
            b = int(budget_map.get(cat, {}).get("amount", 0) or 0)
            s = int(spent_map.get(cat, 0) or 0)
            total_budget += b
            total_spent += s
            rate = (s / b * 100) if b > 0 else 0.0
            categories.append(
                {
                    "category": cat,
                    "budget": b,
                    "spent": s,
                    "rate": round(rate, 1),
                    "over": s > b and b > 0,
                }
            )
        remaining = total_budget - total_spent
        execution_rate = (total_spent / total_budget * 100) if total_budget > 0 else 0.0
        status = self.repo.budget_status_for_date(date_str)
        analysis_row = self.repo.get_analysis(date_str, ANALYSIS_DAILY)
        if analysis_row:
            analysis_text = analysis_row.get("content", "")
        else:
            analysis_text = build_daily_analysis(
                date_str, budget_map, spent_map, total_budget, total_spent
            )
            self.repo.save_analysis(date_str, ANALYSIS_DAILY, analysis_text)
        transactions = self.repo.list_transactions(date_str=date_str, limit=50)
        config = self.repo.get_config()
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
        marks = self.repo.calendar_marks(d.year, d.month)
        return {
            "date": date_str,
            "total_budget": total_budget,
            "total_spent": total_spent,
            "remaining": remaining,
            "execution_rate": round(execution_rate, 1),
            "budget_status": status,
            "categories": categories,
            "transactions": transactions,
            "analysis": analysis_text,
            "sync_status": {
                "last_sync_time": config.get("last_sync_time", ""),
                "last_sync_status": config.get("last_sync_status", ""),
                "configured": bool(config.get("alipay_email") and config.get("alipay_auth_code")),
            },
            "calendar_marks": marks,
        }

    def refresh_analysis_after_sync(self, date_str: str) -> str:
        budget_map = self.repo.budget_map_for_date(date_str)
        spent_map = self.repo.sum_expense_by_category(date_str)
        total_budget = sum(int(budget_map.get(c, {}).get("amount", 0) or 0) for c in CATEGORIES)
        total_spent = sum(int(spent_map.get(c, 0) or 0) for c in CATEGORIES)
        text = build_daily_analysis(date_str, budget_map, spent_map, total_budget, total_spent)
        self.repo.save_analysis(date_str, ANALYSIS_DAILY, text)
        return text

    def ensure_today_budget(self, today_str: str) -> None:
        """若当日无预算，从默认模板生成 WAIT_CONFIRM 状态预算。"""
        daily = self.repo.list_budgets(today_str)
        if daily:
            return
        target = datetime.strptime(today_str, "%Y-%m-%d").date()
        amounts = generate_daily_budget(self.repo, target)
        for cat, amt in amounts.items():
            self.repo.upsert_budget(
                today_str,
                cat,
                amt,
                source="AI",
                status="WAIT_CONFIRM",
                remark="系统自动生成",
            )

    def auto_confirm_if_needed(self, today_str: str) -> int:
        config = self.repo.get_config()
        hour = int(config.get("auto_confirm_hour", 20) or 20)
        if datetime.now().hour < hour:
            return 0
        status = self.repo.budget_status_for_date(today_str)
        if status != "WAIT_CONFIRM":
            return 0
        return self.repo.confirm_budgets_for_date(today_str)
