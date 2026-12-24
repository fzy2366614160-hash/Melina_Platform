# Task 053: 英语全能搜索 + AI 生成爬虫

**Wave:** W6 | **Issues:** —（新功能） | **Patterns:** P5,P11,P12

## 目标

1. **全能搜索**：输入一个主题（例如「商务谈判」），聚合 SearXNG、已有词典适配器、RSS，返回可用的例句来源。
2. **AI 生成爬虫**：用户给一个网址（例如某商务英语网站），AI 读页面结构后**生成抓取代码**，把该站点上的例句全部抓下来。
3. 抓到的例句由 AI 归入**自定义口语场景**，生成例句卡片。
4. 配套 skill。

## 必读

- `.cursor/skills/platform-iteration/references/acquisition.md`（`FeedSourceSpec` / `AcquiredItem` 契约）
- `backend/app/english_crawler/`（现有 Youdao 适配器）
- `backend/app/acquisition/`
- `pyside/app/apps/english_learning/model.py`（`ws["speaking"]`、`default_speaking_node`）
- `shared/tool_policy.py`（风险分级）

## 执行策略（用户已定，不可放宽）

> 先给我看代码和目标网址，我点确认再在独立进程里跑（限时、只写入数据目录）。

具体为：

1. AI 生成代码后**只保存不执行**：`data/english_crawler/generated/<job_id>/crawler.py` + `job.json {url, allowed_hosts, created_at, status: "pending_review"}`。
2. 桌面弹出审阅窗：显示目标网址、允许访问的域名、完整代码（只读、语法高亮）。只有用户点「确认运行」才进入下一步；对话里 AI 无权触发运行。
3. 运行在**独立子进程**：
   - `subprocess` 启动 `python -I runner.py <job_dir>`，`cwd` 设为 job 目录，环境变量清空到白名单。
   - 硬超时（默认 120 秒，界面可调到 600 秒），超时 kill 整个进程树。
   - runner 只开放一个输出口：向 stdout 逐行写 JSON（`AcquiredItem`），由父进程校验后写入 `data/english_crawler/results/<job_id>.jsonl`。子进程本身不拿到任何数据目录以外的路径。
   - 网络限制：runner 包装 `requests` / `httpx`，请求前校验 host 在 `allowed_hosts` 内；子进程禁止 `subprocess`、`os.system`、写文件（runner 开头 monkeypatch `builtins.open` 只读、移除 `os.remove` 等）。这是纵深防御，主隔离仍是独立进程 + 超时 + 父进程写盘。
4. 代码有任何修改都回到 `pending_review`，需要重新确认。
5. 工具风险：`mcp_english_crawler_generate` 为 write（只生成），**不提供** run 工具给模型。

## 搜索与生成流程

1. `mcp_english_search(topic)`：SearXNG（读配置，不写死地址）+ 词典适配器 → 候选来源列表。
2. 用户选一个网址 → 后端用 Playwright 取渲染后的 HTML 片段（截断、去脚本）交给 LLM。
3. LLM 生成符合 `runner` 接口的 `crawl(fetch) -> Iterable[dict]` 函数，只能用传入的 `fetch`。
4. 审阅 → 运行 → 结果入库。
5. `mcp_english_scene_assign`：AI 把结果按场景分组，写入 `ws["speaking"]["collections"]`，每条生成例句卡片（en、zh、来源 URL、场景）。

## 不要做什么

- 不要在后端主进程里 `exec` 生成的代码。
- 不要让对话直接触发运行，哪怕用户在对话里说「运行」——只打开审阅窗。
- 不要新建第四条抓取管线，结果必须是 `AcquiredItem`。

## 验收

- 给一个商务英语网站，生成代码 → 审阅窗显示网址和代码 → 确认后 120 秒内结束，结果写入 jsonl。
- 构造一段访问非白名单域名 / 写文件 / 死循环的代码：分别被拦截、被拦截、超时被杀，主进程不受影响。
- 结果被分到至少两个口语场景，卡片带来源。

## 影响面

英语学习口语页、acquisition、后端新增 job API、桌面审阅对话框。
