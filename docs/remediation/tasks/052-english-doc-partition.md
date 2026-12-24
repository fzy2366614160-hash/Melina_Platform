# Task 052: 英语文档（文档应用第四分区）

**Wave:** W6 | **Issues:** —（新功能） | **Patterns:** P1,P3,P7

## 目标

新增「英语文档」模块：

- 在「文档」应用里作为继文稿、知识库、备忘录之后的**第四个大类**出现。
- 在英语学习的标签栏里也能直接进入（同一份数据，不复制）。
- 支持三种内容：**单词卡**、**短语卡**、**知识区**（自由文档，例如语法笔记、场景表达整理）。

## 必读

- `pyside/app/apps/notebook/model.py`（`nb_wengao` / `nb_knowledge` / `nb_root_memo` 分区定义）
- `backend/app/agent/tools/notebook_ops.py`（`PROTECTED_NODE_IDS`）
- `backend/app/agent/context/layer_builder.py`（分区中文名）
- `pyside/app/apps/english_learning/model.py`（`default_word_card` 等卡片结构）
- `.cursor/rules/pyside-arch-law.mdc`（单一数据源）

## 现状

- 单词卡只存在于英语学习 workspace（`english_learning/workspace.json` 的 `words`）。
- 文档应用三个分区写死在 notebook model 与 agent 侧多处。

## 方案

**数据归属**：英语文档的树放在 notebook workspace 下新根节点 `nb_english`（分区名 `english`），节点类型扩展：

```
{type: "folder" | "doc" | "word_card" | "phrase_card", ...}
word_card:   {id, type, lemma, ipa, meanings[], examples[{en,zh,source}], tags[], word_ref}
phrase_card: {id, type, phrase, meaning, examples[], scene, tags[]}
```

`word_ref` 指向英语学习里的单词 id：卡片内容以英语学习为准，文档侧只存引用和用户批注，避免两处各存一份释义。

**入口**：

- 文档应用左栏分区切换加「英语文档」。
- 英语学习标签栏加「英语文档」标签，嵌入同一个 `NotebookAppWindow`，打开时定位到 `nb_english`。

**AI**：

- `notebook_ops` 识别 `english` 分区；新增 `mcp_notebook_create_card`（type=word_card/phrase_card）。
- 英语学习 app 的工具组加 `notebook`，作用域限定 `nb_english`。

## 分步改法

1. model 增加 `nb_english` 根与迁移（已有 workspace 补根节点，不改动其他分区）。
2. 三处分区常量收敛成一个 `NOTEBOOK_PARTITIONS` 表（pyside 与 backend 各一份，或放 `shared/`）。
3. 卡片渲染组件：单词卡复用英语学习的卡片 widget。
4. 英语学习标签栏接入。
5. 工具与 skill（`english_doc.md`）。

## 不要做什么

- 不要在英语文档里复制一份单词释义。
- 不要为英语文档另起一个编辑器栈，正文仍用 `KnowledgeContentEdit`。

## 验收

- 文档应用能看到第四个分区，英语学习标签栏打开的是同一棵树。
- 在英语学习里改了单词释义，英语文档里的卡片同步显示。
- 对 AI 说「把 negotiate 做成单词卡放到商务英语文件夹」能落库。

## 影响面

文档应用、英语学习、notebook 工具、layer_builder 分区提示。
