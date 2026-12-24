import json
import os
from typing import Any, Dict, List


def _read_json(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            obj = json.load(f)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def _normalize(data: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(data or {})
    out.setdefault("version", 1)
    out.setdefault("tasks", [])
    if not isinstance(out.get("tasks"), list):
        out["tasks"] = []
    return out


def main() -> None:
    from _paths import repo_root
    project_root = repo_root()
    backend_path = os.path.join(project_root, "local", "data", "task_mgmt", "tasks.json")
    src_candidates: List[str] = [
        os.path.join(project_root, "data", "tasks.json"),
        os.path.join(project_root, "..", "data", "tasks.json"),
        os.path.join(project_root, "..", "local", "data", "tasks.json"),
        os.path.join(project_root, "local", "data", "task_mgmt", "tasks.json"),
    ]
    src = None
    src_data: Dict[str, Any] = {}
    for p in src_candidates:
        d = _normalize(_read_json(p))
        if len(d.get("tasks", [])) > 0:
            src = p
            src_data = d
            break
    if src is None:
        print("[migrate_tasks] ??????????????????)
        print("[migrate_tasks] ????????data/tasks.json ?????)
        return
    os.makedirs(os.path.dirname(backend_path), exist_ok=True)
    with open(backend_path, "w", encoding="utf-8") as f:
        json.dump(src_data, f, ensure_ascii=False, indent=2)
    print(f"[migrate_tasks] ????{len(src_data.get('tasks', []))} ?????)
    print(f"[migrate_tasks] ???{src}")
    print(f"[migrate_tasks] ???{backend_path}")


if __name__ == "__main__":
    main()
