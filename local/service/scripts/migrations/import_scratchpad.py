import json
import os
from typing import Any, Dict


def _read_dict(path: str, default: Dict[str, Any]) -> Dict[str, Any]:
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
    src = os.path.join(project_root, "data", "scratchpad.json")
    dst = os.path.join(project_root, "local", "data", "scratchpad", "scratchpad.json")
    default_data = {
        "version": 1,
        "tabs": [{"id": "scratch_default", "title": "????, "content": "", "task_id": "", "notebook_file_id": ""}],
        "active_tab": "scratch_default",
    }
    payload = _read_dict(src, default_data)
    payload.setdefault("version", 1)
    payload.setdefault("tabs", default_data["tabs"])
    payload.setdefault("active_tab", "scratch_default")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"[migrate_scratchpad] tabs={len(payload.get('tabs', []))}")


if __name__ == "__main__":
    main()
