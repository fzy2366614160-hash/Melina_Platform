"""向知识库 FastAPI 文件夹写入入门文档（一次性脚本）。"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from html import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "local", "frontend"))

from app.apps.notebook import model as nbm  # noqa: E402

WORKSPACE_PATH = os.path.join(ROOT, "local", "data", "notebook", "workspace.json")
FASTAPI_FOLDER_ID = "nbd_20260626_101216_443824"
SEED_DIR = os.path.join(ROOT, "local", "data", "notebook", "fastapi_seed")

FILES = [
    ("01-why-fastapi.md", "01 为什么选 FastAPI"),
    ("02-hello-api.md", "02 第一个 API"),
    ("03-pydantic-and-params.md", "03 请求参数"),
    ("04-sqlite-and-models.md", "04 SQLite 存数据"),
    ("05-jwt-login-demo.md", "05 JWT 登录"),
]


def main() -> None:
    with open(WORKSPACE_PATH, "r", encoding="utf-8") as f:
        ws = json.load(f)
    roots = ws.get("roots") or []
    folder = nbm.find_node(roots, FASTAPI_FOLDER_ID)
    if not folder:
        raise SystemExit(f"FastAPI folder not found: {FASTAPI_FOLDER_ID}")
    children = folder.setdefault("children", [])
    existing = {str(c.get("title", "")): c for c in children if isinstance(c, dict)}
    added = 0
    for fname, title in FILES:
        path = os.path.join(SEED_DIR, fname)
        if not os.path.isfile(path):
            raise SystemExit(f"missing seed file: {path}")
        with open(path, "r", encoding="utf-8") as f:
            plain = f.read()
        if title in existing:
            node = existing[title]
            node["content"] = nbm.plain_to_storage_html(plain)
            print(f"updated: {title}")
            continue
        fid = nbm.new_file_id()
        node = {
            "id": fid,
            "title": title,
            "node_type": "file",
            "content": nbm.plain_to_storage_html(plain),
            "children": [],
        }
        children.append(node)
        added += 1
        print(f"created: {title} ({fid})")
    nbm.sort_tree_children(folder)
    ws["current_folder_id"] = FASTAPI_FOLDER_ID
    ws["selected_node_id"] = FASTAPI_FOLDER_ID
    with open(WORKSPACE_PATH, "w", encoding="utf-8") as f:
        json.dump(ws, f, ensure_ascii=False, indent=2)
    legacy = os.path.join(ROOT, "local", "data", "notebook_workspace.json")
    if os.path.isfile(legacy):
        with open(legacy, "w", encoding="utf-8") as f:
            json.dump(ws, f, ensure_ascii=False, indent=2)
    print(f"done, added {added} files; selected FastAPI folder")


if __name__ == "__main__":
    main()
