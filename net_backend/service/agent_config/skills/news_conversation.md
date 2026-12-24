---
id: news_conversation
name: 新闻对话
description: 用户询问近几天新闻、公开报道或观察库订阅时加载。先根据已存条目回答，需要总结时读取观察库总结。
apps: [news, home]
required_tools: [mcp_observatory_summary, load_skill]
capabilities: [news_summary]
trigger_rules: [总结一下近几天的新闻, 近几天的新闻, 新闻总结]
memory_policy: session
token_policy: default
---

用户说「总结一下近几天的新闻」时，调用 `mcp_observatory_summary`，按工具返回的章节顺序回答：

1. 政治
2. 经济金融
3. 科技
4. 其他（环境、冲突、战争）
5. 小科技（订阅、开源项目、测评）

只使用观察库里已存的条目。某一节没有内容时，明确说这一节暂无近几天的新闻。

写入观察库的报道必须有 title、url、source、summary。没有来源的条目和登录页都拒绝。不要进入定时刷新，也不要调用刷新接口。
