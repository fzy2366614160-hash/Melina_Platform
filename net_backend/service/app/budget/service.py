"""预算管理业务编排。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional

from app.budget.alipay_sync import sync_alipay_from_imap
from app.budget.analysis import BudgetAnalysisService, generate_daily_budget
from app.budget.constants import BUDGET_STATUS_WAIT, SOURCE_AUTO
from app.budget.repository import BudgetRepository


class BudgetService:
    def __init__(self) -> None:
        self.repo = BudgetRepository()
        self.analysis = BudgetAnalysisService(self.repo)

    def get_config(self) -> Dict[str, Any]:
        return self.repo.get_config()

    def save_config(self, data: Dict[str, Any]) -> Dict[str, Any]:
        return self.repo.save_config(data)

    def dashboard(self, date_str: Optional[str] = None) -> Dict[str, Any]:
        today_str = date_str or date.today().isoformat()
        self.analysis.ensure_today_budget(today_str)
        self.analysis.auto_confirm_if_needed(today_str)
        return self.analysis.dashboard(today_str)

    def sync_alipay(self) -> Dict[str, Any]:
        config = self.repo.get_config()
        history = self.repo.merchant_category_history()
        items, message = sync_alipay_from_imap(
            str(config.get("alipay_email", "")),
            str(config.get("alipay_auth_code", "")),
            history,
        )
        synced = 0
        skipped = 0
        affected_dates: set[str] = set()
        for item in items:
            trade_no = item.get("trade_no", "")
            if trade_no and self.repo.transaction_exists_by_trade_no(trade_no):
                skipped += 1
                continue
            tx = self.repo.create_transaction(item)
            synced += 1
            tt = str(tx.get("trade_time", ""))
            if len(tt) >= 10:
                affected_dates.add(tt[:10])
        now = datetime.now().isoformat(timespec="seconds")
        status_msg = message
        if synced:
            status_msg = f"同步成功，新增 {synced} 条，跳过 {skipped} 条"
        self.repo.save_config(
            {
                "last_sync_time": now,
                "last_sync_status": status_msg,
            }
        )
        for d in affected_dates:
            self.analysis.refresh_analysis_after_sync(d)
        return {
            "ok": True,
            "synced_count": synced,
            "skipped_count": skipped,
            "message": status_msg,
            "last_sync_time": now,
        }

    def list_transactions(
        self, date_str: Optional[str] = None, limit: int = 200
    ) -> List[Dict[str, Any]]:
        return self.repo.list_transactions(date_str=date_str, limit=limit)

    def create_transaction(self, data: Dict[str, Any]) -> Dict[str, Any]:
        tx = self.repo.create_transaction(data)
        tt = str(tx.get("trade_time", ""))
        if len(tt) >= 10:
            self.analysis.refresh_analysis_after_sync(tt[:10])
        return tx

    def update_transaction(self, tx_id: int, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        tx = self.repo.update_transaction(tx_id, data)
        if tx:
            tt = str(tx.get("trade_time", ""))
            if len(tt) >= 10:
                self.analysis.refresh_analysis_after_sync(tt[:10])
        return tx

    def delete_transaction(self, tx_id: int) -> bool:
        tx = self.repo.get_transaction(tx_id)
        ok = self.repo.soft_delete_transaction(tx_id)
        if ok and tx:
            tt = str(tx.get("trade_time", ""))
            if len(tt) >= 10:
                self.analysis.refresh_analysis_after_sync(tt[:10])
        return ok

    def list_budgets(self, date_str: Optional[str] = None) -> List[Dict[str, Any]]:
        return self.repo.list_budgets(date_str)

    def upsert_budget_item(self, data: Dict[str, Any]) -> Dict[str, Any]:
        return self.repo.upsert_budget(
            data.get("date"),
            data["category"],
            int(data["amount"]),
            data.get("source", "USER"),
            data.get("status", "CONFIRMED"),
            data.get("remark", ""),
        )

    def update_budget_item(self, budget_id: int, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        return self.repo.update_budget(budget_id, data)

    def confirm_budget(self, date_str: str) -> int:
        return self.repo.confirm_budgets_for_date(date_str)

    def generate_daily_budget(self, date_str: str, user_hint: str = "") -> List[Dict[str, Any]]:
        target = datetime.strptime(date_str, "%Y-%m-%d").date()
        amounts = generate_daily_budget(self.repo, target, user_hint)
        out: List[Dict[str, Any]] = []
        for cat, amt in amounts.items():
            row = self.repo.upsert_budget(
                date_str,
                cat,
                amt,
                source="AI",
                status=BUDGET_STATUS_WAIT,
                remark=user_hint or "AI 生成",
            )
            out.append(row)
        return out

    def calendar_marks(self, year: int, month: int) -> Dict[str, List[str]]:
        return self.repo.calendar_marks(year, month)
