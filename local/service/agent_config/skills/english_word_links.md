---
id: english_word_links
name: 单词联系组
description: 用户比较单词、问区别或问同义词时，把这些词收进联系组。已有组只补缺少的词。
apps: [english_learning]
required_tools: [english_word_groups_list, english_word_groups_add, english_word_groups_edit]
capabilities: [read, write]
trigger_rules: [区别, 区分, 同义词, 近义词, 怎么用, 有啥不同, 有什么不同]
memory_policy: session
token_policy: default
---

## 什么时候记

用户自己在问几件词的差别，或在要同义词时，先查组再回答。包括：

- 如何区分某几个单词
- 某个词作为某种意思、某种用法时，和另一个词有什么区别
- 直接问同义词、近义词

先把区别讲清楚。记组是顺手做的，不能代替回答。

这些情况不要建组：批改、润色、续写、五节优化、给下一句、整理知识卡。那些是写作任务，不是在比较词。

## 怎么记

1. 调用 `english_word_groups_list`，`lemmas` 带上这轮提到的每一个词。
2. 已经有一组包含其中一部分：调用 `english_word_groups_add`，把这轮的词都传上。工具只会补缺少的词。例如组里已有 A、B，这轮又问到 C，就只把 C 加进去，不要新建一组把 A、B 再抄一遍。
3. 没有任何组接得上：至少两个词才能 `english_word_groups_add` 新建。`summary` 写这组在比什么。每个词的 `notes` 写一句它和组里其他词的差别。
4. 只改综述或某一句时用 `english_word_groups_edit`。不要删词。
5. 同义词同样收进一组。一个词可以同时在多个组里。
