"""预算管理核心常量。"""

from __future__ import annotations

CATEGORIES: tuple[str, ...] = ("餐饮", "交通", "购物", "零食", "娱乐")

TRADE_TYPE_INCOME = "income"
TRADE_TYPE_EXPENSE = "expense"

SOURCE_AUTO = "AUTO"
SOURCE_MANUAL = "MANUAL"

PLATFORM_ALIPAY = "ALIPAY"

BUDGET_SOURCE_USER = "USER"
BUDGET_SOURCE_AI = "AI"

BUDGET_STATUS_WAIT = "WAIT_CONFIRM"
BUDGET_STATUS_CONFIRMED = "CONFIRMED"

ANALYSIS_DAILY = "daily"
ANALYSIS_WEEKLY = "weekly"
ANALYSIS_MONTHLY = "monthly"

# 商户关键词 → 分类（Phase 0 规则分类，Phase 2 由 AI 接管）
MERCHANT_CATEGORY_RULES: tuple[tuple[str, str], ...] = (
    ("肯德基", "餐饮"),
    ("麦当劳", "餐饮"),
    ("瑞幸", "零食"),
    ("奶茶", "零食"),
    ("淘宝", "购物"),
    ("天猫", "购物"),
    ("京东", "购物"),
    ("美团", "餐饮"),
    ("滴滴", "交通"),
    ("地铁", "交通"),
    ("公交", "交通"),
    ("加油", "交通"),
    ("超市", "购物"),
    ("便利店", "零食"),
)
