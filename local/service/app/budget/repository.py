"""预算 SQLite 数据访问。"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.budget.constants import BUDGET_STATUS_CONFIRMED, BUDGET_STATUS_WAIT, CATEGORIES
from app.budget.db import get_conn


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _row_to_dict(row) -> Dict[str, Any]:
    return dict(row) if row is not None else {}


class BudgetRepository:
    def get_config(self) -> Dict[str, Any]:
        defaults = {
            "alipay_email": "",
            "alipay_auth_code": "",
            "sync_interval_minutes": 60,
            "budget_habit_text": "",
            "budget_profile": "",
            "auto_confirm_hour": 20,
            "last_sync_time": "",
            "last_sync_status": "",
        }
        with get_conn() as conn:
            rows = conn.execute("SELECT key, value FROM system_config").fetchall()
        out = dict(defaults)
        for row in rows:
            key = row["key"]
            raw = row["value"] or ""
            if key in ("sync_interval_minutes", "auto_confirm_hour"):
                try:
                    out[key] = int(raw)
                except ValueError:
                    pass
            else:
                out[key] = raw
        return out

    def save_config(self, data: Dict[str, Any]) -> Dict[str, Any]:
        allowed = {
            "alipay_email",
            "alipay_auth_code",
            "sync_interval_minutes",
            "budget_habit_text",
            "budget_profile",
            "auto_confirm_hour",
            "last_sync_time",
            "last_sync_status",
        }
        now = _now()
        with get_conn() as conn:
            for key in allowed:
                if key not in data:
                    continue
                val = data[key]
                if isinstance(val, (dict, list)):
                    val = json.dumps(val, ensure_ascii=False)
                else:
                    val = str(val)
                conn.execute(
                    "INSERT INTO system_config(key, value) VALUES(?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, val),
                )
        return self.get_config()

    def list_transactions(
        self,
        date_str: Optional[str] = None,
        limit: int = 200,
        include_deleted: bool = False,
    ) -> List[Dict[str, Any]]:
        sql = 'SELECT * FROM "transaction"'
        clauses: List[str] = []
        params: List[Any] = []
        if not include_deleted:
            clauses.append("deleted = 0")
        if date_str:
            clauses.append("trade_time LIKE ?")
            params.append(f"{date_str}%")
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY trade_time DESC LIMIT ?"
        params.append(max(1, min(limit, 1000)))
        with get_conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_row_to_dict(r) for r in rows]

    def get_transaction(self, tx_id: int) -> Optional[Dict[str, Any]]:
        with get_conn() as conn:
            row = conn.execute('SELECT * FROM "transaction" WHERE id = ?', (tx_id,)).fetchone()
        return _row_to_dict(row) if row else None

    def create_transaction(self, data: Dict[str, Any]) -> Dict[str, Any]:
        now = _now()
        with get_conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO "transaction" (
                    trade_time, type, amount, category, merchant, remark,
                    trade_no, platform, source, create_time, update_time,
                    deleted, ai_category, manual_category
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    data["trade_time"],
                    data["type"],
                    int(data["amount"]),
                    data.get("category", ""),
                    data.get("merchant", ""),
                    data.get("remark", ""),
                    data.get("trade_no", "") or None,
                    data.get("platform", ""),
                    data.get("source", "MANUAL"),
                    now,
                    now,
                    data.get("ai_category", ""),
                    data.get("manual_category", ""),
                ),
            )
            tx_id = cur.lastrowid
            row = conn.execute('SELECT * FROM "transaction" WHERE id = ?', (tx_id,)).fetchone()
        return _row_to_dict(row)

    def update_transaction(self, tx_id: int, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        fields = []
        params: List[Any] = []
        for key in ("trade_time", "type", "amount", "category", "merchant", "remark", "manual_category"):
            if key in data and data[key] is not None:
                fields.append(f"{key} = ?")
                params.append(data[key])
        if not fields:
            return self.get_transaction(tx_id)
        fields.append("update_time = ?")
        params.append(_now())
        params.append(tx_id)
        with get_conn() as conn:
            conn.execute(
                f'UPDATE "transaction" SET {", ".join(fields)} WHERE id = ? AND deleted = 0',
                params,
            )
        return self.get_transaction(tx_id)

    def soft_delete_transaction(self, tx_id: int) -> bool:
        with get_conn() as conn:
            cur = conn.execute(
                'UPDATE "transaction" SET deleted = 1, update_time = ? WHERE id = ? AND deleted = 0',
                (_now(), tx_id),
            )
        return cur.rowcount > 0

    def transaction_exists_by_trade_no(self, trade_no: str) -> bool:
        if not trade_no:
            return False
        with get_conn() as conn:
            row = conn.execute(
                'SELECT 1 FROM "transaction" WHERE trade_no = ? AND deleted = 0 LIMIT 1',
                (trade_no,),
            ).fetchone()
        return row is not None

    def sum_expense_by_category(self, date_str: str) -> Dict[str, int]:
        with get_conn() as conn:
            rows = conn.execute(
                """
                SELECT category, SUM(amount) AS total
                FROM "transaction"
                WHERE deleted = 0 AND type = 'expense' AND trade_time LIKE ?
                GROUP BY category
                """,
                (f"{date_str}%",),
            ).fetchall()
        out = {c: 0 for c in CATEGORIES}
        for row in rows:
            cat = row["category"] or ""
            if cat in out:
                out[cat] = int(row["total"] or 0)
            else:
                out[cat] = int(row["total"] or 0)
        return out

    def list_budgets(self, date_str: Optional[str] = None) -> List[Dict[str, Any]]:
        with get_conn() as conn:
            if date_str is None:
                rows = conn.execute(
                    "SELECT * FROM budget WHERE date IS NULL ORDER BY category"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM budget WHERE date = ? ORDER BY category",
                    (date_str,),
                ).fetchall()
        return [_row_to_dict(r) for r in rows]

    def upsert_budget(
        self,
        date_str: Optional[str],
        category: str,
        amount: int,
        source: str = "USER",
        status: str = BUDGET_STATUS_CONFIRMED,
        remark: str = "",
    ) -> Dict[str, Any]:
        now = _now()
        with get_conn() as conn:
            if date_str is None:
                existing = conn.execute(
                    "SELECT id FROM budget WHERE date IS NULL AND category = ?",
                    (category,),
                ).fetchone()
            else:
                existing = conn.execute(
                    "SELECT id FROM budget WHERE date = ? AND category = ?",
                    (date_str, category),
                ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE budget SET amount = ?, source = ?, status = ?, remark = ? WHERE id = ?",
                    (amount, source, status, remark, existing["id"]),
                )
                row = conn.execute("SELECT * FROM budget WHERE id = ?", (existing["id"],)).fetchone()
            else:
                cur = conn.execute(
                    """
                    INSERT INTO budget (date, category, amount, source, status, remark, create_time)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (date_str, category, amount, source, status, remark, now),
                )
                row = conn.execute("SELECT * FROM budget WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_dict(row)

    def update_budget(self, budget_id: int, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        fields = []
        params: List[Any] = []
        for key in ("amount", "status", "remark"):
            if key in data and data[key] is not None:
                fields.append(f"{key} = ?")
                params.append(data[key])
        if not fields:
            return self.get_budget(budget_id)
        params.append(budget_id)
        with get_conn() as conn:
            conn.execute(f"UPDATE budget SET {', '.join(fields)} WHERE id = ?", params)
            row = conn.execute("SELECT * FROM budget WHERE id = ?", (budget_id,)).fetchone()
        return _row_to_dict(row) if row else None

    def get_budget(self, budget_id: int) -> Optional[Dict[str, Any]]:
        with get_conn() as conn:
            row = conn.execute("SELECT * FROM budget WHERE id = ?", (budget_id,)).fetchone()
        return _row_to_dict(row) if row else None

    def confirm_budgets_for_date(self, date_str: str) -> int:
        with get_conn() as conn:
            cur = conn.execute(
                "UPDATE budget SET status = ? WHERE date = ? AND status = ?",
                (BUDGET_STATUS_CONFIRMED, date_str, BUDGET_STATUS_WAIT),
            )
        return cur.rowcount

    def budget_map_for_date(self, date_str: str) -> Dict[str, Dict[str, Any]]:
        """优先当日预算，无则回退默认预算。"""
        daily = self.list_budgets(date_str)
        if daily:
            return {b["category"]: b for b in daily}
        default = self.list_budgets(None)
        return {b["category"]: b for b in default}

    def budget_status_for_date(self, date_str: str) -> str:
        daily = self.list_budgets(date_str)
        if not daily:
            return "NONE"
        if any(b.get("status") == BUDGET_STATUS_WAIT for b in daily):
            return BUDGET_STATUS_WAIT
        return BUDGET_STATUS_CONFIRMED

    def get_analysis(self, date_str: str, period: str) -> Optional[Dict[str, Any]]:
        with get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM budget_analysis WHERE date = ? AND period = ?",
                (date_str, period),
            ).fetchone()
        return _row_to_dict(row) if row else None

    def save_analysis(self, date_str: str, period: str, content: str) -> Dict[str, Any]:
        now = _now()
        with get_conn() as conn:
            existing = conn.execute(
                "SELECT id FROM budget_analysis WHERE date = ? AND period = ?",
                (date_str, period),
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE budget_analysis SET content = ?, create_time = ? WHERE id = ?",
                    (content, now, existing["id"]),
                )
                row = conn.execute(
                    "SELECT * FROM budget_analysis WHERE id = ?", (existing["id"],)
                ).fetchone()
            else:
                cur = conn.execute(
                    "INSERT INTO budget_analysis (date, period, content, create_time) VALUES (?, ?, ?, ?)",
                    (date_str, period, content, now),
                )
                row = conn.execute("SELECT * FROM budget_analysis WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_dict(row)

    def calendar_marks(self, year: int, month: int) -> Dict[str, List[str]]:
        prefix = f"{year:04d}-{month:02d}"
        marks: Dict[str, List[str]] = {}
        with get_conn() as conn:
            budget_rows = conn.execute(
                "SELECT DISTINCT date FROM budget WHERE date LIKE ?",
                (f"{prefix}%",),
            ).fetchall()
            tx_rows = conn.execute(
                'SELECT DISTINCT substr(trade_time, 1, 10) AS d FROM "transaction" '
                "WHERE deleted = 0 AND trade_time LIKE ?",
                (f"{prefix}%",),
            ).fetchall()
            wait_rows = conn.execute(
                "SELECT DISTINCT date FROM budget WHERE date LIKE ? AND status = ?",
                (f"{prefix}%", BUDGET_STATUS_WAIT),
            ).fetchall()
        for row in budget_rows:
            d = row["date"]
            if d:
                marks.setdefault(d, []).append("budget")
        for row in tx_rows:
            d = row["d"]
            if d:
                marks.setdefault(d, []).append("transaction")
        for row in wait_rows:
            d = row["date"]
            if d:
                marks.setdefault(d, []).append("wait_confirm")
        return marks

    def merchant_category_history(self) -> Dict[str, str]:
        """用户手动分类优先于 AI 分类。"""
        with get_conn() as conn:
            rows = conn.execute(
                """
                SELECT merchant, manual_category, ai_category, category
                FROM "transaction"
                WHERE deleted = 0 AND merchant != ''
                ORDER BY trade_time DESC
                LIMIT 500
                """
            ).fetchall()
        hist: Dict[str, str] = {}
        for row in rows:
            m = row["merchant"]
            if m in hist:
                continue
            cat = row["manual_category"] or row["category"] or row["ai_category"]
            if cat:
                hist[m] = cat
        return hist
