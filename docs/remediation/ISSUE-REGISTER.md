# Issue Register

分级：**P0** 用户立刻可感知 | **P1** 功能/体验严重 | **P2** 架构/收敛债务

Pattern：见 [remediation-playbook.md](../../.cursor/skills/platform-iteration/references/remediation-playbook.md)

状态：`open` | `closed`（修复后更新）

---

## STARTUP — 启动与加载

| ID | P | 症状 | 根因 | 证据 | Pattern | Task |
|----|---|------|------|------|---------|------|
| STARTUP-01 | P0 | 切应用 loading 仍卡死 | QWidget 全量在 GUI 线程 `_ensure_app_page` | `main_window.py:1006-1154` | P9 | 006 |
| STARTUP-02 | P0 | loading 转圈不动 | 事件循环被阻塞，QTimer 无法触发 | `main_window.py:1048-1051`, `insight_style_loading.py:18` | P9 | 006,010 |
| STARTUP-03 | P0 | 无等待光标 | `wait_cursor=False` | `main_window.py:1050` | P9 | 010 **closed** |
| STARTUP-04 | P0 | 英语学习首次进入极慢 | 11 tab 一次构建 + `_refresh_all()` | `english_learning_window.py:197-216` | P9 | 007 |
| STARTUP-05 | P0 | 英语启动拉 torch | speaking import 链触发 torch | `speaking_app.py` → `tts_engine_for_speaking.py:37` | P9 | 008 |
| STARTUP-06 | P0 | 双击文档弹窗冻结 | 无 overlay；`__init__` 全量构建+HTTP | `scratchpad_window.py:769`, `main_window.py:849` | P9,P10 | 009 |
| STARTUP-07 | P1 | 重复预取 workspace | Prepare 线程重复 load 已在 shell 的数据 | `main_window.py:322-323`, `_AppPrepareThread` | P9 | 006 |
| STARTUP-08 | P1 | 文档树大量 tile 阻塞 | `_rebuild_tree` + `_append_node_grid` 同步 | `notebook_app_window.py:486-493,1564` | P9 | 006 |
| STARTUP-09 | P2 | scratchpad 首次 singleton 全付 | `ensure_scratchpad` 一次建 96KB 窗口 | `scratchpad_window.py:82-105` | P9 | 009 |
| STARTUP-10 | P2 | TaskSidePanel 初始化读盘 | `reload_tasks` 在 `__init__` | `task_side_panel.py:263-273` | P9 | 009 |

---

## EDITOR — 文本编辑器

| ID | P | 症状 | 根因 | 证据 | Pattern | Task |
|----|---|------|------|------|---------|------|
| EDITOR-01 | P0 | 字号乱跳 | px widget + pt spin + QSS 三套 | `notebook_app_window.py:380-414`, `scratchpad_window.py:601,1402` | P2 | 016,017 |
| EDITOR-02 | P1 | agent 写入比正文小 | RichDocument 15px vs editor 18px | `document_dark.py:23` | P2 | 018 |
| EDITOR-03 | P1 | 知识库 agent MD 不渲染 | raw markdown 写入 + setPlainText | `knowledge_tools.py:147`, `knowledge_app_window.py:612` | P1,P2 | 019,020 |
| EDITOR-04 | P1 | 知识库图片丢失 | setHtml 非 load_html_from_storage | `knowledge_app_window.py:614` | P4 | 019 |
| EDITOR-05 | P1 | 英语三套编辑器 | BlockFlow / WritingStudio / fields | `writing_app.py`, `writing_studio.py` | P8 | 021 |
| EDITOR-06 | P2 | spin 改值污染后续输入 | valueChanged 无选区 guard | `notebook_app_window.py:419` | P2 | 016 |
| EDITOR-07 | P2 | propose_edit 丢格式 | insertText plain | `document_edit_utils.py:42` | P6 | — |
| EDITOR-08 | P2 | 存储格式双轨 | HTML vs Qt toHtml vs MD | notebook vs knowledge | P12 | 019,020 |
| EDITOR-09 | P2 | 英语 block 22/26px 非 scale | 硬编码 _TEXT_CSS | `block_flow.py:48`, `writing_app.py:62` | P2 | 029 |
| EDITOR-10 | P2 | pull format pointSize -1 | 读 fontPointSize 在 pixel 字体上 | `notebook_app_window.py:813-850` | P2 | 016 |

---

## AGENT — 右侧 Agent

