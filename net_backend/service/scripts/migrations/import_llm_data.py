import json
import os
from typing import Any, Dict, List


def _read_dict(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            obj = json.load(f)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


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

    import sys

    project_root = repo_root()
    sys.path.insert(0, os.path.join(project_root, "shared", "service"))
    from app.repositories.agent_repo import AgentRepository

    data_dir = os.path.join(project_root, "data")
    repo = AgentRepository()
    payload = {
        "version": 1,
        "config": _read_dict(os.path.join(data_dir, "config.json")),
        "conversations": _read_list(os.path.join(data_dir, "conversations.json")),
        "stats": _read_dict(os.path.join(data_dir, "token_stats.json")),
        "logs": _read_list(os.path.join(data_dir, "agent_logs.json")),
        "models": _read_list(os.path.join(data_dir, "models.json")),
        "roles": _read_list(os.path.join(data_dir, "roles.json")),
    }
    repo.save(payload)
    print("[migrate_llm] migrated LLM bundle to backend/data/agent/")
    print(
        f"[migrate_llm] conv={len(payload['conversations'])}, logs={len(payload['logs'])}, "
        f"models={len(payload['models'])}, roles={len(payload['roles'])}"
    )


if __name__ == "__main__":
    main()
