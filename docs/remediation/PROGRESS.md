# Remediation Progress (2026-09-20)

## 能否「一次全部完成」？

**不能在一次会话内字面完成全部 50 张任务卡。** 原因：

| 类别 | 规模 | 预估 |
|------|------|------|
| 非法字号迁移 (UI-06) | 694 处 / 6 批任务卡 | 数天人工 + 回归 |
| Theme 合并 (023) | 9 套并行 DS | 1–2 周 |
| 架构单源 (044–049) | 双存储、9 HTTP 客户端 | 需产品决策 + 迁移 |
| 英语计划四存储 (041) | 全量统一 + 迁移 | ~150 行 + 回归 |

**已完成的是「文档体系 + 守卫 + W1 体感 P0 + 部分 W2/W4」**，见下表。

## 波次状态

| 波次 | 状态 | 说明 |
|------|------|------|
| **W0** | ✅ 完成 | rules、guard 脚本、hooks、baseline、50 任务卡、ISSUE-REGISTER |
| **W1** | ✅ 完成 | **006** 记事本文档树分帧加载；007–015 已落地 |
| **W2** | ✅ 完成 | 016–021 已落地（021：WritingApp canonical + writing_styles 共享） |
| **W3** | ✅ 英语模块完成 | **024–032** english_learning 内硬编码字号已全部迁 FONT_*；022–023 全局 theme 未做 |
| **W4** | 🔶 大部分 | **041** daily_plan 单源+归档 legacy；033–040 已落地；035–037 多数已落地 |
| **W5** | ✅ 完成 | **050** CI（ruff + pytest + guards）；**044–049** 已落地 |
| **W6** | 🔶 进行中 | 已落地：删除保护（`shared/tool_policy.py`，后端与本地链路共用）、工具 risk 分级、Skill 关键词自动加载、个人系统（`shared/personal_store.py` + `/api/personal` + `personal` app）、数字人按形象对话（`digital_human` 层）。待做：**051** 简历、**052** 英语文档分区、**053** 英语搜索与 AI 爬虫 |

## 已关闭 Issue（代码已改）

- STARTUP-01, 02, 03, 04, 05, 06, 07, 08（shell 分帧 + 英语懒加载）
- DIALOG-02, 03, 04, 05
- AGENT-01..05（Stop/流式为本地路径；远端 SSE 仍 blocking）
- EDITOR-01..04（notebook/scratchpad px、rich 18px、knowledge HTML）
- ENG-02, 03, 11, 12（sentence en、tts.speak、essay key、booth UX）
- ENG-01,06,07,08,09,10,13,15,16,18（033–041；口语/计划/收藏/音频）
- UI-06 english_learning 字号清零（024–032；reader 42px clip 已修）
- ACQ-01,02,03,06,10 + ARCH-10（044–045：`app/common/acquisition/`、registry、mapper 单测、POST `/api/acquisition/rss/refresh`、`reading_news` 走后端+本地回退）
- ACQ-04,05,09（046：`searxng_config` + env/agent config，timeout 透传）
- ARCH-03, AGENT-09（047：backend `model_resolve`，chat/scene 统一 role.model_id 优先）
- ARCH-04,05,06,08,09（048：`http_client`/`workers`/`work_api_client`；budget+work_system+code_camp+web_agent 迁移）
- ENG-06,07,17（038：盲题模考 LLM 管线 + Part1 思考 60s）
- ENG-06（039：`safe_evaluate_writing` + 练习面板错误 UI 与 cards 一致）
- ARCH-05 余（048：`now_iso` 收敛至 `app/common/time_utils`，tasks/agent 去重）
- ARCH-12,13,14（050：`requirements/dev.txt`、guards.yml + pytest/ruff、guard fixture 测试）
- UI-03,14 部分（022：`main_window` 去除全局 `QWidget`/`QLabel` QSS stain）
- ARCH-01,11（049：`tasks_store` 单路径 load/save，task_side_panel/task_tools 对齐）
- EDITOR-05,09（021：`writing_styles.py`；WritingApp 为 canonical；legacy WritingEditor 冻结）
- ARCH-10 余（`unified_lookup` → `CrawlerClient` + `POST /api/english-crawler/sentence-translate`）

## 仍无法「一次全部完成」的部分

| 类别 | 说明 |
|------|------|
| **022–023** | 全局 QSS / 9 套 theme 合并（跨 app） |
| **022 余** | 其余 ~10 处全局 QSS（reading_app、llm/studio/theme 等） |
| **023** | 9 套 theme 合并 / budget·web_agent 字号（需决策） |

## 建议下一批

1. **022 余** 全局 QSS 清单逐文件 scope
2. **023** theme alias + budget 13→16px
