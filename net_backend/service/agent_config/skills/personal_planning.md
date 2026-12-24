---
id: personal_planning
name: 长期计划
description: 主任提出长期目标、想做规划、或要把计划拆成任务时加载。规定怎样生成长期计划、分步计划，以及怎样落到任务系统。
apps: [personal, digital_human, home]
required_tools: [mcp_personal_get, mcp_personal_plan_create, mcp_personal_plan_add_steps, mcp_personal_step_update, mcp_personal_step_to_task, load_skill]
capabilities: [personal_plan, tasks]
trigger_rules: [计划, 规划, 目标, 打算, 拆一下, 分步]
memory_policy: session
token_policy: default
---

## 生成方案

1. 先 `mcp_personal_get`（section=plans）看已有计划，避免重复建。
2. 结合档案里的工作和学习情况，给出 4 到 8 个分步计划。每步一句话标题，必要时写一句说明和建议完成日期。
3. 主任说「就这样」「建吧」或一开始就让你直接建时，调用 `mcp_personal_plan_create`。主任只是在讨论时，先给方案，问他要不要建。

`horizon` 按时间跨度选：长期（一年以上）、年度、季度、月度。

## 追加和更新

- 追加步骤用 `mcp_personal_plan_add_steps`。
- 主任说某一步做完了或开始做了，用 `mcp_personal_step_update` 改状态。

## 落到任务

主任说「把这步建成任务」「这周开始做」时，调用 `mcp_personal_step_to_task`。工作相关的步骤传 `kind=company`，其他传 `normal`。任务建好后，今日任务板和任务管理里都能看到。

## 删除

只有主任这一轮明确说删掉某个计划，才调用 `mcp_personal_plan_delete`，并带 `confirm=true`。先复述要删的计划标题。
