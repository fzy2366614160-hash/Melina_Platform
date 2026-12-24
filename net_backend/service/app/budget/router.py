"""预算管理 FastAPI 路由。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query

from app.budget.schemas import (
    BudgetConfirmPayload,
    BudgetGeneratePayload,
    BudgetItemCreate,
    BudgetItemUpdate,
    ConfigPayload,
    TransactionCreate,
    TransactionUpdate,
)
from app.budget.service import BudgetService

router = APIRouter(prefix="/api/budget-manager", tags=["budget-manager"])
_service = BudgetService()


@router.get("/dashboard")
def get_dashboard(date: Optional[str] = Query(default=None)) -> Dict[str, Any]:
    return _service.dashboard(date)


@router.get("/config")
def get_config() -> Dict[str, Any]:
    return _service.get_config()


@router.put("/config")
def put_config(payload: ConfigPayload) -> Dict[str, Any]:
    return _service.save_config(payload.model_dump())


@router.post("/sync")
def sync_alipay() -> Dict[str, Any]:
    return _service.sync_alipay()


@router.get("/transactions")
def list_transactions(
    date: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
) -> Dict[str, Any]:
    items = _service.list_transactions(date_str=date, limit=limit)
    return {"items": items}


@router.post("/transactions")
def create_transaction(payload: TransactionCreate) -> Dict[str, Any]:
    return _service.create_transaction(payload.model_dump())


@router.put("/transactions/{tx_id}")
def update_transaction(tx_id: int, payload: TransactionUpdate) -> Dict[str, Any]:
    data = {k: v for k, v in payload.model_dump().items() if v is not None}
    tx = _service.update_transaction(tx_id, data)
    if not tx:
        raise HTTPException(status_code=404, detail="transaction not found")
    return tx


@router.delete("/transactions/{tx_id}")
def delete_transaction(tx_id: int) -> Dict[str, Any]:
    ok = _service.delete_transaction(tx_id)
    if not ok:
        raise HTTPException(status_code=404, detail="transaction not found")
    return {"ok": True}


@router.get("/budgets")
def list_budgets(date: Optional[str] = Query(default=None)) -> Dict[str, Any]:
    items = _service.list_budgets(date)
    return {"items": items, "date": date}


@router.post("/budgets")
def create_budget(payload: BudgetItemCreate) -> Dict[str, Any]:
    return _service.upsert_budget_item(payload.model_dump())


@router.put("/budgets/{budget_id}")
def update_budget(budget_id: int, payload: BudgetItemUpdate) -> Dict[str, Any]:
    data = {k: v for k, v in payload.model_dump().items() if v is not None}
    row = _service.update_budget_item(budget_id, data)
    if not row:
        raise HTTPException(status_code=404, detail="budget not found")
    return row


@router.post("/budgets/confirm")
def confirm_budget(payload: BudgetConfirmPayload) -> Dict[str, Any]:
    count = _service.confirm_budget(payload.date)
    return {"ok": True, "confirmed_count": count}


@router.post("/budgets/generate")
def generate_budget(payload: BudgetGeneratePayload) -> Dict[str, Any]:
    items = _service.generate_daily_budget(payload.date, payload.user_hint)
    return {"items": items}


@router.get("/calendar-marks")
def calendar_marks(
    year: int = Query(..., ge=2000, le=2100),
    month: int = Query(..., ge=1, le=12),
) -> Dict[str, Any]:
    marks = _service.calendar_marks(year, month)
    return {"marks": marks}
