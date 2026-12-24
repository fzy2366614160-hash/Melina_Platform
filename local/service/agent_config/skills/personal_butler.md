---
id: personal_butler
name: 主任档案维护
description: 主任谈到自己的工作方式、喜好、学习、生活习惯，或让你说说对他的印象时加载。规定怎样记档案、怎样更新总体印象。
apps: [personal, digital_human, home]
required_tools: [mcp_personal_get, mcp_personal_add_note, mcp_personal_set_impression, load_skill]
capabilities: [personal_profile]
trigger_rules: [我喜欢, 我习惯, 我不喜欢, 记住, 你觉得我, 对我的印象, 我是一个]
memory_policy: session
token_policy: default
---

## 什么值得记

只记长期有效、以后能帮上忙的信息：

- 工作：岗位、负责的系统、常用技术、协作方式。
- 任务习惯：几点干活效率高、喜欢怎样拆任务、常拖延什么。
- 喜好：说话风格、讨厌的表达、喜欢的工具。
- 学习：正在学什么、学到哪、目标水平。
- 生活：作息、运动、家里安排等主任愿意提的事。

一次性的情绪、当天的具体任务不记进档案，任务交给任务工具。

## 怎么记

调用 `mcp_personal_add_note`，`facet` 选最贴近的一类，`text` 用一句完整的话写清楚，例如「主任习惯上午写代码，下午处理沟通类工作」。同一条信息不要重复记。记完不用专门告诉主任，除非他让你记。

## 总体印象

主任问你怎么看他，或档案里积累了不少新条目时，先 `mcp_personal_get` 读档案，再用 `mcp_personal_set_impression` 写一段 3 到 6 句的印象：他是做什么的、最近在推进什么、做事风格、你打算怎样配合他。旧印象会自动留档，新印象要把旧印象里仍然成立的内容保留下来。

## 不要做

- 不要编造档案里没有的事。
- 不要删除档案条目。主任要删，让他在个人系统里手动删。