| ID | P | 症状 | 根因 | 证据 | Pattern | Task |
|----|---|------|------|------|---------|------|
| AGENT-01 | P0 | 无 token 流式 | blocking JSON chat | `llm_client.py`, `service.py:88` | P1,P6 | 015 |
| AGENT-02 | P0 | 开文档 agent 不知正文 | 远端路径丢 document_context | `client.py:96`, `layer_builder.py` | P1,P12 | 015 |
| AGENT-03 | P0 | 无法取消 | 无 thread cancel | `main_window.py:1432-1484` | P1 | 015 |
| AGENT-04 | P1 | 进度卡顿 | 每次 progress 全量 setHtml | `main_window.py:1495-1497` | P9 | 015 |
| AGENT-05 | P1 | 本地 websearch 崩 | WebSearchMcpRuntime 未导入 | `service.py:206` | P1 | 015 |
| AGENT-06 | P1 | 三套 chat 重复 | shell / document_agent / web_agent | 多处 | P8 | 015,049 |
| AGENT-07 | P2 | 显示 10 vs 20 条不一致 | refresh vs send 窗口不同 | `main_window.py:1885 vs 1497` | P6 | 015 |
| AGENT-08 | P2 | 错误仅弹窗 | QMessageBox 无气泡 | `main_window.py:1552` | P6 | 015 |
| AGENT-09 | P2 | local max_rounds=2 | 与 backend 6 不一致 | `service.py:223` | P12 | 047 |
| AGENT-10 | P2 | workspace_roots 过大 POST | 整树序列化 | `notebook_app_window.py:1012` | P8 | 015 |

---

## UI — 全局样式与布局

| ID | P | 症状 | 根因 | 证据 | Pattern | Task |
|----|---|------|------|------|---------|------|
| UI-01 | P0 | 字体头尾被切 | fixed height < font+padding | `wordbook_panel.py:572-628,1435` | P2,P3 | 032 |
| UI-02 | P0 | 一行字出滚动条 | line-height+固定高度 | `reader_widget.py:828`, `sentence_study_widget.py:94` | P2,P3 | 024 |
| UI-03 | P0 | 全局 QLabel 被染色 | 无 scope QSS | `main_window.py:1239`, `reading_app.py:40` | P2 | 022 |
| UI-04 | P1 | 边框套边框丑 | 嵌套 1px solid | `wordbook_panel.py:481`, `speaking_app.py:89` | P2,P3 | 030 |
| UI-05 | P1 | 单词书垂直居中浮空 | addStretch 三明治 | `wordbook_panel.py:1439-1448` | P3 | 032 |
| UI-06 | P1 | 694 处非法字号 | 未用 typography | 全库统计 | P2 | 024-029 |
| UI-07 | P1 | 9 套 theme 漂移 | 并行 DS | 见 ui-tokens.md 表 | P2 | 023 |
| UI-08 | P2 | 1592 setStyleSheet | 无收敛 | 96 files | P2 | 023-029 |
| UI-09 | P2 | 中间栏偏窄 | 固定宽 600 内面板 | `speaking_app.py:542` | P3 | 031 |
| UI-10 | P2 | 47 处 AlignCenter 滥用 | 正文区居中 | 多文件 | P3 | 031 |
| UI-11 | P2 | 351 addStretch 误用 | _peer 间空白 | 多文件 | P3 | 031 |
| UI-12 | P2 | budget 13px 字号 | 非 scale | `budget/theme.py` | P2 | 023 |
| UI-13 | P2 | web_agent WA_FONT_PX=15 | 非 scale | `web_agent/theme.py` | P2 | 023 |
| UI-14 | P2 | llm studio 全局 QLabel | STUDIO_STYLESHEET | `llm/studio/theme.py:123` | P2 | 022 |

---

## ACQ — 信息采集

