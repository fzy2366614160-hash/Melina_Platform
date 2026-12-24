# 一次性数据迁移（legacy → backend/data）

从仓库根目录的遗留 `data/` 或其它路径导入 JSON 到 `backend/data/` 下按 app 分目录的新布局（见 `backend/data/README.md`）。

```powershell
cd backend/scripts/migrations
python import_tasks.py          # → task_mgmt/tasks.json
python import_knowledge.py      # → knowledge/tree.json
python import_llm_data.py       # → agent/*.json
python import_home_chat.py      # → agent/home/*.json
# ...
```

启动 backend 时也会自动从旧扁平文件迁移（幂等）。

共享路径：`_paths.repo_root()`。
