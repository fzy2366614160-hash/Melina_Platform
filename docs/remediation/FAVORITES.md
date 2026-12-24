# 英语模块 — 收藏语义（产品设计）

执行 task **033** 时必读。本文档是**既定策略**，不是待修复 bug。

## 单词（words[]）

| 操作 | 行为 |
|------|------|
| 收藏 | 写入/更新 `ws["words"]` 条目，`favorited=True`，附带 `fav_type` / `fav_source` |
| **取消收藏** | **从 `words[]` 删除该词条**（不是仅改 flag） |

来源：`english_learning_window.py` 注释 — 统一收藏表即唯一来源；取消收藏 = 彻底删除。

## 短语（phrases[]）

- 结构类似 words：`favorited` 等字段。
- 取消收藏语义：**待产品确认是否与单词相同**；当前部分入口只动 words，task 033 应统一入口并在此文档补全。

## 例句（sentences_v2 + starred_example_ids）

- 收藏 = 将例句 ID 加入 `starred_example_ids`（或等价 graph）。
- **取消收藏 ≠ 删除 sentences_v2 条目** — 仅取消星标关联。

## 阅读 — 小说（reading.novel_favs）

- 收藏 = 小说 ID 列表。
- 取消 = 从列表移除，不删书库内容。

## 写作块（block.pos_groups）

- 「收藏到本文档」= 文档内 `pos_groups`，**不触发全局 words[]**。
- 与单词表收藏独立。

## 卡片（cards）

- 卡片内 add entry：**明确不触发全局收藏**（`cards.py` 注释）。

## UI 要求（task 033）

1. 所有入口调用同一 `favorite_actions` helper（或等价模块）。
2. 按钮文案必须反映真实后果（例句「取消星标」≠ 单词「取消收藏并删除」）。
3. **禁止**将单词「取消收藏=删除」改为仅 `fav=False`。
