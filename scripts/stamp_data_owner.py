# -*- coding: utf-8 -*-
"""给现有业务 JSON 打上主人标记。不删除内容，也不改已经标过的文件。"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared"))

from data_owner import FIELD, LEGACY_OWNER_ID, LEGACY_OWNER_LABEL, ensure_owner  # noqa: E402

DATA = ROOT / "local" / "data"
CONTENT_DIRS = (
    "notebook",
    "english_learning",
    "scratchpad",
    "task_mgmt",
    "stock",
    "knowledge",
    "memo",
    "news",
    "agent",
    "code_camp",
    "ppt_studio",
    "resume",
    "_meta",
    "users",
)
SKIP_DIRS = {"media", "_media", "models", "web_agent", "smart_crawler", "__pycache__", "sessions"}
SKIP_FILES = {"logs.json", "crawler_cache.json", "desktop_crash.log", "paste_debug.log"}


def _stamp_file(path: Path) -> str:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return "skip"
    if not isinstance(data, dict):
        return "index-only"
    if str(data.get(FIELD) or "").strip():
        return "kept"
    ensure_owner(data, LEGACY_OWNER_ID)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return "stamped"


def main() -> None:
    if not DATA.is_dir():
        raise SystemExit(f"没有数据目录: {DATA}")
    files = {}
    stamped = 0
    for folder_name in CONTENT_DIRS:
        folder = DATA / folder_name
        if not folder.is_dir():
            continue
        for path in folder.rglob("*.json"):
            if any(part in SKIP_DIRS for part in path.relative_to(DATA).parts):
                continue
            if path.name in SKIP_FILES:
                continue
            state = _stamp_file(path)
            rel = path.relative_to(DATA).as_posix()
            files[rel] = LEGACY_OWNER_ID if state != "skip" else ""
            if state == "stamped":
                stamped += 1
    meta = DATA / "_meta"
    meta.mkdir(parents=True, exist_ok=True)
    owner = {
        "id": LEGACY_OWNER_ID,
        "label": LEGACY_OWNER_LABEL,
        "note": "当前 backend/data 里原有的业务数据都属于这个人。后来的账号另记用户名。",
    }
    (meta / "owner.json").write_text(json.dumps(owner, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    index = {
        "owner_id": LEGACY_OWNER_ID,
        "stamped_at": datetime.now().isoformat(timespec="seconds"),
        "files": {name: owner_id for name, owner_id in sorted(files.items()) if owner_id},
    }
    (meta / "data_owners.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"已标记 {stamped} 个文件，目录 {DATA}")


if __name__ == "__main__":
    main()
