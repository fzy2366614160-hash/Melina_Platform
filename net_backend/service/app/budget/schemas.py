"""预算管理 API 数据模型。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ConfigPayload(BaseModel):
    alipay_email: str = ""
    alipay_auth_code: str = ""
    sync_interval_minutes: int = Field(default=60, ge=5, le=1440)
    budget_habit_text: str = ""
    budget_profile: str = ""
    auto_confirm_hour: int = Field(default=20, ge=0, le=23)


class TransactionCreate(BaseModel):
    trade_time: str
    type: str
    amount: int = Field(ge=0)
    category: str = ""
    merchant: str = ""
    remark: str = ""
    trade_no: str = ""
    platform: str = ""
    source: str = "MANUAL"
    manual_category: str = ""


class TransactionUpdate(BaseModel):
    trade_time: Optional[str] = None
    type: Optional[str] = None
    amount: Optional[int] = Field(default=None, ge=0)
    category: Optional[str] = None
    merchant: Optional[str] = None
    remark: Optional[str] = None
    manual_category: Optional[str] = None


class BudgetItemCreate(BaseModel):
    date: Optional[str] = None
    category: str
    amount: int = Field(ge=0)
    source: str = "USER"
    status: str = "CONFIRMED"
    remark: str = ""


class BudgetItemUpdate(BaseModel):
    amount: Optional[int] = Field(default=None, ge=0)
    status: Optional[str] = None
    remark: Optional[str] = None


class BudgetConfirmPayload(BaseModel):
    date: str


class BudgetGeneratePayload(BaseModel):
    date: str
    user_hint: str = ""


class SyncResult(BaseModel):
    ok: bool
    synced_count: int = 0
    skipped_count: int = 0
    message: str = ""
    last_sync_time: str = ""


class CategoryProgress(BaseModel):
    category: str
    budget: int
    spent: int
    rate: float
    over: bool


class DashboardResponse(BaseModel):
    date: str
    total_budget: int
    total_spent: int
    remaining: int
    execution_rate: float
    budget_status: str
    categories: List[CategoryProgress]
    transactions: List[Dict[str, Any]]
    analysis: str
    sync_status: Dict[str, Any]
    calendar_marks: Dict[str, List[str]]
