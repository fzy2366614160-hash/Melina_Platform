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
    src = os.path.join(project_root, "data", "english_learning_workspace.json")
    dst = os.path.join(project_root, "local", "data", "english_learning", "workspace.json")
    default_data = {"version": 1, "words": []}
    payload = _read_dict(src, default_data)
    payload.setdefault("version", 1)
    payload.setdefault("words", [])
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"[migrate_english_learning] 来源：{src}")
    print(f"[migrate_english_learning] 目标：{dst}")
    print(f"[migrate_english_learning] words={len(payload.get('words', []))}")


if __name__ == "__main__":
    main()
