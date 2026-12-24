# LLM 个人工作台

四个应用：`local`（本地前后端）、`net_backend`（云端后端）、`melina`（隧道、服务器前端、总控和权限）、`app`（移动端）。

## 目录结构

```text
LLM/
├── local/                 # local 应用：python local/run.py
│   ├── run.py             # 同时启动本地后端和桌面前端
│   ├── backend.py         # 本地后端，只监听本机，不挂隧道
│   ├── desktop.py         # 桌面前端
│   ├── frontend/          # PySide2 桌面代码（import app.xxx）
│   ├── service/app/       # 本地后端业务接口
│   └── data/              # 本地业务数据
├── net_backend/           # net_backend 应用：python net_backend/run.py
│   ├── run.py             # 云端后端；只有它向 Melina 挂隧道
│   ├── service/app/       # 云端后端业务接口
│   ├── ws_tunnel_agent.py
│   └── data/              # 云端后端自己的数据目录
├── melina/                # melina 应用：隧道、服务器前端、总控和权限
├── app/                   # 移动端应用：python app/run.py
│   └── site/              # 移动端页面
├── shared/                # 桌面、Melina、两端后端共用的纯逻辑模块
├── data/                  # Melina 账号库、安装包、新闻快照、英语进度、账号数据包
├── requirements/          # 分模块依赖
├── requirements.txt
├── pyproject.toml
└── setup-venv.ps1
```

`local/frontend`、`local/service` 与 `net_backend/service` 里都有名为 `app` 的包，靠各自的 `sys.path` 区分。
**本地业务数据在 `local/data/`；云端后端数据在 `net_backend/data/`；Melina 账号数据在仓库 `data/`。**

## 启动

```powershell
# 1. 虚拟环境（本地保留 .venv，不提交 Git）
.\setup-venv.ps1
.\.venv\Scripts\Activate.ps1

# 2. local：一个入口同时启动本地后端和桌面前端
python local/run.py
```

桌面先向 Melina 确认账号，确认后直连本机后端。本地后端不挂隧道。默认端口 `8765`；若被占用，`local/run.py` 会改用空闲端口。

另外三个应用各自启动：

```powershell
python melina/run.py
python app/run.py
python net_backend/run.py
```

移动端地址是 `http://127.0.0.1:8780/`。`net_backend` 只有在需要云端常驻时才启动，并且只有它向 Melina 挂隧道。

账号数据包的范围见 [docs/cloud-sync-scope.md](docs/cloud-sync-scope.md)。

## 用户与权限系统

- **存储**：Melina 账号库在仓库 `data/melina.db`（口令为 PBKDF2 散列，会话为 Bearer Token，7 天过期）
- **角色**：`admin`（全部权限）/ `user`（Agent 对话场景 + 数据读写）/ `viewer`（只读）
- **首次启动**自动创建默认管理员 `admin / admin123`（可用 `LLM_ADMIN_USER` / `LLM_ADMIN_PASSWORD` 覆盖，请尽快改密）
- **API**：
  - `POST /api/auth/login` → `{token, user}`；`POST /api/auth/logout`；`GET /api/auth/me`
  - `GET/POST/PATCH/DELETE /api/users/**`（仅 admin）
- **全局强制鉴权（可选）**：设 `LLM_AUTH_REQUIRED=1` 后，所有 `/api/**`（除登录）必须带 `Authorization: Bearer <token>`；
  默认关闭，保持局域网个人使用的既有行为。

## Agent 架构（简要）

- **Chat** → `POST /api/agent/chat`（多轮 FC，不走 Workflow）
- **Scene** → `POST /api/agent/scene/{id}`（按钮/定时固定流程，如 `daily_report`）
- **统一 LLM 网关**：后端所有大模型调用（Chat / Scene / 工时助手 / Code Camp / 新闻分析）
  一律经各自后端 `service/app/agent/models/llm_gateway.py` 的 `LlmGateway`，业务层禁止直接实例化 OpenAI SDK。
- **桌面端**：`local/frontend/app/common/llm_client.py` 的 `LlmClient` 是桌面唯一直连模型的入口
  （离线兜底路径）；正常路径优先走 backend 的 Agent API（`app/common/agent/client.py`）。

## 数据目录

`local/data/` 按业务分子目录；Agent/模型数据在 `agent/`。详见 [local/data/README.md](local/data/README.md)。
启动本地后端时会自动从旧扁平 JSON 迁移到新布局；API 路径不变。

### 从旧版根目录导入（一次性）

```powershell
cd local/service/scripts/migrations
python import_tasks.py
# 或：import_knowledge.py, import_llm_data.py, import_home_chat.py, ...
```

## 虚拟环境

`.venv/` **应保留在本地、已加入 `.gitignore`**，不要提交。克隆仓库后运行 `setup-venv.ps1` 即可。

## 常用环境变量

| 变量 | 说明 |
|------|------|
| `LLM_BACKEND_HOST` / `LLM_BACKEND_PORT` | 后端监听地址（默认 `127.0.0.1:8765`） |
| `MELINA_AUTH_BASE` | 桌面确认账号时访问的 Melina 地址 |
| `LLM_BACKEND_URL` | 桌面直连的本地后端地址，默认 `http://127.0.0.1:8765` |
| `LLM_AUTH_REQUIRED=1` | 强制所有 API 鉴权 |
| `LLM_ADMIN_USER` / `LLM_ADMIN_PASSWORD` | 首次初始化的管理员账号 |
| `LLM_CORS_ORIGINS` | 逗号分隔的 CORS 白名单 |
| `OBS_REFRESH_INTERVAL_SEC` | 观察站刷新间隔（秒） |
