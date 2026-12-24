import json
import os
from typing import Any, Dict


def _read_json(path: str, default: Dict[str, Any]) -> Dict[str, Any]:
    if not os.path.exists(path):
        return dict(default)
    try:
        with open(path, "r", encoding="utf-8") as f:
            obj = json.load(f)
        return obj if isinstance(obj, dict) else dict(default)
    except Exception:
        return dict(default)


def main() -> None:
    from _paths import repo_root
    project_root = repo_root()
    src = os.path.join(project_root, "data", "budget_data.json")
    dst = os.path.join(project_root, "local", "data", "stock", "budget.json")
    default_data = {"version": 1, "daily": {}, "entries": [], "reports": [], "incomes": [], "recurring_costs": []}
    payload = _read_json(src, default_data)
    payload.setdefault("version", 1)
    payload.setdefault("daily", {})
    payload.setdefault("entries", [])
    payload.setdefault("reports", [])
    payload.setdefault("incomes", [])
    payload.setdefault("recurring_costs", [])
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"[migrate_budget] 来源：{src}")
    print(f"[migrate_budget] 目标：{dst}")
    print(f"[migrate_budget] entries={len(payload.get('entries', []))}, reports={len(payload.get('reports', []))}")


if __name__ == "__main__":
    main()