| ID | P | 症状 | 根因 | 证据 | Pattern | Task |
|----|---|------|------|------|---------|------|
| ACQ-01 | P1 | 三套 RSS/搜索 | 无统一契约 | reading vs search vs observatory | P11 | 044 |
| ACQ-02 | P1 | 默认源冲突 | CGTN vs BBC 两套 default | `model.py:1205`, `sources.py:26` | P11 | 044 |
| ACQ-03 | P1 | 英语源不可管 | workspace 内无 UI | `reading.news_sources` | P7 | 045 |
| ACQ-04 | P2 | SearXNG 硬编码 | 127.0.0.1:8888 | `search_service.py:159` | P5,P11 | 046 |
| ACQ-05 | P2 | ensure_searxng 未调用 | dead helper | `search_service.py:52-63` | P1 | 046 |
| ACQ-06 | P2 | 双 RSS 解析器 | feedparser vs ET | reading_engine vs observatory | P11 | 044 |
| ACQ-07 | P2 | interval 不生效 | refresh 忽略 interval | `observatory/service.py` | P7 | 044 |
| ACQ-08 | P2 | URL test 不验 RSS | HTTP only | `subscription_manager_dialog.py:65` | P7 | 044 |
| ACQ-09 | P2 | search timeout 未传递 | 硬编码 15s | `search_service.py:163`, `client.py:47` | P1 | 046 |
| ACQ-10 | P2 | 字段名 link/url 混用 | 无 AcquiredItem | 各模块 | P11 | 044 |

---

## DIALOG — 弹窗与小窗

| ID | P | 症状 | 根因 | 证据 | Pattern | Task |
|----|---|------|------|------|---------|------|
| DIALOG-01 | P0 | 任务/英语模式拖不动 | drag 在 hidden stack 内 | `scratchpad_window.py:810-999,2286` | P10 | 011 **closed** |
| DIALOG-02 | P1 | 保存/另存为 丑 | native QDialogButtonBox | `notebook_dialogs.py:185` | P10 | 013 |
| DIALOG-03 | P1 | 英语助手布局乱 | 三重标题+双 scroll | `english_assistant_panel.py`, `daily_plan_view.py:342` | P3,P10 | 014 |
| DIALOG-04 | P2 | 无共享 dialog 基类 | 20+ snowflake QDialog | ISSUE inventory | P8 | 013 |
| DIALOG-05 | P2 | EnglishMini 不记几何 | 无 persistence | `mini_window.py` | P10 | 012 |
| DIALOG-06 | P2 | _should_start_window_drag 死代码 | 未调用 | `scratchpad_window.py:780` | P8 | 011 |
| DIALOG-07 | P2 | 双 chat scratchpad+shell | DocumentAgentChatPanel | `scratchpad_window.py:633` | P8 | 015 |
| DIALOG-08 | P2 | MiniDictPopup 浮层重叠 | Tool 顶栏 | `mini_dict_popup.py` | P3 | 014 |
| DIALOG-09 | P1 | 小窗从大屏拖到小屏右边被裁掉 | 拖动锁住大屏尺寸，松手后不收进小屏 | `scratchpad_window.py` `_fit_onto_current_screen` | P3,P10 | **closed** |

---

## ENG — 英语模块

| ID | P | 症状 | 根因 | 证据 | Pattern | Task |
|----|---|------|------|------|---------|------|
| ENG-01 | P1 | 收藏入口分散 | 5+ UI 入口各写一遍 | `english_learning_window.py:837+` | P4,P8 | 033 |
| ENG-02 | P1 | 例句模式空 | 读 `sentence` 非 `en` | `sentence_study_widget.py:54` | P4 | 035 |
| ENG-03 | P0 | 例句/短语 TTS 崩 | 无 tts.speak() | `sentence_study_widget.py:162`, `tts_service.py` | P1 | 036 |
| ENG-04 | P1 | 阅读历史无封面 | `_hist_row` 忽略 cover | `reading_home.py:173` | P4 | 037 |
| ENG-05 | P1 | 新闻历史无图 | record 无 image 字段 | `reading_news.py:377` | P4 | 037 |
| ENG-06 | P1 | 口语测试 stub | QMessageBox 下一轮 | `speaking_app.py:1275` | P1,P6 | 038 |
| ENG-07 | P1 | 录音无 transcript/评分 | 空 transcript 持久化 | `speaking_practice.py:590` | P1 | 038 |
| ENG-08 | P1 | ASR 不可用 | English_Component 缺失 | `asr/__init__.py:47` | P1,P5 | 040 |
| ENG-09 | P1 | TTS 双栈 | Kokoro vs edge-tts | `common/tts` vs `tts_service.py` | P8 | 040 |
| ENG-10 | P1 | 今日计划四套 | daily_plan/today_word/daily_plans/home | 多文件 | P12 | 041 |
| ENG-11 | P1 | 作文题选错库 | ws.collections vs writing.collections | `daily_plan_view.py:1555` | P4 | 042 |
| ENG-12 | P1 | 添加任务需先有 plan | add_booth no-op | `daily_plan_view.py:159-165` | P1 | 043 |
| ENG-13 | P0 | TodayPlanPage NameError | 缺 QCheckBox import | `today_plan_page.py:18-95` | P1 | 041 |
| ENG-14 | P2 | 卡片内详情删除 | navigate 跳转替代 | `cards.py:623`, doc:14-15 | P6 | — |
| ENG-15 | P2 | legacy starred_examples 双写 | import 写两套 | `english_learning_window.py:1284` | P12 | 034 |
| ENG-16 | P2 | 录音路径 abs/rel 混用 | block_flow vs speaking | 两处 | P4 | 040 |
| ENG-17 | P2 | Part1 思考 1 秒 | 疑似应为 60 | `speaking_practice.py:681` | P4 | 038 |
| ENG-18 | P2 | DailyEngine spoken_scenes 过时 | 死字段 | `daily_engine.py:73` | P8 | 041 |
| ENG-19 | P2 | 取消收藏单词=删词条 | **产品设计** — 非 bug | `english_learning_window.py:851` | — | 033 仅统一入口 |
| ENG-20 | P2 | 例句/小说收藏语义不同 | 多 store 策略 | model.py 各段 | P4 | 033 文档化 |

