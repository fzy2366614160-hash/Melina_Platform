import json
import os
from typing import Any, Dict, List


def _read_json(path: str, default: Any) -> Any:
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _normalize_knowledge(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, dict) and isinstance(raw.get("roots"), list):
        out = dict(raw)
        out.setdefault("version", 2)
        return out
    if isinstance(raw, list):
        children: List[Dict[str, Any]] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            children.append(
                {
                    "id": str(item.get("id", "") or ""),
                    "type": "card",
                    "title": str(item.get("topic", "????) or "????),
                    "content": str(item.get("content", "") or ""),
                    "children": [],
                }
            )
        return {"version": 2, "roots": [{"id": "root_default", "type": "node", "title": "????, "children": children}]}
    return {"version": 2, "roots": [{"id": "root_default", "type": "node", "title": "????, "children": []}]}


def main() -> None:
    from _paths import repo_root
    project_root = repo_root()
    src = os.path.join(project_root, "data", "knowledge_tags.json")
    dst = os.path.join(project_root, "local", "data", "knowledge", "tree.json")
    payload = _normalize_knowledge(_read_json(src, []))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"[migrate_knowledge] ???{src}")
    print(f"[migrate_knowledge] ???{dst}")
    print(f"[migrate_knowledge] ??????{len(payload.get('roots', []))}")


if __name__ == "__main__":
    main()
