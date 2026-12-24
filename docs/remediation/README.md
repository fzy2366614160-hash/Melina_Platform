# Platform Remediation — 执行指南

本目录是 PySide2+FastAPI 桌面平台**全面整改**的文档体系，供普通能力模型按波次执行。代码审计于 2026-09-20 完成（279 PySide 文件 + 84 backend 文件）。

## 文档地图

| 文件 | 用途 |
|------|------|
| [ISSUE-REGISTER.md](ISSUE-REGISTER.md) | 100 条分级问题（P0/P1/P2），含 file:line 与关联任务 |
| [tasks/](tasks/) | 50 张可执行任务卡 `NNN-slug.md` |
| [guards/GUARD-SPEC.md](guards/GUARD-SPEC.md) | 自动化检查脚本规格 |
| [guards/baseline.json](guards/baseline.json) | 违规计数棘轮 baseline（task 004 填充） |
| `.cursor/rules/pyside-ui-law.mdc` | 每次会话强制 UI 约束 |
| `.cursor/rules/pyside-arch-law.mdc` | 每次会话强制架构约束 |
| `.cursor/skills/platform-iteration/` | 行为 playbook + 表面契约 |

## 波次与依赖

```
W0 地基 ──► W1 体感 P0 ──► W2 编辑器 ──► W3 样式
                │                              │
                └──────────► W4 英语 ◄─────────┘
                                    │
                                    ▼
                              W5 架构/CI
```

| 波次 | 任务卡 | 目标 | 前置 |
|------|--------|------|------|
| **W0** | 001–005 | rules ✓、guard 脚本 ✓、hooks ✓、baseline ✓、typography 文档 | — |
| **W1** | 006–015 | 启动不卡、小窗可拖、agent 流式/context | W0 ✓；**010、011 已落地** |
| **W2** | 016–021 | 编辑器 px 统一、HTML 单路径 | W0 |
| **W3** | 022–032 | 全局 QSS、theme、694 字号分 6 批 | W0-002 |
| **W4** | 033–043 | 英语功能 bug（收藏语义保留删词条策略） | W2 部分 |
| **W5** | 044–050 | 采集契约、单源存储、CI | W3 部分 |

**并行建议：** W2 与 W1 可并行（不同文件）；W3 batch 可并行（024–029 各卡独立文件）。

## 任务卡模板

每张卡包含：

1. **目标** — 一句话
2. **必读** — rules + skill 路径
3. **涉及文件** — 全路径
4. **现状** — 证据行号
5. **分步改法**
6. **不要做什么** — 防跑偏（尤其 ENG-033 不改取消收藏=删词）
7. **验收** — 可复现步骤 + `python scripts/check_ui_law.py --changed-only`
8. **影响面**

## 执行者工作流

```
1. 读 ISSUE-REGISTER 中对应 ID
2. 打开 tasks/NNN-*.md
3. 读 playbook pattern + surface ref
4. 最小 diff 实现
5. 跑 guard（W0-002 落地后）
6. 在 ISSUE-REGISTER 标记 closed
```

## 字号基准（已统一）

**唯一 scale：** 16 / 18 / 20 / 22 / 24 / 26（`typography.py` 的 FONT_XS … FONT_PAGE）

旧 skill 写的 14–24 已废弃；以 rules + ui-tokens.md 为准。

## 产品设计备忘

- **取消收藏单词 = 从本地 words[] 删除词条** — 既定策略，不是 bug（ISSUE ENG-19）。任务 033 只统一入口与文档，不改语义。

## 统计摘要

| 指标 | 值 |
|------|-----|
| 硬编码 font-size | 694（398 off-scale） |
| setStyleSheet | 1592 / 96 files |
| theme 模块 | 9 |
| P0 issues | 18 |
| Task cards | 50 |

## 维护

- 问题关闭：更新 ISSUE-REGISTER 状态，不必改 playbook。
- baseline：仅 `--update-baseline` 在批量迁移后降低棘轮。
- 不要为每个模块新建 skill — 用 pattern + task card。