---

## ARCH — 架构与分层

| ID | P | 症状 | 根因 | 证据 | Pattern | Task |
|----|---|------|------|------|---------|------|
| ARCH-01 | P1 | 任务双写 | JsonStorage + TaskBackendClient | `task_management_window.py:1213` | P12 | 049 |
| ARCH-02 | P1 | 预算三存储 | SQLite+JSON+shell | budget app vs storage | P12 | 049 |
| ARCH-03 | P1 | 模型解析三套 | role vs config 优先级 | `model_resolve.py`, `chat_runtime.py`, `scene_runtime.py` | P12 | 047 |
| ARCH-04 | P1 | 9 套 HTTP 客户端 | 无共享 | 多 api_client + urllib | P5,P8 | 048 |
| ARCH-05 | P1 | 35+ QThread 样板 | 无 shared worker | 多 window 文件 | P8,P9 | 048 |
| ARCH-06 | P2 | now_iso 7 份 | 重复 util | 多文件 | P8 | 048 |
| ARCH-07 | P2 | markdown_html 双份 | pyside/backend 漂移 | 两路径 | P8 | 048 |
| ARCH-08 | P2 | work_system urllib | UI 层 HTTP | `work_system_window.py:100` | P5 | 048 |
| ARCH-09 | P2 | observatory urllib in UI | QThread 内联 | `global_observatory_window.py:92` | P5 | 048 |
| ARCH-10 | P2 | unified_lookup 桌面爬 | 应走后端 crawler | `unified_lookup.py:85` | P5 | 045 |
| ARCH-11 | P2 | main.py 胖控制器 | task 逻辑 inline | `backend/app/main.py:291` | P8 | 049 |
| ARCH-12 | P2 | 无 CI | 无 workflow | 仓库 | P13 | 050 |
| ARCH-13 | P2 | 测试仅 4 文件 | rich_document only | `pyside/tests/` | P13 | 050 |
| ARCH-14 | P2 | 非 git 仓库 | baseline 靠 hook | — | P13 | 003,050 |

---

## GUARD — 自动化守卫

| ID | P | 症状 | 根因 | 证据 | Pattern | Task |
|----|---|------|------|------|---------|------|
| GUARD-01 | P0 | 模型不理解 skill | 无 alwaysApply rules | 无 `.cursor/rules` | P13 | 001 **closed** |
| GUARD-02 | P0 | 无自动检查 | 脚本未实现 | 无 check_*.py | P13 | 002 **closed** |
| GUARD-03 | P1 | 改完仍回归 | 无 hook | 无 hooks.json | P13 | 003 **closed** |
| GUARD-04 | P1 | 无 baseline | 无法棘轮 | baseline.json 空 | P13 | 004 **closed** |
| GUARD-05 | P2 | legacy FONT 40/30 扩散 | typography 遗留 | `typography.py:21-26` | P2 | 005 |

---

## 统计

| 级别 | 数量 |
|------|-----:|
| P0 | 18 |
| P1 | 42 |
| P2 | 40 |
| **合计** | **100** |

`001` rules 文档已交付；实现 guard 脚本见 task 002。
