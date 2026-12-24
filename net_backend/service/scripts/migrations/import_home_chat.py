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


def _write(path: str, data: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def main() -> None:
    from _paths import repo_root
    project_root = repo_root()
    data_dir = os.path.join(project_root, "data")
    backend_data_dir = os.path.join(project_root, "local", "data")

    home_chat = _read_dict(os.path.join(data_dir, "home_chat.json"), {"messages": [], "last_10_turn_memory": []})
    home_chat.setdefault("messages", [])
    home_chat.setdefault("last_10_turn_memory", [])
    _write(os.path.join(backend_data_dir, "agent", "home", "chat.json"), home_chat)

    home_chat_config = _read_dict(
        os.path.join(data_dir, "home_chat_config.json"),
        {"model_name": "qwen-plus", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "api_key": "", "temperature": 0.7},
    )
    home_chat_config.setdefault("model_name", "qwen-plus")
    home_chat_config.setdefault("base_url", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    home_chat_config.setdefault("api_key", "")
    home_chat_config.setdefault("temperature", 0.7)
    _write(os.path.join(backend_data_dir, "agent", "home", "config.json"), home_chat_config)

    print("[migrate_home_chat] ??? home ??? agent/home/")


if __name__ == "__main__":
    main()
