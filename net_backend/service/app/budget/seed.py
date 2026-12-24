"""首次启动时写入示例默认预算（仅当库中无默认预算时）。"""

from __future__ import annotations

from app.budget.constants import CATEGORIES
from app.budget.repository import BudgetRepository

_DEFAULT_FEN = {
    "餐饮": 8000,
    "交通": 1000,
    "购物": 0,
    "娱乐": 0,
    "零食": 1500,
}


def seed_default_budgets_if_empty() -> None:
    repo = BudgetRepository()
    if repo.list_budgets(None):
        return
    for cat in CATEGORIES:
        repo.upsert_budget(None, cat, _DEFAULT_FEN.get(cat, 0), source="USER", status="CONFIRMED")
