import json
import os
from typing import Any, Dict, List


def _read_list(path: str) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            obj = json.load(f)
        if not isinstance(obj, list):
            return []
        return [x for x in obj if isinstance(x, dict)]
    except Exception:
        return []


def main() -> None:
    from _paths import repo_root
    project_root = repo_root()
    src = os.path.join(project_root, "data", "memo_tags.json")
    dst = os.path.join(project_root, "local", "data", "memo", "tags.json")
    payload: Dict[str, Any] = {"items": _read_list(src)}
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"[migrate_memo_tags] items={len(payload['items'])}")


if __name__ == "__main__":
    main()
