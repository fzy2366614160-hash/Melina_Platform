"""预算管理后端 API 客户端。"""



from __future__ import annotations



from typing import Any, Dict, List, Optional



from app.common.http_client import BackendHttpClient





class BudgetApiClient(BackendHttpClient):

    def __init__(self, base_url: Optional[str] = None, timeout: float = 15.0) -> None:

        super().__init__(base_url=base_url, timeout_sec=timeout)



    def dashboard(self, date_str: Optional[str] = None) -> Dict[str, Any]:

        q = f"?date={date_str}" if date_str else ""

        return self.request_json("GET", f"/api/budget-manager/dashboard{q}")



    def get_config(self) -> Dict[str, Any]:

        return self.request_json("GET", "/api/budget-manager/config")



    def save_config(self, data: Dict[str, Any]) -> Dict[str, Any]:

        return self.request_json("PUT", "/api/budget-manager/config", data)



    def sync_alipay(self) -> Dict[str, Any]:

        return self.request_json("POST", "/api/budget-manager/sync")



    def list_transactions(self, date_str: Optional[str] = None) -> List[Dict[str, Any]]:

        q = f"?date={date_str}" if date_str else ""

        data = self.request_json("GET", f"/api/budget-manager/transactions{q}")

        items = data.get("items")

        return list(items) if isinstance(items, list) else []



    def create_transaction(self, payload: Dict[str, Any]) -> Dict[str, Any]:

        return self.request_json("POST", "/api/budget-manager/transactions", payload)



    def delete_transaction(self, tx_id: int) -> Dict[str, Any]:

        return self.request_json("DELETE", f"/api/budget-manager/transactions/{tx_id}")



    def list_budgets(self, date_str: Optional[str] = None) -> List[Dict[str, Any]]:

        q = "" if date_str is None else f"?date={date_str}"

        data = self.request_json("GET", f"/api/budget-manager/budgets{q}")

        items = data.get("items")

        return list(items) if isinstance(items, list) else []



    def upsert_budget(self, payload: Dict[str, Any]) -> Dict[str, Any]:

        return self.request_json("POST", "/api/budget-manager/budgets", payload)



    def confirm_budget(self, date_str: str) -> Dict[str, Any]:

        return self.request_json("POST", "/api/budget-manager/budgets/confirm", {"date": date_str})



    def generate_budget(self, date_str: str, user_hint: str = "") -> List[Dict[str, Any]]:

        data = self.request_json(

            "POST",

            "/api/budget-manager/budgets/generate",

            {"date": date_str, "user_hint": user_hint},

        )

        items = data.get("items")

        return list(items) if isinstance(items, list) else []



    def calendar_marks(self, year: int, month: int) -> Dict[str, List[str]]:

        data = self.request_json("GET", f"/api/budget-manager/calendar-marks?year={year}&month={month}")

        marks = data.get("marks")

        return marks if isinstance(marks, dict) else {}

